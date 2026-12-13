"""Stock adjustment factor handoff and recovery. The formal instance and source are never used."""

import hashlib
import json
from datetime import date, datetime

import pytest

from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.ops import adj_factor_revision as ops
from orchestrator.defs.stock_factor_price_checks import ADJ_FACTOR_PARTITION_SET
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_tracking as checks

case = samples.case
audit = checks.audit
summary = checks.summary
FIRST, SECOND, THIRD = "2026-12-14", "2026-12-15", "2026-12-16"
FRIDAY, NOV24, NOV25, NOV26 = "2026-12-11", "2026-11-24", "2026-11-25", "2026-11-26"
OPERATION = "a1f1cea2-eb9c-4c22-8cf8-11fd263bb327"


def test_first_date_is_an_explicit_optional_input():
    assert ops.RevisionConfig(planned_date=FIRST).first_planned_date is None


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def acceptance(staging, lake):
    # LLD §29.1, §29.5. Fields and physical types checked against the actual 11/19 and 11/20 files.
    # Dates of listing and amounts here are synthetic. The approved stock codes are independent literals.
    retired = ["000016.SZ", "002731.SZ", "301139.SZ", "601059.SH", "601198.SH"]
    halted = ["600185.SH", "600567.SH", "688121.SH", "688496.SH", "688798.SH"]
    # Two stocks already have status D in the accepted report but retired after Nov 20.
    later = {"688121.SH": "2026-12-04", "688496.SH": "2026-12-11"}
    root = staging / "adj_factor" / "history_refresh" / OPERATION
    days = []
    for day, codes in (("2026-11-19", retired), ("2026-11-20", retired + halted)):
        path = root / day / "attempt-fixture" / "differences.parquet"
        samples.table(path, """ts_code VARCHAR, trade_date DATE, old_raw_value DOUBLE,
            old_silver_value DOUBLE, source_value DOUBLE, list_status VARCHAR, list_date DATE,
            delist_date DATE, raw_action VARCHAR, silver_action VARCHAR""",
            [(code, day, 2.0, 2.0, None, "D" if code in retired or code in later else "L", "2015-01-01",
              "2026-10-23" if code in retired else later.get(code), "retain", "retain") for code in codes])
        days.append({"day": day, "status": "通过", "differences": str(path.relative_to(root)),
                     "differences_sha256": digest(path)})
    path = root / "acceptance.json"
    path.write_text(json.dumps({"operation_id": OPERATION, "lake_root": str(lake), "days": days,
                                "totals": {"pending": 0, "review": 0, "blocked": 0, "days": 17,
                                           "files_verified": 34}}))
    return path


