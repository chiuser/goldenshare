"""Read-only stock adjustment revision evidence for a single audit business day (LLD §23)."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import UUID

import dagster as dg
import duckdb
import sqlalchemy as sa
from dagster._core.storage.runs.schema import RunsTable, RunTagsTable
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.adj_factor_revision import INTERVALS
from orchestrator.defs.adj_factor_revision_planning import (
    FIRST_PLANNED_DATE,
    SCHEDULE_START,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.daily_data_audit.evidence import SHANGHAI, read_summary
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.io.adj_factor_silver_publication import _check_path, _sha256
from orchestrator.defs.paths import DEFAULT_LAKE_STAGING_ROOT

JOB = "raw_adj_factor_revision_audit_job"
OP = "raw_adj_factor_revision_audit_op"
COUNTS = ("different", "corrected", "review", "repair_failed", "recheck_pending")
READ_ERRORS = (KeyError, ValueError, TypeError, OSError, duckdb.Error, SQLAlchemyError)
_RUN = RunsTable.c
_TERMINAL = tuple(status.value for status in tracking._TERMINAL)
_QUERY = sa.select(
    _RUN.id, _RUN.run_id, _RUN.start_time, _RUN.end_time, _RUN.status,
).where(_RUN.pipeline_name == JOB)


def _midnight(day):
    return datetime.combine(day, time.min, SHANGHAI).timestamp()


def _processing_day(timestamp):
    return datetime.fromtimestamp(timestamp, SHANGHAI).date()


def _attempt(root, run_id):
    path = root / str(UUID(run_id)) / "attempt.json"
    data = tracking._verify(tracking._read_json(path), run_id)
    return {**data, "sha256": _sha256(path)}


def _date_of(attempt):
    return datetime.fromisoformat(attempt["started_at"]).astimezone(SHANGHAI).date()


def _runs(instance, previous, day, observed_at):
    # Use operation time below. An operation can start after the run crosses midnight.
    lower = _midnight(previous + timedelta(days=1))
    upper = _midnight(day + timedelta(days=1))
    before = _QUERY.where(
        _RUN.status.in_(_TERMINAL), _RUN.end_time < lower,
        sa.exists().where(
            RunTagsTable.c.run_id == _RUN.run_id, RunTagsTable.c.key == tracking.STARTED,
            RunTagsTable.c.value == "1",
        ),
    ).order_by(_RUN.end_time.desc(), _RUN.id.desc()).limit(1)
    # Dagster stores creation as a naive UTC datetime, start/end as epoch seconds.
    # A run created before midnight may have left the queue by the time B is rebuilt.
    window = _QUERY.add_columns(_RUN.create_timestamp).where(
        _RUN.create_timestamp < datetime.fromtimestamp(upper, UTC).replace(tzinfo=None),
        _RUN.create_timestamp <= observed_at.astimezone(UTC).replace(tzinfo=None),
        sa.or_(
            _RUN.create_timestamp >= datetime.fromtimestamp(lower, UTC).replace(tzinfo=None),
            sa.and_(sa.or_(_RUN.start_time < upper, _RUN.start_time.is_(None)),
                    sa.or_(_RUN.end_time >= lower, _RUN.end_time.is_(None))),
        ),
    ).order_by(_RUN.end_time.asc().nulls_last(), _RUN.id)
    with instance.run_storage.connect() as connection:
        base = connection.execute(before).first()
        records = connection.execute(window).all()
    # Dagster can copy the started tag to a rerun that never reaches the op.
    while base and _inherited_only(instance, instance.get_run_by_id(base.run_id)):
        before = before.where(sa.tuple_(_RUN.end_time, _RUN.id) < (base.end_time, base.id))
        with instance.run_storage.connect() as connection:
            base = connection.execute(before).first()
    return base, records


def _inherited_only(instance, run):
    if not run.parent_run_id:
        return False
    parent = instance.get_run_by_id(run.parent_run_id)
    return bool(parent and parent.job_name == JOB and parent.tags.get(tracking.STARTED) == "1"
                and not instance.get_records_for_run(run.run_id, of_type=dg.DagsterEventType.STEP_START, limit=1).records)


def next_revision(instance, state, calendar, observed_at, staging):
    """Select one terminal run. A submitted RunRequest is not an acknowledgement."""
    after = state.get("revision_after")
    condition = (
        sa.tuple_(_RUN.end_time, _RUN.id) > tuple(after) if after
        else _RUN.end_time >= _midnight(date.fromisoformat(FIRST_PLANNED_DATE))
    )
    query = _QUERY.where(
        _RUN.status.in_(_TERMINAL), condition, _RUN.end_time <= observed_at.timestamp(),
    ).order_by(_RUN.end_time, _RUN.id).limit(1)
    with instance.run_storage.connect() as connection:
        record = connection.execute(query).first()
    if not record:
        return None
    try:
        processed = _date_of(_attempt(staging / "adj_factor" / "revision_audit", record.run_id))
    except FileNotFoundError:
        processed = _processing_day(record.start_time or record.end_time)
    # A gap cannot be assumed to be a holiday.
    day = processed
    while calendar.get(day) is False:
        day += timedelta(days=1)
    if day >= observed_at.date():
        return None
    if not calendar.get(day):
        raise CalendarGap(f"{day} 缺少交易日历，股票复权因子复查 {record.run_id} 等待核对")
    return day, record.run_id, (record.end_time, record.id)


class CalendarGap(ValueError):
    """A terminal run cannot yet be assigned to a report."""


def _receipt(root, attempt, trade_day, ref):
    run_id = attempt["run_id"]
    task = attempt["work"][trade_day]
    history._parse_day(trade_day)
    path = root / run_id / trade_day / "receipt.json"
    value = tracking._verify(tracking._read_json(path), run_id)
    actual = {"run_id": run_id, "sha256": _sha256(path)}
    if ref and actual != ref:
        raise ValueError("Unexpected revision receipt")
    binding = tracking.revision_binding(task["original"], task["planned_date"], trade_day, task["interval"])
    if any(value["result"][key] != expected for key, expected in binding.items()):
        raise ValueError("Revision receipt scope mismatch")
    return value, actual


def _verified_file(path, digest):
    _check_path(path)
    if _sha256(path) != digest:
        raise ValueError("Changed revision evidence")
    return read_parquet(path)


def _item_counts(db, root, day, ref, seen):
    if not ref:
        return {}
    path = root / str(UUID(ref["run_id"])) / day / "items.parquet"
    key = path, ref["sha256"]
    if key in seen:
        return seen[key]
    source = _verified_file(path, ref["sha256"])
    row = db.execute(f"""
        SELECT count(DISTINCT ts_code) FILTER (WHERE next_step='review'),
               count(DISTINCT ts_code) FILTER (WHERE next_step='publish'),
               count(DISTINCT ts_code) FILTER (WHERE next_step='recheck'),
               count(DISTINCT ts_code) FILTER (WHERE state='retained' AND next_step IS NULL),
               max(last_seen) FILTER (WHERE next_step IS NOT NULL)
        FROM {source}
    """).fetchone()
    seen[key] = dict(zip(("review", "repair_failed", "recheck_pending", "retained", "last_seen"), row, strict=True))
    return seen[key]


def _difference_counts(db, sources):
    # One query per T, not one per stock. The same sealed response can be
    # referenced again by a recheck. Count it only in its observation window.
    selects = []
    for (path, digest), (compare, corrected) in sources.items():
        source = _verified_file(path, digest)
        selects.append(f"""SELECT ts_code, {compare} AS compared,
                        {corrected} AND (raw_action='update' OR silver_action='update') AS corrected
                        FROM {source}""")
    if not selects:
        return 0, 0
    return db.execute(f"""
        SELECT count(DISTINCT ts_code) FILTER (WHERE compared),
               count(DISTINCT ts_code) FILTER (WHERE corrected)
        FROM ({" UNION ALL ".join(selects)})
    """).fetchone()


def _scope(key):
    if key.startswith("plan:"):
        return {"trade_date": None, "planned_dates": [key[5:]]}
    history._parse_day(key)
    return {"trade_date": key, "planned_dates": []}


def _pending_row(key, entry, counts, receipt):
    scope = _scope(key)
    plans = set(entry.get("missed", {})) | set(scope["planned_dates"])
    plans.update(entry.get("resume", {}).get("plans", {}))
    problems = entry.get("problems", {})
    steps = entry["next_steps"]
    times = [entry["first_seen"], *(p["last_seen"] for p in problems.values())]
    if counts.get("last_seen"):
        times.append(counts["last_seen"])
    if receipt:
        plans.update(receipt["plans"])
        times.append(receipt["recorded_at"])
    return {
        **scope, "planned_dates": sorted(plans), "count": entry["count"],
        "first_seen": entry["first_seen"], "last_processed_at": max(times, key=datetime.fromisoformat),
        "reasons": sorted(set(entry.get("reasons", {})) | set(problems)
                          | ({entry["deferred_reason"]} if "deferred_reason" in entry else set())
                          | ({entry["reason"]} if "reason" in entry else set())),
        "next_steps": steps, **{k: v for k, v in counts.items() if k != "last_seen"},
    }


def _layer(result, layer):
    if layer in result.get("layers", {}):
        return "changed" if result["layers"][layer]["changed"] else "unchanged"
    return result.get("layer_progress", {}).get(layer, "not_started")


def _event(receipt, attempt, confirmed):
    result = receipt["result"]
    return {
        "processing_date": _date_of(attempt).isoformat(), "processed_at": receipt["recorded_at"],
        "file_status": result["file_status"], "latest_status": result["latest"]["status"],
        "raw": _layer(result, "raw"), "silver": _layer(result, "silver"),
        "failed_step": result.get("failed_step") or ("checks" if result["file_status"] == "blocked" else None),
        "manual": receipt["manual"], "confirmed": confirmed, "planned_dates": sorted(receipt["plans"]),
    }


def _changes(root, day, sources, receipt, attempt, published):
    result = receipt["result"]
    prepared = result.get("observation")
    latest = result["latest"]
    observations = receipt["observed_at"]
    compared = prepared and tracking._observed(prepared) in observations
    operation = result["operation_id"]
    changed = (result["file_status"] == "verified" and operation not in published
               and attempt["work"][day]["action"] != "recheck")
    if changed:
        published.add(operation)
    if result.get("differences") and (compared or changed):
        path = root.parent / "history_refresh" / str(UUID(operation)) / day / result["differences"]
        if path.parent.parent != root.parent / "history_refresh" / operation / day:
            raise ValueError("Unexpected difference location")
        key = path, result["difference_sha256"]
        previous = sources.get(key, (False, False))
        sources[key] = (bool(compared or previous[0]), changed or previous[1])
    if latest.get("differences") and tracking._observed(latest) in observations:
        path = root / str(UUID(result["run_id"])) / day / "latest_differences.parquet"
        sources[path, latest["differences"]["sha256"]] = (True, False)


def _groups(entry, counts, step):
    groups = {}
    if not entry:
        return groups
    actions = set(entry["next_steps"])
    if "review" in actions:
        groups["manual_review"] = counts.get("review") or None
    if actions & {"publish", "checks"}:
        groups["repair_failed"] = counts.get("repair_failed") or None
    if (actions & {"calendar", "verify_progress"} or entry.get("problems", {}).keys() & {"interrupted", "prepare"}
            or step in {"prepare", "recheck", "interrupted"}):
        groups["audit_failed"] = counts.get("recheck_pending") or None
    return groups


def _notices(key, entry, counts, step, ref, at):
    scope = _scope(key)
    return {
        kind: {"scope": "target" if scope["trade_date"] else "plan", "date": key.removeprefix("plan:"),
               "kind": kind, "step": step, "state": "open", "count": count,
               "first_seen": entry["first_seen"], "last_processed_at": at, "evidence": ref,
               "reasons": sorted(entry.get("reasons", {})), "next_steps": entry["next_steps"]}
        for kind, count in _groups(entry, counts, step).items()
    }


def _pending_evidence(root, db, key, entry, items):
    receipt = None
    step = entry.get("reason")
    if ref := entry.get("receipt"):
        path = root / str(UUID(ref["run_id"])) / key / "receipt.json"
        receipt = tracking._verify(tracking._read_json(path), ref["run_id"])
        if _sha256(path) != ref["sha256"] or receipt["result"]["day"] != key:
            raise ValueError("Pending revision receipt changed")
        step = receipt["result"].get("failed_step")
    counts = _item_counts(db, root, key, entry.get("items"), items)
    row = _pending_row(key, entry, counts, receipt)
    notices = _notices(key, entry, counts, step, entry.get("receipt"), row["last_processed_at"])
    if receipt:
        for notice in notices.values():
            notice.update(file_status=receipt["result"]["file_status"], latest_status=receipt["result"]["latest"]["status"])
    return row, notices


def _plan_checks(attempt, key, receipt, actual):
    """One confirmed comparison may also cover an earlier missed plan."""
    if receipt["manual"] or not receipt["observed_at"]:
        return []
    plans = receipt["plans"]
    if plans != attempt["work"][key]["plans"]:
        raise ValueError("Revision comparison plans disagree")
    observed = max(receipt["observed_at"], key=datetime.fromisoformat)
    return [
        {"planned_date": plan, "trade_date": key, "interval": interval,
         "observed_at": observed, "receipt": actual}
        for plan, interval in plans.items()
    ]


def _target(root, db, key, work, pending, alerts, items):
    """Fold one stock date, preserving the order of confirmation and recurrence."""
    events, refs, closed, checks = [], [], [], []
    plans, sources, published = set(), {}, set()
    last_counts = {}
    compared = False
    incomplete = False
    for attempt, ref, current, ended_at in work:
        confirmed = ref is not None
        receipt, actual = _receipt(root, attempt, key, ref)
        if not confirmed and datetime.fromisoformat(receipt["recorded_at"]).timestamp() > ended_at:
            # A later revision may have reconstructed the missing receipt. Only
            # its signed recovery summary can introduce that evidence.
            raise ValueError("Receipt was not present when this attempt ended")
        if actual in refs:
            continue
        refs.append(actual)
        if receipt["unverified_evidence"]:
            raise ValueError("Unverified revision evidence")
        if receipt["replay"]:
            continue
        result = receipt["result"]
        event = _event(receipt, attempt, confirmed)
        if not current:
            # An older receipt confirmed now is an index change, not a new comparison.
            if result["file_status"] == "verified":
                published.add(result["operation_id"])
        else:
            events.append(event)
            plans.update(receipt["plans"])
            plans.add(result["planned_date"])
            compared |= bool(receipt["observed_at"])
            _changes(root, key, sources, receipt, attempt, published)
        if not confirmed:
            incomplete = True
            continue
        checks.extend(_plan_checks(attempt, key, receipt, actual))
        last_counts = _item_counts(db, root, key, receipt["items"], items)
        if not receipt["items"] and receipt["retained"]:
            last_counts["retained"] = receipt["retained"]["count"]
        entry = receipt["pending"]
        pending = _pending_row(key, entry, last_counts, receipt) if entry else None
        active = _notices(key, entry, last_counts, event["failed_step"], actual, event["processed_at"])
        for kind, notice in alerts.items():
            if kind in active:
                active[kind]["first_seen"] = notice["first_seen"]
                continue
            if (receipt["manual"] and kind == "manual_review") or (
                not receipt["manual"] and result["file_status"] in ("verified", "unchanged")
                and (kind == "repair_failed" or receipt["observed_at"])
            ):
                closed.append({**notice, "state": "resolved", "count": 0, "evidence": actual,
                               "last_processed_at": event["processed_at"],
                               "file_status": event["file_status"], "latest_status": event["latest_status"],
                               "retained": receipt["retained"] is not None and receipt["manual"]})
            else:
                active[kind] = notice
        alerts = active
    row = None
    if events:
        final = events[-1]
        file = next((e for e in reversed(events) if not e["manual"]), final)
        different, corrected = _difference_counts(db, sources)
        unknown = final["failed_step"] in ("prepare", "verify_progress")
        row = {
            "trade_date": key, "planned_dates": sorted(plans),
            "processing_dates": sorted({e["processing_date"] for e in events}),
            "last_processed_at": final["processed_at"], "history": events,
            "reason": final["failed_step"], "different": different if compared and not unknown else None,
            "corrected": corrected, "failed_step": final["failed_step"],
            **{field: file[field] for field in ("raw", "silver", "file_status", "latest_status")},
            **{field: last_counts.get(field, 0) for field in ("review", "repair_failed", "recheck_pending", "retained")},
        }
        if final["failed_step"] in ("checks", "publish") and not row["repair_failed"]:
            row["repair_failed"] = None
        if incomplete or unknown:
            for field in ("review", "repair_failed", "recheck_pending"):
                row[field] = None
            if not compared or incomplete:
                row["corrected"] = None
        if incomplete:
            row.update(reason="unmerged", failed_step="interrupted")
            alerts["audit_failed"] = {
                "scope": "target", "date": key, "kind": "audit_failed", "step": "interrupted",
                "state": "open", "count": None, "evidence": refs[-1], "last_processed_at": final["processed_at"],
                "first_seen": final["processed_at"], "reasons": ["unmerged"], "next_steps": ["verify_progress"],
            }
        for notice in alerts.values():
            notice.update(file_status=row["file_status"], latest_status=row["latest_status"])
    return row, pending, [*closed, *alerts.values()], refs, checks


def _totals(current):
    return {field: sum(r[field] for r in current)
            if current and all(r.get(field) is not None for r in current) else None for field in COUNTS}


def _empty(day, observed, status):
    return {
        "version": 1, "business_date": day.isoformat(), "observed_at": observed.isoformat(),
        "status": status, "last_attempt": None, "current": [], "pending": [], "notifications": [],
        "totals": _totals([]),
        "evidence": {"runs": [], "attempts": [], "receipts": {}, "confirmed": None, "plan_checks": []},
    }


def _unavailable(section, key):
    section["status"] = "unavailable"
    section["current"].append({**_scope(key), **_totals([]), "reason": "unavailable", "failed_step": "verify_progress"})


def _confirmed(instance, run_id, attempt):
    summary = tracking._output(instance, run_id, OP)
    if summary and (summary["attempt_sha256"] != attempt["sha256"]
                    or summary["previous"] != attempt["previous"]
                    or summary["planned_date"] != attempt["planned_date"]
                    or summary["days"].keys() != attempt["targets"].keys()
                    or summary["processing_date"] != _date_of(attempt).isoformat()):
        raise ValueError("Revision output and scope disagree")
    return summary


def _regular(scope, day):
    if tuple(scope.get("intervals", INTERVALS)) != INTERVALS:
        raise ValueError("Unknown revision intervals")
    return (date.fromisoformat(scope["planned_date"]) == day
            and scope.get("target_date") is None and scope.get("manual_decision") is None)


def _run_scope(instance, record, finished, scope):
    """Prefer the signed attempt. Read the submitted config only before the op or without one."""
    if finished:
        try:
            return scope(record.run_id), None
        except FileNotFoundError:
            if record.status == "SUCCESS":
                raise
    run = instance.get_run_by_id(record.run_id)
    if not run or (finished and run.tags.get(tracking.STARTED) and not _inherited_only(instance, run)):
        raise ValueError("Missing revision scope")
    return None, run.run_config["ops"][OP]["config"]


def _retried_plan(summary, scope):
    # A registered plan can return an empty success. Only count registration
    # or confirmed work bound to this plan, not an unrelated recovery.
    plan = summary["planned_date"]
    if scope(summary["run_id"])["registration"].get("through") == plan:
        return True
    for batch in [summary, *summary["recovered"]]:
        work = scope(batch["run_id"])["work"]
        for target, result in batch["days"].items():
            if (work[target]["plans"].get(plan) in INTERVALS and not result["replay"]
                    and not result["failed_step"] and result["file_status"] in ("verified", "unchanged")):
                return True
    return False


def _read_window(instance, root, day, previous_day, observed, section):
    base, records = _runs(instance, previous_day, day, observed)
    attempts, unfinished, work = {}, {}, defaultdict(list)
    previous = None
    evidence = section["evidence"]
    regular_status = None
    running = False
    interrupted_regular = set()
    upper = _midnight(day + timedelta(days=1))

    def scope(run_id):
        if run_id not in attempts:
            attempts[run_id] = _attempt(root, run_id)
        return attempts[run_id]

    # A Friday operation finishing on Saturday belongs to Friday. Its
    # confirmation is the opening balance for Monday, even if no job ran since.
    relevant = []
    for record in records:
        if (record.start_time and record.start_time < _midnight(previous_day + timedelta(days=1))
                and record.end_time and record.end_time <= observed.timestamp()):
            try:
                if _date_of(scope(record.run_id)) <= previous_day:
                    base = record
                    continue
            except FileNotFoundError:
                if record.status == "SUCCESS":
                    raise
                continue
        relevant.append(record)
    if base:
        attempt = scope(base.run_id)
        previous = _confirmed(instance, base.run_id, attempt)
        if not previous:
            if base.status == "SUCCESS":
                raise ValueError("Missing confirmed output")
            link = tracking._reference(attempt)
            while link:
                run_id = link["run_id"]
                candidate = scope(run_id)
                if run_id in unfinished or tracking._reference(candidate) != link or candidate["previous"] != attempt["previous"]:
                    raise ValueError("Broken unmerged reference")
                unfinished[run_id] = candidate, base.end_time
                link = candidate["unmerged"]
            unfinished = dict(reversed(unfinished.items()))
            if prior := attempt["previous"]:
                previous = _confirmed(instance, prior["run_id"], scope(prior["run_id"]))
                if not previous or tracking._reference(previous) != prior:
                    raise ValueError("Missing base version")
    confirmed = previous
    # No previous daily report is required for a verified base index.
    if previous:
        evidence["confirmed"] = tracking._reference(previous)
    errors, successors = [], {}
    for record in relevant:
        rid = record.run_id
        terminal = record.status in _TERMINAL and record.end_time is not None and record.end_time <= observed.timestamp()
        started = record.start_time
        # Only the submission belongs to B. Do not read tomorrow's receipts or
        # acknowledge the terminal run in B's refresh cursor.
        later = (started is not None and (started >= upper or started > observed.timestamp())) or (
            started is None and terminal and record.end_time >= upper
        )
        try:
            attempt, config = _run_scope(instance, record, terminal and not later, scope)
            submitted = attempt or config
            routine = _regular(submitted, day)
            plan = submitted["planned_date"]
            processed = _date_of(attempt) if attempt else (
                _processing_day(started or record.end_time) if started or terminal else day
            )
        except READ_ERRORS:
            # Still fold the verified opening balance and preceding attempts.
            section["status"] = "unavailable"
            break
        if later or processed > day:
            running |= routine
            continue
        if processed <= previous_day or (not started and not terminal and plan != day.isoformat()):
            continue
        finished = record.end_time if terminal else None
        last = {"run_id": rid, "processing_date": processed.isoformat(), "planned_date": plan,
                "status": "STARTED" if not terminal and record.end_time else record.status, "failed_step": None,
                "at": datetime.fromtimestamp(finished or record.start_time or observed.timestamp(), UTC).isoformat()}
        evidence["attempts"].append(last)
        section["last_attempt"] = last
        if not terminal:
            running |= routine
            continue
        evidence["runs"].append(rid)
        try:
            summary = _confirmed(instance, rid, attempt) if attempt else None
        except READ_ERRORS:
            section["status"] = "unavailable"
            break
        if not summary:
            if record.status == "SUCCESS":
                section["status"] = "unavailable"
                break
            last["failed_step"] = "interrupted"
            if routine:
                regular_status = "incomplete"
                interrupted_regular.add(rid)
            if attempt:
                unfinished[rid] = attempt, record.end_time
            else:
                errors.append(last)
            continue
        source = (summary["previous"] or {}).get("run_id")
        if source in successors:
            raise ValueError("Conflicting revision versions")
        successors[source] = summary
        for details in summary["days"].values():
            if details.get("failed_step") or details["file_status"] == "blocked":
                last["failed_step"] = details["failed_step"] or "checks"
        if attempt["calendar_error"]:
            last["failed_step"] = "calendar"
        if routine:
            if record.status != "SUCCESS" or last["failed_step"]:
                regular_status = "incomplete"
            elif regular_status != "incomplete" or _retried_plan(summary, scope):
                regular_status = "complete"
                errors = [e for e in errors if e["run_id"] not in interrupted_regular]

    # Attempt chronology and confirmed history differ, for example when two
    # terminal records share the same timestamp. Only the signed links order versions.
    while successors:
        summary = successors.pop(confirmed["run_id"] if confirmed else None, None)
        if not summary or summary["previous"] != (tracking._reference(confirmed) if confirmed else None):
            raise ValueError("Revision chain interrupted")
        attempt = scope(summary["run_id"])
        link = attempt["unmerged"]
        for batch in reversed(summary["recovered"]):
            original = scope(batch["run_id"])
            if (tracking._reference(original) != link or original["previous"] != summary["previous"]
                    or not batch["days"].keys() <= original["targets"].keys()):
                raise ValueError("Unverified recovery chain")
            link = original["unmerged"]
        if link:
            raise ValueError("Missing recovered version")
        for batch in [*summary["recovered"], summary]:
            original = scope(batch["run_id"])
            unfinished.pop(batch["run_id"], None)
            for key, details in batch["days"].items():
                work[key].append((original, details["receipt"], _date_of(original) > previous_day, None))
        confirmed = summary
    evidence["confirmed"] = tracking._reference(confirmed) if confirmed else None
    if section["status"] != "unavailable":
        if running:
            section["status"] = "running"
        elif any(_regular(attempt, day) for attempt, _ in unfinished.values()):
            section["status"] = "incomplete"
        elif regular_status:
            section["status"] = regular_status
    for attempt, ended_at in unfinished.values():
        for key in attempt["targets"]:
            work[key].append((attempt, None, _date_of(attempt) > previous_day, ended_at))
    return previous, confirmed, work, errors


def _collect_rows(section, root, db, previous, confirmed, work, cached):
    start = previous["pending"] if previous else {}
    end = confirmed["pending"] if confirmed else {}
    refs = section["evidence"]["receipts"]
    for key in sorted(start.keys() | end.keys() | work.keys(), reverse=True):
        entry = end.get(key)
        old = start.get(key)
        pending, alerts, items = None, {}, {}
        checks = []
        try:
            if old:
                if key in cached:
                    pending, alerts = cached[key]
                else:
                    pending, alerts = _pending_evidence(root, db, key, old, items)
            if key in work:
                row, pending, notices, receipts, checks = _target(root, db, key, work[key], pending, alerts, items)
                refs[key] = receipts
                if row:
                    section["current"].append(row)
                section["notifications"].extend(notices)
            elif entry:
                if old != entry:
                    pending, alerts = _pending_evidence(root, db, key, entry, items)
                for notice in alerts.values():
                    if not notice["evidence"]:
                        notice["evidence"] = tracking._reference(confirmed)
                section["notifications"].extend(alerts.values())
                if key.startswith("plan:") and old != entry:
                    section["current"].append({**_scope(key), **_totals([]), "failed_step": "calendar",
                                               "reason": "calendar"})
            elif key.startswith("plan:") and confirmed:
                section["notifications"].extend(
                    {**notice, "state": "resolved", "count": 0, "evidence": tracking._reference(confirmed)}
                    for notice in alerts.values()
                )
                pending = None
            if entry and (not pending or pending["count"] != entry["count"]):
                pending, _ = _pending_evidence(root, db, key, entry, items)
            section["evidence"]["plan_checks"].extend(checks)
        except READ_ERRORS:
            _unavailable(section, key)
            section["notifications"].extend(
                {**notice, "state": "unverified"} for notice in alerts.values()
            )
            if entry or (old and not pending):
                pending = _pending_row(key, entry or old, {}, None)
        if pending:
            section["pending"].append(pending)


def _cached_pending(instance, day, previous):
    if not previous or not previous["pending"]:
        return {}
    report = read_summary(instance, day)
    section = (report or {}).get("adj_factor_revision")
    if not section or section["status"] == "unavailable" or section["evidence"]["confirmed"] != tracking._reference(previous):
        return {}
    cache = {}
    for entry in section["pending"]:
        key = entry["trade_date"] or "plan:" + entry["planned_dates"][0]
        cache[key] = entry, {}
    for notice in section["notifications"]:
        key = ("plan:" if notice["scope"] == "plan" else "") + notice["date"]
        if key in cache and notice["state"] == "open":
            cache[key][1][notice["kind"]] = notice
    return cache


def _missing_plan(instance, day, observed, prior):
    plan = day.isoformat()
    if prior is None:
        try:
            prior = (read_summary(instance, day) or {}).get("adj_factor_revision")
        except READ_ERRORS:
            # The old report is used only to retain the original observation time.
            prior = None
    if prior and prior.get("status") == "not_run" and prior.get("business_date") == plan:
        for event in prior["notifications"]:
            if (event["scope"], event["date"], event["step"], event["state"]) == ("plan", plan, "not_run", "open"):
                return {"planned_date": plan, "failed_step": "not_run", "at": event["last_processed_at"],
                        "first_seen": event["first_seen"]}
    return {"planned_date": plan, "failed_step": "not_run", "at": observed.isoformat()}


def revision_report(instance, lake, day, calendar, observed_at, *, prior=None):
    status = "not_enabled"
    if day >= SCHEDULE_START.date():
        due_at = datetime.combine(day, SCHEDULE_START.timetz())
        status = "not_due" if observed_at < due_at else "not_run"
    section = _empty(day, observed_at, status)
    root = lake.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "adj_factor" / "revision_audit"
    previous_day = max((d for d, opened in calendar.items() if opened and d < day), default=None)
    try:
        if not calendar.get(day) or not previous_day or any(
            calendar.get(day - timedelta(days=i)) is None for i in range(1, (day - previous_day).days)
        ):
            raise CalendarGap(day.isoformat())
        previous, confirmed, work, errors = _read_window(instance, root, day, previous_day, observed_at, section)
        if work or (confirmed and confirmed["pending"]) or (previous and previous["pending"]):
            cached = _cached_pending(instance, previous_day, previous)
            with history._connect(root) as db:
                _collect_rows(section, root, db, previous, confirmed, work, cached)
        if section["status"] == "not_run":
            errors.append(_missing_plan(instance, day, observed_at, prior))
        for error in errors:
            plan = error["planned_date"] or day.isoformat()
            step = error["failed_step"]
            section["current"].append({**_scope("plan:" + plan), **_totals([]), "failed_step": step, "reason": step})
            section["notifications"].append({
                "scope": "plan", "date": plan, "step": step, "kind": "audit_failed", "state": "open",
                "count": None, "first_seen": error.get("first_seen", error["at"]), "last_processed_at": error["at"],
                "next_steps": ["verify_progress"], "reasons": [step], "evidence": {"run_id": error.get("run_id")},
            })
        if section["status"] != "unavailable":
            section["totals"] = _totals(section["current"])
    except READ_ERRORS:
        section["status"] = "unavailable"
    if section["status"] == "unavailable" and not section["evidence"]["confirmed"]:
        # If the chain itself is broken, a missing pending list is not a resolution.
        if not prior:
            try:
                for saved_day in (day, previous_day):
                    if saved_day:
                        prior = (read_summary(instance, saved_day) or {}).get("adj_factor_revision")
                        if prior:
                            break
            except READ_ERRORS:
                return section
        if prior:
            section["pending"] = prior["pending"]
            section["evidence"]["confirmed"] = prior["evidence"]["confirmed"]
    return section
