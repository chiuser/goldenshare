from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
import os
import socket
from typing import Callable
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.foundation.realtime.config_apply_state import (
    REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY,
    build_realtime_config_apply_state,
)
from src.foundation.realtime.runtime_config import RealtimeRuntimeConfig, get_realtime_runtime_config
from src.foundation.realtime.etf_rt_daily import EtfRtDailyCollector, EtfRtDailyCycleResult
from src.foundation.realtime.etf_rt_min_collector import EtfRtMinCollector, EtfRtMinCycleResult
from src.foundation.realtime.constants import ETF_RT_MIN_FEED_KEY_PREFIX
from src.foundation.realtime.state_store import RedisRealtimeStateStore, RealtimeStateStore, RealtimeStateStoreUnavailable
from src.foundation.realtime.stock_rt_daily import StockRtDailyCollector, StockRtDailyCycleResult
from src.foundation.realtime.stock_rt_min import StockRtMinCollector, StockRtMinCycleResult


CN_TIMEZONE = ZoneInfo("Asia/Shanghai")


@dataclass(frozen=True, slots=True)
class RealtimeCollectorFeedRun:
    feed_key: str
    status: str
    collection_status: str
    batch_id: str | None
    fetched_rows: int
    snapshot_count: int
    delta_count: int
    invalid_count: int
    freq: str | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class RealtimeCollectorCycleResult:
    feed_runs: tuple[RealtimeCollectorFeedRun, ...]
    next_sleep_seconds: float


class RealtimeCollectorService:
    def __init__(
        self,
        *,
        store: RealtimeStateStore,
        config: RealtimeRuntimeConfig | None = None,
        daily_collector: StockRtDailyCollector | None = None,
        stock_rt_min_collector: StockRtMinCollector | None = None,
        etf_rt_daily_collector: EtfRtDailyCollector | None = None,
        etf_rt_min_collector: EtfRtMinCollector | None = None,
        monotonic_provider: Callable[[], float] | None = None,
        collector_id: str | None = None,
        index_minute_state: Callable[[], dict | None] | None = None,
        index_minute_instance: str | None = None,
    ) -> None:
        self._store = store
        self._index_minute_state = index_minute_state
        self._index_minute_instance = index_minute_instance
        self._config = config or get_realtime_runtime_config()
        self._collector_id = collector_id or f"{socket.gethostname()}:{os.getpid()}"
        self._process_started_at = datetime.now(CN_TIMEZONE).isoformat()
        self._daily_collector = daily_collector or StockRtDailyCollector(
            store=store,
            config=self._config.stock_rt_daily,
            collector_id=self._collector_id,
        )
        self._stock_rt_min_collector = stock_rt_min_collector or StockRtMinCollector(
            store=store,
            config=self._config.stock_rt_min,
            collector_id=self._collector_id,
        )
        self._etf_rt_daily_collector = etf_rt_daily_collector or EtfRtDailyCollector(
            store=store,
            config=self._config.etf_rt_daily,
            collector_id=self._collector_id,
        )
        self._etf_rt_min_collector = etf_rt_min_collector
        if self._config.etf_rt_min.enabled and etf_rt_min_collector is None and isinstance(store, RedisRealtimeStateStore):
            self._etf_rt_min_collector = EtfRtMinCollector(
                config=self._config.etf_rt_min, store=store.etf_minute_store(), health_store=store,
            )
        self._monotonic_provider = monotonic_provider or time.monotonic
        self._next_due_at: dict[str, float] = {}

    def run_due_cycle(self, session: Session) -> RealtimeCollectorCycleResult:
        self._record_config_apply_state()
        now = self._monotonic_provider()
        feed_runs: list[RealtimeCollectorFeedRun] = []
        daily_feed_key = self._config.stock_rt_daily.feed_key
        if self._is_due(daily_feed_key, now=now):
            try:
                feed_runs.append(_from_daily_result(daily_feed_key, self._daily_collector.run_cycle(session)))
            except Exception as exc:
                feed_runs.append(_failed_feed_run(feed_key=daily_feed_key, message=str(exc)))
            self._mark_scheduled(daily_feed_key, interval_seconds=self._config.stock_rt_daily.poll_interval_seconds, now=now)

        if self._config.stock_rt_min.enabled:
            for freq in self._config.stock_rt_min.enabled_freqs:
                feed_key = self._config.stock_rt_min.feed_key_for_freq(freq)
                if not self._is_due(feed_key, now=now):
                    continue
                try:
                    feed_runs.append(_from_min_result(self._stock_rt_min_collector.run_freq_cycle(session, freq=freq)))
                except Exception as exc:
                    feed_runs.append(_failed_feed_run(feed_key=feed_key, freq=freq, message=str(exc)))
                self._mark_scheduled(feed_key, interval_seconds=self._config.stock_rt_min.poll_interval_seconds, now=now)

        etf_feed_key = self._config.etf_rt_daily.feed_key
        if self._config.etf_rt_daily.enabled and self._is_due(etf_feed_key, now=now):
            try:
                feed_runs.append(_from_etf_result(etf_feed_key, self._etf_rt_daily_collector.run_cycle(session)))
            except Exception as exc:
                feed_runs.append(_failed_feed_run(feed_key=etf_feed_key, message=str(exc)))
            self._mark_scheduled(etf_feed_key, interval_seconds=self._config.etf_rt_daily.poll_interval_seconds, now=now)

        if self._config.etf_rt_min.enabled and self._is_due(ETF_RT_MIN_FEED_KEY_PREFIX, now=self._monotonic_provider()):
            self._next_due_at.pop(ETF_RT_MIN_FEED_KEY_PREFIX, None)
            try:
                if self._etf_rt_min_collector is None:
                    raise RealtimeStateStoreUnavailable("ETF 分钟 Redis 存储不可用")
                result = self._etf_rt_min_collector.run_cycle(session)
                if result.freq is not None:
                    feed_runs.append(_from_etf_min_result(result))
                if result.next_due_at is not None:
                    seconds = (result.next_due_at - self._etf_rt_min_collector.now()).total_seconds()
                    self._next_due_at[ETF_RT_MIN_FEED_KEY_PREFIX] = self._monotonic_provider() + max(0, seconds)
            except Exception as exc:
                feed_runs.append(_failed_feed_run(feed_key=ETF_RT_MIN_FEED_KEY_PREFIX, message=str(exc)))

        return RealtimeCollectorCycleResult(
            feed_runs=tuple(feed_runs),
            next_sleep_seconds=self.seconds_until_next_due(),
        )

    def seconds_until_next_due(self) -> float:
        if not self._next_due_at:
            return 0.1
        now = self._monotonic_provider()
        return max(min(self._next_due_at.values()) - now, 0.1)

    def _is_due(self, feed_key: str, *, now: float) -> bool:
        due_at = self._next_due_at.get(feed_key)
        return due_at is None or now >= due_at

    def _mark_scheduled(self, feed_key: str, *, interval_seconds: int, now: float) -> None:
        self._next_due_at[feed_key] = now + interval_seconds

    def _record_config_apply_state(self) -> None:
        try:
            minute = self._index_minute_state() if self._index_minute_state else None
            report = build_realtime_config_apply_state(
                config=self._config,
                collector_id=self._collector_id,
                process_started_at=self._process_started_at,
                applied_at=datetime.now(CN_TIMEZONE),
                index_minute=minute,
            )
            report["index_minute_instance"] = self._index_minute_instance or (minute or {}).get("instance")
            self._store.set_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY, report)
        except RealtimeStateStoreUnavailable:
            return