@pytest.fixture
def automatic(case, audit, monkeypatch):
    from orchestrator.defs import adj_factor_revision_planning as planning

    class TestDate(datetime):
        @classmethod
        def now(cls, tz=None):
            # Only move the due-date guard. Observation times remain real and distinct.
            if tz is samples.history.SHANGHAI:
                return cls(2026, 12, 31, 18, tzinfo=tz)
            return datetime.now(tz)

    monkeypatch.setattr(ops, "datetime", TestDate)
    monkeypatch.setattr(samples.history, "datetime", TestDate)
    _, instance, _, _, _ = audit
    lake = case["lake"]
    samples.calendar(lake, date(2026, 12, 31))
    days = [FRIDAY, NOV24, FIRST, NOV25, SECOND, NOV26, "2026-12-30"]
    for day in days:
        samples.files(lake, day, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(ADJ_FACTOR_PARTITION_SET, days)
    path = acceptance(case["staging"], lake)
    monkeypatch.setattr(planning, "ACCEPTANCE_SHA256", digest(path))
    return audit


def test_handoff_deducts_only_approved_prior_coverage_and_defers_outage(automatic):
    run, instance, root, _, calls = automatic
    early = run(FIRST, target_date=FRIDAY)
    assert not summary(instance, early)["handoff_complete"]
    result = run(THIRD, first_planned_date=FIRST)
    data = summary(instance, result)
    assert result.success and data["handoff_complete"]
    assert (data["first_planned_date"], data["registered_through"]) == (FIRST, THIRD)
    assert not data["coverage"]
    assert {day: r["count"] for day, r in data["retained"].items()} == {"2026-11-19": 5, "2026-11-20": 10}
    assert data["retained"]["2026-11-20"]["delisted"] == 5
    assert data["retained"]["2026-11-20"]["full_day_suspension"] == 5
    assert calls == [FRIDAY, SECOND, NOV26]
    assert set(data["pending"]) == {NOV24, FIRST, NOV25}
    assert data["pending"][NOV24]["missed"] == {FIRST: 14}
    assert all(p["count"] is None for p in data["pending"].values())
    assert len(data["days"]) + len(data["pending"]) == 5
    assert data["handoff"]["operation_id"] == OPERATION
    assert "000016.SZ" not in json.dumps(data)
    assert not (root / result.run_id / NOV24).exists()
    repeated = summary(instance, run(THIRD, first_planned_date=FIRST))
    assert repeated["pending"] == data["pending"] and not repeated["days"]
    assert repeated["retained"] == data["retained"]
    late = summary(instance, run(FIRST))
    assert late["registered_through"] == THIRD and calls == [FRIDAY, SECOND, NOV26]
    single = summary(instance, run(FIRST, target_date=NOV24))
    assert set(single["pending"]) == {FIRST, NOV25} and single["registered_through"] == THIRD
    assert calls == [FRIDAY, SECOND, NOV26, NOV24] and not single["coverage"]


def test_automatic_recheck_uses_original_versions_and_recovers_before_current_day(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("offline")]
    failed = run(FIRST, first_planned_date=FIRST)
    original = summary(instance, failed)
    assert not failed.success and original["handoff_complete"]
    assert original["pending"][FRIDAY]["next_steps"] == ["recheck"]
    before = samples.identities(case, FRIDAY)
    saved = (root / failed.run_id / FRIDAY / "receipt.json").read_bytes()
    resumed = run(SECOND)
    after = summary(instance, resumed)
    assert resumed.success and not after["pending"] and after["days"][FRIDAY]["resolved"] == 1
    assert calls == [FRIDAY, FRIDAY, NOV24, FRIDAY, FIRST, NOV25]
    assert samples.identities(case, FRIDAY) == before
    assert (root / failed.run_id / FRIDAY / "receipt.json").read_bytes() == saved
    item = json.loads((root / resumed.run_id / FRIDAY / "receipt.json").read_bytes())
    assert item["result"]["planned_date"] == FIRST and item["result"]["run_id"] == failed.run_id
    assert len(item["observed_at"]) == 1
    assert not summary(instance, run(THIRD))["pending"] and calls[-2:] == [SECOND, NOV26]


def test_first_handoff_midway_interruption_replays_finished_date_and_finishes_once(automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    original = tracking.RevisionTracking.record

    def interrupt(self, result):
        original(self, result)
        raise RuntimeError("stop after durable first receipt")

    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "record", interrupt)
        stopped = run(FIRST, first_planned_date=FIRST)
    assert not stopped.success and calls == [FRIDAY]
    before = (root / stopped.run_id / FRIDAY / "receipt.json").read_bytes()
    result = run(FIRST, first_planned_date=FIRST)
    data = summary(instance, result)
    assert result.success and data["handoff_complete"] and data["registered_through"] == FIRST
    assert set(data["recovered"][0]["days"]) == {FRIDAY}
    assert set(data["days"]) == {NOV24} and not data["pending"]
    assert calls == [FRIDAY, NOV24]
    assert (root / stopped.run_id / FRIDAY / "receipt.json").read_bytes() == before
    assert not summary(instance, run(FIRST, first_planned_date=FIRST))["days"]
    assert calls == [FRIDAY, NOV24]


@pytest.mark.parametrize("damage", ["acceptance", "differences", "coverage", "confirmed"])
def test_invalid_handoff_is_never_treated_as_empty(automatic, case, damage):
    run, instance, root, _, calls = automatic
    early = run(FIRST, target_date=FRIDAY)
    original = summary(instance, early)
    approved = case["staging"] / "adj_factor" / "history_refresh" / OPERATION
    path = {"acceptance": approved / "acceptance.json",
            "differences": approved / "2026-11-20/attempt-fixture/differences.parquet",
            "coverage": root / early.run_id / FRIDAY / "receipt.json",
            "confirmed": root / early.run_id / "attempt.json"}[damage]
    saved = path.read_bytes()
    path.write_bytes(saved + b" ")
    failed = run(FIRST, first_planned_date=FIRST)
    assert not failed.success and calls == [FRIDAY]
    assert not (root / failed.run_id / "attempt.json").exists()
    assert summary(instance, early) == original
    path.write_bytes(saved)
    resumed = summary(instance, run(FIRST, first_planned_date=FIRST))
    assert resumed["handoff_complete"] and calls == [FRIDAY, NOV24]


def test_no_implicit_initialization_and_no_reset_or_mixed_handoff(automatic):
    run, instance, _, _, calls = automatic
    before = summary(instance, run("2026-12-11", first_planned_date=FIRST))
    assert not before["handoff_complete"] and not calls
    assert not run(FIRST, first_planned_date=SECOND).success
    assert not run(FIRST, first_planned_date=FIRST, target_date=FRIDAY).success
    assert not calls
    assert not summary(instance, run(FIRST))["handoff_complete"]
    result = summary(instance, run(SECOND, first_planned_date=FIRST))
    assert result["handoff_complete"] and not result["pending"]
    assert calls == [FRIDAY, NOV24, FIRST, NOV25]
    ahead = summary(instance, run(THIRD, target_date=NOV26))
    assert ahead["registered_through"] == SECOND and list(ahead["coverage"]) == [THIRD]
    normal = summary(instance, run(THIRD))
    assert normal["registered_through"] == THIRD and not normal["coverage"]
    assert calls == [FRIDAY, NOV24, FIRST, NOV25, NOV26, SECOND]
    assert not run(THIRD, first_planned_date=THIRD).success
    closed = summary(instance, run("2026-12-19"))
    assert closed["registered_through"] == THIRD and not closed["days"]
    assert closed["first_planned_date"] == FIRST and len(calls) == 6


def test_calendar_hole_blocks_registration_until_whole_range_is_known(automatic, case):
    run, instance, _, _, calls = automatic
    summary(instance, run(FIRST, first_planned_date=FIRST))
    samples.calendar(case["lake"], date(2026, 12, 31), exclude=(date(2026, 12, 15),))
    hole = run(THIRD)
    data = summary(instance, hole)
    assert not hole.success and data["registered_through"] == FIRST
    assert data["pending"]["plan:" + THIRD]["reason"] == "calendar"
    assert calls == [FRIDAY, NOV24]
    samples.calendar(case["lake"], date(2026, 12, 31))
    later = summary(instance, run(THIRD))
    assert later["registered_through"] == THIRD and set(later["pending"]) == {FIRST, NOV25}
    assert calls == [FRIDAY, NOV24, SECOND, NOV26]


def test_new_group_preserves_original_planned_date_and_resumes_by_dg_id(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [RuntimeError("first page"), samples.NEW, RuntimeError("recheck")]
    responses[NOV24] = [RuntimeError("first page")]
    first = summary(instance, run(FIRST, first_planned_date=FIRST))
    assert set(first["pending"]) == {FRIDAY, NOV24}
    second = run(SECOND)
    data = summary(instance, second)
    assert not second.success and set(data["pending"]) == {FRIDAY}
    assert sorted(calls[2:-2]) == [NOV24, FRIDAY, FRIDAY] and calls[-2:] == [FIRST, NOV25]
    attempt = json.loads((root / second.run_id / "attempt.json").read_bytes())
    group = attempt["work"][FRIDAY]["original"]
    assert group == attempt["work"][NOV24]["original"] and group != second.run_id
    assert json.loads((root / group / "scope.json").read_bytes()) == {
        "planned_date": FIRST, "targets": {FRIDAY: 1, NOV24: 14}}
    receipt = json.loads((root / second.run_id / FRIDAY / "receipt.json").read_bytes())
    previous_calls = calls.copy()
    resumed = run(FIRST, target_date=FRIDAY, resume_run_id=second.run_id,
                  difference_sha256=receipt["result"]["difference_sha256"])
    assert resumed.success and not summary(instance, resumed)["pending"]
    assert calls == [*previous_calls, FRIDAY]


def test_two_due_reasons_share_one_recheck_and_new_value_waits(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("timeout"), samples.OLD]
    initial = summary(instance, run(FIRST, first_planned_date=FIRST))
    assert initial["pending"][FRIDAY]["count"] == 1
    before = samples.identities(case, FRIDAY)
    both = run("2026-12-31")
    final = summary(instance, both)
    assert both.success and calls == [FRIDAY, FRIDAY, NOV24, FRIDAY, "2026-12-30"]
    receipt = json.loads((root / both.run_id / FRIDAY / "receipt.json").read_bytes())
    assert receipt["plans"] == {FIRST: 1, "2026-12-31": 14}
    assert final["days"][FRIDAY]["resolved"] == 1 and final["days"][FRIDAY]["new"] == 1
    assert final["pending"][FRIDAY]["next_steps"] == ["prepare"]
    assert samples.identities(case, FRIDAY) == before


def test_explicit_date_never_runs_other_automatic_work_or_advances_progress(automatic, case):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("unavailable")]
    first = summary(instance, run(FIRST, first_planned_date=FIRST))
    manual = summary(instance, run(SECOND, target_date=NOV25))
    assert manual["pending"] == first["pending"] and manual["registered_through"] == FIRST
    assert calls == [FRIDAY, FRIDAY, NOV24, NOV25]
    assert not summary(instance, run(SECOND))["pending"]
    assert calls == [FRIDAY, FRIDAY, NOV24, NOV25, FRIDAY, FIRST]


def test_automatic_priority_is_publish_then_recheck_then_today(automatic, case, monkeypatch):
    run, instance, root, responses, calls = automatic
    for day in (FRIDAY, NOV24):
        samples.files(case["lake"], day, samples.OLD, samples.OLD)
    checkpoint = samples.history._checkpoint
    responses[FRIDAY] = [samples.NEW, RuntimeError("missing recheck")]

    def interrupted(path, data):
        if path.name == "raw-publication.json" and path.parent.name == NOV24 and data["phase"] == "verified":
            raise RuntimeError("after Raw replacement")
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(samples.history, "_checkpoint", interrupted)
        original = run(FIRST, first_planned_date=FIRST)
    data = summary(instance, original)
    assert not original.success and data["pending"][NOV24]["next_steps"] == ["publish"]
    assert data["pending"][FRIDAY]["next_steps"] == ["recheck"]
    partial = samples.identities(case, NOV24)
    verified = samples.identities(case, FRIDAY)
    fixed = run(SECOND)
    after = summary(instance, fixed)
    assert fixed.success and not after["pending"]
    assert calls == [FRIDAY, FRIDAY, NOV24, NOV24, FRIDAY, FIRST, NOV25]
    assert samples.identities(case, NOV24)[0] == partial[0]
    assert samples.identities(case, NOV24)[1] != partial[1]
    assert samples.identities(case, FRIDAY) == verified
    for day in (FRIDAY, NOV24):
        receipt = json.loads((root / fixed.run_id / day / "receipt.json").read_bytes())
        assert receipt["result"]["run_id"] == original.run_id
        assert after["days"][day]["resolved"] == 1


def test_manual_review_and_blocked_dates_are_not_republished(automatic, case):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], NOV24, samples.OLD, {samples.SPDB: 17.3771})
    responses[FRIDAY] = [{**samples.NEW, samples.BOCOM: 2.8}]
    old = {day: samples.identities(case, day) for day in (FRIDAY, NOV24)}
    first = summary(instance, run(FIRST, first_planned_date=FIRST))
    assert first["pending"][FRIDAY]["reasons"] == {"missing_both": 1}
    assert first["pending"][NOV24]["reasons"] == {"missing_silver": 1}
    second = summary(instance, run(SECOND))
    assert second["pending"] == first["pending"] and calls == [FRIDAY, NOV24, FIRST, NOV25]
    assert all(samples.identities(case, day) == before for day, before in old.items())


