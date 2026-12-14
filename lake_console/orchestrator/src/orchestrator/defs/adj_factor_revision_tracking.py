"""Cross-day evidence for stock adjustment factor revisions (LLD §30.7).

A receipt belongs to the observing DG run. The mutable publication checkpoints
belong to the original operation. Only a verified DG output advances the index.
"""

import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from uuid import UUID, uuid5

import dagster as dg
import pandas as pd

from orchestrator.defs.adj_factor_revision import RevisionCalendarError
from orchestrator.defs.adj_factor_revision_decisions import (
    apply_retention,
    decide,
    historical_items,
    historical_path,
)
from orchestrator.defs.adj_factor_revision_planning import (
    ACCEPTED_RETENTIONS,
    OLDER_REVIEW_MONTH,
    accepted_history,
    plan_older_review,
    plan_revision,
    with_missed,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.io.adj_factor_silver_publication import (
    _check_path,
    _checkpoint,
    _sha256,
)
from orchestrator.defs.paths import silver_stock_lifecycle_path

STARTED = "goldenshare/adj_factor_revision_started"
_TERMINAL = [dg.DagsterRunStatus.SUCCESS, dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED]
_COMPLETE = ("same", "different", "missing")


def _digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _signed(data):
    return {**data, "sha256": _digest(data)}


def _verify(data, run_id):
    if data["run_id"] != run_id or data["sha256"] != _digest({k: v for k, v in data.items() if k != "sha256"}):
        raise ValueError(f"Revision evidence changed: {run_id}")
    return data


def _read_json(path):
    _check_path(path)
    return history._json(path)


def save_progress(path, result):
    _checkpoint(path, _signed(result))


def read_progress(path, original):
    data = _read_json(path)
    if "attempt_run_id" in data:
        _verify(data, original)
        del data["sha256"]
    return data


def revision_binding(original, planned, day, interval):
    return {"run_id": original, "planned_date": planned, "day": day,
            "interval": interval, "operation_id": str(uuid5(UUID(original), day))}


def read_preparation(run, lake, binding):
    day = binding["day"]
    plan, seal = history.read_sealed_plan(run, lake)
    if plan["days"] != [day] or any(plan["revision"][k] != v for k, v in binding.items()):
        raise ValueError("Sealed revision differs from the original plan")
    record = history._sealed_day(run, day, seal["days"][day])
    history._verify_prepared_artifacts(run, record, include_candidates=False)
    details = {"counts": record.get("counts"), "observation": record.get("observation"),
               "difference_sha256": record.get("differences", {}).get("sha256")}
    if "attempt" in record:
        details["differences"] = f"{record['attempt']}/differences.parquet"
    return record, details


def read_publications(lake, run, record):
    day = record["day"]
    states = {}
    for layer, target in history._targets(lake, day).items():
        state = _read_json(run / day / f"{layer}-publication.json")
        prepared = record["layers"][layer]
        if (state["phase"] != "verified" or state["candidate"] != prepared["candidate"]
                or state["changed"] != bool(prepared["candidate"]) or state["checks"] != prepared["checks"]):
            raise ValueError(f"Unverified publication: {day} {layer}")
        history._assert_identity(target, state["target"])
        states[layer] = state
    return states


def layer_progress(lake, run, record):
    """Read the existing publication checkpoints without finishing or replacing a layer."""
    day = record["day"]
    folder = history._attempt_path(run, record) if "attempt" in record else run / day
    progress = {}
    for layer, target in history._targets(lake, day).items():
        candidate = folder / f"{layer}.parquet"
        _, state = history._publish_state(run, day, layer, target, record["inputs"][layer],
                                          candidate, record["layers"][layer]["candidate"])
        if not state:
            progress[layer] = "not_started"
        elif state["phase"] == "prepared" and not candidate.exists():
            progress[layer] = "replaced"
        else:
            progress[layer] = state["phase"]
    return progress


def _rows(db, path, digest):
    _check_path(path)
    if _sha256(path) != digest:
        raise ValueError(f"Revision details changed: {path.name}")
    result = db.execute(f"SELECT * FROM {read_parquet(path, hive_partitioning=False)}")
    keys = [column[0] for column in result.description]
    return [dict(zip(keys, row, strict=True)) for row in result.fetchall()]


def _save_items(db, directory, records):
    path = directory / "items.parquet"
    _check_path(path)
    if path.exists():
        digest = _sha256(path)
        if _rows(db, path, digest) != records:
            raise ValueError("Conflicting interrupted revision items")
        return {"run_id": directory.parent.name, "sha256": digest}
    # Explicit types keep all-null columns stable across different kinds of failures.
    types = dict.fromkeys(records[0], "string")
    types.update(old_raw_value="Float64", old_silver_value="Float64", source_value="Float64",
                 full_day_suspension_record="boolean")
    frame = pd.DataFrame(records).astype(types)
    db.register("revision_items", frame)
    temporary = directory / "items.parquet.tmp"
    _check_path(temporary)
    history._copy_query(db, "SELECT * FROM revision_items", temporary)
    digest = _sha256(temporary)
    if _rows(db, temporary, digest) != records:
        raise ValueError("Revision item readback failed")
    os.replace(temporary, path)
    return {"run_id": directory.parent.name, "sha256": digest}


def _observed(outcome):
    return outcome["pages"][-1]["received_at"]


def _compare_items(previous, result, comparisons, run_id, replaces):
    """Apply only complete observations; a missing code in an incomplete response proves nothing."""
    day = result["day"]
    active = {(r["ts_code"], r["reason"]): r for r in previous if r["state"] == "open"}
    closed = []
    original = {r["issue_id"] for r in active.values()}
    # Restoring the same sealed operation advances its publication status.
    # Its old response must never reopen a key closed by a later comparison.
    for key, item in active.items():
        if result.get("failed_step") == "review" or (
            replaces and item["operation_id"] == replaces["operation_id"] and item["next_step"] == "publish"
        ):
            # The superseded candidate is no longer an action. Only a fresh
            # comparison below can make this key eligible for another write.
            step = "prepare" if result.get("failed_step") == "prepare" else "review"
            active[key] = {**item, "next_step": step}
            if replaces and item["operation_id"] == replaces["operation_id"]:
                progress = replaces["layer_progress"]
                active[key].update(raw_status=progress["raw"], silver_status=progress["silver"])
            continue
        if item["operation_id"] == result["operation_id"] and result.get("layer_progress"):
            progress = result["layer_progress"]
            step = item["next_step"]
            if step == "publish" and result["file_status"] == "verified":
                step = "recheck"
            active[key] = {**item, "raw_status": progress["raw"], "silver_status": progress["silver"],
                           "next_step": step}

    def resolve(key, at):
        closed.append({**active.pop(key), "state": "resolved", "next_step": None,
                       "last_seen": at, "resolved_by": run_id})

    for phase, observed, differences, covered in comparisons:
        current = {(r["ts_code"], r["revision_reason"]): r for r in differences}
        different = {key[0] for key in current}
        for key, item in list(active.items()):
            code, reason = key
            # A newer source value after publication is a separate occurrence.
            rechecked = phase == "latest" and reason == "value" and item["next_step"] == "recheck"
            if rechecked and code not in covered and observed >= item["last_seen"]:
                # This response is complete, but has no value for this key. The
                # same sealed recheck cannot supply another observation.
                active[key] = {**item, "next_step": "review", "last_seen": observed}
                continue
            if observed >= item["last_seen"] and code in covered and (
                rechecked or code not in different or reason == "source_missing"
            ):
                resolve(key, observed)

        for key, row in current.items():
            code, reason = key
            old = active.get(key)
            if old and observed < old["last_seen"]:
                continue
            if reason != "value":
                step = "review"
            elif phase == "latest":
                step = "prepare"
            elif result["file_status"] == "verified":
                step = "recheck"
            else:
                step = "publish" if result["file_status"] == "incomplete" else "review"
            active[key] = {
                "planned_date": old["planned_date"] if old else result["planned_date"],
                "decision": None, "suspension_events": row.get("suspension_events"),
                "issue_id": old["issue_id"] if old else _digest([day, code, reason, run_id, phase]),
                "first_receipt": old["first_receipt"] if old else run_id,
                "first_seen": old["first_seen"] if old else observed, "last_seen": observed,
                "day": day, "ts_code": code, "reason": reason, "state": "open",
                "next_step": step, "resolved_by": None, "operation_id": result["operation_id"],
                "old_raw_value": row["old_raw_value"], "old_silver_value": row["old_silver_value"],
                "source_value": row["source_value"], "raw_action": row["raw_action"],
                "silver_action": row["silver_action"], "list_status": row["list_status"],
                "raw_status": result.get("layer_progress", {}).get("raw"),
                "silver_status": result.get("layer_progress", {}).get("silver"),
                "list_date": str(row["list_date"]) if row["list_date"] else None,
                "delist_date": str(row["delist_date"]) if row["delist_date"] else None,
                "full_day_suspension_record": row.get("full_day_suspension_record"),
            }

    opened = list(active.values())
    counts = {
        "new": len({r["ts_code"] for r in opened if r["issue_id"] not in original}),
        "continued": len({r["ts_code"] for r in opened if r["issue_id"] in original}),
        "resolved": len({r["ts_code"] for r in closed}), "retained": 0,
    }
    return opened, closed, counts


def _daily_problem(result, previous, now):
    status = result["file_status"]
    if status in ("verified", "unchanged"):
        return {}
    step = result.get("failed_step", "checks")
    # Do not erase a previous failure further along if this attempt stopped earlier.
    problems = dict(previous)
    if result.get("observation"):
        problems.pop("prepare", None)
    if step == "publish":
        problems.pop("checks", None)
    problems[step] = {"first_seen": previous.get(step, {}).get("first_seen", now),
                      "last_seen": now, "reason": result["reason"], "next_step": step}
    if step == "review":
        problems.pop("prepare", None)
        problems[step]["original"] = previous.get(step, {}).get("original", result["run_id"])
    return problems


def _retention_ref(ref, decisions):
    if not decisions:
        return None
    waiting = sum(row["next_step"] == "review" for row in decisions)
    return {**ref, "count": len(decisions) - waiting, "unverified": waiting}


def _index(opened, problems, ref):
    if not opened and not problems:
        return None
    seen = [row["first_seen"] for row in opened] + [p["first_seen"] for p in problems.values()]
    return {
        "count": None if problems else len({row["ts_code"] for row in opened}),
        "first_seen": min(seen), "problems": problems,
        "reasons": dict(Counter(row["reason"] for row in opened)),
        "next_steps": sorted({row["next_step"] for row in opened} | {p["next_step"] for p in problems.values()}),
        "items": ref if opened else None,
    }


def _last_runs(instance, job_name):
    def latest(tags, limit=1):
        return instance.get_run_records(
            filters=dg.RunsFilter(job_name=job_name, statuses=_TERMINAL, tags=tags),
            order_by="end_time", ascending=False, limit=limit,
        )

    latest_attempt = latest({})
    if not latest_attempt:
        return None, None
    last = latest_attempt[0].dagster_run
    attempt = {"run_id": last.run_id, "status": last.status.value}
    # The normal query is a single tagged run. A rerun can inherit the tag
    # before its op enters; only skip a proven pre-op cancellation.
    skipped = 0
    while records := latest({STARTED: "1"}, skipped + 1):
        if len(records) <= skipped:
            break
        run = records[skipped].dagster_run
        if not run.parent_run_id:
            return attempt, run
        parent = instance.get_run_by_id(run.parent_run_id)
        if not parent or parent.job_name != job_name or parent.tags.get(STARTED) != "1":
            return attempt, run
        started = instance.get_records_for_run(
            run.run_id, of_type=dg.DagsterEventType.STEP_START, limit=1,
        ).records
        if started:
            return attempt, run
        skipped += 1
    return attempt, None


def _output(instance, run_id, op_name):
    events = instance.get_records_for_run(
        run_id, of_type={dg.DagsterEventType.STEP_OUTPUT, dg.DagsterEventType.STEP_FAILURE},
        limit=1, ascending=False,
    ).records
    if not events:
        return None
    event = events[0].event_log_entry.dagster_event
    if event.step_key != op_name:
        raise ValueError("Unexpected operation in revision run")
    data = (event.step_output_data if event.event_type == dg.DagsterEventType.STEP_OUTPUT
            else event.step_failure_data.user_failure_data)
    entry = data.metadata.get("revision_summary") if data else None
    if entry is None:
        return None
    summary = _verify(entry.value, run_id)
    if summary["schema_version"] != 1:
        raise ValueError("Unknown revision summary version")
    return summary


def _reference(data):
    return {"run_id": data["run_id"], "sha256": data["sha256"]}


def merge_older_receipt(older, attempt, directory, day, *, expected=None):
    """Use the same checks for the original read-back and interrupted DG runs."""
    path = directory / "receipt.json"
    identity = history._identity(path)
    saved = _verify(_read_json(path), attempt["run_id"])
    if expected is not None and saved != expected:
        raise ValueError("Historical comparison receipt changed")
    if (saved["day"], saved["planned_date"], saved["attempt_sha256"]) != (
        day, attempt["planned_date"], attempt["sha256"],
    ):
        raise ValueError("Historical comparison belongs to a different revision scope")
    ref = {"run_id": attempt["run_id"], "sha256": _sha256(path), "identity": identity,
           "requests": saved["requests"], "elapsed_seconds": saved["elapsed_seconds"]}
    if "differences" in saved:
        history._assert_artifact(directory / "differences.parquet", saved["differences"])
        ref["detail_identity"] = saved["differences"]["identity"]
    history._assert_identity(path, identity)
    if saved["status"] == "compared":
        ref["counts"] = saved["counts"]
        ref["presence"] = {key: len(values) for key, values in saved["presence"].items()}
        older["days"][day] = ref
        older["incomplete"].pop(day, None)
    elif saved["status"] == "incomplete":
        older["incomplete"][day] = {**ref, "failed_step": saved["failed_step"], "reason": saved["reason"]}
    else:
        raise ValueError("Unknown historical comparison result")


def _check_older_references(root, older):
    # A timestamp change alone does not invalidate the signed receipt digest.
    for section in ("days", "incomplete"):
        results = older.get(section, {})
        for day, ref in list(results.items()):
            try:
                history._parse_day(day)
                directory = root / str(UUID(ref["run_id"])) / "older_review" / day
                receipt = directory / "receipt.json"
                if history._identity(receipt) != ref["identity"]:
                    current = history._fingerprint(receipt)
                    if current["sha256"] != ref["sha256"]:
                        raise ValueError("Confirmed historical receipt changed")
                    ref["identity"] = current["identity"]
                if "detail_identity" in ref:
                    history._assert_identity(directory / "differences.parquet", ref["detail_identity"])
            except (ValueError, FileNotFoundError, KeyError):
                older.setdefault("unverified", {})[day] = {**ref, "reason": "confirmed_evidence_changed"}
                del results[day]


class RevisionRequestLimit(RuntimeError):
    """LLD §30.10 limits a scheduled run to six Tushare requests, including rechecks."""


class RevisionTracking:
    """Single writer in the revision job, using that job's own DG output as the confirmed version."""

    def __init__(self, context, lake, staging, original, planned):
        self.instance = context.instance
        self.lake = lake
        self.run_id = context.run_id
        self.job_name = context.job_name
        self.scheduled = context.run.tags.get("dagster/schedule_name") == "raw_adj_factor_revision_audit_schedule"
        self.requests_remaining = 6 if self.scheduled else None
        self.op_name = context.op.name
        self.root = staging / "adj_factor" / "revision_audit"
        self.original = original
        self.planned = planned
        self.started = datetime.now(history.SHANGHAI)
        self.directory = self.root / self.run_id
        self.days = {}
        self.pending = {}
        self.coverage = {}
        self.handoff = None
        self.first_planned_date = None
        self.registered_through = None
        self.retained = {}
        self.last_days = {}
        self.recovered = []
        self.previous = None
        self.older_review = None
        self.unmerged = None
        self.sources = []

    def check_cancel(self):
        status = self.instance.get_run_by_id(self.run_id).status
        if status in (dg.DagsterRunStatus.CANCELING, dg.DagsterRunStatus.CANCELED):
            raise dg.DagsterExecutionInterruptedError()

    def verify_pending(self, day):
        old = self.pending.get(day, {})
        if receipt := old.get("receipt"):
            path = self.root / str(UUID(receipt["run_id"])) / day / "receipt.json"
            _check_path(path)
            if _sha256(path) != receipt["sha256"]:
                raise ValueError("Pending revision receipt changed")
        if ref := old.get("items"):
            self._items_path(day, ref)
        decision = self.retained.get(day)
        if decision and "operation_id" in decision:
            historical_path(self.root.parent / "history_refresh", decision)
        if decision and "run_id" in decision and not ref:
            self._items_path(day, decision)

    def verify_coverage(self, planned, day, interval, ref):
        run_id = str(UUID(ref["run_id"]))
        path = self.root / run_id / day / "receipt.json"
        receipt = _verify(_read_json(path), run_id)
        result = receipt["result"]
        if (_sha256(path) != ref["sha256"] or ref["interval"] != interval
                or (result["planned_date"], result["day"], result["interval"]) != (planned, day, interval)
                or receipt["replay"] or receipt["unverified_evidence"]):
            raise ValueError("Unconfirmed advance revision coverage")
        if receipt["items"]:
            self._items_path(day, receipt["items"])
        return receipt

    def resume_original(self, day):
        attempt = self._attempt(self.original)
        task = attempt["work"][day]
        if task["planned_date"] != self.planned:
            raise ValueError("Recovery plan date differs from the original")
        original = task["original"]
        seen = set()
        while True:
            path = self.root / original / day / "result.json"
            if not path.exists():
                return original
            link = read_progress(path, original).get("successor")
            if not link:
                return original
            successor = self._attempt(link["run_id"])["work"][day]
            old = revision_binding(original, self.planned, day, task["interval"])
            if (original in seen or successor["original"] != link["original"]
                    or any(successor["replaces"][k] != v for k, v in old.items())):
                raise ValueError("Invalid revision successor")
            seen.add(original)
            original = successor["original"]

    def _link_replacement(self, attempt, day):
        task = attempt["work"][day]
        prior = task["replaces"]
        old = prior["run_id"]
        binding = revision_binding(old, prior["planned_date"], day, prior["interval"])
        path = self.root / old / day / "result.json"
        result = read_progress(path, old) if path.exists() else {
            **binding, "attempt_run_id": attempt["run_id"], "file_status": "incomplete",
            "latest": {"status": "not_requested"},
        }
        link = {"run_id": attempt["run_id"], "original": task["original"]}
        if (any(result[k] != value for k, value in binding.items())
                or result.get("successor", link) != link or result["file_status"] != "incomplete"):
            raise ValueError("Conflicting revision replacement")
        scope = self.root / task["original"] / "scope.json"
        if not scope.exists():
            old_scope = _read_json(self.root / old / "scope.json")
            if old_scope["planned_date"] != task["planned_date"] or old_scope["targets"].get(day) != task["interval"]:
                raise ValueError("Conflicting original revision dates")
            scope.parent.mkdir(exist_ok=True)
            _checkpoint(scope, {"planned_date": task["planned_date"], "targets": {day: task["interval"]}})
        if "successor" not in result:
            save_progress(path, {**result, "successor": link})

    def replace_operation(self, day, evidence):
        # Persist the forward and backward references before any new source request.
        original = str(uuid5(UUID(self.run_id), f"lifecycle/{day}"))
        task = self.attempt["work"][day]
        task.update(original=original, action="prepare", difference_sha256=None, replaces=evidence)
        self.attempt["operations"][day] = str(uuid5(UUID(original), day))
        path = self.directory / "attempt.json"
        data = {k: v for k, v in self.attempt.items() if k != "sha256"}
        _checkpoint(path, _signed(data))
        self.attempt["sha256"] = _sha256(path)
        self._link_replacement(self.attempt, day)
        return revision_binding(original, task["planned_date"], day, task["interval"])

    def replacement_evidence(self, day, task):
        if "retry_replacement" not in task:
            return task.get("replaces")
        prior = self._attempt(task["retry_replacement"])["work"][day]
        if any(prior[k] != task[k] for k in ("original", "planned_date", "interval")):
            raise ValueError("Replacement retry differs from the confirmed operation")
        return prior["replaces"]

    def _attempt(self, run_id):
        if str(UUID(run_id)) != run_id:
            raise ValueError("Invalid tracked run ID")
        path = self.root / run_id / "attempt.json"
        data = _verify(_read_json(path), run_id)
        return {**data, "sha256": _sha256(path)}

    def load_previous(self):
        self.latest, run = _last_runs(self.instance, self.job_name)
        self.latest_started = run.run_id if run else None
        if not run:
            return
        attempt = self._attempt(run.run_id)
        config = run.run_config["ops"][self.op_name]["config"]
        submitted = config.get("manual_decision")
        if (attempt["planned_date"] != config["planned_date"]
                or attempt["manual_decision"] != (submitted and {k: v for k, v in submitted.items() if v is not None})
                or attempt["target_date"] != config.get("target_date")
                or attempt["first_planned_date"] != config.get("first_planned_date")
                or attempt["difference_sha256"] != config.get("difference_sha256")
                or attempt["original"] != (config.get("resume_run_id") or run.run_id)):
            raise ValueError("Revision attempt does not match run configuration")
        summary = _output(self.instance, run.run_id, self.op_name)
        incomplete = []
        if summary is None:
            if run.status == dg.DagsterRunStatus.SUCCESS:
                raise ValueError("Confirmed revision output unavailable")
            self.unmerged = _reference(attempt)
            base = attempt["previous"]
            seen = set()
            while True:
                if attempt["run_id"] in seen or attempt["previous"] != base:
                    raise ValueError("Conflicting revision history")
                seen.add(attempt["run_id"])
                incomplete.append(attempt)
                link = attempt["unmerged"]
                if not link:
                    break
                attempt = self._attempt(link["run_id"])
                if _reference(attempt) != link:
                    raise ValueError("Unconfirmed revision reference changed")
            if base:
                summary = _output(self.instance, base["run_id"], self.op_name)
                if not summary or _reference(summary) != base:
                    raise ValueError("Previous revision summary unavailable")
        elif (summary["attempt_sha256"] != attempt["sha256"] or summary["previous"] != attempt["previous"]
              or summary["planned_date"] != attempt["planned_date"] or summary["days"].keys() != attempt["targets"].keys()):
            raise ValueError("Revision attempt and summary disagree")
        if summary:
            self.previous = _reference(summary)
            self.older_review = summary.get("older_review")
            if self.older_review:
                _check_older_references(self.root, self.older_review)
            self.pending = dict(summary["pending"])
            self.coverage = dict(summary["coverage"])
            self.handoff = summary["handoff"]
            self.first_planned_date = summary["first_planned_date"]
            self.registered_through = summary["registered_through"]
            self.retained = dict(summary["retained"])
            self.last_days = summary["days"]
        for prior in reversed(incomplete):
            self._recover(prior)
        if older := self.older_review:
            older["remaining"] = [day for day in older["dates"] if day not in older["days"]]

    def begin(self, targets, config, original, calendar_error=None):
        work, registration = {}, {}
        if not calendar_error:
            try:
                work, registration = plan_revision(self, config, targets, original)
            except RevisionCalendarError as error:
                calendar_error = str(error)
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / "attempt.json"
        if path.exists():
            raise ValueError("Revision attempt already recorded")
        self.attempt = {
            "manual_decision": config.manual_decision.model_dump(exclude_none=True) if config.manual_decision else None,
            "run_id": self.run_id, "original": self.original, "planned_date": self.planned,
            "started_at": self.started.isoformat(), "previous": self.previous, "unmerged": self.unmerged,
            "handoff_complete": bool(self.handoff), "first_planned_date": config.first_planned_date,
            "targets": {t: w["interval"] for t, w in work.items()}, "target_date": config.target_date,
            "difference_sha256": config.difference_sha256, "work": work, "registration": registration,
            "operations": {t: str(uuid5(UUID(w["original"]), t)) for t, w in work.items()},
            "calendar_error": calendar_error,
        }
        older = plan_older_review(self, work, registration)
        if older is not None:
            self.attempt["older_review"] = older
        _checkpoint(path, _signed(self.attempt))
        self.attempt["sha256"] = _sha256(path)
        self._older_scope(self.attempt)
        self.instance.add_run_tags(self.run_id, {STARTED: "1"})
        self._calendar(self.attempt)
        return work

    def _calendar(self, attempt):
        key = "plan:" + attempt["planned_date"]
        if attempt["calendar_error"]:
            first = self.pending.get(key, {}).get("first_seen", attempt["started_at"])
            self.pending[key] = {"first_seen": first, "count": None, "reason": "calendar",
                                 "next_steps": ["calendar"], "run_id": attempt["run_id"]}
        elif not attempt["target_date"]:
            self.pending.pop(key, None)
        registration = attempt["registration"]
        if not registration:
            return
        if "handoff" in registration:
            if attempt["run_id"] != self.run_id:
                evidence, retained = accepted_history(self.lake, self.root.parent.parent)
                if (registration["handoff"], registration["retained"]) != (evidence, retained):
                    raise ValueError("Interrupted revision handoff changed")
            self.handoff = registration["handoff"]
            self.first_planned_date = registration["first"]
            # A pre-handoff comparison already reconciled that day's historical
            # decisions by stock, including any invalidations or new approvals.
            for planned, dates in self.coverage.items():
                for day in registration["retained"].keys() & dates.keys():
                    ref = dates[day]
                    self.verify_coverage(planned, day, ref["interval"], ref)
            for day, ref in registration["retained"].items():
                if not self._has_observation(day):
                    self.retained[day] = ref
        self.registered_through = registration["through"]
        self.coverage = {d: dates for d, dates in self.coverage.items() if d > self.registered_through}
        # The calendar proof includes closed dates as well as the open dates that generate work.
        for key in list(self.pending):
            if key.startswith("plan:") and registration["calendar_start"] <= key[5:] <= self.registered_through:
                self.pending.pop(key)
        for day, dates in registration["missed"].items():
            old = self.pending.get(day)
            missed = {**(old or {}).get("missed", {}), **dates}
            self.pending[day] = with_missed(old, missed, attempt["started_at"])

    def _has_observation(self, day):
        return any(dates.get(day, {}).get("observed") for dates in self.coverage.values())

    def _apply(self, receipt, digest):
        day = receipt["result"]["day"]
        if (receipt["before"] != _digest(self.pending.get(day))
                or receipt["before_retained"] != _digest(self.retained.get(day))):
            raise ValueError("Stale revision receipt")
        ref = {"run_id": receipt["run_id"], "sha256": digest}
        if not receipt["replay"] and not receipt["unverified_evidence"]:
            if receipt["pending"] is None:
                self.pending.pop(day, None)
            else:
                self.pending[day] = {**receipt["pending"], "receipt": ref}
            planned = receipt["result"]["planned_date"]
            if not receipt["manual"] and (not self.registered_through or planned > self.registered_through):
                dates = self.coverage.setdefault(planned, {})
                dates[day] = {**ref, "interval": receipt["result"]["interval"],
                              "observed": bool(receipt["observed_at"]) or dates.get(day, {}).get("observed", False)}
            if receipt["retained"]:
                self.retained[day] = receipt["retained"]
            else:
                self.retained.pop(day, None)
        result = receipt["result"]
        return {**receipt["counts"], "receipt": ref, "file_status": result["file_status"],
                "latest_status": result["latest"]["status"], "replay": receipt["replay"],
                "failed_step": result.get("failed_step"), "reason": result.get("reason")}

    def _interrupted_result(self, attempt, day, interval):
        """Reconcile a missing receipt from the original operation, without resuming publication."""
        task = attempt["work"][day]
        original = task["original"]
        binding = revision_binding(original, task["planned_date"], day, interval)
        run = self.root.parent / "history_refresh" / binding["operation_id"]
        path = self.root / original / day / "result.json"
        _check_path(run)
        progress = read_progress(path, original) if path.exists() else {}
        if progress and any(progress[k] != v for k, v in binding.items()):
            raise ValueError("Interrupted revision scope changed")
        published = progress.get("file_status") in ("unchanged", "verified")
        if progress.get("attempt_run_id") != attempt["run_id"] and not published:
            progress = {}
        if not (run / "sealed.json").exists():
            if progress.get("failed_step") == "prepare":
                return progress
            if "replaces" in task or "retry_replacement" in task:
                return {**binding, "attempt_run_id": attempt["run_id"], "file_status": "incomplete",
                        "latest": {"status": "not_requested"}, "failed_step": "prepare", "reason": "interrupted"}
            return None
        record, details = read_preparation(run, self.lake, binding)
        if progress and any(progress.get(k) != v for k, v in details.items()):
            raise ValueError("Interrupted revision preparation changed")
        if record["status"] != "ready":
            return progress or None
        if progress.get("file_status") in ("verified", "unchanged"):
            if progress["layers"] != read_publications(self.lake, run, record):
                raise ValueError("Interrupted revision publication changed")
            if "differences" in progress["latest"]:
                history._assert_artifact(path.parent / "latest_differences.parquet",
                                         progress["latest"]["differences"])
            return progress
        # Until the original operation has completed its own readback, even a
        # moved candidate is only evidence of a replacement, not a verified day.
        try:
            layers = layer_progress(self.lake, run, record)
        except (history.AdjFactorHistoryRefreshError, OSError):
            # A different writer may have replaced Silver while this run was
            # down. Only the recovery operation checks its publication evidence.
            plan, _ = history.read_sealed_plan(run, self.lake)
            if plan["lifecycle"] == history._identity(silver_stock_lifecycle_path(self.lake)):
                raise
            layers = {"raw": "unconfirmed", "silver": "unconfirmed"}
        return {**binding, **details, "attempt_run_id": attempt["run_id"], "layer_progress": layers,
                "file_status": "incomplete", "latest": {"status": "not_requested"},
                "failed_step": "publish", "reason": progress.get("reason", "interrupted")}

    def _recover(self, attempt):
        run_id = attempt["run_id"]
        self._calendar(attempt)
        recovered = {}
        for day, interval in attempt["targets"].items():
            self.check_cancel()
            history._parse_day(day)
            task = attempt["work"][day]
            if "replaces" in task:
                self._link_replacement(attempt, day)
            path = self.root / run_id / day / "receipt.json"
            if task["action"] == "manual" and not path.exists():
                # No decision was committed. Do not infer approval from the request.
                continue
            if not path.exists():
                self.verify_pending(day)
                result = self._interrupted_result(attempt, day, interval)
                if result:
                    self._write_receipt(attempt, result, recovering=True)
            if not path.exists():
                # A fresh operation creates its day folder before its first request.
                # A resume shares its original folder, so absence alone is inconclusive there.
                old = self.pending.get(day, {})
                now = attempt["started_at"]
                untouched = task["action"] in ("compare", "prepare") and not (
                    self.root / task["original"] / day
                ).exists()
                restart = task["action"] in ("compare", "prepare") and not (
                    self.root.parent / "history_refresh" / attempt["operations"][day] / "sealed.json"
                ).exists()
                step = "prepare" if restart else "verify_progress"
                problems = dict(old.get("problems", {}))
                problems["interrupted"] = {
                    "first_seen": problems.get("interrupted", {}).get("first_seen", now),
                    "last_seen": now, "reason": "not_started" if untouched else "missing_receipt", "next_step": step,
                    "run_id": run_id, "original": task["original"], "planned_date": task["planned_date"],
                }
                self.pending[day] = {**old, "first_seen": old.get("first_seen", now),
                                     "count": None, "problems": problems, "resume": task,
                                     "next_steps": sorted(set(old.get("next_steps", [])) | {step})}
                continue
            receipt = _verify(_read_json(path), run_id)
            result = receipt["result"]
            if (result["day"], result["planned_date"], result["run_id"], result["interval"]) != (
                day, task["planned_date"], task["original"], interval,
            ) or result["operation_id"] != attempt["operations"][day]:
                raise ValueError("Receipt belongs to a different revision scope")
            ref = receipt["items"]
            if ref:
                self._items_path(day, ref)
            recovered[day] = self._apply(receipt, _sha256(path))
            self.last_days[day] = recovered[day]
        self.recovered.append({"run_id": run_id, "days": recovered})
        self._recover_older(attempt)

    def _older_scope(self, attempt):
        plan = attempt.get("older_review")
        if not plan or "dates" not in plan:
            return None
        if self.older_review is None:
            self.older_review = {"scope": _reference(attempt), "month": plan["month"],
                                 "dates": plan["dates"], "days": {}, "incomplete": {},
                                 "remaining": plan["dates"]}
        return plan

    def _recover_older(self, attempt):
        plan = self._older_scope(attempt)
        if not plan:
            return
        older = self.older_review
        valid_scope = (plan["month"] == older["month"] == OLDER_REVIEW_MONTH.strftime("%Y-%m")
                       and plan["dates"] == older["dates"] and plan["previous"] == attempt["previous"]
                       and plan["planned_date"] == attempt["planned_date"])
        for day in plan["selected"]:
            self.check_cancel()
            try:
                history._parse_day(day)
                if not valid_scope or day not in older["dates"] or day in attempt["work"]:
                    raise ValueError("Invalid historical revision scope")
                directory = self.root / attempt["run_id"] / "older_review" / day
                path = directory / "receipt.json"
                _check_path(path)
                if not path.exists() or day in older["days"] or day in older.get("unverified", {}):
                    # A reservation or a difference file alone proves no comparison.
                    continue
                merge_older_receipt(older, attempt, directory, day)
            except (ValueError, KeyError, TypeError, FileNotFoundError):
                older.setdefault("unverified", {})[day] = {
                    "run_id": attempt["run_id"], "reason": "invalid_historical_evidence",
                }

    def _items_path(self, day, ref):
        path = self.root / str(UUID(ref["run_id"])) / day / "items.parquet"
        _check_path(path)
        if _sha256(path) != ref["sha256"]:
            raise ValueError("Revision item digest mismatch")
        return path

    def older_review_dates(self):
        """Only release reserved dates after normal receipts, checking credit between dates."""
        if self.days.keys() != self.attempt["targets"].keys() or any(
            row["file_status"] in ("blocked", "incomplete") or row["failed_step"] for row in self.days.values()
        ):
            return
        for day in self.attempt.get("older_review", {}).get("selected", []):
            if not self.requests_remaining:
                return
            yield day

    def pages(self, pages, day):
        # Keep only the codes in this response, only until this day's receipt.
        # The existing validated comparison supplies all values and timestamps.
        codes = set()
        self.sources.append(codes)
        # iter_tushare_pages calls the provider once per next(), including on errors.
        iterator = iter(pages(day))
        while True:
            if self.requests_remaining is not None:
                if not self.requests_remaining:
                    raise RevisionRequestLimit(day)
                self.requests_remaining -= 1
            page = next(iterator, None)
            if page is None:
                return
            offset, rows = page
            codes.update(row.get("ts_code") for row in rows)
            yield offset, rows

    def _comparisons(self, db, result, attempt, recovering):
        day = result["day"]
        latest = result["latest"]
        started = datetime.fromisoformat(attempt["started_at"])
        raw_codes = None

        def covered(rows, index):
            nonlocal raw_codes
            if not recovering:
                return self.sources[index]
            if result.get("layer_progress", {}).get("raw") == "unconfirmed":
                # read_preparation checked the sealed response. The current Raw
                # may have been replaced and cannot establish the original keys.
                if "differences" not in result:
                    return set()
                folder = self.root.parent / "history_refresh" / result["operation_id"] / day
                source = _read_json((folder / result["differences"]).parent / "source.json")
                return {row["ts_code"] for row in source["rows"]}
            # A complete comparison covers the old keys except for the missing
            # responses, plus any source-only codes. Both layers were verified above.
            if raw_codes is None:
                path = history._targets(self.lake, day)["raw"]
                keys = db.execute(f"SELECT ts_code FROM {read_parquet(path, hive_partitioning=False)}")
                raw_codes = {code for code, in keys.fetchall()}
                if result.get("layers"):
                    history._assert_identity(path, result["layers"]["raw"]["target"])
            return ((raw_codes - {r["ts_code"] for r in rows if r["source_value"] is None})
                    | {r["ts_code"] for r in rows if r["source_value"] is not None})

        if result.get("observation") and datetime.fromisoformat(_observed(result["observation"])) >= started:
            rows = []
            if "differences" in result:
                path = (self.root.parent / "history_refresh" / result["operation_id"] / day
                        / result["differences"])
                rows = _rows(db, path, result["difference_sha256"])
            yield "prepared", _observed(result["observation"]), rows, covered(rows, 0)
        if latest["status"] in _COMPLETE:
            rows = []
            if "differences" in latest:
                path = self.root / result["run_id"] / day / "latest_differences.parquet"
                rows = _rows(db, path, latest["differences"]["sha256"])
            yield "latest", _observed(latest), rows, covered(rows, -1)

    def record(self, result):
        path = self._write_receipt(self.attempt, result, recovering=False)
        receipt = _verify(_read_json(path), self.run_id)
        self.days[result["day"]] = self._apply(receipt, _sha256(path))
        self.sources.clear()

    def _manual_items(self, db, day, ref):
        self.verify_pending(day)
        # No remaining issues or active decisions. A resubmission can only
        # acknowledge the preceding receipt, never approve an older open row.
        if not ref and day in self.last_days:
            prior = self.last_days[day]["receipt"]
            path = self.root / prior["run_id"] / day / "receipt.json"
            _check_path(path)
            if _sha256(path) != prior["sha256"]:
                raise ValueError("Manual receipt changed")
            ref = _read_json(path)["items"]
        if not ref:
            raise ValueError("No reviewable item for this date")
        records = _rows(db, self._items_path(day, ref), ref["sha256"])
        changed = decide(db, self.lake, self.root.parent / "history_refresh", day, self.planned,
                         self.attempt["manual_decision"], ref, records, self.run_id)
        return records, ref, changed

    def _write_receipt(self, attempt, result, *, recovering):
        run_id = attempt["run_id"]
        day = result["day"]
        directory = self.root / run_id / day
        _check_path(directory)
        directory.mkdir(exist_ok=True)
        path = directory / "receipt.json"
        if path.exists():
            raise ValueError("Revision receipt is immutable")
        old = self.pending.get(day)
        now = datetime.now(timezone.utc).isoformat()
        ref = old.get("items") if old else None
        task = attempt["work"][day]
        problems = dict((old or {}).get("problems", {}))
        if "replaces" in task or result.get("failed_step") == "review":
            problems.pop("publish", None)
            problems.pop("interrupted", None)
        manual = task["action"] == "manual"
        retained = self.retained.get(day)
        history_root = self.root.parent / "history_refresh"
        unverified = result.get("failed_step") == "verify_progress" and bool(old or retained)
        replay = "attempt_run_id" in result and result["attempt_run_id"] != run_id
        observed_at = [] if replay else [
            _observed(obs) for obs in (result.get("observation"), result["latest"])
            if obs and obs.get("pages") and datetime.fromisoformat(_observed(obs)) >=
            datetime.fromisoformat(attempt["started_at"])
        ]
        if (observed_at and day in ACCEPTED_RETENTIONS and not self.handoff
                and not self._has_observation(day)):
            _, approved = accepted_history(self.lake, self.root.parent.parent, target=day)
            retained = approved[day]
        if retained and "run_id" in retained:
            ref = _reference(retained)
        pending = old
        counts = {"new": 0, "continued": 0, "resolved": 0, "retained": 0}
        if manual:
            try:
                with history._connect(directory) as db:
                    records, ref, changed = self._manual_items(db, day, ref)
                    replay = not changed
            except (ValueError, KeyError, OSError) as error:
                result.update(file_status="blocked", failed_step="verify_progress", reason=type(error).__name__)
                unverified = True
                ref = None
            if not replay and not unverified:
                records = [r for r in records if r["state"] != "resolved" or r["resolved_by"] == run_id]
                with history._connect(directory) as db:
                    ref = _save_items(db, directory, records)
                counts["resolved"] = 1
                held = [r for r in records if r["state"] == "retained"]
                retained = _retention_ref(ref, held)
                opened = [r for r in records if r["next_step"]]
                counts["continued"] = len({r["ts_code"] for r in opened})
                pending = _index(opened, problems, ref)
                if pending:
                    pending["resume"] = old["resume"]
                pending = with_missed(pending, old.get("missed", {}), now)
        elif replay or unverified:
            if unverified:
                ref = None
        elif not ref and not result.get("differences") and not result["latest"].get("differences") and not retained:
            problems = _daily_problem(result, problems, now)
            pending = _index([], problems, None)
        else:
            with history._connect(directory) as db:
                records = _rows(db, self._items_path(day, ref), ref["sha256"]) if ref else []
                previous = [r for r in records if r["state"] == "open"]
                historical = retained and "operation_id" in retained
                if historical and observed_at:
                    records.extend(historical_items(db, history_root, day, retained))
                held = {r["ts_code"]: r for r in records if r["state"] == "retained"}
                comparisons = self._comparisons(db, result, attempt, recovering)
                if observed_at:
                    comparisons = apply_retention(db, self.lake, day, held, comparisons)
                opened, closed, counts = _compare_items(previous, result, comparisons, run_id, task.get("replaces"))
                decisions = list(held.values())
                waiting = [r for r in decisions if r["next_step"]]
                if observed_at:
                    counts["retained"] = len(decisions) - len(waiting)
                updated = opened + closed + decisions
                if not updated:
                    ref = None
                    if observed_at:
                        retained = None
                elif updated != [r for r in records if r["state"] != "resolved"]:
                    ref = _save_items(db, directory, updated)
                    retained = _retention_ref(ref, decisions)
                problems = _daily_problem(result, problems, now)
                pending = _index(opened + waiting, problems, ref)
        if not manual and not replay and not unverified:
            if pending:
                resume = {k: v for k, v in task.items() if k not in ("replaces", "retry_replacement")}
                if result.get("failed_step") in ("prepare", "review") and (
                    "replaces" in task or "retry_replacement" in task
                ):
                    resume["retry_replacement"] = task.get("retry_replacement", run_id)
                pending["resume"] = {**resume, "difference_sha256": result.get("difference_sha256")}
            missed = dict((old or {}).get("missed", {}))
            if observed_at:
                for planned in task["plans"]:
                    missed.pop(planned, None)
            elif len(task["plans"]) > 1:
                missed.update({d: i for d, i in task["plans"].items() if d != task["planned_date"]})
            pending = with_missed(pending, missed, now)
        receipt = _signed({
            "run_id": run_id, "result": result, "replay": replay, "before": _digest(old),
            "manual": manual, "before_retained": _digest(self.retained.get(day)), "retained": retained,
            "replaces": task.get("replaces"),
            "unverified_evidence": unverified,
            "observed_at": observed_at, "plans": task["plans"],
            "recorded_at": now, "pending": pending, "items": ref, "counts": counts,
        })
        _checkpoint(path, receipt)
        return path

    def finish(self):
        latest, run = _last_runs(self.instance, self.job_name)
        if latest != self.latest or (run.run_id if run else None) != self.latest_started:
            raise ValueError("Revision history advanced while merging")
        if self.previous:
            base = _output(self.instance, self.previous["run_id"], self.op_name)
            if not base or _reference(base) != self.previous:
                raise ValueError("Previous revision summary changed")
        return _signed({
            "schema_version": 1, "run_id": self.run_id, "previous": self.previous,
            "attempt_sha256": self.attempt["sha256"], "previous_attempt": self.latest,
            "processing_date": self.started.date().isoformat(), "planned_date": self.planned,
            "handoff_complete": bool(self.handoff), "first_planned_date": self.first_planned_date,
            "registered_through": self.registered_through, "handoff": self.handoff,
            "coverage": self.coverage, "days": self.days, "recovered": self.recovered,
            "pending": self.pending, "retained": self.retained,
            **({"older_review": self.older_review} if self.older_review is not None else {}),
        })
