"""Calendar and handoff evidence for the stock adjustment factor audit (LLD §30.7–11)."""

import hashlib
from calendar import monthrange
from datetime import date, datetime, timedelta
from math import ceil
from uuid import UUID, uuid5

from orchestrator.defs.adj_factor_revision import (
    INTERVALS,
    RevisionCalendarError,
    revision_targets,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.io.adj_factor_silver_publication import _check_path, _sha256
from orchestrator.defs.paths import silver_trade_calendar_path

FIRST_PLANNED_DATE = "2026-12-14"
SCHEDULE_START = datetime(2026, 12, 15, 0, 14, tzinfo=history.SHANGHAI)
# The single November pilot requires separate activation. Never infer it from today's date.
OLDER_REVIEW_MONTH = date(2026, 11, 1)
OLDER_REVIEW_START: date | None = None
ACCEPTED_OPERATION = "a1f1cea2-eb9c-4c22-8cf8-11fd263bb327"
ACCEPTANCE_SHA256 = "9d993fc02372bfbd90ebbf8ece576b0d48da66331c89bae78205219dc317ba46"
# §29.1 records delisting on both days, plus five full-day suspensions on Nov 20.
_RETIRED = {"000016.SZ", "002731.SZ", "301139.SZ", "601059.SH", "601198.SH"}
_HALTED = {"600185.SH", "600567.SH", "688121.SH", "688496.SH", "688798.SH"}
ACCEPTED_RETENTIONS = {"2026-11-19": _RETIRED, "2026-11-20": _RETIRED | _HALTED}


def accepted_history(lake, staging, *, target=None):
    """Use the accepted report, not a new preparation or a scan of the 17 partitions."""
    root = staging / "adj_factor" / "history_refresh" / ACCEPTED_OPERATION
    path = root / "acceptance.json"
    _check_path(path)
    if _sha256(path) != ACCEPTANCE_SHA256:
        raise ValueError("Stock adjustment factor acceptance digest mismatch")
    report = history._json(path)
    if (report["lake_root"] != str(lake) or report["operation_id"] != ACCEPTED_OPERATION
            or any(report["totals"][k] for k in ("blocked", "review", "pending"))):
        raise ValueError("Unconfirmed stock adjustment factor handoff")
    days = {row["day"]: row for row in report["days"]}
    retained = {}
    with history._connect(staging) as db:
        for day, expected in ACCEPTED_RETENTIONS.items():
            if target and day != target:
                continue
            evidence = days[day]
            details = root / evidence["differences"]
            _check_path(details)
            if _sha256(details) != evidence["differences_sha256"]:
                raise ValueError(f"Accepted adjustment factor differences changed: {day}")
            rows = db.execute(f"""
                SELECT ts_code, coalesce(delist_date <= trade_date, false)
                FROM {read_parquet(details, hive_partitioning=False)}
                WHERE trade_date = ?::DATE AND raw_action = 'retain' AND silver_action = 'retain'
                  AND old_raw_value = old_silver_value AND source_value IS NULL
            """, [day]).fetchall()
            retired = {code for code, ended in rows if ended}
            if len(rows) != len(expected) or {code for code, _ in rows} != expected or retired != _RETIRED:
                raise ValueError(f"Unconfirmed adjustment factor retention: {day}")
            retained[day] = {"operation_id": ACCEPTED_OPERATION, "differences": evidence["differences"],
                             "sha256": evidence["differences_sha256"], "count": len(rows),
                             "basis": "§29.1, §29.5", "delisted": len(retired),
                             "full_day_suspension": len(expected - retired)}
    return {"operation_id": ACCEPTED_OPERATION, "sha256": ACCEPTANCE_SHA256}, retained


def _calendar_days(db, lake, first, last):
    calendar = read_parquet(silver_trade_calendar_path(lake), hive_partitioning=False)
    rows = db.execute(f"""SELECT trade_date, is_open FROM {calendar}
                          WHERE exchange = 'SSE' AND trade_date BETWEEN ? AND ?
                          ORDER BY trade_date""", [first, last]).fetchall()
    if len(rows) != (last - first).days + 1 or any(
        day != first + timedelta(days=i) or opened is None for i, (day, opened) in enumerate(rows)
    ):
        raise RevisionCalendarError(f"Incomplete SSE calendar from {first} to {last}")
    return rows


def _calendar(lake, first, last, today):
    """Only inspect the unregistered calendar range and each open day's two intervals."""
    with history._connect(lake) as db:
        rows = _calendar_days(db, lake, first, last)
        return {day.isoformat(): today if day == last else revision_targets(db, lake, day)
                for day, opened in rows if opened}


def plan_older_review(state, work, registration):
    """Reserve dates only on fresh scheduled registrations, outside the repair work list."""
    if OLDER_REVIEW_START is None or not state.scheduled or not registration or "handoff" in registration:
        return None
    planned = history._parse_day(state.planned)
    if planned < OLDER_REVIEW_START:
        return None
    prior = state.older_review
    if prior and prior["days"].keys() == set(prior["dates"]):
        return None

    month = OLDER_REVIEW_MONTH
    plan = {"month": month.strftime("%Y-%m"), "effective_from": OLDER_REVIEW_START.isoformat(),
            "planned_date": state.planned, "previous": state.previous, "selected": []}
    last = planned.replace(day=monthrange(planned.year, planned.month)[1])
    try:
        with history._connect(state.lake) as db:
            rows = _calendar_days(db, state.lake, month, last)
    except RevisionCalendarError as error:
        return {**plan, "reason": "calendar", "detail": str(error)}
    evidence = "".join(f"{day},{int(opened)}\n" for day, opened in rows)
    plan["calendar_sha256"] = hashlib.sha256(evidence.encode()).hexdigest()
    opens = [day for day, opened in rows if opened]
    month_end = month.replace(day=monthrange(month.year, month.month)[1])
    dates = [day.isoformat() for day in opens if day <= month_end]
    if prior and dates != prior["dates"]:
        return {**plan, "reason": "scope_changed", "added": sorted(set(dates) - set(prior["dates"])),
                "removed": sorted(set(prior["dates"]) - set(dates))}

    # Strictly before the first open day of D's month, even on a late first run.
    intervening = [day for day in opens if month_end < day < planned.replace(day=1)]
    if len(intervening) < max(INTERVALS):
        return {**plan, "reason": "not_due"}
    available = sum(day >= planned for day in opens)
    plan.update(dates=dates, due=intervening[max(INTERVALS) - 1].isoformat(), available=available)
    if not available:
        return {**plan, "reason": "no_open_days"}
    remaining = [day for day in dates if not prior or day not in prior["days"]]
    busy = work.keys() | state.pending.keys() | registration["missed"].keys()
    if prior:
        busy.update(prior.get("unverified", {}))
    plan["excluded"] = sorted(busy.intersection(remaining))
    count = min(ceil(len(remaining) / available), 2, 4 - len(work))
    plan["selected"] = [day for day in remaining if day not in busy][:count]
    return plan


def _job(original, planned, interval, action, digest=None):
    return {"original": original, "planned_date": planned, "interval": interval, "action": action,
            "difference_sha256": digest, "plans": {planned: interval}}


def _resume(entry):
    pending = entry.get("resume")
    if not pending or "review" in entry.get("problems", {}):
        return None
    steps = entry["next_steps"]
    if "publish" in steps:
        return "publish"
    if "recheck" in steps and pending.get("difference_sha256"):
        return "recheck"
    if "prepare" in steps:
        return "prepare"
    return None


def _work(state, due, targets):
    work = {}
    # One original operation per D. No queue for manual review, blocked checks
    # or outage dates for which no catch-up quota has been established.
    groups = {"publish": {}, "recheck": {}, "prepare": {}}
    for day, entry in state.pending.items():
        if action := _resume(entry):
            groups[action][day] = entry["resume"]
    # The calendar pair still belongs to this plan after interrupted registration,
    # even when there are no newly due dates. Only other days use the recovery slot.
    extra_selected = False
    for action, days in groups.items():
        for day in sorted(days) if state.scheduled else days:
            if state.scheduled and day not in targets:
                if extra_selected:
                    continue
                extra_selected = True
            old = days[day]
            planned = old["planned_date"]
            original = old["original"]
            if action == "prepare" and "retry_replacement" in old:
                work[day] = dict(old)
                continue
            if action == "prepare":
                original = str(uuid5(UUID(state.run_id), planned)) if planned != state.planned else state.run_id
            work[day] = _job(original, planned, old["interval"], action,
                             old["difference_sha256"] if action == "recheck" else None)
            work[day]["plans"].update(old["plans"])
    for day, interval in due.items():
        if day in work:
            work[day]["plans"][state.planned] = interval
        else:
            work[day] = _job(state.run_id, state.planned, interval, "compare")
    return work


def plan_revision(state, config, targets, original):
    """Return execution and registration evidence without moving the confirmed cursor."""
    start = config.first_planned_date
    planned = config.planned_date
    if config.manual_decision is not None:
        return {config.target_date: _job(original, planned, None, "manual")}, {}
    if config.target_date or not (start or state.handoff):
        action = "recheck" if config.difference_sha256 else "resume" if config.resume_run_id else "compare"
        work = {t: _job(original, planned, i, action, config.difference_sha256) for t, i in targets.items()}
        if action == "resume":
            prior = state.pending.get(config.target_date, {}).get("resume", {})
            if prior.get("original") == original and "retry_replacement" in prior:
                work[config.target_date]["retry_replacement"] = prior["retry_replacement"]
        return work, {}
    if planned < FIRST_PLANNED_DATE or not targets:
        return {}, {}
    if state.registered_through and planned <= state.registered_through:
        # A recovered attempt registered its dates before all receipts were written.
        # Continue unfinished steps on a retry, without scheduling the dates again.
        if planned == state.registered_through and state.recovered:
            return _work(state, {}, targets), {}
        return {}, {}
    first = (history._parse_day(state.registered_through) + timedelta(days=1)
             if state.registered_through else history._parse_day(FIRST_PLANNED_DATE))
    calendar = _calendar(state.lake, first, history._parse_day(planned), targets)
    registration = {"calendar_start": first.isoformat(), "through": planned, "missed": {}}
    if not state.handoff:
        evidence, retained = accepted_history(state.lake, state.root.parent.parent)
        registration.update(handoff=evidence, retained=retained, first=FIRST_PLANNED_DATE)

    due = {}
    for plan, dates in calendar.items():
        for day, interval in dates.items():
            ref = state.coverage.get(plan, {}).get(day)
            if ref:
                state.verify_coverage(plan, day, interval, ref)
            elif plan == planned:
                due[day] = interval
            else:
                registration["missed"].setdefault(day, {})[plan] = interval
    work = _work(state, due, targets)
    # A fresh response can serve several due comparisons for the same T.
    for day, task in work.items():
        task["plans"].update(state.pending.get(day, {}).get("missed", {}))
        task["plans"].update(registration["missed"].get(day, {}))
    return work, registration


def with_missed(entry, missed, at):
    if not missed:
        return entry
    current = entry or {"first_seen": at, "reasons": {}, "problems": {}, "items": None, "next_steps": []}
    return {**current, "missed": missed, "count": None, "deferred_reason": "catch_up_scope_or_quota_unconfirmed",
            "next_steps": sorted(set(current["next_steps"]) | {"deferred"})}