def test_new_difference_after_recheck_waits_until_the_next_regular_run(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, samples.OLD, samples.OLD, samples.OLD]
    prior = run(FIRST, first_planned_date=FIRST)
    first = summary(instance, prior)
    assert first["pending"][FRIDAY]["next_steps"] == ["prepare"]
    assert calls == [FRIDAY, FRIDAY, NOV24]
    assert samples.rows(samples.raw_adj_factor_path(case["lake"], FRIDAY)) == samples.NEW
    later = run(SECOND)
    final = summary(instance, later)
    assert later.success and not final["pending"]
    assert calls == [FRIDAY, FRIDAY, NOV24, FRIDAY, FRIDAY, FIRST, NOV25]
    assert samples.rows(samples.raw_adj_factor_path(case["lake"], FRIDAY)) == samples.OLD
    assert samples.rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == samples.OLD
    assert json.loads((root / later.run_id / FRIDAY / "receipt.json").read_bytes())["result"]["run_id"] != prior.run_id


def test_interrupted_automatic_recheck_before_start_never_republishes(automatic, case, monkeypatch):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("missing recheck")]
    failed = run(FIRST, first_planned_date=FIRST)
    assert not failed.success
    before = samples.identities(case, FRIDAY)
    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "check_cancel",
                      lambda self: (_ for _ in ()).throw(RuntimeError("after writing the plan")))
        interrupted = run(SECOND)
    assert not interrupted.success and calls == [FRIDAY, FRIDAY, NOV24]
    recovered = run(THIRD)
    final = summary(instance, recovered)
    assert recovered.success and not final["pending"]
    assert calls[3] == FRIDAY and set(calls[4:6]) == {FIRST, NOV25}
    assert calls[6:] == [SECOND, NOV26] and samples.identities(case, FRIDAY) == before


