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


def _previous_dates(session, day):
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


def read_bases(session, day, existing):
    """Return only missing observations merged with each code's confirmed observations."""
    dates = next((base["dates"] for base in existing.values() if len(base.get("dates", ())) == DAYS), None)
    if dates is None:
        dates, previous = _previous_dates(session, day)
    else:
        previous = dates[0]
    pairs = set()
    result = {}
    for code, base in existing.items():
        confirmed = dates if len(dates) >= len(base.get("dates", ())) else base["dates"]
        volumes = dict(base.get("volumes", {}))
        prior_day = previous or base.get("previous_date")
        result[code] = {"dates": confirmed, "volumes": volumes, "pre_close": base.get("pre_close"),
                        "previous_date": prior_day}
        if prior_day and base.get("pre_close") is None:
            pairs.add((code, date.fromisoformat(prior_day)))
        for stamp in confirmed:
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
            if volume is not None:
                current["volumes"].setdefault(stamp, str(volume))
    for base in result.values():
        volumes = base["volumes"]
        base["volume_sum"] = (str(sum(Decimal(volumes[d]) for d in base["dates"]) * 100)
                              if len(base["dates"]) == DAYS and all(d in volumes for d in base["dates"]) else None)
    return result