def _from_daily_result(feed_key: str, result: StockRtDailyCycleResult) -> RealtimeCollectorFeedRun:
    return RealtimeCollectorFeedRun(
        feed_key=feed_key,
        status=result.status,
        collection_status=result.collection_status,
        batch_id=result.batch_id,
        fetched_rows=result.fetched_rows,
        snapshot_count=result.snapshot_count,
        delta_count=result.delta_count,
        invalid_count=0,
        message=result.message,
    )


def _from_min_result(result: StockRtMinCycleResult) -> RealtimeCollectorFeedRun:
    return RealtimeCollectorFeedRun(
        feed_key=result.feed_key,
        freq=result.freq,
        status=result.status,
        collection_status=result.collection_status,
        batch_id=result.batch_id,
        fetched_rows=result.fetched_rows,
        snapshot_count=result.snapshot_count,
        delta_count=result.delta_count,
        invalid_count=result.invalid_count,
        message=result.message,
    )


def _from_etf_result(feed_key: str, result: EtfRtDailyCycleResult) -> RealtimeCollectorFeedRun:
    return RealtimeCollectorFeedRun(
        feed_key=feed_key,
        status=result.status,
        collection_status=result.collection_status,
        batch_id=result.batch_id,
        fetched_rows=result.fetched_rows,
        snapshot_count=result.snapshot_count,
        delta_count=result.delta_count,
        invalid_count=result.invalid_count,
        message=result.message,
    )


def _from_etf_min_result(result: EtfRtMinCycleResult) -> RealtimeCollectorFeedRun:
    return RealtimeCollectorFeedRun(
        feed_key=f"{ETF_RT_MIN_FEED_KEY_PREFIX}_{result.freq}",
        freq=result.freq,
        status="degraded" if result.state == "gap" else "ok",
        collection_status=result.state or "unknown",
        batch_id=result.minute_end.isoformat() if result.minute_end else None,
        fetched_rows=result.fetched_rows,
        snapshot_count=result.stored_rows,
        delta_count=0,
        invalid_count=result.invalid_rows,
        message=result.reason,
    )


def _failed_feed_run(*, feed_key: str, message: str, freq: str | None = None) -> RealtimeCollectorFeedRun:
    return RealtimeCollectorFeedRun(
        feed_key=feed_key,
        freq=freq,
        status="degraded",
        collection_status="unknown",
        batch_id=None,
        fetched_rows=0,
        snapshot_count=0,
        delta_count=0,
        invalid_count=0,
        message=message,
    )
