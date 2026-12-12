from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from redis import Redis
from redis.exceptions import RedisError

from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist
from src.foundation.realtime.constants import ETF_RT_MIN_RETENTION_DAYS
from src.foundation.realtime.etf_rt_min import EtfMinuteBar, EtfMinuteSourceObservation, etf_minute_end_times
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable


_VALUE_FIELDS = ("open", "close", "high", "low", "vol", "amount_yuan")

_START_ATTEMPT = """
local minute, token = ARGV[1], ARGV[2]
local expiry, due, deadline = tonumber(ARGV[3]), tonumber(ARGV[4]), tonumber(ARGV[5])
local timeout, ttl, attempt_id = tonumber(ARGV[6]), tonumber(ARGV[7]), tonumber(ARGV[8])
local now = redis.call('TIME')
local now_epoch = tonumber(now[1]) + tonumber(now[2]) / 1000000
if now_epoch < due or now_epoch >= expiry or now_epoch + timeout >= deadline then return 0 end
if redis.call('GET', KEYS[2]) then return 0 end
local raw_window = redis.call('HGET', KEYS[1], minute)
local window = raw_window and cjson.decode(raw_window) or {state = 'not_ready', attempts = {}}
if window.state == 'complete' or window.state == 'gap' then return 0 end
local last = window.attempts[#window.attempts]
if last and attempt_id <= last.attempt_id then return 0 end

local stamp = now[1] .. '.' .. string.format('%06d', tonumber(now[2]))
local attempt = cjson.decode(ARGV[9])
attempt.recorded_at = stamp
attempt.conflict_codes = {}
table.insert(window.attempts, attempt)
window.lease_until = string.format('%.0f', tonumber(now[1]) + ttl) .. '.' .. string.format('%06d', tonumber(now[2]))
window.window_updated_at = stamp
local encoded = cjson.encode(window)
redis.call('SET', KEYS[2], token, 'EX', ttl)
redis.call('HSET', KEYS[1], minute, encoded)
redis.call('EXPIREAT', KEYS[1], expiry)
return 1
"""

# Prepare every value before changing Redis. Both the first publication and
# attempt evidence use the Redis clock inside the same operation.
_WRITE_WINDOW = """
local minute = ARGV[1]
local expiry = tonumber(ARGV[2])
local now = redis.call('TIME')
local now_epoch = tonumber(now[1]) + tonumber(now[2]) / 1000000
if tonumber(now[1]) >= expiry or tonumber(now[1]) < tonumber(ARGV[3]) then
    return 0
end
local raw_window = redis.call('HGET', KEYS[1], minute)
local window = raw_window and cjson.decode(raw_window) or {attempts = {}}
if window.state == 'complete' or window.state == 'gap' then return 0 end

local attempt = cjson.decode(ARGV[4])
local last_attempt = window.attempts[#window.attempts]
local deadline = tonumber(ARGV[8])
local lease_key = KEYS[#KEYS]
local owner = redis.call('GET', lease_key)
local completing = ARGV[7] ~= ''
if completing then
    if owner ~= ARGV[7] or now_epoch >= deadline or not last_attempt
        or last_attempt.outcome ~= 'unknown' or last_attempt.attempt_id ~= attempt.attempt_id then
        return 0
    end
elseif deadline then
    if owner and now_epoch < deadline then return 0 end
elseif window.lease_until or (attempt ~= cjson.null and last_attempt and attempt.attempt_id <= last_attempt.attempt_id) then
    return 0
end

local published_at = now[1] .. '.' .. string.format('%06d', tonumber(now[2]))
local input = cjson.decode(ARGV[5])
local writes = {}
local conflicts = {}
local covered = 0
for index = 2, #KEYS - 1 do
    local candidate = input[index - 1]
    local existing = redis.call('HGET', KEYS[index], minute)
    if existing then
        covered = covered + 1
        if candidate ~= cjson.null then
            local old_values = cjson.decode(existing).values
            for field, value in pairs(candidate.values) do
                if old_values[field] ~= value then
                    table.insert(conflicts, candidate.ts_code)
                    break
                end
            end
        end
    elseif candidate ~= cjson.null then
        covered = covered + 1
        candidate.published_at = published_at
        table.insert(writes, {key = KEYS[index], value = cjson.encode(candidate)})
    end
end

if attempt ~= cjson.null then
    attempt.recorded_at = published_at
    attempt.conflict_codes = conflicts
    if completing then
        window.attempts[#window.attempts] = attempt
    else
        table.insert(window.attempts, attempt)
    end
end
window.window_updated_at = published_at
window.lease_until = nil
if covered == #KEYS - 2 then
    window.state = 'complete'
elseif ARGV[6] == '1' then
    window.state = 'gap'
    window.gap_reason = ARGV[9]
elseif covered > 0 then
    window.state = 'partial'
else
    window.state = 'not_ready'
end
local encoded_window = cjson.encode(window)
for _, write in ipairs(writes) do
    redis.call('HSET', write.key, minute, write.value)
    redis.call('EXPIREAT', write.key, expiry)
end
redis.call('HSET', KEYS[1], minute, encoded_window)
redis.call('EXPIREAT', KEYS[1], expiry)
if owner then redis.call('DEL', lease_key) end
return 1
"""


