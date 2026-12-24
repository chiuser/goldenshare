from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
import re
from functools import lru_cache
from typing import Any

from sqlalchemy.orm import Session

from src.foundation.config.settings import Settings, get_settings
from src.foundation.models.meta.realtime_runtime_config import RealtimeRuntimeConfigRecord
from src.foundation.realtime.config_catalog import (
    INDEX_RT_MIN_CATALOG, INDEX_RT_MIN_OBJECT_KEY, INDEX_RT_MIN_POLL_SECONDS,
    INDEX_RT_DAILY_MAX_CALLS, INDEX_RT_DAILY_OBJECT_KEY, INDEX_RT_DAILY_CATALOG,
    ETF_RT_DAILY_CATALOG,
    ETF_RT_DAILY_OBJECT_KEY,
    ETF_RT_MIN_CATALOG,
    ETF_RT_MIN_OBJECT_KEY,
    STOCK_RT_DAILY_CATALOG,
    STOCK_RT_DAILY_OBJECT_KEY,
    STOCK_RT_MIN_CATALOG,
    STOCK_RT_MIN_FEED_KEY_PREFIX,
    STOCK_RT_MIN_OBJECT_KEY,
)
from src.foundation.realtime.constants import (
    INDEX_RT_MIN_LATEST, INDEX_RT_MIN_DAILY,
    INDEX_RT_DAILY_SOURCE_API_NAME,
    ETF_RT_DAILY_SOURCE_API_NAME,
    STOCK_RT_DAILY_SOURCE_API_NAME,
    STOCK_RT_MIN_SOURCE_API_NAME,
)


STOCK_RT_MIN_ALLOWED_FREQS = ("1MIN", "5MIN", "15MIN", "30MIN", "60MIN")
ETF_RT_MIN_NUMERIC_FIELDS = (
    "first_request_delay_seconds",
    "window_deadline_seconds",
    "source_timeout_seconds",
    "lease_ttl_seconds",
    "max_response_bytes",
)


class RealtimeRuntimeConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RealtimeFeedStorageConfig:
    snapshot_ttl_seconds: int
    keep_recent_batches: int
    batch_stream_maxlen: int
    delta_stream_maxlen: int


@dataclass(frozen=True, slots=True)
class RealtimeStockRtDailyConfig:
    version: int
    feed_key: str
    display_name: str
    source_api_name: str
    exchange: str
    enabled: bool
    poll_interval_seconds: int
    collection_sessions: str
    max_calls_per_minute: int
    lease_ttl_seconds: int
    stale_after_seconds: int
    storage: RealtimeFeedStorageConfig
    ts_code_pattern: str


@dataclass(frozen=True, slots=True)
class RealtimeStockRtMinConfig:
    version: int
    display_name: str
    source_api_name: str
    exchange: str
    enabled: bool
    enabled_freqs: tuple[str, ...]
    poll_interval_seconds: int
    collection_sessions: str
    max_calls_per_minute: int
    lease_ttl_seconds: int
    stale_after_seconds: int
    storage: RealtimeFeedStorageConfig
    ts_code_pattern: str
    source_timeout_seconds: int

    def feed_key_for_freq(self, freq: str) -> str:
        normalized_freq = normalize_stock_rt_min_freq(freq)
        return f"{STOCK_RT_MIN_FEED_KEY_PREFIX}_{normalized_freq.lower()}"


@dataclass(frozen=True, slots=True)
class RealtimeEtfRtDailyRequestSegment:
    market: str
    topic: str
    ts_code: str


@dataclass(frozen=True, slots=True)
class RealtimeEtfRtDailyConfig:
    version: int
    feed_key: str
    display_name: str
    source_api_name: str
    exchange: str
    enabled: bool
    poll_interval_seconds: int
    collection_sessions: str
    max_calls_per_minute: int
    lease_ttl_seconds: int
    stale_after_seconds: int
    storage: RealtimeFeedStorageConfig
    ts_code_pattern: str
    request_segments: tuple[RealtimeEtfRtDailyRequestSegment, ...]
    source_timeout_seconds: int


@dataclass(frozen=True, slots=True)
class RealtimeEtfRtMinConfig:
    version: int
    enabled: bool
    first_request_delay_seconds: int | None = None
    retry_offsets_seconds: tuple[int, ...] | None = None
    window_deadline_seconds: int | None = None
    source_timeout_seconds: int | None = None
    lease_ttl_seconds: int | None = None
    max_response_bytes: int | None = None

    def editable_config(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            **{key: getattr(self, key) for key in ETF_RT_MIN_NUMERIC_FIELDS},
            "retry_offsets_seconds": (
                list(self.retry_offsets_seconds) if self.retry_offsets_seconds is not None else None
            ),
        }


