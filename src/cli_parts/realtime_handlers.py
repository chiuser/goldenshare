from __future__ import annotations

import time
from datetime import date, datetime, time as datetime_time, timedelta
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


def run_etf_minute_monitor_live(
    *, session_local: Callable[[], Session], echo_fn: Callable[[str], None],
) -> str:
    import asyncio
    import json
    import signal
    from threading import Event

    import httpx
    from redis import Redis
    from redis.exceptions import RedisError
    from sqlalchemy.exc import SQLAlchemyError

    from src.foundation.config.settings import get_settings
    from src.foundation.realtime.etf_minute_history_pg import (
        configure_etf_history_read, is_etf_history_trade_day, read_pg_etf_monitor_history,
    )
    from src.foundation.realtime.etf_rt_min_store import EtfMinuteStore
    from src.foundation.realtime.market_clock import CN_TIMEZONE
    from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
    from src.ops.services.etf_realtime_monitor.delivery import deliver_next_card
    from src.ops.services.etf_realtime_monitor.feishu import validate_webhook
    from src.ops.services.etf_realtime_monitor.live import LiveTiming, run_live_day
    from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

    def clock():
        return datetime.now(CN_TIMEZONE)

    now = clock()
    if now.time() < datetime_time(9, 25):
        return "outside_session"
    day = now.date()
    settings = get_settings()
    timing = LiveTiming(timedelta(seconds=27), timedelta(seconds=27),
                        timedelta(seconds=1), timedelta(seconds=15))

    def load_baseline():
        with session_local() as session:
            configure_etf_history_read(session, 6)
            history = read_pg_etf_monitor_history(session, day, spec.codes, MINUTES)
        return build_baseline(history, spec)

    stop = Event()
    previous_handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGINT, signal.SIGTERM)}

    def request_stop(_signum, _frame):
        stop.set()

    try:
        options = {"decode_responses": True, "socket_timeout": 2, "socket_connect_timeout": 2}
        try:
            redis_client = Redis.from_url(settings.redis_url, **options)
        except ValueError:
            raise ValueError("ETF 正式监控 Redis 地址无效") from None
        with redis_client as client:
            spec = MonitorSpec.load()
            store = MonitorStateStore(client, prefix="rt:etf:monitor:live", target="live", day=day, spec=spec)
            if now.time() >= datetime_time(15) and not store.has_checkpoint():
                return "outside_session"
            with session_local() as session:
                configure_etf_history_read(session, 6)
                if not is_etf_history_trade_day(session, day):
                    return "market_closed"
            webhook = settings.etf_live_webhook_url.strip()
            secret = settings.etf_live_webhook_secret.strip()
            if not webhook or not secret:
                raise ValueError("ETF 正式监控需要配置飞书机器人地址和签名密钥")
            validate_webhook(webhook)
            for signum in previous_handlers:
                signal.signal(signum, request_stop)

            async def send():
                async with httpx.AsyncHTTPTransport(verify=True, trust_env=False, retries=0) as transport:
                    return await deliver_next_card(
                        store, transport, webhook=webhook, secret=secret, clock=clock,
                        timeout_seconds=5, lease_seconds=8,
                    )

            return run_live_day(
                store, EtfMinuteStore(client).read_etf_minute_window, load_baseline=load_baseline, timing=timing,
                clock=clock, pause=stop.wait, stopped=stop.is_set, deliver_due=lambda: asyncio.run(send()),
                emit=lambda event: echo_fn(json.dumps(event, ensure_ascii=False, separators=(",", ":"))),
            )
    except (RedisError, SQLAlchemyError) as exc:
        echo_fn(f"ops-etf-minute-monitor: unavailable={type(exc).__name__}")
        return "unavailable"
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_etf_minute_monitor_archive(
    *, session_local: Callable[[], Session], day: date | None, mode: str | None, scheduled: bool,
) -> dict:
    from redis import Redis
    from redis.exceptions import RedisError
    from sqlalchemy.exc import SQLAlchemyError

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
        return identity | ArchiveResult("disabled").report()
    if mode != "live":
        raise ValueError("ETF 收盘归档模式须为 live，定时任务也可配置为 disabled")

    try:
        options = {"decode_responses": True, "socket_connect_timeout": 2, "socket_timeout": 2}
        try:
            redis_client = Redis.from_url(settings.redis_url, **options)
        except ValueError:
            raise ValueError("ETF 收盘归档 Redis 地址无效") from None
        with redis_client as client:
            outcome = archive_trade_date(
                day, session_factory=session_local, quotes=EtfMinuteStore(client),
                monitor=MonitorStateStore(client, prefix="rt:etf:monitor:live", target="live",
                                          day=day, spec=MonitorSpec.load()), now=now,
            )
        return identity | outcome.report()
    except (RedisError, SQLAlchemyError, RealtimeStateStoreUnavailable) as exc:
        return identity | ArchiveResult("failed", reason=type(exc).__name__).report()