@dataclass(frozen=True, slots=True)
class EtfMinuteAttempt:
    attempt_id: int
    started_at: datetime
    returned_at: datetime | None
    outcome: Literal["response", "request_failed", "unknown"]
    source_row_count: int
    observations: dict[str, EtfMinuteSourceObservation] = field(default_factory=dict)
    target_row_count: int = 0
    recorded_at: datetime | None = None
    conflict_codes: tuple[str, ...] = ()
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class EtfMinuteMissingDetail:
    ts_code: str
    reason: str
    last_source_minute_end: datetime | None
    attempt_id: int | None
    source_attempt_id: int | None


@dataclass(frozen=True, slots=True)
class EtfMinuteWindowSnapshot:
    bars: tuple[EtfMinuteBar, ...]
    expected_codes: tuple[str, ...]
    missing_codes: tuple[str, ...]
    missing_details: tuple[EtfMinuteMissingDetail, ...]
    state: Literal["not_ready", "partial", "complete", "gap", "expired"]
    attempts: tuple[EtfMinuteAttempt, ...]
    window_updated_at: datetime | None
    gap_reason: str | None = None


@dataclass(frozen=True, slots=True)
class EtfMinuteWindowProgress:
    state: str = "not_ready"
    last_attempt_id: int = 0
    lease_until: datetime | None = None