@dataclass(frozen=True, slots=True)
class RealtimeIndexRtDailyConfig:
    version: int
    enabled: bool
    source_timeout_seconds: int | None = None
    max_response_bytes: int | None = None
    lease_ttl_seconds: int | None = None
    stale_after_seconds: int | None = None

    def editable_config(self) -> dict[str, Any]:
        return {"enabled": self.enabled, **{key: getattr(self, key) for key in INDEX_RT_DAILY_NUMERIC_FIELDS}}


INDEX_RT_DAILY_NUMERIC_FIELDS = (
    "source_timeout_seconds", "max_response_bytes", "lease_ttl_seconds", "stale_after_seconds",
)


def _build_index_rt_daily_config(raw: Mapping[str, Any], *, version: int) -> RealtimeIndexRtDailyConfig:
    enabled = _required_value(raw, "enabled", object_key=INDEX_RT_DAILY_OBJECT_KEY)
    if type(enabled) is not bool:
        raise RealtimeRuntimeConfigError("index_rt_daily.enabled 必须是布尔值")
    values = {}
    for key in INDEX_RT_DAILY_NUMERIC_FIELDS:
        value = _required_value(raw, key, object_key=INDEX_RT_DAILY_OBJECT_KEY)
        if (enabled or value is not None) and (type(value) is not int or value <= 0):
            raise RealtimeRuntimeConfigError(f"index_rt_daily.{key} 必须是正整数")
        values[key] = value
    return RealtimeIndexRtDailyConfig(version=version, enabled=enabled, **values)


@dataclass(frozen=True, slots=True)
class RealtimeIndexRtMinConfig:
    version: int
    enabled: bool = False
    ts_codes: tuple[str, ...] = ("000001.SH",)
    source_timeout_seconds: int | None = None
    max_response_bytes: int | None = None
    lease_ttl_seconds: int | None = None
    settlement_seconds: int | None = None
    minute_lag_seconds: int | None = None
    base_recheck_seconds: int | None = None
    post_close_check_interval_seconds: int | None = None
    latest_max_calls_per_minute: int | None = None
    daily_max_calls_per_minute: int | None = None
    universe_version: str | None = None

    def editable_config(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "ts_codes": list(self.ts_codes),
                **{key: getattr(self, key) for key in INDEX_RT_MIN_NUMERIC_FIELDS}}

    def published_selection(self, version: str, universe: tuple[str, ...]) -> tuple[str, ...]:
        selected = self.selected(universe)
        if not isinstance(version, str) or not version.strip() or self.universe_version != version or self.ts_codes != selected:
            raise RealtimeRuntimeConfigError("指数分钟名单版本缺失或选择不一致，请核对后重新发布")
        return selected

    def selected(self, universe: tuple[str, ...]) -> tuple[str, ...]:
        missing = set(self.ts_codes).difference(universe)
        if missing:
            raise RealtimeRuntimeConfigError(f"不在沪深主要指数名单中: {', '.join(sorted(missing))}")
        return tuple(code for code in universe if code in self.ts_codes)


INDEX_RT_MIN_NUMERIC_FIELDS = {
    "source_timeout_seconds": "源请求超时秒数", "max_response_bytes": "响应大小上限（字节）",
    "lease_ttl_seconds": "领取有效秒数", "settlement_seconds": "收尾窗口秒数",
    "minute_lag_seconds": "分钟停更等待秒数", "base_recheck_seconds": "基准复查间隔秒数",
    "post_close_check_interval_seconds": "盘后检查间隔秒数",
    "latest_max_calls_per_minute": "最新分钟每分钟请求额度",
    "daily_max_calls_per_minute": "当日序列每分钟请求额度",
}


