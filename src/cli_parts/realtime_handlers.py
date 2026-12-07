from __future__ import annotations

import time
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