class EtfMinuteStore:
    def __init__(self, client: Redis) -> None:
        self._client = client
        self._watchlist = load_realtime_etf_watchlist()

    def read_day_progress(
        self, trade_date: date, grid: dict[str, tuple[datetime, ...]],
    ) -> dict[tuple[str, datetime], EtfMinuteWindowProgress]:
        try:
            with self._client.pipeline(transaction=False) as pipe:
                for freq, ends in grid.items():
                    pipe.hmget(_window_key(trade_date, freq), [end.strftime("%H:%M") for end in ends])
                results = pipe.execute()
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("无法读取 ETF 分钟采集进度") from exc
        progress = {}
        for (freq, ends), values in zip(grid.items(), results, strict=True):
            for end, raw in zip(ends, values, strict=True):
                if raw:
                    info = json.loads(raw)
                    attempts = info["attempts"]
                    progress[freq, end] = EtfMinuteWindowProgress(
                        state=info["state"],
                        last_attempt_id=attempts[-1]["attempt_id"] if attempts else 0,
                        lease_until=_redis_datetime(info["lease_until"]) if info.get("lease_until") else None,
                    )
        return progress

    def start_window_attempt(
        self, minute_end: datetime, freq: str, *, token: str, slot_at: datetime,
        deadline_at: datetime, timeout: int, lease_ttl: int, attempt: EtfMinuteAttempt,
    ) -> bool:
        trade_date = minute_end.date()
        try:
            return bool(self._client.eval(
                _START_ATTEMPT, 2, _window_key(trade_date, freq), _lease_key(minute_end, freq),
                minute_end.strftime("%H:%M"), token, _expiry_at(trade_date),
                int(slot_at.timestamp()), int(deadline_at.timestamp()), timeout, lease_ttl,
                attempt.attempt_id, _encode_attempt(attempt, 0),
            ))
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("无法领取 ETF 分钟窗口") from exc

    def write_etf_minute_window(
        self,
        trade_date: date,
        freq: str,
        minute_end: datetime,
        bars: Sequence[EtfMinuteBar],
        *,
        attempt: EtfMinuteAttempt | None = None,
        close_window: bool = False,
        lease_token: str | None = None,
        deadline_at: datetime | None = None,
        gap_reason: str | None = None,
    ) -> bool:
        """Commit a normalized attempt, or close the window with its existing coverage."""
        minute_end = _window_end(trade_date, freq, minute_end)
        if attempt is None and (bars or not close_window):
            raise ValueError("写入行情必须提供请求尝试，无尝试时只能关闭窗口")
        if lease_token is not None and (attempt is None or deadline_at is None):
            raise ValueError("采集结果提交须提供尝试和截止时间")

        codes = self._watchlist.codes_for(trade_date)
        rows = {}
        for bar in bars:
            if (
                bar.ts_code not in codes
                or bar.trade_date != trade_date
                or bar.freq != freq
                or bar.minute_end != minute_end
                or bar.ts_code in rows
            ):
                raise ValueError("ETF 行情代码、周期或结束时刻与当前窗口不符，或代码重复")
            rows[bar.ts_code] = _encode_bar(bar)

        if attempt is not None and (attempt.attempt_id < 1 or set(attempt.observations) - set(codes)):
            raise ValueError("ETF 分钟请求的尝试序号或观察代码无效")
        attempt_json = _encode_attempt(attempt, len(rows)) if attempt is not None else "null"
        keys = (*_window_keys(trade_date, freq, codes), _lease_key(minute_end, freq))
        try:
            written = self._client.eval(
                _WRITE_WINDOW,
                len(keys),
                *keys,
                minute_end.strftime("%H:%M"),
                _expiry_at(trade_date),
                int(minute_end.timestamp()),
                attempt_json,
                json.dumps([rows.get(code) for code in codes]),
                int(close_window),
                lease_token or "",
                int(deadline_at.timestamp()) if deadline_at is not None else "",
                gap_reason or "",
            )
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("无法写入 ETF 分钟行情") from exc
        return bool(written)

    def read_etf_minute_window(self, trade_date: date, freq: str, minute_end: datetime) -> EtfMinuteWindowSnapshot:
        minute_end = _window_end(trade_date, freq, minute_end)
        codes = self._watchlist.codes_for(trade_date)
        keys = _window_keys(trade_date, freq, codes)
        minute_field = minute_end.strftime("%H:%M")
        try:
            with self._client.pipeline(transaction=True) as pipe:
                pipe.time()
                for key in keys:
                    pipe.hget(key, minute_field)
                now, raw_window, *raw_bars = pipe.execute()
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("无法读取 ETF 分钟窗口") from exc

        expired = now[0] >= _expiry_at(trade_date)
        if expired:
            return EtfMinuteWindowSnapshot((), codes, (), (), "expired", (), None)

        window = json.loads(raw_window) if raw_window else {}
        bars = tuple(_decode_bar(raw, trade_date, freq) for raw in raw_bars if raw)
        used_codes = {bar.ts_code for bar in bars}
        missing_codes = tuple(code for code in codes if code not in used_codes)
        attempts = tuple(_decode_attempt(item) for item in window.get("attempts", ()))
        return EtfMinuteWindowSnapshot(
            bars=bars,
            expected_codes=codes,
            missing_codes=missing_codes,
            missing_details=tuple(_missing_detail(code, attempts) for code in missing_codes),
            state=window.get("state", "not_ready"),
            attempts=attempts,
            window_updated_at=_redis_datetime(window["window_updated_at"]) if window else None,
            gap_reason=window.get("gap_reason") or None,
        )

    def read_etf_minute_series(
        self, trade_date: date, ts_code: str, freq: str, start: datetime, end: datetime,
    ) -> tuple[EtfMinuteBar, ...]:
        if ts_code not in self._watchlist.codes_for(trade_date):
            raise ValueError(f"ETF 不在监控名单：{ts_code}")
        start, end = _local_time(start), _local_time(end)
        if start.date() != trade_date or end.date() != trade_date or start > end:
            raise ValueError("ETF 分钟序列必须按同一交易日内的顺序时间读取")
        minutes = tuple(
            minute for minute in etf_minute_end_times(trade_date, freq, is_trading_day=True)
            if start <= minute <= end
        )
        if not minutes:
            return ()
        try:
            rows = self._client.hmget(_bar_key(trade_date, freq, ts_code), [m.strftime("%H:%M") for m in minutes])
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("无法读取 ETF 分钟序列") from exc
        return tuple(_decode_bar(raw, trade_date, freq) for raw in rows if raw)


def _window_keys(trade_date: date, freq: str, codes: tuple[str, ...]) -> tuple[str, ...]:
    return (_window_key(trade_date, freq), *(_bar_key(trade_date, freq, code) for code in codes))


def _bar_key(trade_date: date, freq: str, ts_code: str) -> str:
    return f"rt:etf:min:bars:{trade_date}:{freq}:{ts_code}"


def _window_key(trade_date: date, freq: str) -> str:
    return f"rt:etf:min:windows:{trade_date}:{freq}"