def _check_index_minute_schedule(cfg, slots):
    # Scale time by Q: the minimum interval is exactly 60 scaled units. A release at
    # the next slot's boundary is too late. No transport latency is assumed here.
    step, codes = INDEX_RT_MIN_POLL_SECONDS, cfg.ts_codes
    q = cfg.daily_max_calls_per_minute
    latest = cfg.latest_max_calls_per_minute
    if latest * step < 60:
        # At attempt i (zero based), the accumulated delay is i * (60 - step*Q).
        drift = 60 - step * latest
        i = (step * latest + drift - 1) // drift
        raise RealtimeRuntimeConfigError(
            f"{INDEX_RT_MIN_LATEST} {','.join(codes)} 连续取最新时第 {i * step} 秒的请求"
            f"最早在第 {i * 60 / latest:g} 秒放行，须早于第 {(i + 1) * step} 秒"
        )

    def admit(start, previous, code, phase):
        sent = max(start * q, previous + 60)
        if sent >= (start + step) * q:
            raise RealtimeRuntimeConfigError(
                f"{INDEX_RT_MIN_DAILY} {code} {phase}第 {start} 秒的请求最早在第 {sent / q:g} 秒放行，"
                f"须早于第 {start + step} 秒"
            )
        return sent

    last = -60
    # For each cold prefix, shift its last release to the corresponding session boundary.
    # Alternating gap/latest calls are at least two slots apart, so cannot add delay.
    carry = [(0, -60), (step, -step * q), (2 * step, -2 * step * q)]
    for i, code in enumerate(codes):
        last = admit(i * step, last, code, "冷启动")
        lead = (i + 1) * step
        carry.append((lead, last - lead * q))
    # Each gap request alternates with one latest request. If the interval fits,
    # further alternating releases cannot accumulate more delay than the first.
    last = admit((len(codes) + 1) * step, last, codes[0], "连续补缺")
    drift = 60 - 2 * step * q
    if drift > 0:
        for i in range(1, 1 + (step * q + drift - 1) // drift):
            last = admit((len(codes) + 1 + 2 * i) * step, last, codes[i % len(codes)], "连续补缺")

    first = (slots + (cfg.lease_ttl_seconds + step - 1) // step) * step
    interval = cfg.post_close_check_interval_seconds
    drift = len(codes) * 60 - interval * q
    # Two rounds bound steady operation. If overloaded, simulate up to the first
    # guaranteed miss (one slot's accumulated delay) to identify the affected code.
    rounds = 2 if drift <= 0 else 1 + (step * q + drift - 1) // drift

    # Both sessions follow the same five-second grid. Only actual releases consume quota.
    for lead, last in carry:
        count = 0
        for i in range(slots):
            sent = max(i * step * q, last + 60)
            if sent < (i + 1) * step * q:
                last = sent
                count += 1
        if count < len(codes):
            raise RealtimeRuntimeConfigError(
                f"{INDEX_RT_MIN_DAILY} {codes[count]} 场末前 {lead} 秒开始，收尾第 {i * step} 秒的请求"
                f"最早在第 {sent / q:g} 秒放行，须早于第 {slots * step} 秒"
            )
        for offset in range(first, first + rounds * interval, interval):
            for i, code in enumerate(codes):
                last = admit(offset + i * step, last, code, "收盘后")


def _build_index_minute(raw: Mapping[str, Any], version: int, *, published=False) -> RealtimeIndexRtMinConfig:
    enabled, selected = raw.get("enabled"), raw.get("ts_codes")
    if type(enabled) is not bool or not isinstance(selected, list) or (enabled and not selected):
        raise RealtimeRuntimeConfigError("index_rt_min 需要布尔开关和指数代码数组，启用时至少选择一只")
    codes = tuple(code.strip().upper() for code in selected if isinstance(code, str))
    if len(set(codes)) != len(selected) or any(not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) for code in codes):
        raise RealtimeRuntimeConfigError("index_rt_min.ts_codes 必须为不重复的沪深指数代码")
    params = {}
    for key in INDEX_RT_MIN_NUMERIC_FIELDS:
        value = raw.get(key)
        if enabled or value is not None:
            if type(value) is not int or value < (0 if key == "settlement_seconds" else 1):
                raise RealtimeRuntimeConfigError(f"index_rt_min.{key} 数值未填写或无效")
        params[key] = value
    cfg = RealtimeIndexRtMinConfig(version, enabled, codes, universe_version=raw.get("universe_version"), **params)
    if enabled:
        step = INDEX_RT_MIN_POLL_SECONDS
        if cfg.base_recheck_seconds % step or cfg.post_close_check_interval_seconds % step:
            raise RealtimeRuntimeConfigError("基准和盘后检查间隔必须按采集周期对齐")
        if cfg.post_close_check_interval_seconds < len(codes) * step:
            raise RealtimeRuntimeConfigError("盘后检查间隔不足以逐只检查")
        slots = cfg.settlement_seconds // step + 1
        # Morning close 11:30 to afternoon open 13:00, including final lease expiry.
        if slots < len(codes) or slots * step + cfg.lease_ttl_seconds >= 90 * 60:
            raise RealtimeRuntimeConfigError("收尾窗口无法覆盖名单或会占用下午交易时段")
        if cfg.source_timeout_seconds > cfg.lease_ttl_seconds:
            raise RealtimeRuntimeConfigError("采集权有效时间不能短于请求超时")
        # A legacy selection cannot run (published_selection rejects it). Keep it readable
        # for repair even if its quota no longer passes the stricter settlement check.
        if not published or cfg.universe_version:
            _check_index_minute_schedule(cfg, slots)
    return cfg


@dataclass(frozen=True, slots=True)
class RealtimeRuntimeConfig:
    index_rt_min: RealtimeIndexRtMinConfig
    redis_url: str
    stock_rt_daily: RealtimeStockRtDailyConfig
    stock_rt_min: RealtimeStockRtMinConfig
    etf_rt_daily: RealtimeEtfRtDailyConfig
    etf_rt_min: RealtimeEtfRtMinConfig
    index_rt_daily: RealtimeIndexRtDailyConfig


def get_realtime_runtime_config(
    session: Session | None = None,
    settings: Settings | None = None,
) -> RealtimeRuntimeConfig:
    if session is not None:
        return load_realtime_runtime_config(session, settings=settings)
    if settings is not None:
        return _load_runtime_config_with_short_session(settings=settings)
    return _get_cached_realtime_runtime_config()


def load_realtime_runtime_config(
    session: Session,
    *,
    settings: Settings | None = None,
) -> RealtimeRuntimeConfig:
    daily_record = _get_required_record(session, STOCK_RT_DAILY_OBJECT_KEY, expected_kind=STOCK_RT_DAILY_CATALOG.object_kind)
    minute_record = _get_required_record(session, STOCK_RT_MIN_OBJECT_KEY, expected_kind=STOCK_RT_MIN_CATALOG.object_kind)
    etf_record = _get_required_record(session, ETF_RT_DAILY_OBJECT_KEY, expected_kind=ETF_RT_DAILY_CATALOG.object_kind)
    etf_min_record = _get_required_record(session, ETF_RT_MIN_OBJECT_KEY, expected_kind=ETF_RT_MIN_CATALOG.object_kind)
    index_min = _get_required_record(session, INDEX_RT_MIN_OBJECT_KEY, expected_kind=INDEX_RT_MIN_CATALOG.object_kind)
    index_record = _get_required_record(session, INDEX_RT_DAILY_OBJECT_KEY, expected_kind=INDEX_RT_DAILY_CATALOG.object_kind)
    return build_realtime_runtime_config_from_json(
        index_min_config=index_min.runtime_config_json, index_min_version=index_min.version, index_min_published=True,
        index_config=index_record.runtime_config_json,
        index_version=index_record.version,
        daily_config=daily_record.runtime_config_json,
        minute_config=minute_record.runtime_config_json,
        etf_config=etf_record.runtime_config_json,
        etf_min_config=etf_min_record.runtime_config_json,
        daily_version=daily_record.version,
        minute_version=minute_record.version,
        etf_version=etf_record.version,
        etf_min_version=etf_min_record.version,
        settings=settings,
    )


@lru_cache(maxsize=1)
def _get_cached_realtime_runtime_config() -> RealtimeRuntimeConfig:
    return _load_runtime_config_with_short_session(settings=get_settings())


def clear_realtime_runtime_config_cache() -> None:
    _get_cached_realtime_runtime_config.cache_clear()


def get_realtime_stock_rt_daily_config(session: Session | None = None) -> RealtimeStockRtDailyConfig:
    return get_realtime_runtime_config(session).stock_rt_daily


def get_realtime_stock_rt_min_config(session: Session | None = None) -> RealtimeStockRtMinConfig:
    return get_realtime_runtime_config(session).stock_rt_min


def get_realtime_etf_rt_daily_config(session: Session | None = None) -> RealtimeEtfRtDailyConfig:
    return get_realtime_runtime_config(session).etf_rt_daily


def get_realtime_tushare_max_calls_per_minute(
    api_name: str, session: Session | None = None, *, index_min_config: RealtimeIndexRtMinConfig | None = None,
) -> int | None:
    if api_name in (INDEX_RT_MIN_LATEST, INDEX_RT_MIN_DAILY):
        cfg = index_min_config or get_realtime_runtime_config(session).index_rt_min
        return cfg.latest_max_calls_per_minute if api_name == INDEX_RT_MIN_LATEST else cfg.daily_max_calls_per_minute
    if api_name == INDEX_RT_DAILY_SOURCE_API_NAME:
        return INDEX_RT_DAILY_MAX_CALLS
    if api_name == STOCK_RT_DAILY_SOURCE_API_NAME:
        return get_realtime_stock_rt_daily_config(session).max_calls_per_minute
    if api_name == STOCK_RT_MIN_SOURCE_API_NAME:
        return get_realtime_stock_rt_min_config(session).max_calls_per_minute
    if api_name == ETF_RT_DAILY_SOURCE_API_NAME:
        return get_realtime_etf_rt_daily_config(session).max_calls_per_minute
    return None


def build_realtime_runtime_config_from_json(
    *,
    daily_config: Mapping[str, Any],
    minute_config: Mapping[str, Any],
    etf_config: Mapping[str, Any],
    etf_min_config: Mapping[str, Any],
    index_config: Mapping[str, Any],
    index_min_config: Mapping[str, Any],
    index_min_version: int = 0,
    index_min_published: bool = False,
    index_version: int = 0,
    daily_version: int = 0,
    minute_version: int = 0,
    etf_version: int = 0,
    etf_min_version: int = 0,
    settings: Settings | None = None,
) -> RealtimeRuntimeConfig:
    source_settings = settings or get_settings()
    stock_rt_daily = _build_stock_rt_daily_config(daily_config, version=daily_version)
    stock_rt_min = _build_stock_rt_min_config(minute_config, version=minute_version)
    etf_rt_daily = _build_etf_rt_daily_config(etf_config, version=etf_version)
    return RealtimeRuntimeConfig(
        redis_url=_non_empty_text("REDIS_URL", source_settings.redis_url),
        stock_rt_daily=stock_rt_daily,
        stock_rt_min=stock_rt_min,
        etf_rt_daily=etf_rt_daily,
        index_rt_min=_build_index_minute(index_min_config, index_min_version, published=index_min_published),
        index_rt_daily=_build_index_rt_daily_config(index_config, version=index_version),
        etf_rt_min=_build_etf_rt_min_config(etf_min_config, version=etf_min_version),
    )


def _build_etf_rt_min_config(raw: Mapping[str, Any], *, version: int) -> RealtimeEtfRtMinConfig:
    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        raise RealtimeRuntimeConfigError("etf_rt_min.enabled 必须是布尔值")
    numbers = {key: raw.get(key) for key in ETF_RT_MIN_NUMERIC_FIELDS}
    for key, value in numbers.items():
        minimum = 0 if key == "first_request_delay_seconds" else 1
        if value is None and not enabled:
            continue
        if type(value) is not int or value < minimum:
            raise RealtimeRuntimeConfigError(f"etf_rt_min.{key} 必须是大于等于 {minimum} 的整数")

    offsets = raw.get("retry_offsets_seconds")
    if enabled or offsets is not None:
        if not isinstance(offsets, list) or any(type(value) is not int or value <= 0 for value in offsets):
            raise RealtimeRuntimeConfigError("etf_rt_min.retry_offsets_seconds 必须是正整数数组")
        if any(left >= right for left, right in zip(offsets, offsets[1:])):
            raise RealtimeRuntimeConfigError("etf_rt_min.retry_offsets_seconds 必须严格递增")

    first = numbers["first_request_delay_seconds"]
    deadline = numbers["window_deadline_seconds"]
    timeout = numbers["source_timeout_seconds"]
    lease = numbers["lease_ttl_seconds"]
    if first is not None and deadline is not None and first + (timeout or 0) >= deadline:
        raise RealtimeRuntimeConfigError("ETF 分钟首次请求须能在窗口截止前完成")
    if offsets and (
        (first is not None and offsets[0] <= first) or (deadline is not None and offsets[-1] >= deadline)
    ):
        raise RealtimeRuntimeConfigError("ETF 分钟补取偏移须晚于首次请求且早于窗口截止")
    if timeout is not None and lease is not None and timeout >= lease:
        raise RealtimeRuntimeConfigError("ETF 分钟源请求超时须小于领取有效期")
    return RealtimeEtfRtMinConfig(
        version=version,
        enabled=enabled,
        retry_offsets_seconds=tuple(offsets) if offsets is not None else None,
        **numbers,
    )


def normalize_stock_rt_min_freq(value: str) -> str:
    normalized = str(value or "").strip().upper()
    if normalized not in STOCK_RT_MIN_ALLOWED_FREQS:
        raise RealtimeRuntimeConfigError(f"invalid stock realtime minute freq: {value}")
    return normalized


def _load_runtime_config_with_short_session(*, settings: Settings) -> RealtimeRuntimeConfig:
    from src.db import SessionLocal

    with SessionLocal() as session:
        return load_realtime_runtime_config(session, settings=settings)


def _get_required_record(session: Session, object_key: str, *, expected_kind: str) -> RealtimeRuntimeConfigRecord:
    record = session.get(RealtimeRuntimeConfigRecord, object_key)
    if record is None:
        raise RealtimeRuntimeConfigError(f"realtime runtime config missing: {object_key}")
    if record.object_kind != expected_kind:
        raise RealtimeRuntimeConfigError(
            f"realtime runtime config {object_key} object_kind must be {expected_kind}, got {record.object_kind}"
        )
    if not isinstance(record.runtime_config_json, dict):
        raise RealtimeRuntimeConfigError(f"realtime runtime config {object_key} runtime_config_json must be an object")
    return record


def _build_stock_rt_daily_config(raw_config: Mapping[str, Any], *, version: int) -> RealtimeStockRtDailyConfig:
    poll_interval_seconds = _positive_int(
        "stock_rt_daily.poll_interval_seconds",
        _required_value(raw_config, "poll_interval_seconds", object_key=STOCK_RT_DAILY_OBJECT_KEY),
    )
    max_calls_per_minute = _positive_int(
        "stock_rt_daily.max_calls_per_minute",
        _required_value(raw_config, "max_calls_per_minute", object_key=STOCK_RT_DAILY_OBJECT_KEY),
    )
    _validate_collection_sessions("stock_rt_daily.collection_sessions", STOCK_RT_DAILY_CATALOG.collection_sessions)
    _validate_request_budget(
        label="stock_rt_daily",
        feed_count=1,
        poll_interval_seconds=poll_interval_seconds,
        max_calls_per_minute=max_calls_per_minute,
    )
    stale_after_seconds = _positive_int(
        "stock_rt_daily.stale_after_seconds",
        _required_value(raw_config, "stale_after_seconds", object_key=STOCK_RT_DAILY_OBJECT_KEY),
    )
    _validate_stale_window(
        label="stock_rt_daily",
        poll_interval_seconds=poll_interval_seconds,
        stale_after_seconds=stale_after_seconds,
    )
    return RealtimeStockRtDailyConfig(
        version=int(version),
        feed_key=_non_empty_text("stock_rt_daily.feed_key", STOCK_RT_DAILY_CATALOG.feed_key),
        display_name=STOCK_RT_DAILY_CATALOG.display_name,
        source_api_name=STOCK_RT_DAILY_CATALOG.source_api_name,
        exchange=STOCK_RT_DAILY_CATALOG.exchange,
        enabled=_bool_value("stock_rt_daily.enabled", _required_value(raw_config, "enabled", object_key=STOCK_RT_DAILY_OBJECT_KEY)),
        poll_interval_seconds=poll_interval_seconds,
        collection_sessions=STOCK_RT_DAILY_CATALOG.collection_sessions,
        max_calls_per_minute=max_calls_per_minute,
        lease_ttl_seconds=_positive_int(
            "stock_rt_daily.lease_ttl_seconds",
            _required_value(raw_config, "lease_ttl_seconds", object_key=STOCK_RT_DAILY_OBJECT_KEY),
        ),
        stale_after_seconds=stale_after_seconds,
        storage=_build_storage_config(STOCK_RT_DAILY_OBJECT_KEY, raw_config),
        ts_code_pattern=STOCK_RT_DAILY_CATALOG.ts_code_pattern,
    )


def _build_stock_rt_min_config(raw_config: Mapping[str, Any], *, version: int) -> RealtimeStockRtMinConfig:
    enabled_freqs = _parse_stock_rt_min_freqs(_required_value(raw_config, "enabled_freqs", object_key=STOCK_RT_MIN_OBJECT_KEY))
    poll_interval_seconds = _positive_int(
        "stock_rt_min.poll_interval_seconds",
        _required_value(raw_config, "poll_interval_seconds", object_key=STOCK_RT_MIN_OBJECT_KEY),
    )
    max_calls_per_minute = _positive_int(
        "stock_rt_min.max_calls_per_minute",
        _required_value(raw_config, "max_calls_per_minute", object_key=STOCK_RT_MIN_OBJECT_KEY),
    )
    _validate_collection_sessions("stock_rt_min.collection_sessions", STOCK_RT_MIN_CATALOG.collection_sessions)
    _validate_request_budget(
        label="stock_rt_min",
        feed_count=len(enabled_freqs),
        poll_interval_seconds=poll_interval_seconds,
        max_calls_per_minute=max_calls_per_minute,
    )
    stale_after_seconds = _positive_int(
        "stock_rt_min.stale_after_seconds",
        _required_value(raw_config, "stale_after_seconds", object_key=STOCK_RT_MIN_OBJECT_KEY),
    )
    _validate_stale_window(
        label="stock_rt_min",
        poll_interval_seconds=poll_interval_seconds,
        stale_after_seconds=stale_after_seconds,
    )
    return RealtimeStockRtMinConfig(
        version=int(version),
        display_name=STOCK_RT_MIN_CATALOG.display_name,
        source_api_name=STOCK_RT_MIN_CATALOG.source_api_name,
        exchange=STOCK_RT_MIN_CATALOG.exchange,
        enabled=_bool_value("stock_rt_min.enabled", _required_value(raw_config, "enabled", object_key=STOCK_RT_MIN_OBJECT_KEY)),
        enabled_freqs=enabled_freqs,
        poll_interval_seconds=poll_interval_seconds,
        collection_sessions=STOCK_RT_MIN_CATALOG.collection_sessions,
        max_calls_per_minute=max_calls_per_minute,
        lease_ttl_seconds=_positive_int(
            "stock_rt_min.lease_ttl_seconds",
            _required_value(raw_config, "lease_ttl_seconds", object_key=STOCK_RT_MIN_OBJECT_KEY),
        ),
        stale_after_seconds=stale_after_seconds,
        storage=_build_storage_config(STOCK_RT_MIN_OBJECT_KEY, raw_config),
        ts_code_pattern=STOCK_RT_MIN_CATALOG.ts_code_pattern,
        source_timeout_seconds=_positive_int(
            "stock_rt_min.source_timeout_seconds",
            _required_value(raw_config, "source_timeout_seconds", object_key=STOCK_RT_MIN_OBJECT_KEY),
        ),
    )


def _build_etf_rt_daily_config(raw_config: Mapping[str, Any], *, version: int) -> RealtimeEtfRtDailyConfig:
    poll_interval_seconds = _positive_int(
        "etf_rt_daily.poll_interval_seconds",
        _required_value(raw_config, "poll_interval_seconds", object_key=ETF_RT_DAILY_OBJECT_KEY),
    )
    max_calls_per_minute = _positive_int(
        "etf_rt_daily.max_calls_per_minute",
        _required_value(raw_config, "max_calls_per_minute", object_key=ETF_RT_DAILY_OBJECT_KEY),
    )
    request_segments = _build_etf_request_segments()
    _validate_collection_sessions("etf_rt_daily.collection_sessions", ETF_RT_DAILY_CATALOG.collection_sessions)
    _validate_request_budget(
        label="etf_rt_daily",
        feed_count=len(request_segments),
        poll_interval_seconds=poll_interval_seconds,
        max_calls_per_minute=max_calls_per_minute,
    )
    stale_after_seconds = _positive_int(
        "etf_rt_daily.stale_after_seconds",
        _required_value(raw_config, "stale_after_seconds", object_key=ETF_RT_DAILY_OBJECT_KEY),
    )
    _validate_stale_window(
        label="etf_rt_daily",
        poll_interval_seconds=poll_interval_seconds,
        stale_after_seconds=stale_after_seconds,
    )
    return RealtimeEtfRtDailyConfig(
        version=int(version),
        feed_key=_non_empty_text("etf_rt_daily.feed_key", ETF_RT_DAILY_CATALOG.feed_key),
        display_name=ETF_RT_DAILY_CATALOG.display_name,
        source_api_name=ETF_RT_DAILY_CATALOG.source_api_name,
        exchange=ETF_RT_DAILY_CATALOG.exchange,
        enabled=_bool_value("etf_rt_daily.enabled", _required_value(raw_config, "enabled", object_key=ETF_RT_DAILY_OBJECT_KEY)),
        poll_interval_seconds=poll_interval_seconds,
        collection_sessions=ETF_RT_DAILY_CATALOG.collection_sessions,
        max_calls_per_minute=max_calls_per_minute,
        lease_ttl_seconds=_positive_int(
            "etf_rt_daily.lease_ttl_seconds",
            _required_value(raw_config, "lease_ttl_seconds", object_key=ETF_RT_DAILY_OBJECT_KEY),
        ),
        stale_after_seconds=stale_after_seconds,
        storage=_build_storage_config(ETF_RT_DAILY_OBJECT_KEY, raw_config),
        ts_code_pattern=ETF_RT_DAILY_CATALOG.ts_code_pattern,
        request_segments=request_segments,
        source_timeout_seconds=_positive_int(
            "etf_rt_daily.source_timeout_seconds",
            _required_value(raw_config, "source_timeout_seconds", object_key=ETF_RT_DAILY_OBJECT_KEY),
        ),
    )


def _build_etf_request_segments() -> tuple[RealtimeEtfRtDailyRequestSegment, ...]:
    segments: list[RealtimeEtfRtDailyRequestSegment] = []
    for raw_segment in ETF_RT_DAILY_CATALOG.request_segments:
        segments.append(
            RealtimeEtfRtDailyRequestSegment(
                market=_non_empty_text("etf_rt_daily.request_segments.market", raw_segment.get("market")),
                topic=str(raw_segment.get("topic") or "").strip(),
                ts_code=_non_empty_text("etf_rt_daily.request_segments.ts_code", raw_segment.get("ts_code")),
            )
        )
    if not segments:
        raise RealtimeRuntimeConfigError("etf_rt_daily request_segments cannot be empty")
    return tuple(segments)


def _build_storage_config(object_key: str, raw_config: Mapping[str, Any]) -> RealtimeFeedStorageConfig:
    return RealtimeFeedStorageConfig(
        snapshot_ttl_seconds=_positive_int(
            f"{object_key}.snapshot_ttl_seconds",
            _required_value(raw_config, "snapshot_ttl_seconds", object_key=object_key),
        ),
        keep_recent_batches=_positive_int(
            f"{object_key}.keep_recent_batches",
            _required_value(raw_config, "keep_recent_batches", object_key=object_key),
        ),
        batch_stream_maxlen=_positive_int(
            f"{object_key}.batch_stream_maxlen",
            _required_value(raw_config, "batch_stream_maxlen", object_key=object_key),
        ),
        delta_stream_maxlen=_positive_int(
            f"{object_key}.delta_stream_maxlen",
            _required_value(raw_config, "delta_stream_maxlen", object_key=object_key),
        ),
    )


def _parse_stock_rt_min_freqs(raw_value: Any) -> tuple[str, ...]:
    raw_items = raw_value if isinstance(raw_value, list | tuple) else str(raw_value or "").split(",")
    seen: set[str] = set()
    results: list[str] = []
    for raw_part in raw_items:
        part = str(raw_part or "").strip()
        if not part:
            continue
        freq = normalize_stock_rt_min_freq(part)
        if freq in seen:
            continue
        seen.add(freq)
        results.append(freq)
    if not results:
        raise RealtimeRuntimeConfigError("stock_rt_min.enabled_freqs cannot be empty")
    return tuple(results)


def _required_value(raw_config: Mapping[str, Any], key: str, *, object_key: str) -> Any:
    if key not in raw_config:
        raise RealtimeRuntimeConfigError(f"realtime runtime config {object_key}.{key} is required")
    return raw_config[key]


def _positive_int(name: str, value: Any) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise RealtimeRuntimeConfigError(f"{name} must be an integer") from exc
    if parsed <= 0:
        raise RealtimeRuntimeConfigError(f"{name} must be greater than 0")
    return parsed


def _bool_value(name: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
    raise RealtimeRuntimeConfigError(f"{name} must be a boolean")


def _non_empty_text(name: str, value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        raise RealtimeRuntimeConfigError(f"{name} cannot be empty")
    return text


def _validate_collection_sessions(name: str, value: str) -> None:
    has_session = False
    for raw_part in str(value or "").split(","):
        part = raw_part.strip()
        if not part:
            continue
        has_session = True
        start_text, separator, end_text = part.partition("-")
        if not separator:
            raise RealtimeRuntimeConfigError(f"{name} contains invalid session: {part}")
        start = time.fromisoformat(start_text.strip())
        end = time.fromisoformat(end_text.strip())
        if start >= end:
            raise RealtimeRuntimeConfigError(f"{name} session start must be before end: {part}")
    if not has_session:
        raise RealtimeRuntimeConfigError(f"{name} cannot be empty")


def _validate_request_budget(
    *,
    label: str,
    feed_count: int,
    poll_interval_seconds: int,
    max_calls_per_minute: int,
) -> None:
    required_calls_per_minute = feed_count * 60 / poll_interval_seconds
    if required_calls_per_minute > max_calls_per_minute:
        raise RealtimeRuntimeConfigError(
            f"{label} max_calls_per_minute={max_calls_per_minute} cannot cover "
            f"{feed_count} feed(s) at poll_interval_seconds={poll_interval_seconds}"
        )


def _validate_stale_window(*, label: str, poll_interval_seconds: int, stale_after_seconds: int) -> None:
    if _positive_int(f"{label}.stale_after_seconds", stale_after_seconds) < poll_interval_seconds:
        raise RealtimeRuntimeConfigError(f"{label} stale_after_seconds must be greater than or equal to poll_interval_seconds")
