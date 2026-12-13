"""Cross-run acceptance for the stock adjustment factor audit, LLD §30.7.6 and §30.7.11."""

import json

import dagster as dg

from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_decisions as decisions
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_lifecycle as lifecycle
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
