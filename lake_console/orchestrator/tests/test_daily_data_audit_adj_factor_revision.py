"""LLD §23. Real revision receipts and daily reports. No live provider or formal instance."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta

import dagster as dg
import pytest
from dagster._core.test_utils import freeze_time

from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.daily_data_audit import adj_factor_revision as revision
from orchestrator.defs.daily_data_audit import dc_index_review, jobs, registry
from orchestrator.defs.daily_data_audit.evidence import SHANGHAI, SUMMARY_META
from orchestrator.defs.duckdb_connection import DEFAULT_DUCKDB_CONNECTION_SETTINGS
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_decisions as decisions
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_tracking as checks
from tests import test_daily_data_audit_evidence as evidence
from tests.test_adj_factor_revision import NEW, OLD, PLAN, RECENT, files, identities

case = samples.case
audit = checks.audit
automatic = handoff.automatic
FRIDAY = date.fromisoformat(handoff.FRIDAY)
MONDAY = date.fromisoformat(handoff.FIRST)
TUESDAY = date.fromisoformat(handoff.SECOND)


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
            with freeze_time(Clock.at):
                return run(planned, **kwargs)

        def generate(self, day, *, fail=False, tags=None, hour=0, **options):
            Clock.at = datetime.combine(day + timedelta(days=1), datetime.min.time(), SHANGHAI) + timedelta(hours=hour)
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
    assert carry["pending"] == first["pending"] and not carry["current"]
    assert carry["notifications"] == first["notifications"]
    digest = json.loads((root / failed.run_id / RECENT / "receipt.json").read_bytes())["result"]["difference_sha256"]
    fixed = reports.revise(TUESDAY, target_date=RECENT, resume_run_id=failed.run_id, difference_sha256=digest)
    assert fixed.success
    done = reports.generate(TUESDAY, revision_run_id=fixed.run_id)["adj_factor_revision"]
    assert not done["pending"] and done["totals"] == dict.fromkeys(revision.COUNTS, 0)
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
        row, = held["current"]
        assert len(row["history"]) == 1
        assert row["different"] is None and row["review"] == row["corrected"] == 0 and row["retained"] == 1
        assert not held["pending"] and "reviewer" not in json.dumps(held)
        notice, = held["notifications"]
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


def test_no_daily_obligation_until_enabled_and_no_first_report(reports, automatic, case):
    _, instance, root, _, _ = automatic
    cal = jobs.read_calendar(case["lake"], MONDAY)
    at = datetime(2026, 12, 15, 1, tzinfo=SHANGHAI)

    def report(**kwargs):
        return revision.revision_report(instance, case["lake"], MONDAY, cal, at, **kwargs)

    assert report()["status"] == "not_enabled" and not report()["notifications"]
    assert report(due=None)["status"] == "not_due"
    assert report(due=True)["status"] == "not_run"
    run = reports.revise(MONDAY, handoff.FIRST, target_date=handoff.FRIDAY)
    assert run.success
    assert not reports.tick(TUESDAY).run_requests
    assert reports.generate(MONDAY, revision_run_id=run.run_id, fail=True)
    assert report(due=True)["status"] == "not_run"
    assert report(due=True)["notifications"][0]["date"] == handoff.FIRST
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
    assert partial["status"] == "incomplete"
    assert partial["current"][0]["reason"] == "unmerged" and not partial["pending"]
    assert partial["totals"]["corrected"] is None
    assert not partial["evidence"]["confirmed"] and partial["notifications"][0]["step"] == "interrupted"
    recovered = reports.revise(TUESDAY, target_date=samples.OLDER)
    assert recovered.success and checks.summary(instance, recovered)["recovered"][0]["run_id"] == stopped.run_id
    report = reports.generate(TUESDAY)["adj_factor_revision"]
    assert report["pending"][0]["count"] == 1 and report["pending"][0]["trade_date"] == RECENT
    assert [r["trade_date"] for r in report["current"]] == [samples.OLDER]
    assert report["totals"]["corrected"] == 0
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
    assert reports.generate(FRIDAY)["adj_factor_revision"]["status"] == "running"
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
    assert running["status"] == "running" and not running["current"] and not running["notifications"]


def test_same_day_success_then_source_failure_keeps_old_rows(reports, automatic):
    _, _, _, responses, _ = automatic
    assert reports.revise(MONDAY, target_date=RECENT).success
    responses[samples.OLDER] = [RuntimeError("private")]
    assert not reports.revise(MONDAY, hour=11, target_date=samples.OLDER).success
    section = reports.generate(MONDAY)["adj_factor_revision"]
    assert section["last_attempt"]["status"] == "FAILURE" and section["status"] == "incomplete"
    ok, failed = section["current"]
    assert ok["corrected"] == 1 and failed["failed_step"] == "prepare"
    assert all(failed[k] is None for k in revision.COUNTS)
    assert section["notifications"][0]["kind"] == "audit_failed"
    assert section["totals"]["different"] is None and "private" not in json.dumps(section)


def test_inherited_cancel_and_waiting_in_queue_never_erase_pending(reports, automatic, case):
    _, instance, _, responses, _ = automatic
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = reports.revise(MONDAY, target_date=RECENT)
    parent = instance.get_run_by_id(first.run_id)
    job = dg.Definitions(jobs=[checks.raw_adj_factor_revision_audit_job], resources={
        "lake_root": checks.LakeRootResource(root_path=str(case["lake"])),
        "tushare": checks.TushareResource(token="isolated"),
    }).resolve_job_def(revision.JOB)
    with freeze_time(datetime(2026, 12, 14, 16, tzinfo=SHANGHAI)):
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
    assert not (root / stopped.run_id / RECENT / "receipt.json").exists()
    assert calls == [RECENT, RECENT] and identities(case) == published
    assert reports.revise(TUESDAY, target_date=samples.OLDER).success
    assert (root / stopped.run_id / RECENT / "receipt.json").exists()
    assert reports.generate(MONDAY)["adj_factor_revision"] == partial
    assert reports.generate(TUESDAY)["adj_factor_revision"]["totals"]["corrected"] == 0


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