def test_pre_handoff_failure_is_carried_forward_and_its_recheck_counts_for_that_day(automatic, case):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("timeout")]
    early = summary(instance, run(FIRST, target_date=FRIDAY))
    assert not early["handoff_complete"]
    before = samples.identities(case, FRIDAY)
    after = summary(instance, run(FIRST, first_planned_date=FIRST))
    assert after["handoff_complete"] and not after["coverage"] and not after["pending"]
    assert calls == [FRIDAY, FRIDAY, FRIDAY, NOV24] and samples.identities(case, FRIDAY) == before


def test_same_target_on_two_dates_one_explicit_check_only_clears_its_own_reason(automatic):
    run, instance, _, _, calls = automatic
    # Dec 11 is due on Dec 14 (+1) and Dec 31 (+14). An early check for Dec 31
    # cannot satisfy Dec 14, even if its values are identical.
    early = summary(instance, run("2026-12-31", target_date=FRIDAY))
    assert early["coverage"]["2026-12-31"][FRIDAY]["interval"] == 14
    after = summary(instance, run(THIRD, first_planned_date=FIRST))
    assert after["pending"][FRIDAY]["missed"] == {FIRST: 1}
    assert "2026-12-31" in after["coverage"]
    final = summary(instance, run("2026-12-31"))
    assert not final["coverage"] and final["pending"][FRIDAY]["missed"] == {FIRST: 1}
    assert calls == [FRIDAY, SECOND, NOV26, "2026-12-30"]


