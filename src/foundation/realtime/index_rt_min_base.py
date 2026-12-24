"""Read only the previous five actual SSE sessions for the selected index codes."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select, tuple_

from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.realtime.config_catalog import INDEX_RT_MIN_CATALOG

DAYS = 5


def needs_base(base):
    return base.get("pre_close") is None or base.get("volume_sum") is None


def previous_dates(session, day):
    calendar = TradeCalendar
    exchange = INDEX_RT_MIN_CATALOG.exchange
    # Bound the calendar read by the last five open days, including holidays between them.
    recent = session.scalars(select(calendar.trade_date).where(
        calendar.exchange == exchange, calendar.trade_date < day, calendar.is_open.is_(True),
    ).order_by(calendar.trade_date.desc()).limit(DAYS)).all()
    if not recent:
        return [], None
    rows = {r.trade_date: r for r in session.execute(select(
        calendar.trade_date, calendar.is_open, calendar.pretrade_date,
    ).where(calendar.exchange == exchange, calendar.trade_date.between(recent[-1], day)))}
    dates = []
    cursor = day
    for previous in recent:
        if cursor not in rows or rows[cursor].pretrade_date != previous:
            break
        gap = [r for d, r in rows.items() if previous < d < cursor]
        if len(gap) != (cursor - previous).days - 1 or any(r.is_open or r.pretrade_date != previous for r in gap):
            break
        dates.append(previous.isoformat())
        cursor = previous
    previous = recent[0].isoformat() if day in rows and rows[day].pretrade_date == recent[0] else None
    return dates, previous


def volume_total(dates, volumes):
    if len(dates) == DAYS and all(d in volumes for d in dates):
        return str(sum(Decimal(volumes[d]) for d in dates) * 100)
    return None


def read_bases(session, day, existing, *, calendar=None):
    """Only the SSE calendar supplies shared dates. Each index supplies its own observations."""
    dates, previous = calendar if calendar is not None else previous_dates(session, day)
    pairs = set()
    result = {}
    for code, base in existing.items():
        volumes = {d: v for d, v in base.get("volumes", {}).items() if d in dates}
        close = base.get("pre_close") if previous and previous == base.get("previous_date") else None
        result[code] = {"dates": dates, "volumes": volumes, "pre_close": close, "previous_date": previous}
        if previous and close is None:
            pairs.add((code, date.fromisoformat(previous)))
        for stamp in dates:
            if stamp not in volumes:
                pairs.add((code, date.fromisoformat(stamp)))
    table = IndexDailyServing
    if pairs:
        for code, traded, close, volume in session.execute(select(
            table.ts_code, table.trade_date, table.close, table.vol,
        ).where(tuple_(table.ts_code, table.trade_date).in_(pairs))):
            stamp = traded.isoformat()
            current = result[code]
            if current["previous_date"] == stamp and close is not None and current["pre_close"] is None:
                current["pre_close"] = str(close)
            if volume is not None and stamp in dates:
                current["volumes"].setdefault(stamp, str(volume))
    for base in result.values():
        base["volume_sum"] = volume_total(dates, base["volumes"])
    return result
