"""Cross-run acceptance for the stock adjustment factor audit, LLD §30.7 and §30.11."""

import hashlib
import json
from datetime import date, datetime

import dagster as dg
import duckdb

from orchestrator.defs import adj_factor_revision_planning as planning
from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_decisions as decisions
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_lifecycle as lifecycle
from tests import test_adj_factor_revision_schedule as scheduled
from tests import test_adj_factor_revision_tracking as checks
from tests.test_adj_factor_revision import (
    BOCOM,
    CATL,
    NEW,
    OLD,
    SPDB,
    files,
    identities,
)
from tests.test_adj_factor_revision_handoff import (
    FIRST,
    FRIDAY,
    NOV24,
    NOV25,
    NOV26,
    SECOND,
    THIRD,
)

case = samples.case
audit = checks.audit
automatic = handoff.automatic


def test_handoff_decision_and_lifecycle_change_survive_interrupted_merge(case, automatic, monkeypatch):
    run, instance, root, responses, calls = automatic
    # §29.5 and §30.3. Friday needs a recheck. Nov 24 has two independent
    # reviews. Monday will be interrupted between Raw and Silver.
    for day in (FRIDAY, FIRST):
        files(case["lake"], day, OLD, OLD)
    decisions.suspension(case, day=NOV24)
    mixed = {CATL: 1.9568, BOCOM: 2.8}
    responses[FRIDAY] = [NEW, RuntimeError("recheck unavailable"), NEW]
    responses[NOV24] = [mixed, mixed, NEW, mixed]
    first = run(FIRST, first_planned_date=FIRST)
    original = checks.summary(instance, first)
    assert not first.success and calls == [FRIDAY, FRIDAY, NOV24]
    assert original["pending"][FRIDAY]["next_steps"] == ["recheck"]
    assert original["pending"][NOV24]["reasons"] == {"source_missing": 1, "missing_both": 1}
    friday_files = identities(case, FRIDAY)
    approval = decisions.decision(automatic, first, day=NOV24)
    manual = run(FIRST, target_date=NOV24, manual_decision=approval)
    previous = checks.summary(instance, manual)
    assert manual.success and calls == [FRIDAY, FRIDAY, NOV24]
    assert previous["pending"][FRIDAY] == original["pending"][FRIDAY]
    assert previous["pending"][NOV24]["reasons"] == {"missing_both": 1}
    assert previous["retained"][NOV24]["count"] == 1

    checkpoint = history._checkpoint

    def pause_after_raw(path, record):
        checkpoint(path, record)
        if path.name == "raw-publication.json" and path.parent.name == FIRST and record["phase"] == "verified":
            raise RuntimeError("stop this date before Silver")

    def stop_before_summary(self):
        raise dg.DagsterExecutionInterruptedError()

    calls.clear()
    with monkeypatch.context() as patch:
        patch.setattr(history, "_checkpoint", pause_after_raw)
        patch.setattr(RevisionTracking, "finish", stop_before_summary)
        stopped = run(SECOND)
    assert not stopped.success and calls == [FRIDAY, FIRST, NOV25]
    assert samples.rows(samples.raw_adj_factor_path(case["lake"], FIRST)) == NEW
    assert samples.rows(samples.silver_adj_factor_path(case["lake"], FIRST)) == OLD
    half = identities(case, FIRST)
    receipts = {day: (root / stopped.run_id / day / "receipt.json").read_bytes()
                for day in (FRIDAY, FIRST, NOV25)}
    assert json.loads(receipts[FRIDAY])["counts"]["resolved"] == 1
    assert json.loads(receipts[FIRST])["result"]["layer_progress"] == {"raw": "verified", "silver": "not_started"}
    lifecycle.replace_lifecycle(case)

    apply = RevisionTracking._apply
    merged = []

    def interrupt_merge(self, receipt, digest):
        apply(self, receipt, digest)
        merged.append(receipt["run_id"])
        raise dg.DagsterExecutionInterruptedError()

    calls.clear()
    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "_apply", interrupt_merge)
        interrupted = run(THIRD)
    assert not interrupted.success and merged == [stopped.run_id]
    assert not (root / interrupted.run_id / "attempt.json").exists()
    assert not calls and half == identities(case, FIRST) and friday_files == identities(case, FRIDAY)

    resumed = run(THIRD)
    final = checks.summary(instance, resumed)
    assert resumed.success and calls == [FIRST, FIRST, SECOND, NOV26]
    assert final["previous"]["run_id"] == manual.run_id
    assert final["previous_attempt"]["run_id"] == interrupted.run_id
    recovered, = final["recovered"]
    assert recovered["run_id"] == stopped.run_id and recovered["days"].keys() == receipts.keys()
    assert recovered["days"][FRIDAY]["resolved"] == final["days"][FIRST]["resolved"] == 1
    assert final["registered_through"] == THIRD
    assert final["pending"] == {NOV24: previous["pending"][NOV24]}
    assert final["retained"] == previous["retained"]
    assert identities(case, FIRST)[0] == half[0] and identities(case, FRIDAY) == friday_files
    assert samples.rows(samples.silver_adj_factor_path(case["lake"], FIRST)) == NEW
    for day, saved in receipts.items():
        assert (root / stopped.run_id / day / "receipt.json").read_bytes() == saved
    for day, before, after in [(FRIDAY, first, stopped), (FIRST, stopped, resumed)]:
        opened, = checks.items(root, before.run_id, day)
        closed, = checks.items(root, after.run_id, day)
        assert opened["issue_id"] == closed["issue_id"] and closed["state"] == "resolved"

    # A replay of the original Nov 24 comparison after a newer complete
    # response must not reinstate the obsolete approval.
    calls.clear()
    held = checks.summary(instance, run(FIRST, target_date=NOV24))
    assert not held["recovered"] and held["days"][NOV24]["retained"] == 1
    restored = checks.summary(instance, run(FIRST, target_date=NOV24))
    assert NOV24 not in restored["retained"]
    replay = checks.summary(instance, run(FIRST, target_date=NOV24, resume_run_id=first.run_id))
    assert replay["days"][NOV24]["replay"] and replay["retained"] == restored["retained"]
    assert replay["pending"] == restored["pending"] and calls == [NOV24, NOV24]
    recurrence = run(FIRST, target_date=NOV24)
    assert decisions.decision(automatic, recurrence, SPDB, day=NOV24)["issue_id"] != approval["issue_id"]
    assert checks.summary(instance, recurrence)["pending"][NOV24]["count"] == 2
    assert calls == [NOV24] * 3


