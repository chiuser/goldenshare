"""LLD §23. Real revision receipts and daily reports. No live provider or formal instance."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import dagster as dg
import pytest
from dagster._core.test_utils import freeze_time

from orchestrator.defs import adj_factor_revision_planning as planning
from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.daily_data_audit import adj_factor_revision as revision
from orchestrator.defs.daily_data_audit import dc_index_review, jobs, registry
from orchestrator.defs.daily_data_audit.evidence import SHANGHAI, SUMMARY_META
from orchestrator.defs.duckdb_connection import DEFAULT_DUCKDB_CONNECTION_SETTINGS
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_decisions as decisions
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_schedule as scheduled
from tests import test_adj_factor_revision_tracking as checks
from tests import test_daily_data_audit_evidence as evidence
from tests.test_adj_factor_revision import NEW, OLD, PLAN, RECENT, files, identities

case = samples.case
audit = checks.audit
automatic = handoff.automatic
FRIDAY = date.fromisoformat(handoff.FRIDAY)
MONDAY = date.fromisoformat(handoff.FIRST)
TUESDAY = date.fromisoformat(handoff.SECOND)
WEDNESDAY = date(2026, 12, 16)


def metadata(instance, run_id):
    records = instance.get_records_for_run(run_id, of_type=dg.DagsterEventType.STEP_OUTPUT).records
    event, = records
    return event.event_log_entry.dagster_event.step_output_data.metadata[SUMMARY_META].value


@pytest.fixture
def reports(case, automatic, monkeypatch):
    # Only the clock, storage roots and provider are substituted. The real SSE
    # calendar reader uses the synthetic weekday calendar from handoff.automatic.
    run, instance, _, _, _ = automatic
    lake = case["lake"]
    # Include Nov 16 (PLAN - 14 trading days), as well as the dates of the reports.
    samples.calendar(lake, date(2026, 12, 23))
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(lake))
    monkeypatch.setattr(dc_index_review, "DEFAULT_LAKE_ROOT", str(lake))
    settings = replace(DEFAULT_DUCKDB_CONNECTION_SETTINGS, temp_directory=lake)
    monkeypatch.setattr(jobs, "read_calendar", lambda p, d: registry.read_calendar(p, d, read_settings=settings))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    class Reports:
        def tick(self, day, cursor=None):
            Clock.at = datetime.combine(day, datetime.min.time(), SHANGHAI) + timedelta(hours=1)
            repo = dg.Definitions(
                jobs=[jobs.daily_data_audit_summary_job], sensors=[jobs.daily_data_audit_summary_refresh_sensor],
            ).get_repository_def()
            context = dg.build_sensor_context(instance=instance, cursor=cursor, repository_def=repo)
            return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context)

        def revise(self, day, planned=PLAN, *, hour=10, minute=0, **kwargs):
            Clock.at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=SHANGHAI)
            # SqlRunStorage.add_run stores a naive UTC creation timestamp. The
            # SQLite fixture drops tzinfo without conversion when given local time.
            with freeze_time(Clock.at.astimezone(UTC)):
                return run(planned, **kwargs)

        def generate(self, day, *, fail=False, tags=None, hour=0, at=None, **options):
            Clock.at = at or datetime.combine(day + timedelta(days=1), datetime.min.time(), SHANGHAI) + timedelta(hours=hour)
            config = jobs.SummaryConfig(business_date=day.isoformat(), **options)
            result = jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance, run_config=dg.RunConfig(ops={"generate_data_audit_summary": config}),
                raise_on_error=not fail, tags=tags,
            )
            if fail:
                assert not result.success
                return result
            return metadata(instance, result.run_id)

    for module in (tracking, history, jobs):
        monkeypatch.setattr(module, "datetime", Clock)
    return Reports()


def test_failure_is_visible_without_changing_current_assets(reports, automatic, case):
    _, _, root, responses, calls = automatic
    before = reports.generate(MONDAY)
    responses[RECENT] = [NEW, RuntimeError("private"), NEW]
    failed = reports.revise(MONDAY)
    assert not failed.success
    assert calls == [RECENT, RECENT, samples.OLDER]
    prior = identities(case)
    saved = reports.generate(MONDAY)
    assert saved["summary"] == before["summary"] and saved["rows"] == before["rows"]
    section = saved["adj_factor_revision"]
    row = next(d for d in section["current"] if d["trade_date"] == RECENT)
    assert (row["different"], row["corrected"], row["recheck_pending"]) == (1, 1, 1)
    assert (row["file_status"], row["latest_status"], row["failed_step"]) == ("verified", "unverified", "recheck")
    assert row["raw"] == row["silver"] == "changed"
    assert section["pending"][0]["count"] == 1
    assert section["notifications"][0]["kind"] == "audit_failed"
    assert section["notifications"][0]["state"] == "open"
    assert calls == [RECENT, RECENT, samples.OLDER]
    assert not any(v in json.dumps(section) for v in ("private", str(case["lake"]), samples.CATL))
    digest = json.loads((root / failed.run_id / RECENT / "receipt.json").read_bytes())["result"]["difference_sha256"]
    assert reports.revise(
        MONDAY, hour=11, target_date=RECENT, resume_run_id=failed.run_id, difference_sha256=digest,
    ).success
    done = reports.generate(MONDAY)["adj_factor_revision"]
    assert not done["pending"] and done["totals"]["corrected"] == 1
    assert done["totals"]["recheck_pending"] == 0
    assert identities(case) == prior
    assert calls == [RECENT, RECENT, samples.OLDER, RECENT]


def test_cross_day_bulk_recheck_does_not_count_previous_writes(reports, automatic, case):
    _, _, root, responses, calls = automatic
    large = checks.bulk_sample(case["lake"])
    responses[RECENT] = [large, RuntimeError("timeout"), large]
    failed = reports.revise(MONDAY, target_date=RECENT)
    published = identities(case)
    first = reports.generate(MONDAY)["adj_factor_revision"]
    assert first["totals"] == {
        "different": 5402, "corrected": 5402, "review": 0, "repair_failed": 0, "recheck_pending": 5402,
    }
    assert first["pending"][0]["count"] == 5402
    carry = reports.generate(TUESDAY)["adj_factor_revision"]
    assert carry["pending"] == first["pending"] and carry["status"] == "not_run"
    assert [row["reason"] for row in carry["current"]] == ["not_run"]
    assert carry["notifications"][:-1] == first["notifications"]
    assert carry["notifications"][-1]["step"] == "not_run"
    digest = json.loads((root / failed.run_id / RECENT / "receipt.json").read_bytes())["result"]["difference_sha256"]
    fixed = reports.revise(TUESDAY, target_date=RECENT, resume_run_id=failed.run_id, difference_sha256=digest)
    assert fixed.success
    done = reports.generate(TUESDAY, revision_run_id=fixed.run_id)["adj_factor_revision"]
    assert not done["pending"] and done["totals"] == dict.fromkeys(revision.COUNTS)
    checked, missed = done["current"]
    assert checked["trade_date"] == RECENT and all(checked[k] == 0 for k in revision.COUNTS)
    assert missed["reason"] == "not_run"
    assert done["notifications"][0]["state"] == "resolved"
    assert reports.generate(MONDAY)["adj_factor_revision"] == first
    assert ".SZ" not in json.dumps([first, done])
    expected = {f"{i:06d}.SZ" for i in range(1, 5403)}
    for run, state in ((failed, "open"), (fixed, "resolved")):
        detail = checks.items(root, run.run_id)
        assert len(detail) == 5402 and {i["ts_code"] for i in detail if i["state"] == state} == expected
    for layer in (samples.raw_adj_factor_path, samples.silver_adj_factor_path):
        assert samples.rows(layer(case["lake"], RECENT)) == large
    assert published == identities(case) and calls == [RECENT] * 3


def test_one_layer_weekend_regular_and_new_difference(reports, automatic, case):
    _, _, _, responses, calls = automatic
    files(case["lake"], RECENT, OLD, NEW)
    responses[RECENT] = [NEW, OLD]
    saturday = FRIDAY + timedelta(days=1)
    assert reports.revise(saturday, target_date=RECENT).success
    friday = reports.generate(FRIDAY)["adj_factor_revision"]
    assert not friday["current"] and not friday["pending"]
    weekend = reports.generate(MONDAY)["adj_factor_revision"]
    row, = weekend["current"]
    assert row["processing_dates"] == [saturday.isoformat()] and row["planned_dates"] == [PLAN]
    assert row["raw"] == "changed" and row["silver"] == "unchanged"
    assert row["different"] == row["corrected"] == 1 and row["latest_status"] == "different"
    assert weekend["pending"][0]["count"] == 1
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    normal = reports.generate(MONDAY)["adj_factor_revision"]
    assert normal["status"] == "complete"
    target = next(row for row in normal["current"] if row["trade_date"] == handoff.FRIDAY)
    assert target["different"] == target["corrected"] == 0
    assert target["raw"] == target["silver"] == "unchanged"
    assert calls[:2] == [RECENT, RECENT]


def test_missing_stock_manual_retention_and_replay(reports, automatic, case):
    _, _, _, responses, calls = automatic
    decisions.suspension(case)
    files(case["lake"], RECENT, NEW, NEW)
    responses[RECENT] = [decisions.MISSING]
    result = reports.revise(MONDAY, target_date=RECENT)
    approval = decisions.decision(automatic, result)
    missing = reports.generate(MONDAY)["adj_factor_revision"]
    assert missing["totals"]["review"] == missing["totals"]["different"] == 1
    assert missing["notifications"][0]["kind"] == "manual_review"
    for hour in (10, 11):
        assert reports.revise(TUESDAY, hour=hour, target_date=RECENT, manual_decision=approval).success
        held = reports.generate(TUESDAY)["adj_factor_revision"]
        assert not held["evidence"]["plan_checks"]  # A retention decision or its replay is not a comparison.
        row, missed = held["current"]
        assert missed["reason"] == held["status"] == "not_run"
        assert len(row["history"]) == 1
        assert row["different"] is None and row["review"] == row["corrected"] == 0 and row["retained"] == 1
        assert not held["pending"] and "reviewer" not in json.dumps(held)
        notice, open_plan = held["notifications"]
        assert open_plan["step"] == "not_run" and open_plan["state"] == "open"
        assert notice["retained"] and notice["state"] == "resolved"
    assert calls == [RECENT]


def test_late_refresh_failure_retry_and_equal_time_cursor(reports, automatic):
    _, instance, root, _, _ = automatic
    before = reports.generate(MONDAY)
    old_id = instance.get_runs(filters=dg.RunsFilter(job_name=jobs.SUMMARY_JOB))[0].run_id
    first = reports.revise(MONDAY, target_date=RECENT)
    second = reports.revise(MONDAY, target_date=samples.OLDER)
    assert first.success and second.success
    tick = reports.tick(TUESDAY)
    request, = tick.run_requests
    assert first.run_id in request.run_key and not json.loads(tick.cursor).get("revision_after")
    path = root / first.run_id / RECENT / "receipt.json"
    saved = path.read_bytes()
    path.write_bytes(b"{}")
    failed = reports.generate(MONDAY, revision_run_id=first.run_id, fail=True, tags={jobs.RUN_KEY_TAG: request.run_key})
    assert jobs.read_summary(instance, MONDAY) == before
    retry = reports.tick(TUESDAY, tick.cursor)
    assert not retry.run_requests and failed.run_id in retry.skip_message and first.run_id in retry.skip_message
    assert not json.loads(retry.cursor).get("revision_after")
    path.write_bytes(saved)
    fresh = reports.generate(MONDAY, revision_run_id=first.run_id)
    assert fresh["adj_factor_revision"]["evidence"]["runs"] == [first.run_id, second.run_id]
    assert all(fresh[k] == v for k, v in before.items() if k not in {"generated_at", "adj_factor_revision"})
    assert metadata(instance, old_id) == before
    a = reports.tick(TUESDAY, retry.cursor)
    b = reports.tick(TUESDAY, a.cursor)
    assert not a.run_requests and not b.run_requests
    p, q = (json.loads(t.cursor)["revision_after"] for t in (a, b))
    assert p[0] == q[0] and p[1] < q[1]
    assert json.loads(reports.tick(TUESDAY, b.cursor).cursor)["revision_after"] == q


def test_first_scheduled_report_detects_a_missing_plan_without_a_revision_event(reports, automatic):
    # §30.10: first scheduled plan Dec 15. The Dec 16 midnight report is for Dec 15.
    _, instance, _, _, calls = automatic
    with dg.build_schedule_context(scheduled_execution_time=datetime(2026, 12, 16, tzinfo=SHANGHAI)) as context:
        request = jobs.daily_data_audit_summary_schedule(context)
    config = request.run_config["ops"]["generate_data_audit_summary"]["config"]
    assert config["business_date"] == "2026-12-15"
    result = reports.generate(date.fromisoformat(config["business_date"]), tags=request.tags,
                              **{k: v for k, v in config.items() if k != "business_date"})
    section = result["adj_factor_revision"]
    assert section["status"] == "not_run"
    row, = section["current"]
    assert row["trade_date"] is None and row["planned_dates"] == ["2026-12-15"]
    assert row["reason"] == row["failed_step"] == "not_run"
    assert section["totals"] == dict.fromkeys(("different", "corrected", "review", "repair_failed", "recheck_pending"))
    notice, = section["notifications"]
    assert (notice["scope"], notice["date"], notice["step"], notice["state"]) == ("plan", handoff.SECOND, "not_run", "open")
    assert notice["count"] is None and notice["evidence"] == {"run_id": None}
    assert not calls and not section["evidence"]["runs"] and not section["pending"]
    # Compare asset observations at the same time. A later refresh updates observed_at.
    for later in (reports.generate(TUESDAY, changed_asset_keys=[jobs.RAW_CLASSIFICATION]),
                  reports.generate(TUESDAY)):
        assert later["adj_factor_revision"]["notifications"] == [notice]
        assert later["rows"] == result["rows"] and later["summary"] == result["summary"]
    reports.generate(TUESDAY, revision_run_id="nonexistent", fail=True)
    assert jobs.read_summary(instance, TUESDAY) == later


def test_first_obligation_clock_in_the_real_report(reports, automatic):
    assert reports.generate(MONDAY)["adj_factor_revision"]["status"] == "not_enabled"
    before = datetime(2026, 12, 15, 0, 13, 59, tzinfo=SHANGHAI)
    early = reports.generate(TUESDAY, at=before)["adj_factor_revision"]
    assert early["status"] == "not_due" and not early["notifications"]
    due = reports.generate(TUESDAY, at=before + timedelta(seconds=1))["adj_factor_revision"]
    assert due["status"] == "not_run"
    assert due["notifications"][0]["first_seen"] == "2026-12-15T00:14:00+08:00"
    assert reports.generate(TUESDAY)["adj_factor_revision"]["notifications"] == due["notifications"]


@pytest.mark.parametrize("scheduled", [False, True])
def test_regular_scope_is_independent_of_old_and_single_attempts(reports, automatic, scheduled):
    _, _, _, responses, calls = automatic
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    responses[RECENT] = [RuntimeError("earlier plan")]
    assert not reports.revise(TUESDAY, hour=1, target_date=RECENT).success
    before = reports.generate(TUESDAY)["adj_factor_revision"]
    assert before["last_attempt"]["status"] == "FAILURE" and before["status"] == "not_run"
    assert before["pending"] and before["notifications"][-1]["step"] == "not_run"
    tags = {"dagster/schedule_name": "raw_adj_factor_revision_audit_schedule"} if scheduled else {}
    assert reports.revise(TUESDAY, handoff.SECOND, tags=tags).success
    # A later, failed ad hoc check must remain visible without changing the whole plan.
    responses[handoff.NOV25] = [RuntimeError("single date")]
    assert not reports.revise(TUESDAY, handoff.SECOND, hour=11, target_date=handoff.NOV25).success
    section = reports.generate(TUESDAY)["adj_factor_revision"]
    assert section["status"] == "complete" and section["last_attempt"]["status"] == "FAILURE"
    assert {handoff.FIRST, handoff.NOV25} <= set(calls)
    assert all(n["step"] != "not_run" for n in section["notifications"])
    assert any(row["trade_date"] == handoff.NOV25 and row["failed_step"] == "prepare" for row in section["current"])


def test_individual_coverage_and_empty_registration_are_distinct(reports, automatic):
    _, instance, _, _, calls = automatic
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    calls.clear()
    for hour, target in enumerate((handoff.FIRST, handoff.NOV25), 1):
        assert reports.revise(TUESDAY, handoff.SECOND, hour=hour, target_date=target).success
        single = reports.generate(TUESDAY)["adj_factor_revision"]
        assert single["status"] == "not_run" and len(single["current"]) == hour + 1
    # Both dates were already compared. Real plan_revision verifies the coverage,
    # registers the regular plan and intentionally issues no more requests.
    regular = reports.revise(TUESDAY, handoff.SECOND)
    assert regular.success and not checks.summary(instance, regular)["days"]
    section = reports.generate(TUESDAY, revision_run_id=regular.run_id)["adj_factor_revision"]
    assert section["status"] == "complete" and not section["notifications"]
    assert [r["trade_date"] for r in section["current"]] == [handoff.FIRST, handoff.NOV25]
    assert [(c["trade_date"], c["interval"]) for c in section["evidence"]["plan_checks"]] == [
        ("2026-12-14", 1), ("2026-11-25", 14),
    ]
    assert all(c["receipt"]["run_id"] != regular.run_id for c in section["evidence"]["plan_checks"])
    assert calls == [handoff.FIRST, handoff.NOV25]


def test_empty_success_does_not_hide_a_failed_registered_plan(reports, automatic):
    _, instance, _, responses, calls = automatic
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    responses[handoff.NOV25] = [RuntimeError("unavailable")]
    assert not reports.revise(TUESDAY, handoff.SECOND, hour=1).success
    assert reports.revise(TUESDAY, handoff.SECOND, hour=2, target_date=handoff.FIRST).success
    assert reports.generate(TUESDAY)["adj_factor_revision"]["status"] == "incomplete"
    repeat = reports.revise(TUESDAY, handoff.SECOND, hour=3)
    assert repeat.success and not checks.summary(instance, repeat)["days"]
    section = reports.generate(TUESDAY)["adj_factor_revision"]
    assert section["status"] == "incomplete" and section["last_attempt"]["status"] == "SUCCESS"
    assert section["pending"][0]["trade_date"] == handoff.NOV25 and calls.count(handoff.NOV25) == 1


def test_real_full_retry_after_interrupted_registration(reports, automatic, monkeypatch):
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    begin = tracking.RevisionTracking.begin

    def stop(self, *args):
        begin(self, *args)
        raise RuntimeError("interrupted before receipts")

    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "begin", stop)
        assert not reports.revise(TUESDAY, handoff.SECOND, hour=1).success
    assert reports.revise(TUESDAY, handoff.SECOND, hour=2).success
    section = reports.generate(TUESDAY)["adj_factor_revision"]
    assert section["status"] == "complete" and not section["pending"]
    assert {r["trade_date"] for r in section["current"]} == {handoff.FIRST, handoff.NOV25}


@pytest.mark.parametrize("submitted,started", [(False, False), (True, False), (True, True)])
def test_late_submission_and_cross_midnight_queue_are_distinct(reports, automatic, submitted, started):
    # In SQLite use the same naive UTC representation as DG. Only the creation
    # and run start vary. The operation and both receipts are really from Dec 16.
    _, instance, _, _, _ = automatic
    late = reports.revise(WEDNESDAY, handoff.SECOND, hour=1)
    assert late.success
    if submitted:
        table = revision.RunsTable
        created = datetime(2026, 12, 15, 15, 59, tzinfo=UTC)
        times = {"create_timestamp": created.replace(tzinfo=None)}
        if started:
            times["start_time"] = created.timestamp() + 1
        with instance.run_storage.connect() as db:
            db.execute(table.update().where(table.c.run_id == late.run_id).values(**times))
            db.commit()
    earlier = reports.generate(TUESDAY, at=datetime(2026, 12, 15, 23, 58, tzinfo=SHANGHAI))
    assert earlier["adj_factor_revision"]["status"] == "not_run"
    for hour in (0, 2):
        section = reports.generate(TUESDAY, hour=hour)["adj_factor_revision"]
        assert section["status"] == ("running" if submitted else "not_run")
        assert not section["evidence"]["runs"] and not section["evidence"]["receipts"]
        assert [r["reason"] for r in section["current"]] == ([] if submitted else ["not_run"])
    assert reports.generate(TUESDAY, revision_run_id=late.run_id, fail=True)
    assert reports.revise(WEDNESDAY, handoff.THIRD, hour=2).success
    next_day = reports.generate(WEDNESDAY)["adj_factor_revision"]
    assert next_day["status"] == "complete" and late.run_id in next_day["evidence"]["runs"]
    old = [r for r in next_day["current"] if handoff.SECOND in r["planned_dates"]]
    assert {r["trade_date"] for r in old} == {handoff.FIRST, handoff.NOV25}
    assert all(r["processing_dates"] == [handoff.THIRD] for r in old)
    assert reports.generate(TUESDAY, hour=3)["adj_factor_revision"]["status"] == section["status"]


def test_late_finish_refreshes_original_day_after_midnight(reports, automatic):
    _, instance, _, _, _ = automatic
    run = reports.revise(TUESDAY, handoff.SECOND, hour=23, minute=59)
    table = revision.RunsTable
    with instance.run_storage.connect() as db:
        db.execute(table.update().where(table.c.run_id == run.run_id)
                   .values(end_time=datetime(2026, 12, 16, 0, 1, tzinfo=SHANGHAI).timestamp()))
        db.commit()
    first = reports.generate(TUESDAY)["adj_factor_revision"]
    assert first["status"] == "running" and not first["current"]
    later = reports.generate(TUESDAY, revision_run_id=run.run_id, hour=1)["adj_factor_revision"]
    assert later["status"] == "complete" and later["evidence"]["runs"] == [run.run_id]
    assert all(row["processing_dates"] == [handoff.SECOND] for row in later["current"])


def test_unknown_calendar_does_not_become_a_missed_plan(reports, automatic, case):
    _, instance, _, _, _ = automatic
    at = datetime(2026, 12, 16, tzinfo=SHANGHAI)
    for calendar in ({TUESDAY: True}, {FRIDAY: True, MONDAY: None, TUESDAY: True}):
        report = revision.revision_report(instance, case["lake"], TUESDAY, calendar, at)
        assert report["status"] == "unavailable" and not report["notifications"]
    samples.calendar(case["lake"], date(2026, 12, 23), exclude=[TUESDAY])
    assert reports.generate(TUESDAY, fail=True)
    assert reports.generate(date(2026, 12, 19), fail=True)
    assert not jobs.read_summary(instance, TUESDAY)


def test_no_daily_obligation_until_enabled_and_no_first_report(reports, automatic, case):
    _, instance, root, _, _ = automatic
    cal = jobs.read_calendar(case["lake"], MONDAY)
    at = datetime(2026, 12, 15, 1, tzinfo=SHANGHAI)

    def report():
        return revision.revision_report(instance, case["lake"], MONDAY, cal, at)

    assert report()["status"] == "not_enabled" and not report()["notifications"]
    run = reports.revise(MONDAY, handoff.FIRST, target_date=handoff.FRIDAY)
    assert run.success
    assert not reports.tick(TUESDAY).run_requests
    assert reports.generate(MONDAY, revision_run_id=run.run_id, fail=True)
    assert report()["status"] == "not_enabled" and not report()["notifications"]
    assert revision.next_revision(instance, {}, cal, at, root.parent.parent)[0] == MONDAY
    del cal[MONDAY]
    with pytest.raises(revision.CalendarGap, match=handoff.FIRST):
        revision.next_revision(instance, {}, cal, at, root.parent.parent)
    assert report()["status"] == "unavailable"


def test_interrupted_after_receipt_only_confirmed_once(reports, automatic, monkeypatch):
    _, instance, root, responses, calls = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "finish", lambda self: 1 / 0)
        stopped = reports.revise(MONDAY, target_date=RECENT)
    assert not stopped.success
    path = root / stopped.run_id / RECENT / "receipt.json"
    data = path.read_bytes()
    partial = reports.generate(MONDAY)["adj_factor_revision"]
    assert partial["status"] == "not_enabled" and partial["last_attempt"]["status"] == "FAILURE"
    assert partial["current"][0]["reason"] == "unmerged" and not partial["pending"]
    assert partial["totals"]["corrected"] is None
    assert not partial["evidence"]["confirmed"] and partial["notifications"][0]["step"] == "interrupted"
    assert not partial["evidence"]["plan_checks"]
    recovered = reports.revise(TUESDAY, target_date=samples.OLDER)
    assert recovered.success and checks.summary(instance, recovered)["recovered"][0]["run_id"] == stopped.run_id
    report = reports.generate(TUESDAY)["adj_factor_revision"]
    assert report["pending"][0]["count"] == 1 and report["pending"][0]["trade_date"] == RECENT
    late, = [c for c in report["evidence"]["plan_checks"] if c["trade_date"] == RECENT]
    assert late["receipt"]["run_id"] == stopped.run_id
    assert late["observed_at"] == json.loads(data)["observed_at"][-1]
    checked, missed = report["current"]
    assert checked["trade_date"] == samples.OLDER and checked["corrected"] == 0
    assert missed["reason"] == "not_run" and report["totals"]["corrected"] is None
    assert calls == [RECENT, RECENT, samples.OLDER] and path.read_bytes() == data
    assert reports.generate(MONDAY)["adj_factor_revision"] == partial


@pytest.mark.parametrize("name", ["receipt.json", "items.parquet", "attempt.json", "missing"])
def test_one_bad_proof_preserves_report_and_confirmed_pending(name, reports, automatic):
    _, _, root, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    failed = reports.revise(MONDAY)
    before = reports.generate(MONDAY)
    folder = root / failed.run_id
    path = folder / name if name == "attempt.json" else folder / RECENT / name
    if name == "missing":
        (folder / RECENT / "receipt.json").unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
    now = reports.generate(MONDAY)
    assert now["summary"] == before["summary"] and now["rows"] == before["rows"]
    section = now["adj_factor_revision"]
    assert section["status"] == "unavailable"
    assert section["pending"][0]["count"] == 1 and section["totals"]["corrected"] is None
    if name != "attempt.json":
        assert next(r for r in section["current"] if r["trade_date"] == samples.OLDER)["different"] == 0
    assert not any(n["state"] == "resolved" for n in section["notifications"])
    reports.generate(MONDAY, revision_run_id=failed.run_id, fail=True)


def test_cross_midnight_prior_failure_kept_and_no_live_receipt_read(reports, automatic, monkeypatch):
    _, instance, _, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    run = reports.revise(FRIDAY, hour=23, minute=59, target_date=RECENT)
    # Only adjust the terminal timestamp in this ephemeral Dagster instance.
    end = datetime(2026, 12, 12, 0, 2, tzinfo=SHANGHAI).timestamp()
    table = revision.RunsTable
    with instance.run_storage.connect() as db:
        db.execute(table.update().where(table.c.run_id == run.run_id).values(end_time=end))
        db.commit()
    pending = reports.generate(FRIDAY)["adj_factor_revision"]
    assert pending["status"] == "not_enabled" and pending["last_attempt"]["status"] == "STARTED"
    friday = reports.generate(FRIDAY, hour=1)["adj_factor_revision"]
    assert friday["last_attempt"]["processing_date"] == handoff.FRIDAY
    assert friday["pending"][0]["count"] == 1
    monday = reports.generate(MONDAY)["adj_factor_revision"]
    assert not monday["current"] and monday["pending"] == friday["pending"]
    reports.generate(MONDAY, revision_run_id=run.run_id, fail=True)
    with instance.run_storage.connect() as db:
        db.execute(table.update().where(table.c.run_id == run.run_id).values(status="STARTED", end_time=None))
        db.commit()
    monkeypatch.setattr(revision, "_attempt", lambda *args: pytest.fail("in progress"))
    running = reports.generate(FRIDAY)["adj_factor_revision"]
    assert running["last_attempt"]["status"] == "STARTED" and running["status"] == "not_enabled"
    assert not running["current"] and not running["notifications"]


def test_same_day_success_then_source_failure_keeps_old_rows(reports, automatic):
    _, _, _, responses, _ = automatic
    assert reports.revise(MONDAY, target_date=RECENT).success
    responses[samples.OLDER] = [RuntimeError("private")]
    assert not reports.revise(MONDAY, hour=11, target_date=samples.OLDER).success
    section = reports.generate(MONDAY)["adj_factor_revision"]
    assert section["last_attempt"]["status"] == "FAILURE" and section["status"] == "not_enabled"
    ok, failed = section["current"]
    assert ok["corrected"] == 1 and failed["failed_step"] == "prepare"
    assert all(failed[k] is None for k in revision.COUNTS)
    assert section["notifications"][0]["kind"] == "audit_failed"
    assert section["totals"]["different"] is None and "private" not in json.dumps(section)


def revision_job(case):
    return dg.Definitions(jobs=[checks.raw_adj_factor_revision_audit_job], resources={
        "lake_root": checks.LakeRootResource(root_path=str(case["lake"])),
        "tushare": checks.TushareResource(token="isolated"),
    }).resolve_job_def(revision.JOB)


def test_unknown_submitted_scope_keeps_verified_pending(reports, automatic, case):
    _, instance, _, responses, _ = automatic
    responses[RECENT] = [RuntimeError("failed request")]
    first = reports.revise(MONDAY, target_date=RECENT)
    assert not first.success
    before = reports.generate(MONDAY)["adj_factor_revision"]
    assert before["pending"][0]["trade_date"] == RECENT
    # Deliberately malformed request. The approved pair is [1, 14].
    with freeze_time(datetime(2026, 12, 15, 1, tzinfo=UTC)):
        instance.create_run_for_job(revision_job(case), run_config={"ops": {revision.OP: {"config": {
            "planned_date": handoff.SECOND, "intervals": [1],
        }}}})
    section = reports.generate(TUESDAY)["adj_factor_revision"]
    assert section["status"] == "unavailable"
    assert section["pending"] == before["pending"]
    assert section["evidence"]["confirmed"] == before["evidence"]["confirmed"]
    assert all(n["step"] != "not_run" and n["state"] != "resolved" for n in section["notifications"])


def test_queued_single_then_regular_cancellation_after_success(reports, automatic, case):
    _, instance, _, _, _ = automatic
    job = revision_job(case)
    with freeze_time(datetime(2026, 12, 15, 1, tzinfo=UTC)):
        single = instance.create_run_for_job(job, run_config={"ops": {revision.OP: {"config": {
            "planned_date": handoff.SECOND, "target_date": handoff.NOV25,
        }}}})
        assert reports.generate(TUESDAY)["adj_factor_revision"]["status"] == "not_run"
        instance.report_run_canceled(single)
    assert reports.revise(TUESDAY, handoff.SECOND).success
    assert reports.generate(TUESDAY)["adj_factor_revision"]["status"] == "complete"
    with freeze_time(datetime(2026, 12, 15, 3, tzinfo=UTC)):
        regular = instance.create_run_for_job(job, run_config={"ops": {revision.OP: {"config": {
            "planned_date": handoff.SECOND,
        }}}})
        assert reports.generate(TUESDAY)["adj_factor_revision"]["status"] == "running"
        instance.report_run_canceled(regular)
    section = reports.generate(TUESDAY)["adj_factor_revision"]
    assert section["status"] == "incomplete" and section["last_attempt"]["status"] == "CANCELED"
    assert {n["evidence"]["run_id"] for n in section["notifications"]} == {single.run_id, regular.run_id}


def test_inherited_cancel_and_waiting_in_queue_never_erase_pending(reports, automatic, case):
    _, instance, _, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = reports.revise(MONDAY, target_date=RECENT)
    parent = instance.get_run_by_id(first.run_id)
    job = revision_job(case)
    with freeze_time(datetime(2026, 12, 14, 16, tzinfo=SHANGHAI).astimezone(UTC)):
        child = instance.create_run_for_job(job, run_config=parent.run_config, tags=parent.tags,
                                            parent_run_id=parent.run_id, root_run_id=parent.run_id)
        queued = instance.create_run_for_job(job, run_config={"ops": {revision.OP: {"config": {
            "planned_date": handoff.FIRST,
        }}}})
        assert reports.generate(MONDAY)["adj_factor_revision"]["status"] == "running"
        instance.report_run_canceled(queued)
        instance.report_run_canceled(child)
    current = reports.generate(MONDAY)["adj_factor_revision"]
    assert current["last_attempt"]["status"] == "CANCELED"
    assert current["evidence"]["confirmed"]["run_id"] == first.run_id
    assert current["pending"][0]["count"] == 1
    assert reports.generate(TUESDAY)["adj_factor_revision"]["pending"] == current["pending"]


def test_two_planned_dates_same_stock_and_recheck_changes_again(reports, automatic, case):
    _, _, _, responses, calls = automatic
    samples.calendar(case["lake"], date(2026, 12, 31))
    files(case["lake"], handoff.FRIDAY, OLD, OLD)
    responses[handoff.FRIDAY] = [NEW, RuntimeError("timeout"), OLD]
    assert not reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    reports.generate(MONDAY)
    later = date(2026, 12, 31)
    assert reports.revise(later, later.isoformat()).success
    report = reports.generate(later)["adj_factor_revision"]
    row, = [r for r in report["current"] if r["trade_date"] == handoff.FRIDAY]
    assert row["planned_dates"] == [handoff.FIRST, later.isoformat()]
    proof = [c for c in report["evidence"]["plan_checks"] if c["trade_date"] == handoff.FRIDAY]
    assert {(c["planned_date"], c["interval"]) for c in proof} == {("2026-12-14", 1), ("2026-12-31", 14)}
    assert proof[0]["receipt"] == proof[1]["receipt"]
    assert row["different"] == 1 and row["corrected"] == row["recheck_pending"] == 0
    assert row["latest_status"] == "different"
    assert all(n["state"] == "resolved" for n in report["notifications"])
    assert any(p["next_steps"] == ["deferred"] and p["count"] is None for p in report["pending"])
    assert calls.count(handoff.FRIDAY) == 3


def test_partial_publication_then_resume(reports, automatic, case, monkeypatch):
    _, _, _, _, calls = automatic
    files(case["lake"], handoff.FRIDAY, OLD, OLD)
    checkpoint = history._checkpoint

    def stop(path, data):
        if path.name == "raw-publication.json" and data["phase"] == "verified":
            raise RuntimeError("after Raw replacement")
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(history, "_checkpoint", stop)
        assert not reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    before = reports.generate(MONDAY)["adj_factor_revision"]
    row = next(r for r in before["current"] if r["trade_date"] == handoff.FRIDAY)
    assert row["raw"] == "replaced" and row["silver"] == "not_started"
    assert row["corrected"] == 0 and row["repair_failed"] == 1
    assert before["notifications"][0]["kind"] == "repair_failed"
    assert reports.revise(TUESDAY, handoff.SECOND).success
    after = reports.generate(TUESDAY)["adj_factor_revision"]
    assert after["totals"]["corrected"] == 1 and after["totals"]["repair_failed"] == 0
    assert after["notifications"][0]["state"] == "resolved" and calls.count(handoff.FRIDAY) == 2


def test_retained_and_pending_decisions_are_separate(reports, automatic, case):
    decisions.historical(case, automatic)
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    day = decisions.NOV20
    path = samples.silver_stock_suspend_daily_path(case["lake"], day)
    path.rename(path.with_suffix(".unavailable"))
    reports.revise(MONDAY, "2026-12-10", hour=13, target_date=day)
    before = reports.generate(MONDAY)["adj_factor_revision"]
    row = next(r for r in before["current"] if r["trade_date"] == day)
    assert row["retained"] == row["review"] == 5 and row["different"] == 10
    assert before["pending"][0]["count"] == 5
    decisions.suspension(case, day=day, codes=decisions.HALTED)
    assert reports.revise(TUESDAY, "2026-12-10", target_date=day).success
    after = reports.generate(TUESDAY)["adj_factor_revision"]
    assert after["current"][0]["retained"] == 10
    assert not after["pending"] and after["notifications"][0]["state"] == "resolved"


def test_missing_receipt_does_not_publish_or_rewrite_source(reports, automatic, case, monkeypatch):
    _, _, root, _, calls = automatic
    checkpoint = tracking._checkpoint

    def interrupt(path, data):
        if path.name == "receipt.json":
            raise RuntimeError("before receipt")
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(tracking, "_checkpoint", interrupt)
        stopped = reports.revise(MONDAY, target_date=RECENT)
    published = identities(case)
    partial = reports.generate(MONDAY)["adj_factor_revision"]
    assert partial["status"] == "unavailable" and partial["totals"]["corrected"] is None
    assert not partial["evidence"]["plan_checks"]
    assert not (root / stopped.run_id / RECENT / "receipt.json").exists()
    assert calls == [RECENT, RECENT] and identities(case) == published
    assert reports.revise(TUESDAY, target_date=samples.OLDER).success
    assert (root / stopped.run_id / RECENT / "receipt.json").exists()
    assert reports.generate(MONDAY)["adj_factor_revision"] == partial
    later = reports.generate(TUESDAY)["adj_factor_revision"]
    assert later["current"][0]["corrected"] == 0 and later["status"] == "not_run"
    assert later["totals"]["corrected"] is None


def test_board_and_incremental_refresh_include_real_revision(reports, automatic, case):
    _, instance, _, _, _ = automatic
    raw = jobs.RAW_CLASSIFICATION
    day, target = jobs.BASELINE_DAY, "2026-11-18"
    samples.calendar(case["lake"], date(2026, 11, 25))
    files(case["lake"], target, OLD, OLD)
    instance.add_dynamic_partitions(samples.ADJ_FACTOR_PARTITION_SET, [target])
    # Same asset/check contract as the board confirmation workflow in test_daily_data_audit_evidence.
    with freeze_time(datetime(2026, 11, 19, 17, tzinfo=SHANGHAI)):
        assert evidence._materialize(
            instance, digest=evidence.DIGEST, key=raw, partition=day.isoformat(),
            checks=[(jobs.BOARD_CHECKS[raw], True)],
            published={"goldenshare/tushare_source_fingerprint": evidence.DIGEST},
            check_metadata={"goldenshare/board_classification_codes": [
                {"category": "行业板块", "code": "BK0101.DC", "name": "行业样本"},
                {"category": "地域板块", "code": "BK0201.DC", "name": "地域样本"},
                {"category": "概念板块", "code": "BK0301.DC", "name": "概念样本"},
            ]},
        ).success
    baseline = reports.generate(day, use_board_history=True)
    run = reports.revise(day, day.isoformat(), target_date=target)
    confirm = evidence.daily_data_audit_board_confirm_job.execute_in_process(
        instance=instance, run_config={"ops": {"save_dc_index_standard": {"config": {
            "business_date": day.isoformat(), "requested_by": "isolated-test", "use_history": True,
        }}}},
    )
    assert confirm.success and run.success
    board = reports.generate(day, changed_asset_keys=[raw], board_confirmation_run_id=confirm.run_id)
    assert board["board_standard_version"] == confirm.run_id
    assert not baseline["adj_factor_revision"]["current"]
    assert board["adj_factor_revision"]["totals"]["corrected"] == 1
    assert reports.generate(day, changed_asset_keys=[raw])["adj_factor_revision"] == board["adj_factor_revision"]
    assert reports.generate(day, revision_run_id=run.run_id)["adj_factor_revision"] == board["adj_factor_revision"]
    assert reports.generate(day)["adj_factor_revision"] == board["adj_factor_revision"]


def test_two_reasons_for_one_stock_and_reused_item_evidence(reports, automatic, case, monkeypatch):
    _, _, _, responses, _ = automatic
    decisions.suspension(case, codes=(samples.CATL,))
    responses[RECENT] = [NEW, {samples.SPDB: 17.3771}, RuntimeError("offline")]
    assert reports.revise(MONDAY, target_date=RECENT).success
    report = reports.generate(MONDAY)["adj_factor_revision"]
    assert report["pending"][0]["reasons"] == ["source_missing", "value"]
    assert report["pending"][0]["count"] == report["totals"]["review"] == report["totals"]["different"] == 1
    row, = report["current"]
    assert row["latest_status"] == "missing" and row["corrected"] == 1 and row["recheck_pending"] == 0
    assert not reports.revise(MONDAY, hour=11, target_date=RECENT).success
    read = []
    verify = revision._verified_file

    def record(path, digest):
        read.append(path)
        return verify(path, digest)

    monkeypatch.setattr(revision, "_verified_file", record)
    again = reports.generate(MONDAY)["adj_factor_revision"]
    assert len([p for p in read if p.name == "items.parquet"]) == 1
    assert {n["kind"] for n in again["notifications"]} == {"manual_review", "audit_failed"}
    assert again["pending"][0]["count"] is None


def test_missing_plan_calendar_and_recovery_without_invented_targets(reports, case, automatic):
    _, _, _, _, calls = automatic
    samples.calendar(case["lake"], date(2026, 12, 23), exclude=[date(2026, 11, 26)])
    assert not reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    earlier = reports.generate(MONDAY)["adj_factor_revision"]
    assert not calls and earlier["pending"][0]["trade_date"] is None
    assert earlier["current"][0]["planned_dates"] == [handoff.FIRST]
    assert earlier["notifications"][0]["scope"] == "plan" and earlier["notifications"][0]["step"] == "calendar"
    samples.calendar(case["lake"], date(2026, 12, 23))
    assert reports.revise(TUESDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    after = reports.generate(TUESDAY)["adj_factor_revision"]
    assert not after["pending"] and after["notifications"][0]["state"] == "resolved"


def test_broken_original_scope_when_rebuilding_without_prior_report(reports, automatic):
    _, _, root, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    failed = reports.revise(MONDAY, target_date=RECENT)
    after = reports.revise(TUESDAY, target_date=samples.OLDER)
    assert after.success
    report = reports.generate(TUESDAY)["adj_factor_revision"]
    assert report["pending"][0]["count"] == 1 and report["notifications"][0]["step"] == "recheck"
    assert failed.run_id == report["notifications"][0]["evidence"]["run_id"]
    (root / failed.run_id / RECENT / "items.parquet").write_bytes(b"")
    damaged = reports.generate(TUESDAY)["adj_factor_revision"]
    assert damaged["status"] == "unavailable" and damaged["pending"][0]["count"] == 1
    assert any(r["trade_date"] == samples.OLDER and r["different"] == 0 for r in damaged["current"])


def test_verified_base_survives_broken_later_attempt_without_any_saved_report(reports, automatic):
    _, _, root, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = reports.revise(MONDAY, target_date=RECENT)
    later = reports.revise(TUESDAY, target_date=samples.OLDER)
    (root / later.run_id / "attempt.json").write_bytes(b"{}")
    result = reports.generate(TUESDAY)["adj_factor_revision"]
    assert result["status"] == "unavailable" and result["evidence"]["confirmed"]["run_id"] == first.run_id
    assert result["pending"][0]["count"] == 1 and result["pending"][0]["trade_date"] == RECENT


def test_queued_refresh_is_not_resubmitted_and_cannot_acknowledge_a_revision(reports, automatic):
    _, instance, _, _, _ = automatic
    reports.generate(MONDAY)
    run = reports.revise(MONDAY, target_date=RECENT)
    tick = reports.tick(TUESDAY)
    request, = tick.run_requests
    queued = instance.create_run_for_job(
        jobs.daily_data_audit_summary_job, tags={jobs.RUN_KEY_TAG: request.run_key}, run_config=request.run_config,
    )
    waiting = reports.tick(TUESDAY, tick.cursor)
    assert not waiting.run_requests and "revision_after" not in json.loads(waiting.cursor)
    instance.report_run_canceled(queued)
    canceled = reports.tick(TUESDAY, waiting.cursor)
    assert not canceled.run_requests and run.run_id in canceled.skip_message and queued.run_id in canceled.skip_message
    assert "revision_after" not in json.loads(canceled.cursor)


@pytest.fixture
def january_reports(reports, automatic, case, monkeypatch):
    # Same 21-day pilot and real scheduler selection as the isolated job tests.
    _, instance, _, _, calls = automatic
    scheduled.older_calendar(case["lake"])
    monkeypatch.setattr(handoff.ops, "datetime", tracking.datetime)
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    days = ["2026-12-31", "2027-01-04", "2026-11-02", "2026-11-03"]
    for day in days:
        values = OLD if day == "2026-11-02" else NEW
        files(case["lake"], day, values, values)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, days)
    assert reports.revise(MONDAY, handoff.FIRST, first_planned_date=handoff.FIRST).success
    calls.clear()
    return reports


@pytest.mark.parametrize("mode", ["disabled", "enabled", "recovered"])
def test_older_report_preserves_only_regular_proofs(january_reports, automatic, monkeypatch, mode):
    reports = january_reports
    _, instance, root, responses, calls = automatic
    planned = date(2027, 1, 4)
    if mode == "disabled":
        monkeypatch.setattr(planning, "OLDER_REVIEW_START", None)
    responses["2026-11-03"] = [RuntimeError("historical source unavailable")]
    with monkeypatch.context() as patch:
        if mode == "recovered":
            patch.setattr(tracking.RevisionTracking, "finish", scheduled.stop_before_output)
        original = reports.revise(planned, "2027-01-04", tags=scheduled.SCHEDULED)
    assert original.success == (mode != "recovered")
    final = (reports.revise(planned, "2027-01-04", hour=11, tags=scheduled.SCHEDULED)
             if mode == "recovered" else original)
    data = checks.summary(instance, final)
    assert final.success and data["registered_through"] == "2027-01-04" and not data["coverage"]
    assert set(data["retained"]) == {"2026-11-19", "2026-11-20"}
    # All weekday registrations from Dec 15 through 31 were deliberately missed.
    # T+1 maps to Dec 14–30, T+14 to Nov 25–Dec 11. Dec 14 was just compared.
    pending = {f"2026-12-{n:02}" for n in (1, 2, 3, 4, 7, 8, 9, 10, 11, 15, 16, 17, 18, 21, 22, 23, 24, 25, 28, 29, 30)}
    pending.update({"2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30"})
    assert set(data["pending"]) == pending
    extra = [] if mode == "disabled" else ["2026-11-02", "2026-11-03"]
    assert calls == ["2026-12-31", "2026-12-14", *extra]
    if extra:
        assert data["older_review"]["days"][extra[0]]["counts"] == {"value": 1}
        assert data["older_review"]["incomplete"][extra[1]]["failed_step"] == "source"
        # No consumer may need historical detail files to release regular proofs.
        (root / original.run_id / "older_review" / extra[0] / "differences.parquet").unlink()
    section = reports.generate(planned)["adj_factor_revision"]
    assert section["status"] == "complete"
    assert {row["trade_date"] for row in section["pending"]} == pending
    assert {row["trade_date"] for row in section["current"]} == {"2026-12-31", "2026-12-14"}
    assert not section["notifications"] and not section["totals"]["different"]
    evidence = section["evidence"]
    assert set(evidence["receipts"]) == {"2026-12-31", "2026-12-14"}
    assert {(c["planned_date"], c["trade_date"], c["interval"]) for c in evidence["plan_checks"]} == {
        ("2027-01-04", "2026-12-31", 1), ("2027-01-04", "2026-12-14", 14),
        ("2026-12-15", "2026-12-14", 1),
    }
    assert all(c["receipt"]["run_id"] == original.run_id for c in evidence["plan_checks"])
    assert "older_review" not in json.dumps(section)
