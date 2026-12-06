from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from src.foundation.realtime.market_clock import CN_TIMEZONE


_PERIOD_MINUTES = {"1min": 1, "5min": 5, "15min": 15, "30min": 30, "60min": 60}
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
