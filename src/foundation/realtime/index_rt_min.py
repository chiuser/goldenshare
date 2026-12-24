"""Intraday exchange index time grid, source rows and per-code series, LLD §§3–6."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from src.foundation.realtime.config_catalog import INDEX_RT_MIN_CATALOG, INDEX_RT_MIN_POLL_SECONDS as STEP
from src.foundation.realtime.constants import (
    INDEX_RT_MIN_CONTRACTS, INDEX_RT_MIN_DAILY, INDEX_RT_MIN_FIELDS, INDEX_RT_MIN_FREQ,
)
from src.foundation.realtime.index_rt_daily import _decimal_text
from src.foundation.realtime.market_clock import CN_TIMEZONE, _parse_collection_sessions

(OPEN, LUNCH), (RESUME, CLOSE) = _parse_collection_sessions(INDEX_RT_MIN_CATALOG.collection_sessions)


def _times(start, end, include_start):
    cursor = datetime.combine(date.min, start)
    minutes = int((datetime.combine(date.min, end) - cursor).total_seconds() // 60)
    return tuple((cursor + timedelta(minutes=i)).time().isoformat() for i in range(0 if include_start else 1, minutes + 1))


MORNING = _times(OPEN, LUNCH, True)
MINUTES = MORNING + _times(RESUME, CLOSE, False)
ELAPSED = {stamp: i for i, stamp in enumerate(MINUTES)}


def session_at(now: datetime, is_open: bool) -> tuple[str, tuple[str, ...]]:
    if not is_open:
        return "non_trading_day", ()
    clock = now.time()
    if clock < OPEN:
        return "pre_open", ()
    if LUNCH <= clock < RESUME:
        return "lunch", MORNING
    if clock >= CLOSE:
        return "closed", MINUTES
    if clock.hour == RESUME.hour and clock.minute == RESUME.minute:
        return "trading", MORNING
    return "trading", MINUTES[:ELAPSED[clock.replace(second=0, microsecond=0).isoformat()] + 1]


def settlement_end(now, session, settings):
    end = LUNCH if session == "lunch" else CLOSE
    seconds = settings["settlement_seconds"] // STEP * STEP + STEP + settings["lease_ttl_seconds"]
    return datetime.combine(now.date(), end, CN_TIMEZONE) + timedelta(seconds=seconds)


def missing_times(doc, expected):
    rows = doc.get("rows", {})
    return [stamp for stamp in expected if stamp not in rows]


def lag_seconds(now, first):
    start = datetime.fromisoformat(f"{now.date()}T{first}").replace(tzinfo=CN_TIMEZONE)
    return sum(max(0, int((min(now, datetime.combine(now.date(), end, CN_TIMEZONE)) -
                           max(start, datetime.combine(now.date(), begin, CN_TIMEZONE))).total_seconds()))
               for begin, end in ((OPEN, LUNCH), (RESUME, CLOSE)))


def fetch_minutes(client, api, codes, cfg, check, before_request, timing, send_before):
    return client.call_bounded(
        api_name=api, response_contract=INDEX_RT_MIN_CONTRACTS[api], fields=INDEX_RT_MIN_FIELDS,
        params={"ts_code": ",".join(codes), "freq": INDEX_RT_MIN_FREQ}, index_codes=codes,
        index_min_config=cfg,
        maximum=cfg.max_response_bytes, timeout=cfg.source_timeout_seconds, check=check, tick=check,
        before_request=before_request, timing=timing, send_before=send_before,
    )


def select_minutes(rows, codes, day: date, expected):
    """Group without relying on upstream order. A conflicting time is not a valid row."""
    valid = {code: {} for code in codes}
    conflicts = {code: set() for code in codes}
    invalid = 0
    for raw in rows:
        if set(raw) != set(INDEX_RT_MIN_FIELDS):
            raise ValueError("指数分钟字段不符")
        code = str(raw["ts_code"]).strip().upper()
        try:
            stamp = datetime.strptime(raw["time"], "%Y-%m-%d %H:%M:%S")
            key = stamp.time().isoformat()
            if (code not in valid or raw["freq"] != INDEX_RT_MIN_FREQ or stamp.date() != day
                    or key not in expected or raw["close"] is None):
                invalid += 1
                continue
            row = {field: _decimal_text(raw[field]) for field in INDEX_RT_MIN_FIELDS[3:]}
        except (ValueError, TypeError, InvalidOperation):
            invalid += 1
            continue
        if key in conflicts[code]:
            continue
        previous = valid[code].get(key)
        if previous is not None and previous != row:
            del valid[code][key]
            conflicts[code].add(key)
        else:
            valid[code][key] = row
    return valid, conflicts, invalid


def _rounded(value):
    result = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return str(result) if result else "0.0000"


def _calculate(rows, base):
    previous = Decimal(base.get("pre_close") or 0)
    total = Decimal(base.get("volume_sum") or 0)
    cumulative = Decimal(0)
    for index, (stamp, row) in enumerate(rows.items()):
        elapsed = ELAPSED[stamp]
        if index != elapsed or row["vol"] is None:
            cumulative = None
        elif cumulative is not None:
            cumulative += Decimal(row["vol"])
        row["change_pct"] = _rounded((Decimal(row["close"]) - previous) * 100 / previous) if previous else None
        row["volume_ratio"] = (
            _rounded(cumulative * (5 * (len(MINUTES) - 1)) / (elapsed * total))
            if elapsed and total and cumulative is not None else None
        )


def valid_verifications(flags, rows, conflicts):
    verified = dict(flags)
    for phase, required in (("lunch", MORNING), ("closed", MINUTES)):
        if verified.get(phase):
            times = set(required)
            if not times.issubset(rows) or not times.isdisjoint(conflicts):
                verified.pop(phase)
    return verified


def merge_series(prior, code, slot, *, base, api, received, incoming, conflicts, session, expected):
    """Build one replacement; a partial response can fill gaps but never certify a session."""
    rows = prior.get("rows", {})
    pending = set(prior.get("conflicts", ())) | conflicts
    verified = valid_verifications(prior.get("verified", {}), rows, pending)
    daily = api == INDEX_RT_MIN_DAILY
    if daily:
        pending.difference_update(incoming)
        if session in ("lunch", "closed") and not pending and incoming.keys() == set(expected):
            verified[session] = True
    else:
        last = max(rows, default="")
        incoming = {k: v for k, v in incoming.items() if k >= last and k not in pending}
    base = base or prior.get("base", {})
    if (not incoming and pending == set(prior.get("conflicts", ())) and base == prior.get("base", {})
            and verified == prior.get("verified", {})):
        return None
    changed = base != prior.get("base", {}) or any(
        key not in rows or any(rows[key][name] != value for name, value in values.items())
        for key, values in incoming.items()
    )
    if changed:
        combined = {**rows, **incoming}
        ordered = {stamp: dict(combined[stamp]) for stamp in MINUTES if stamp in combined}
        _calculate(ordered, base)
    else:
        ordered = rows
    result = {
        **prior, "ts_code": code, "trade_date": slot.date().isoformat(), "freq": INDEX_RT_MIN_FREQ,
        "slot": slot.isoformat(), "base": base, "rows": ordered, "verified": verified, "conflicts": sorted(pending),
    }
    if incoming:
        result.update(source=api, received_at=received.isoformat())
    return result