def test_fresh_current_comparison_can_cover_a_deferred_date_for_same_stock_day(automatic):
    run, instance, root, _, calls = automatic
    result = run("2026-12-31", first_planned_date=FIRST)
    data = summary(instance, result)
    assert result.success and FRIDAY not in data["pending"]
    assert calls == ["2026-12-30", FRIDAY]
    receipt = json.loads((root / result.run_id / FRIDAY / "receipt.json").read_bytes())
    assert receipt["plans"] == {FIRST: 1, "2026-12-31": 14} and len(receipt["observed_at"]) == 1


def test_missing_key_in_completed_recheck_requires_review_not_replaying_that_recheck(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, {samples.SPDB: 17.3771}]
    first = run(FIRST, first_planned_date=FIRST)
    original = summary(instance, first)
    assert original["pending"][FRIDAY]["count"] == 1
    assert {r["reason"] for r in checks.items(root, first.run_id, FRIDAY)} == {"value", "source_missing"}
    assert original["days"][FRIDAY]["resolved"] == 0
    next_day = summary(instance, run(SECOND))
    assert FRIDAY not in next_day["days"]
    assert calls == [FRIDAY, FRIDAY, NOV24, FIRST, NOV25]
    assert next_day["pending"][FRIDAY]["next_steps"] == ["review"]
    after = summary(instance, run("2026-12-31"))
    assert calls[-2:] == ["2026-12-30", FRIDAY]
    assert FRIDAY not in after["pending"] and after["days"][FRIDAY]["resolved"] == 1


