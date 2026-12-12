from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from src.foundation.clients.tushare_client import TushareHttpClient
from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist
from src.foundation.realtime.constants import (
    ETF_RT_MIN_FIELDS,
    ETF_RT_MIN_PERIODS,
    ETF_RT_MIN_RESPONSE_CONTRACT,
    ETF_RT_MIN_SOURCE_API_NAME,
)
from src.foundation.realtime.market_clock import CN_TIMEZONE


_PERIOD_MINUTES = {freq: int(freq.removesuffix("min")) for freq in ETF_RT_MIN_PERIODS}
_SESSIONS = ((time(9, 30), time(11, 30)), (time(13), time(15)))


@dataclass(frozen=True, slots=True)
class EtfMinuteBar:
    trade_date: date
    ts_code: str
    freq: str
    minute_end: datetime
    open: Decimal | None
    close: Decimal | None
    high: Decimal | None
    low: Decimal | None
    vol: Decimal | None
    amount_yuan: Decimal
    received_at: datetime
    published_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class EtfMinuteSourceObservation:
    source_minute_end: datetime | None
    reason: Literal["target_bar", "previous_bar", "newer_bar", "invalid_row"]


@dataclass(frozen=True, slots=True)
class EtfMinuteNormalizedResponse:
    bars: tuple[EtfMinuteBar, ...]
    observations: dict[str, EtfMinuteSourceObservation]
    invalid_rows: int


class TushareEtfRtMinProvider:
    def __init__(self, client: TushareHttpClient) -> None:
        self._client = client
        self._watchlist = load_realtime_etf_watchlist()

    def fetch(
        self, freq: str, *, trade_date: date, maximum: int, timeout: int,
        check: Callable[[], None], before_request: Callable[[], None],
    ) -> list[dict]:
        if freq not in _PERIOD_MINUTES:
            raise ValueError(f"不支持的 ETF 分钟周期：{freq}")
        return self._client.call_bounded(
            api_name=ETF_RT_MIN_SOURCE_API_NAME,
            params={"ts_code": ",".join(self._watchlist.codes_for(trade_date)), "freq": freq.upper()},
            fields=ETF_RT_MIN_FIELDS,
            maximum=maximum,
            timeout=timeout,
            check=check,
            tick=_nothing,
            before_request=before_request,
            response_contract=ETF_RT_MIN_RESPONSE_CONTRACT,
            etf_trade_date=trade_date,
        )


def _nothing() -> None:
    pass


def normalize_etf_rt_min_rows(
    rows: Sequence[Mapping],
    *,
    ts_codes: tuple[str, ...],
    freq: str,
    minute_end: datetime,
    received_at: datetime,
) -> EtfMinuteNormalizedResponse:
    known_codes = set(ts_codes)
    counts = Counter(
        code for row in rows if isinstance(code := row.get("ts_code"), str) and code in known_codes
    )
    bars: dict[str, EtfMinuteBar] = {}
    observations: dict[str, EtfMinuteSourceObservation] = {}
    invalid_rows = 0
    for row in rows:
        code = row.get("ts_code")
        if not isinstance(code, str) or code not in known_codes:
            invalid_rows += 1
            continue
        if counts[code] > 1:
            observations[code] = EtfMinuteSourceObservation(None, "invalid_row")
            invalid_rows += 1
            continue

        source_end = None
        try:
            source_end = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN_TIMEZONE)
            if row["freq"] != freq.upper() or source_end.second:
                raise ValueError("ETF 分钟源频率或时间无效")
            if source_end != minute_end:
                reason = "previous_bar" if source_end < minute_end else "newer_bar"
                observations[code] = EtfMinuteSourceObservation(source_end, reason)
                continue
            amount = _source_decimal(row["amount"])
            if amount is None or amount < 0:
                raise ValueError("ETF 分钟成交额无效")
            bars[code] = EtfMinuteBar(
                trade_date=minute_end.date(), ts_code=code, freq=freq,
                minute_end=minute_end, received_at=received_at, amount_yuan=amount,
                **{field: _source_decimal(row[field]) for field in ("open", "close", "high", "low", "vol")},
            )
            observations[code] = EtfMinuteSourceObservation(source_end, "target_bar")
        except (KeyError, TypeError, ValueError):
            observations[code] = EtfMinuteSourceObservation(source_end, "invalid_row")
            invalid_rows += 1
    return EtfMinuteNormalizedResponse(tuple(bars[code] for code in ts_codes if code in bars), observations, invalid_rows)


def _source_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal) and value.is_finite():
        return value
    if type(value) is int:
        return Decimal(value)
    raise ValueError("ETF 分钟源字段须为有限数值")

def etf_minute_end_times(
    trade_date: date,
    freq: str,
    *,
    is_trading_day: bool,
) -> tuple[datetime, ...]:
    """Return Beijing-time bar endings for a date already checked by the trading calendar."""
    try:
        period = _PERIOD_MINUTES[freq]
    except KeyError:
        raise ValueError(f"不支持的 ETF 分钟周期：{freq}") from None
    if not is_trading_day:
        return ()

    ends = [datetime.combine(trade_date, _SESSIONS[0][0], CN_TIMEZONE)] if period == 1 else []
    for start, end in _SESSIONS:
        session_start = datetime.combine(trade_date, start, CN_TIMEZONE)
        session_end = datetime.combine(trade_date, end, CN_TIMEZONE)
        for minutes in range(period, int((session_end - session_start).total_seconds()) // 60 + 1, period):
            ends.append(session_start + timedelta(minutes=minutes))
    return tuple(ends)