def _lease_key(minute_end: datetime, freq: str) -> str:
    return f"rt:etf:min:lease:{minute_end.date()}:{freq}:{minute_end:%H:%M}"


def _local_time(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("ETF 分钟时间必须含时区")
    return value.astimezone(CN_TIMEZONE)


def _window_end(trade_date: date, freq: str, minute_end: datetime) -> datetime:
    minute_end = _local_time(minute_end)
    if minute_end not in etf_minute_end_times(trade_date, freq, is_trading_day=True):
        raise ValueError("ETF 分钟结束时刻不在目标交易日及周期的时间网格内")
    return minute_end


def _expiry_at(trade_date: date) -> int:
    return int(datetime.combine(trade_date + timedelta(days=ETF_RT_MIN_RETENTION_DAYS), time.min, CN_TIMEZONE).timestamp())


def _redis_datetime(timestamp: str) -> datetime:
    seconds, microseconds = timestamp.split(".")
    return datetime.fromtimestamp(int(seconds), CN_TIMEZONE).replace(microsecond=int(microseconds))


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if not value.is_finite():
        raise ValueError("ETF 行情只保存有限数值")
    if value.is_zero():
        return "0"
    rendered = format(value, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def _encode_bar(bar: EtfMinuteBar) -> dict:
    if bar.amount_yuan is None or not bar.amount_yuan.is_finite() or bar.amount_yuan < 0:
        raise ValueError("ETF 成交额必须为有限非负数")
    return {
        "ts_code": bar.ts_code,
        "minute_end": _local_time(bar.minute_end).isoformat(),
        "received_at": _local_time(bar.received_at).isoformat(),
        "values": {name: _decimal_text(getattr(bar, name)) for name in _VALUE_FIELDS},
    }


def _decode_bar(raw: str | bytes, trade_date: date, freq: str) -> EtfMinuteBar:
    item = json.loads(raw)
    values = {name: Decimal(value) if value is not None else None for name, value in item["values"].items()}
    return EtfMinuteBar(
        trade_date=trade_date,
        ts_code=item["ts_code"],
        freq=freq,
        minute_end=_local_time(datetime.fromisoformat(item["minute_end"])),
        received_at=_local_time(datetime.fromisoformat(item["received_at"])),
        published_at=_redis_datetime(item["published_at"]),
        **values,
    )


def _encode_attempt(attempt: EtfMinuteAttempt, target_row_count: int) -> str:
    return json.dumps({
        "attempt_id": attempt.attempt_id,
        "started_at": _local_time(attempt.started_at).isoformat(),
        "returned_at": _local_time(attempt.returned_at).isoformat() if attempt.returned_at else None,
        "outcome": attempt.outcome,
        "error_code": attempt.error_code,
        "source_row_count": attempt.source_row_count,
        "target_row_count": target_row_count,
        "observations": {
            code: {
                "source_minute_end": _local_time(obs.source_minute_end).isoformat() if obs.source_minute_end else None,
                "reason": obs.reason,
            }
            for code, obs in attempt.observations.items()
        },
    })


def _decode_attempt(item: dict) -> EtfMinuteAttempt:
    return EtfMinuteAttempt(
        attempt_id=item["attempt_id"],
        started_at=datetime.fromisoformat(item["started_at"]),
        returned_at=datetime.fromisoformat(item["returned_at"]) if item["returned_at"] else None,
        outcome=item["outcome"],
        source_row_count=item["source_row_count"],
        target_row_count=item["target_row_count"],
        observations={
            code: EtfMinuteSourceObservation(
                datetime.fromisoformat(obs["source_minute_end"]) if obs["source_minute_end"] else None,
                obs["reason"],
            )
            for code, obs in item["observations"].items()
        },
        recorded_at=_redis_datetime(item["recorded_at"]),
        conflict_codes=tuple(item["conflict_codes"]),
        error_code=item.get("error_code"),
    )


def _missing_detail(code: str, attempts: tuple[EtfMinuteAttempt, ...]) -> EtfMinuteMissingDetail:
    if not attempts:
        return EtfMinuteMissingDetail(code, "not_requested", None, None, None)
    source_time = source_attempt_id = None
    for attempt in reversed(attempts):
        observation = attempt.observations.get(code)
        if observation and observation.source_minute_end is not None:
            source_time, source_attempt_id = observation.source_minute_end, attempt.attempt_id
            break
    latest = attempts[-1]
    observation = latest.observations.get(code)
    reason = observation.reason if observation else (
        "no_code_returned" if latest.outcome == "response" else latest.outcome
    )
    return EtfMinuteMissingDetail(code, reason, source_time, latest.attempt_id, source_attempt_id)
