"""Homepage index daily feed. The composition root supplies the ordered universe."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import time

from src.foundation.clients.tushare_client import TushareHttpClient
from src.foundation.realtime.config_catalog import INDEX_RT_DAILY_CATALOG, INDEX_RT_DAILY_POLL_SECONDS
from src.foundation.realtime.constants import (
    INDEX_RT_DAILY_FIELDS, INDEX_RT_DAILY_RESPONSE_CONTRACT, INDEX_RT_DAILY_SOURCE_API_NAME,
)
from src.foundation.realtime.market_clock import CN_TIMEZONE, _parse_collection_sessions


INTERVAL = timedelta(seconds=INDEX_RT_DAILY_POLL_SECONDS)
SESSIONS = _parse_collection_sessions(INDEX_RT_DAILY_CATALOG.collection_sessions)


def next_index_slot(now: datetime) -> datetime | None:
    """First scheduled instant at or after now, within this Shanghai day."""
    local = now.astimezone(CN_TIMEZONE)
    for start, end in SESSIONS:
        first = datetime.combine(local.date(), start, CN_TIMEZONE)
        if local <= first:
            return first
        if local <= datetime.combine(local.date(), end, CN_TIMEZONE):
            return first - ((first - local) // INTERVAL) * INTERVAL
    return None


def fetch_index_daily(client: TushareHttpClient, codes: tuple[str, ...], *, maximum: int, timeout: int,
                      check, before_request, timing: dict, send_before: float | None = None) -> list[dict]:
    def ready():
        timing["limiter_end_mono"] = time.monotonic()
        before_request()

    timing["limiter_start_mono"] = time.monotonic()
    return client.call_bounded(
        api_name=INDEX_RT_DAILY_SOURCE_API_NAME, response_contract=INDEX_RT_DAILY_RESPONSE_CONTRACT,
        params={"ts_code": ",".join(codes)}, index_codes=codes, fields=INDEX_RT_DAILY_FIELDS,
        maximum=maximum, timeout=timeout, check=check, tick=check, before_request=ready,
        timing=timing, send_before=send_before,
    )


@dataclass(frozen=True, slots=True)
class IndexDailySelection:
    snapshots: dict[str, dict]
    conflicting: tuple[str, ...]
    invalid_rows: int
    unexpected_rows: int


def _decimal_text(value) -> str | None:
    if value is None:
        return None
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("非有限数值")
    if not number:
        return "0"
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def select_daily_rows(rows: list[dict], codes: tuple[str, ...], day: date, received_at: datetime) -> IndexDailySelection:
    selected = {}
    conflicts = set()
    invalid = unexpected = 0
    for row in rows:
        code = str(row["ts_code"] or "").strip().upper()
        if code not in codes:
            unexpected += 1
            continue
        try:
            stamp = datetime.strptime(row["trade_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN_TIMEZONE)
            if stamp.date() != day or row["close"] is None:
                invalid += 1
                continue
            numbers = {key: _decimal_text(row[key]) for key in INDEX_RT_DAILY_FIELDS[3:]}
        except (InvalidOperation, ValueError, TypeError):
            invalid += 1
            continue
        snapshot = {
            "ts_code": code, "name": str(row["name"] or "").strip() or None,
            "trade_date": day.isoformat(), "trade_time": stamp.strftime("%Y-%m-%d %H:%M:%S"),
            **numbers, "received_at": received_at.isoformat(),
        }
        previous = selected.get(code)
        if previous is None or snapshot["trade_time"] > previous["trade_time"]:
            selected[code] = snapshot
            conflicts.discard(code)
        elif snapshot["trade_time"] == previous["trade_time"] and snapshot != previous:
            conflicts.add(code)
    for code in conflicts:
        del selected[code]
    return IndexDailySelection(selected, tuple(code for code in codes if code in conflicts), invalid, unexpected)
