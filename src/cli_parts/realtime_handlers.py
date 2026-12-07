from __future__ import annotations

import time
from contextlib import ExitStack
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Callable

from sqlalchemy.orm import Session

from src.foundation.realtime import RealtimeCollectorService, build_realtime_state_store, get_realtime_runtime_config


def run_realtime_collector_serve(
    *,
    session_local: Callable[[], Session],
    max_cycles: int | None,
    echo_fn: Callable[[str], None],
) -> None:
    with session_local() as session:
        config = get_realtime_runtime_config(session)
    store = build_realtime_state_store(config.redis_url)
    collector = RealtimeCollectorService(store=store, config=config)
    cycle = 0
    while True:
        cycle += 1
        with session_local() as session:
            cycle_result = collector.run_due_cycle(session)
        if not cycle_result.feed_runs:
            echo_fn(f"realtime-collector-serve: cycle={cycle} no_due_feeds=true")
        for result in cycle_result.feed_runs:
            freq = f" freq={result.freq}" if result.freq else ""
            echo_fn(
                "realtime-collector-serve: "
                f"cycle={cycle} feed_key={result.feed_key}{freq} status={result.status} "
                f"collection_status={result.collection_status} batch_id={result.batch_id or '-'} "
                f"fetched={result.fetched_rows} snapshots={result.snapshot_count} "
                f"deltas={result.delta_count} invalid={result.invalid_count}"
            )
            if result.message:
                echo_fn(f"realtime-collector-serve: feed_key={result.feed_key}{freq} message={result.message}")
        if max_cycles is not None and cycle >= max_cycles:
            return
        time.sleep(cycle_result.next_sleep_seconds)


def run_etf_minute_monitor_shadow(
    *,
    session_local: Callable[[], Session],
    day: date,
    history_timeout_seconds: int,
    wait_seconds: int,
    source_window_seconds: int,
    poll_seconds: float,
    redis_timeout_seconds: float,
    lease_seconds: int,
    echo_fn: Callable[[str], None],
) -> str:
    import json
    import signal
    from threading import Event

    from redis import Redis

    from src.foundation.config.settings import get_settings
    from src.foundation.realtime.etf_minute_history_pg import (
        configure_etf_history_read, is_etf_history_trade_day, read_pg_etf_monitor_history,
    )
    from src.foundation.realtime.etf_rt_min_store import EtfMinuteStore
    from src.foundation.realtime.market_clock import CN_TIMEZONE
    from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
    from src.ops.services.etf_realtime_monitor.shadow import ShadowTiming, run_shadow_day
    from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

    if day != datetime.now(CN_TIMEZONE).date():
        raise ValueError("真实行情旁路仅处理北京时间当日")
    if redis_timeout_seconds <= 0:
        raise ValueError("Redis 连接与读取超时须为正")
    timing = ShadowTiming(timedelta(seconds=wait_seconds), timedelta(seconds=source_window_seconds),
                          timedelta(seconds=poll_seconds), timedelta(seconds=lease_seconds))
    settings = get_settings()
    state_url = settings.etf_shadow_redis_url.strip()
    if not state_url:
        raise ValueError("旁路需要配置 GOLDENSHARE_ETF_SHADOW_REDIS_URL")

    with session_local() as session:
        configure_etf_history_read(session, history_timeout_seconds)
        if not is_etf_history_trade_day(session, day):
            return "market_closed"

    spec = MonitorSpec.load()

    def load_baseline():
        with session_local() as session:
            configure_etf_history_read(session, history_timeout_seconds)
            history = read_pg_etf_monitor_history(session, day, spec.codes, MINUTES)
        return build_baseline(history, spec)

    stop = Event()
    previous_handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGINT, signal.SIGTERM)}

    def request_stop(_signum, _frame):
        stop.set()

    try:
        for signum in previous_handlers:
            signal.signal(signum, request_stop)
        options = {"decode_responses": True, "socket_timeout": redis_timeout_seconds,
                   "socket_connect_timeout": redis_timeout_seconds}
        with Redis.from_url(settings.redis_url, **options) as source, Redis.from_url(state_url, **options) as state:
            store = MonitorStateStore(state, prefix="rt:etf:monitor:shadow", target="shadow", day=day, spec=spec)
            return run_shadow_day(
                store, EtfMinuteStore(source).read_etf_minute_window, load_baseline=load_baseline, timing=timing,
                clock=lambda: datetime.now(CN_TIMEZONE), pause=stop.wait, stopped=stop.is_set,
                emit=lambda event: echo_fn(json.dumps(event, ensure_ascii=False, separators=(",", ":"))),
            )
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_etf_minute_monitor_send_trial(
    *, day: date, timeout_seconds: int, redis_timeout_seconds: int, lease_seconds: int,
) -> str:
    import asyncio

    import httpx
    from redis import Redis
    from redis.exceptions import RedisError

    from src.foundation.config.settings import get_settings
    from src.foundation.realtime.market_clock import CN_TIMEZONE
    from src.ops.services.etf_realtime_monitor.baseline import MonitorSpec
    from src.ops.services.etf_realtime_monitor.delivery import deliver_next_trial_card
    from src.ops.services.etf_realtime_monitor.feishu import validate_webhook
    from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

    if day != datetime.now(CN_TIMEZONE).date():
        raise ValueError("ETF 试发只处理北京时间当日的待发卡片")
    if lease_seconds <= timeout_seconds + redis_timeout_seconds:
        raise ValueError("ETF 试发领取期须长于 HTTP 总超时与 Redis 超时之和")
    settings = get_settings()
    state_url = settings.etf_trial_redis_url.strip()
    webhook = settings.etf_trial_webhook_url.strip()
    secret = settings.etf_trial_webhook_secret.strip()
    if not all((state_url, webhook, secret)):
        raise ValueError("ETF 试发需要专用 Redis、飞书机器人地址和签名密钥")
    validate_webhook(webhook)

    async def send(store: MonitorStateStore) -> str:
        async with httpx.AsyncHTTPTransport(verify=True, trust_env=False, retries=0) as transport:
            return await deliver_next_trial_card(
                store, transport, webhook=webhook, secret=secret, clock=lambda: datetime.now(CN_TIMEZONE),
                timeout_seconds=timeout_seconds, lease_seconds=lease_seconds,
            )

    try:
        client = Redis.from_url(
            state_url, decode_responses=True, socket_timeout=redis_timeout_seconds,
            socket_connect_timeout=redis_timeout_seconds,
        )
    except ValueError:
        raise ValueError("ETF 试发 Redis 地址无效") from None
    try:
        with client:
            store = MonitorStateStore(client, prefix="rt:etf:monitor:trial", target="trial", day=day,
                                      spec=MonitorSpec.load())
            return asyncio.run(send(store))
    except RedisError:
        return "redis_unavailable"