def test_older_full_month_keeps_five_original_comparisons_and_stops(automatic, case, monkeypatch):
    # SSE dates in §30.11.1–2. Use literal sessions, not the planner, for expected targets.
    november = scheduled.NOVEMBER
    december = [f"2026-12-{d:02}" for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14, 15, 16, 17, 18,
                                             21, 22, 23, 24, 25, 28, 29, 30, 31)]
    january = [f"2027-01-{d:02}" for d in (4, 5, 6, 7, 8, 11, 12, 13, 14, 15,
                                           18, 19, 20, 21, 22, 25, 26, 27, 28, 29)]
    sessions = november + december + january + ["2027-02-01"]
    run, instance, root, responses, calls = automatic
    lake = case["lake"]
    scheduled.older_calendar(lake)
    for day in sessions:
        files(lake, day, NEW, NEW)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, sessions)
    before = {day: identities(case, day) for day in november}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    for module in (handoff.ops, history, tracking):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    originals, selected = {}, []
    for i in range(sessions.index(FIRST), len(sessions)):
        plan = sessions[i]
        Clock.at = datetime.fromisoformat(plan + "T00:14:00+08:00")
        if plan == "2027-01-04":
            # Same new source value on two dates. Only Nov 24 has an earlier T+14 observation.
            responses["2026-11-02"] = [OLD]
            responses["2026-11-24"] = [OLD]
        calls.clear()
        config = {"first_planned_date": FIRST} if plan == FIRST else {"tags": scheduled.SCHEDULED}
        result = run(plan, **config)
        data = checks.summary(instance, result)
        assert result.success and not data["pending"] and data["registered_through"] == plan
        pair = [sessions[i - 1], sessions[i - 14]]
        assert set(data["days"]) == set(pair) and calls[:2] == pair
        if plan in december:
            assert len(calls) == 2 and "older_review" not in data
            if pair[1] in november:
                originals[pair[1]] = (plan, data["days"][pair[1]]["receipt"])
            continue
        progress = data["older_review"]
        extra = 2 if plan == "2027-01-04" else 1 if plan in january else 0
        assert calls[2:] == november[len(selected):len(selected) + extra]
        selected.extend(calls[2:])
        assert set(progress["days"]) == set(selected) and progress["remaining"] == november[len(selected):]
        if plan == "2027-01-29":
            completed = progress
    assert selected == november and progress == completed and not progress["incomplete"]
    assert {day: identities(case, day) for day in november} == before
    assert {day: plan for day, (plan, _) in originals.items()} == {
        "2026-11-24": "2026-12-14", "2026-11-25": "2026-12-15", "2026-11-26": "2026-12-16",
        "2026-11-27": "2026-12-17", "2026-11-30": "2026-12-18",
    }
    # Independent literals. The changed code is CATL, SPDB stays unchanged.
    first_values = hashlib.sha256(b'{"300750.SZ":1.9568,"600000.SH":17.3771}').hexdigest()
    later_values = hashlib.sha256(b'{"300750.SZ":1.8928,"600000.SH":17.3771}').hexdigest()
    for day, ref in progress["days"].items():
        path = root / ref["run_id"] / "older_review" / day / "receipt.json"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == ref["sha256"]
        receipt = json.loads(path.read_bytes())
        changed = day in ("2026-11-02", "2026-11-24")
        assert receipt["day"] == day and receipt["run_id"] == ref["run_id"]
        assert receipt["attempt_sha256"] == hashlib.sha256((root / ref["run_id"] / "attempt.json").read_bytes()).hexdigest()
        observed = datetime.fromisoformat(receipt["observation"]["pages"][0]["received_at"])
        assert observed.astimezone(history.SHANGHAI).date().isoformat() == receipt["planned_date"]
        assert receipt["observation"]["values_sha256"] == (later_values if changed else first_values)
        assert receipt["counts"] == ({"value": 1} if changed else {})
        if changed:
            detail = path.parent / "differences.parquet"
            assert hashlib.sha256(detail.read_bytes()).hexdigest() == receipt["differences"]["sha256"]
            with duckdb.connect() as db:
                rows = db.execute("""
                    SELECT ts_code, trade_date, old_raw_value, old_silver_value, source_value
                    FROM read_parquet(?, hive_partitioning=false)
                """, [str(detail)]).fetchall()
            assert rows == [("300750.SZ", date.fromisoformat(day), 1.9568, 1.9568, 1.8928)]
        if day in originals:
            planned, prior = originals[day]
            path = root / prior["run_id"] / day / "receipt.json"
            assert hashlib.sha256(path.read_bytes()).hexdigest() == prior["sha256"]
            proof = json.loads(path.read_bytes())
            assert proof["plans"] == {planned: 14}
            prior_time = datetime.fromisoformat(proof["result"]["observation"]["pages"][0]["received_at"])
            assert prior_time.astimezone(history.SHANGHAI).date().isoformat() == planned and prior_time < observed
            assert proof["result"]["observation"]["values_sha256"] == first_values