def test_original_december_four_cross_week_case_is_automatic(audit, case, monkeypatch):
    # §30.3 / §30.7.6 require a simulated earlier start. Never change the formal constant.
    from orchestrator.defs import adj_factor_revision_planning as planning

    run, instance, root, responses, calls = audit
    proof = acceptance(case["staging"], case["lake"])
    monkeypatch.setattr(planning, "ACCEPTANCE_SHA256", digest(proof))
    monkeypatch.setattr(planning, "FIRST_PLANNED_DATE", "2026-12-04")
    monkeypatch.setattr(ops, "FIRST_PLANNED_DATE", "2026-12-04")
    day = "2026-12-03"
    monday_old = "2026-11-17"
    samples.files(case["lake"], monday_old, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(ADJ_FACTOR_PARTITION_SET, [monday_old])
    responses[day] = [samples.NEW, RuntimeError("recheck failed")]
    first = run("2026-12-04", first_planned_date="2026-12-04")
    assert not first.success and summary(instance, first)["pending"][day]["count"] == 1
    raw = samples.rows(samples.raw_adj_factor_path(case["lake"], day))
    assert raw["300750.SZ"] == 1.9568
    before = samples.identities(case, day)
    receipt = root / first.run_id / day / "receipt.json"
    saved = receipt.read_bytes()
    monday = run("2026-12-07")
    data = summary(instance, monday)
    assert monday.success and not data["pending"] and data["days"][day]["resolved"] == 1
    assert samples.identities(case, day) == before and receipt.read_bytes() == saved
    assert calls == [day, day, "2026-11-16", day, "2026-12-04", monday_old]
    assert not summary(instance, run("2026-12-07"))["days"]
    assert calls.count(day) == 3


def test_confirmed_closed_day_clears_calendar_failure_without_a_false_missed_date(automatic, case):
    run, instance, _, _, calls = automatic
    run(THIRD, first_planned_date=FIRST)
    lake = case["lake"]
    samples.calendar(lake, date(2026, 12, 31), exclude=(date(2026, 12, 19),))
    unknown = summary(instance, run("2026-12-19"))
    assert unknown["registered_through"] == THIRD and "plan:2026-12-19" in unknown["pending"]
    samples.calendar(lake, date(2026, 12, 31))
    targets = ["2026-12-18", "2026-12-01"]
    for day in targets:
        samples.files(lake, day, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(ADJ_FACTOR_PARTITION_SET, targets)
    latest = summary(instance, run("2026-12-21"))
    assert "plan:2026-12-19" not in latest["pending"]
    assert not any("2026-12-19" in v.get("missed", {}) for v in latest["pending"].values())
    assert calls == [SECOND, NOV26, *targets]


def test_replaced_file_stops_only_the_affected_recheck(automatic, case):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError("timeout")]
    first = summary(instance, run(FIRST, first_planned_date=FIRST))
    # Replacing a verified layer invalidates the version binding even with equal values.
    silver = samples.silver_adj_factor_path(case["lake"], FRIDAY)
    replacement = silver.with_suffix(".new")
    replacement.write_bytes(silver.read_bytes())
    replacement.replace(silver)
    before = samples.identities(case, FRIDAY)
    failed = run(SECOND)
    data = summary(instance, failed)
    assert not failed.success and data["days"][FRIDAY]["failed_step"] == "verify_progress"
    assert data["pending"][FRIDAY] == first["pending"][FRIDAY]
    assert data["registered_through"] == SECOND and data["days"][NOV25]["file_status"] == "unchanged"
    assert calls == [FRIDAY, FRIDAY, NOV24, FIRST, NOV25] and samples.identities(case, FRIDAY) == before
