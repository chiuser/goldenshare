"""Read the exact PostgreSQL projection used for the ETF monitor's daily baseline."""

from datetime import date, datetime, time
from decimal import Decimal
from math import isfinite

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from src.foundation.models.core.trade_calendar import TradeCalendar

from .etf_minute_history import DayAmounts, HISTORY_DAYS


_READ_MINUTES = text("""
SELECT watch.ts_code, bars.freq, bars.trade_time, bars.amount
FROM unnest(CAST(:codes AS varchar[])) AS watch(ts_code)
CROSS JOIN (
    VALUES (CAST(:am_start AS timestamp), CAST(:am_stop AS timestamp)),
           (CAST(:pm_start AS timestamp), CAST(:pm_stop AS timestamp))
) AS bounds(first_at, stop_at)
CROSS JOIN LATERAL (
    SELECT freq, trade_time, amount
    FROM raw_tushare.etf_minute_bar
    WHERE ts_code = watch.ts_code AND freq = '1min'
      AND trade_time >= :am_start AND trade_time < :pm_stop
      AND trade_time >= bounds.first_at AND trade_time < bounds.stop_at
    ORDER BY trade_time
) AS bars
""")


def configure_etf_history_read(session: Session, timeout_seconds: int) -> None:
    session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                    {"timeout": f"{timeout_seconds}s"})


def is_etf_history_trade_day(session: Session, day: date) -> bool:
    return bool(session.scalar(select(TradeCalendar.is_open).where(
        TradeCalendar.exchange == "SSE", TradeCalendar.trade_date == day,
    )))


def read_pg_etf_monitor_history(
    session: Session, day: date, codes: tuple[str, ...], minutes: tuple[int, ...],
) -> dict[date, DayAmounts]:
    dates = tuple(reversed(session.scalars(
        select(TradeCalendar.trade_date).where(
            TradeCalendar.exchange == "SSE", TradeCalendar.is_open.is_(True), TradeCalendar.trade_date < day,
        ).order_by(TradeCalendar.trade_date.desc()).limit(HISTORY_DAYS),
    ).all()))
    if len(dates) != HISTORY_DAYS:
        raise ValueError(f"{day} 缺少完整的前 {HISTORY_DAYS} 个 SSE 交易日")

    def boundary(part: date, minute: int) -> datetime:
        return datetime.combine(part, time(*divmod(minute, 60)))

    morning = tuple(slot for slot in minutes if slot < 12 * 60)
    afternoon = tuple(slot for slot in minutes if slot >= 12 * 60)
    code_set = set(codes)
    history: dict[date, DayAmounts] = {}
    for part in dates:
        result = session.execute(_READ_MINUTES, {
            "codes": list(codes),
            "am_start": boundary(part, morning[0]), "am_stop": boundary(part, morning[-1] + 1),
            "pm_start": boundary(part, afternoon[0]), "pm_stop": boundary(part, afternoon[-1] + 1),
        })
        slots: DayAmounts = {slot: {} for slot in minutes}
        for code, freq, end, amount in result:
            slot = end.hour * 60 + end.minute
            if (code not in code_set or freq != "1min" or end.date() != part or end.second or end.microsecond
                    or slot not in slots or code in slots[slot]):
                raise ValueError(f"{part} {code} {end} 的 ETF 历史分钟线身份无效或重复")
            if amount is None or not isfinite(amount) or amount < 0:
                raise ValueError(f"{part} {code} {end} 的 ETF 历史成交额无效")
            slots[slot][code] = Decimal(str(amount))
        for slot, amounts in slots.items():
            if missing := code_set - amounts.keys():
                raise ValueError(f"{part} {slot // 60:02d}:{slot % 60:02d} 缺少 ETF 历史成交额："
                                 f"{'、'.join(sorted(missing))}")
        history[part] = slots
    return history