def run_etf_minute_monitor_archive(
    *, session_local: Callable[[], Session], day: date | None, mode: str | None, scheduled: bool,
) -> dict:
    from redis import Redis
    from redis.exceptions import RedisError
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError, SQLAlchemyError
    from sqlalchemy.orm import sessionmaker

    from src.foundation.config.settings import get_settings
    from src.foundation.realtime.etf_rt_min_store import EtfMinuteStore
    from src.foundation.realtime.market_clock import CN_TIMEZONE
    from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable
    from src.ops.services.etf_realtime_monitor.archive import ArchiveResult, archive_trade_date
    from src.ops.services.etf_realtime_monitor.baseline import MonitorSpec
    from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

    now = datetime.now(CN_TIMEZONE)
    settings = get_settings()
    if scheduled:
        mode, day = settings.etf_archive_mode, now.date()
    assert day is not None
    identity = {"trade_date": day.isoformat(), "mode": mode}
    if scheduled and mode == "disabled":
        return identity | asdict(ArchiveResult("disabled"))
    if mode not in {"shadow", "live"}:
        raise ValueError("ETF 收盘归档模式须为 shadow 或 live，定时任务也可配置为 disabled")

    monitor_url = (settings.etf_shadow_redis_url if mode == "shadow" else settings.etf_live_redis_url).strip()
    if not monitor_url:
        raise ValueError("ETF 收盘归档尚未配置所选模式的 Redis 地址")

    archive_engine = None
    if mode == "shadow":
        target = settings.etf_shadow_archive_database_url.strip()
        if not target:
            raise ValueError("ETF 旁路归档需要独立 PostgreSQL 地址")
        try:
            archive_url = make_url(target)
            primary_url = make_url(settings.database_url)
            if (archive_url.get_backend_name() != "postgresql" or not archive_url.database
                    or not primary_url.database or archive_url.database == primary_url.database):
                raise ValueError("ETF 旁路归档必须使用与业务库名称不同的 PostgreSQL 数据库")
            archive_engine = create_engine(archive_url)
        except ArgumentError:
            raise ValueError("ETF 旁路归档数据库地址无效") from None

    try:
        options = {"decode_responses": True, "socket_connect_timeout": 2, "socket_timeout": 2}
        with ExitStack() as stack:
            try:
                quotes = stack.enter_context(Redis.from_url(settings.redis_url, **options))
                state = stack.enter_context(Redis.from_url(monitor_url, **options))
            except ValueError:
                raise ValueError("ETF 收盘归档 Redis 地址无效") from None
            outcome = archive_trade_date(
                day, session_factory=sessionmaker(archive_engine) if archive_engine is not None else session_local,
                calendar_session_factory=session_local, quotes=EtfMinuteStore(quotes),
                monitor=MonitorStateStore(state, prefix=f"rt:etf:monitor:{mode}", target=mode,
                                          day=day, spec=MonitorSpec.load()), now=now,
            )
        return identity | asdict(outcome)
    except (RedisError, SQLAlchemyError, RealtimeStateStoreUnavailable) as exc:
        return identity | asdict(ArchiveResult("failed")) | {"reason": type(exc).__name__}
    finally:
        if archive_engine is not None:
            archive_engine.dispose()
