"""LLD §30.7 step 1. Real DG events and daily files, with a local three-column source."""

import hashlib
import json
import logging
from datetime import date
from types import SimpleNamespace

import dagster as dg
import duckdb
import pytest

from orchestrator.defs import adj_factor_revision_older as older
from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.jobs.adj_factor_revision import raw_adj_factor_revision_audit_job
from orchestrator.defs.resources import LakeRootResource, TushareResource, TushareResult
from orchestrator.defs.stock_factor_price_checks import ADJ_FACTOR_PARTITION_SET
from tests import test_adj_factor_revision as samples
from tests.test_adj_factor_revision import (
    BOCOM,
    CATL,
    NEW,
    OLDER,
    PLAN,
    RECENT,
    SPDB,
    files,
    identities,
    source,
)

case = samples.case
OP = "raw_adj_factor_revision_audit_op"
MONDAY = "2026-12-07"
FRIDAY = "2026-12-04"


@pytest.fixture
def audit(case, monkeypatch):
    calls = []
    root = case["staging"] / "adj_factor" / "revision_audit"
    files(case["lake"], FRIDAY, NEW, NEW)
    responses = {}

    def call(_, api_name, params, fields):
        assert api_name == "adj_factor" and fields == ("ts_code", "trade_date", "adj_factor")
        day = date.fromisoformat(params["trade_date"]).isoformat()
        calls.append(day)
        response = responses[day].pop(0) if responses.get(day) else NEW
        if isinstance(response, Exception):
            raise response
        return TushareResult(source(day, response), fields, {})

    monkeypatch.setattr(TushareResource, "call", call)
    with dg.DagsterInstance.ephemeral(tempdir=str(case["lake"].parent)) as instance:
        instance.add_dynamic_partitions(ADJ_FACTOR_PARTITION_SET, [RECENT, OLDER, FRIDAY])

        def run(planned=PLAN, *, tags=None, **extra):
            result = raw_adj_factor_revision_audit_job.execute_in_process(
                instance=instance, tags=tags, raise_on_error=False,
                resources={"lake_root": LakeRootResource(root_path=str(case["lake"])),
                           "tushare": TushareResource(token="isolated")},
                run_config={"ops": {OP: {"config": {"planned_date": planned, **extra}}}},
            )
            assert not result.get_asset_materialization_events()
            assert not result.get_asset_check_evaluations()
            return result

        yield run, instance, root, responses, calls


def summary(instance, result):
    # Read persisted events independently of the production summary reader.
    event = next(r.event_log_entry.dagster_event for r in instance.get_records_for_run(
        result.run_id, of_type=dg.DagsterEventType.STEP_OUTPUT if result.success
        else dg.DagsterEventType.STEP_FAILURE).records)
    if not result.success:
        assert event.step_failure_data.user_failure_data, event.step_failure_data.error.to_string()
    metadata = (event.step_output_data if result.success else event.step_failure_data.user_failure_data).metadata
    assert "planned_date" in metadata and "targets" in metadata
    data = metadata["revision_summary"].value
    assert data["run_id"] == result.run_id
    expected = dict(data)
    digest = expected.pop("sha256")
    assert digest == hashlib.sha256(json.dumps(
        expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    return data


def items(root, run_id, day=RECENT):
    with duckdb.connect() as db:
        rows = db.execute("SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY ts_code,reason",
                          [str(root / run_id / day / "items.parquet")])
        keys = [c[0] for c in rows.description]
        return [dict(zip(keys, row, strict=True)) for row in rows.fetchall()]


def test_failed_recheck_survives_other_day_then_explicit_resume_closes_once(audit, case):
    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("secret")]
    failed = run()
    assert not failed.success
    first = summary(instance, failed)
    assert first["handoff_complete"] is False and first["first_planned_date"] is None
    assert set(first["pending"]) == {RECENT} and first["pending"][RECENT]["count"] == 1
    assert first["days"][OLDER]["file_status"] == "unchanged"
    assert CATL not in json.dumps(first) and "secret" not in json.dumps(first)
    original, = items(root, failed.run_id)
    assert (original["ts_code"], original["reason"], original["next_step"]) == (CATL, "value", "recheck")
    assert (original["old_raw_value"], original["old_silver_value"], original["source_value"]) == (
        1.8928, 1.8928, 1.9568)
    path = root / failed.run_id / RECENT / "receipt.json"
    saved = path.read_bytes()
    digest = json.loads(saved)["result"]["difference_sha256"]
    after_publish = identities(case)
    following = run(MONDAY, target_date=FRIDAY)
    second = summary(instance, following)
    assert second["pending"] == first["pending"]
    assert calls == [RECENT, RECENT, OLDER, FRIDAY]
    assert second["previous"]["run_id"] == failed.run_id
    params = {"resume_run_id": failed.run_id, "target_date": RECENT, "difference_sha256": digest}
    fixed = run(**params)
    assert fixed.success
    final = summary(instance, fixed)
    assert final["pending"] == {}
    assert final["days"][RECENT]["resolved"] == 1
    done, = items(root, fixed.run_id)
    assert done["issue_id"] == original["issue_id"] and done["state"] == "resolved"
    assert done["first_seen"] == original["first_seen"]
    again = summary(instance, run(**params))
    assert not again["pending"] and again["days"][RECENT]["resolved"] == 0
    assert path.read_bytes() == saved and identities(case) == after_publish
    assert calls == [RECENT, RECENT, OLDER, FRIDAY, RECENT]


def test_mixed_day_success_is_not_all_resolved(audit):
    run, instance, root, responses, calls = audit
    mix = {CATL: 1.9568, BOCOM: 2.8}
    responses[RECENT] = [mix, mix, mix]
    result = run(target_date=RECENT)
    assert result.success
    first = summary(instance, result)
    assert first["pending"][RECENT]["count"] == 2
    data = items(root, result.run_id)
    assert {(r["ts_code"], r["reason"], r["state"]) for r in data} == {
        (CATL, "value", "resolved"), (SPDB, "source_missing", "open"), (BOCOM, "missing_both", "open"),
    }
    nxt = run(target_date=RECENT)
    second = summary(instance, nxt)
    assert second["days"][RECENT]["continued"] == 2 and not second["days"][RECENT]["new"]
    assert {i["issue_id"] for i in items(root, nxt.run_id)} == {
        i["issue_id"] for i in data if i["state"] == "open"}
    assert calls == [RECENT, RECENT, RECENT]


def test_failed_source_unknown_count_keeps_unrelated_items_and_other_day(audit):
    run, instance, _, responses, calls = audit
    responses[RECENT] = [{CATL: 1.9568}, {CATL: 1.9568}, RuntimeError("secret")]
    first = summary(instance, run(target_date=RECENT))
    failed = run()
    assert not failed.success
    problem = summary(instance, failed)
    assert problem["pending"][RECENT]["count"] is None
    assert problem["pending"][RECENT]["problems"]["prepare"]["reason"] == "RuntimeError"
    assert problem["pending"][RECENT]["items"] == first["pending"][RECENT]["items"]
    assert problem["days"][OLDER]["file_status"] == "unchanged"
    assert "secret" not in json.dumps(problem)
    fixed = run(resume_run_id=failed.run_id, target_date=RECENT)
    assert summary(instance, fixed)["pending"] == {}
    assert calls == [RECENT, RECENT, RECENT, OLDER, RECENT]


@pytest.mark.parametrize("absent_file", [False, True])
def test_missing_calendar_records_planned_date_without_stock_counts(audit, case, absent_file):
    run, instance, root, _, calls = audit
    calendar = samples.silver_trade_calendar_path(case["lake"])
    if absent_file:
        detached = calendar.rename(calendar.with_suffix(".unavailable"))
    missing = run("2026-10-12")
    assert not missing.success
    first = summary(instance, missing)
    assert first["pending"]["plan:2026-10-12"]["count"] is None
    assert "calendar" in first["pending"]["plan:2026-10-12"]["next_steps"]
    assert not calls and not any(p.is_dir() for p in (root / missing.run_id).iterdir())
    if absent_file:
        detached.rename(calendar)
    newer = summary(instance, run())
    assert newer["pending"] == first["pending"]


def test_recheck_changes_again_and_recurrence_gets_a_distinct_id(audit):
    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, samples.OLD]
    first = run(target_date=RECENT)
    data = items(root, first.run_id)
    assert len(data) == 2
    old, = [r for r in data if r["state"] == "resolved"]
    new, = [r for r in data if r["state"] == "open"]
    assert old["issue_id"] != new["issue_id"]
    assert new["source_value"] == 1.8928 and new["next_step"] == "prepare"
    assert summary(instance, first)["pending"][RECENT]["count"] == 1
    fixed = run(target_date=RECENT)
    assert not summary(instance, fixed)["pending"]
    assert items(root, fixed.run_id)[0]["issue_id"] == new["issue_id"]
    responses[RECENT] = [samples.OLD, RuntimeError("retry")]
    recurrence = run(target_date=RECENT)
    assert items(root, recurrence.run_id)[0]["issue_id"] not in {old["issue_id"], new["issue_id"]}
    assert calls == [RECENT] * 5


def test_missing_both_cannot_close_without_coverage_or_from_replayed_observation(audit):
    run, instance, _, responses, calls = audit
    first = run(target_date=RECENT)
    responses[RECENT] = [{**NEW, BOCOM: 2.8}]
    pending = summary(instance, run(target_date=RECENT))["pending"]
    assert pending[RECENT]["reasons"] == {"missing_both": 1}
    replay = summary(instance, run(target_date=RECENT, resume_run_id=first.run_id))
    assert replay["pending"] == pending
    assert replay["days"][RECENT]["replay"]
    assert len(calls) == 3
    # The source-only code now vanishes from all three inputs. There is no equality proof.
    later = summary(instance, run(target_date=RECENT))
    assert later["pending"][RECENT]["reasons"] == {"missing_both": 1}


def test_two_interrupted_summaries_merge_in_order_without_source_replay(audit, monkeypatch):
    from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking

    run, instance, root, responses, calls = audit
    initial = summary(instance, run(target_date=OLDER))
    responses[RECENT] = [NEW, RuntimeError("no recheck")]

    def stop(self):
        raise RuntimeError("stop before event")

    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "finish", stop)
        first = run(target_date=RECENT)
        second = run(target_date=FRIDAY, planned=MONDAY)
    assert not first.success and not second.success
    old = root / first.run_id / RECENT / "receipt.json"
    original = old.read_bytes()
    final = summary(instance, run(target_date=OLDER))
    assert final["previous"]["run_id"] == initial["run_id"]
    assert [r["run_id"] for r in final["recovered"]] == [first.run_id, second.run_id]
    assert final["pending"][RECENT]["count"] == 1
    assert calls == [OLDER, RECENT, RECENT, FRIDAY, OLDER]
    assert old.read_bytes() == original
    following = summary(instance, run(target_date=OLDER))
    assert not following["recovered"] and following["pending"] == final["pending"]


def test_corrupted_receipt_cannot_reset_previous_index_or_request_source(audit, monkeypatch):
    from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking

    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = run(target_date=RECENT)
    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "finish", lambda self: 1 / 0)
        interrupted = run(target_date=OLDER)
    receipt = root / interrupted.run_id / OLDER / "receipt.json"
    record = json.loads(receipt.read_text())
    record["result"]["day"] = RECENT
    receipt.write_text(json.dumps(record))
    following = run(planned=MONDAY, target_date=FRIDAY)
    assert not following.success and calls == [RECENT, RECENT, OLDER]
    assert summary(instance, first)["pending"][RECENT]["count"] == 1
    assert not (root / following.run_id / "attempt.json").exists()


def test_failed_checks_preserve_specific_cause_and_partial_progress(audit, case):
    run, instance, root, _, _ = audit
    files(case["lake"], RECENT, samples.OLD, {SPDB: 17.3771})
    result = run()
    assert not result.success
    data = summary(instance, result)
    assert data["pending"][RECENT]["reasons"] == {"missing_silver": 1}
    assert data["days"][OLDER]["file_status"] == "unchanged"
    item, = items(root, result.run_id)
    assert item["ts_code"] == CATL and item["next_step"] == "review"


@pytest.mark.parametrize("name", ["receipt.json", "items.parquet"])
def test_tampered_pending_date_stops_before_another_observation(audit, name):
    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    failed = run(target_date=RECENT)
    before = summary(instance, failed)
    path = root / failed.run_id / RECENT / name
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    other = summary(instance, run(target_date=OLDER))
    assert other["pending"] == before["pending"]
    assert not run(target_date=RECENT).success
    assert calls == [RECENT, RECENT, OLDER]
    path.write_bytes(original)
    assert not summary(instance, run(target_date=RECENT))["pending"]


@pytest.mark.parametrize("failed_recheck", [True, False])
def test_progress_before_receipt_is_reconciled_without_writes_or_source(audit, case, monkeypatch, failed_recheck):
    from orchestrator.defs import adj_factor_revision_tracking as tracking

    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("unavailable") if failed_recheck else NEW]
    checkpoint = tracking._checkpoint

    def interrupt(path, data):
        if path.name == "receipt.json":
            raise RuntimeError("after writing items, before receipt")
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(tracking, "_checkpoint", interrupt)
        interrupted = run(target_date=RECENT)
    assert not interrupted.success
    folder = root / interrupted.run_id / RECENT
    assert not (folder / "receipt.json").exists()
    detail = folder / "items.parquet"
    before = detail.stat().st_ino, detail.read_bytes(), identities(case)
    final = summary(instance, run(target_date=OLDER))
    assert (folder / "receipt.json").exists()
    assert (detail.stat().st_ino, detail.read_bytes(), identities(case)) == before
    day = final["recovered"][0]["days"][RECENT]
    assert day["file_status"] == "verified"
    assert day["resolved"] == int(not failed_recheck)
    if failed_recheck:
        assert final["pending"][RECENT]["next_steps"] == ["recheck"]
    else:
        assert not final["pending"]
    assert calls == [RECENT, RECENT, OLDER]


def bulk_sample(lake):
    # LLD §29.5 cardinalities. The test uses synthetic codes and simple literal amounts.
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE codes AS SELECT lpad(i::VARCHAR, 6, '0') || '.SZ' AS ts_code
                      FROM range(1, 5589) t(i)""")
        db.execute("""COPY (SELECT ts_code, 'L' AS list_status, DATE '2010-01-01' AS list_date,
                      NULL::DATE AS delist_date, true AS is_cny_stock FROM codes)
                      TO ? (FORMAT PARQUET)""", [str(samples.silver_stock_lifecycle_path(lake))])
        for stamp, target in (("'20261203'", samples.raw_adj_factor_path),
                              ("DATE '2026-12-03'", samples.silver_adj_factor_path)):
            db.execute(f"COPY (SELECT ts_code, {stamp} AS trade_date, 1.0::DOUBLE AS adj_factor FROM codes)"
                       " TO ? (FORMAT PARQUET)", [str(target(lake, RECENT))])
    return {f"{i:06d}.SZ": 2.0 if i <= 5402 else 1.0 for i in range(1, 5589)}


def test_bulk_failed_recheck_is_merged_per_stock_without_embedding_values(audit, case):
    run, instance, root, responses, calls = audit
    lake = case["lake"]
    changed = bulk_sample(lake)
    responses[RECENT] = [changed, RuntimeError("timeout"), changed]
    first = run(target_date=RECENT)
    pending = summary(instance, first)
    assert not first.success and pending["pending"][RECENT]["count"] == 5402
    assert ".SZ" not in json.dumps(pending)
    expected = {code for code, value in changed.items() if value == 2.0}
    opened = items(root, first.run_id)
    assert len(opened) == 5402 and {i["ts_code"] for i in opened if i["state"] == "open"} == expected
    receipt = json.loads((root / first.run_id / RECENT / "receipt.json").read_bytes())
    before = identities(case)
    fixed = run(target_date=RECENT, resume_run_id=first.run_id,
                difference_sha256=receipt["result"]["difference_sha256"])
    final = summary(instance, fixed)
    assert fixed.success and not final["pending"] and final["days"][RECENT]["resolved"] == 5402
    assert ".SZ" not in json.dumps(final)
    closed = items(root, fixed.run_id)
    assert len(closed) == 5402 and {i["ts_code"] for i in closed if i["state"] == "resolved"} == expected
    assert {i["issue_id"] for i in opened} == {i["issue_id"] for i in closed}
    assert before == identities(case) and calls == [RECENT] * 3
    assert samples.rows(samples.raw_adj_factor_path(lake, RECENT)) == changed
    assert samples.rows(samples.silver_adj_factor_path(lake, RECENT)) == changed


@pytest.mark.parametrize(("layer", "when", "raw", "silver"), [
    ("raw", "prepared", "prepared", "not_started"),
    ("raw", "replaced", "replaced", "not_started"),
    ("silver", "verified", "verified", "verified"),
])
def test_interrupted_layers_record_physical_progress_before_explicit_resume(
    audit, case, monkeypatch, layer, when, raw, silver,
):
    run, instance, root, _, calls = audit
    checkpoint = samples.history._checkpoint

    def interrupt(path, data):
        if path.name == f"{layer}-publication.json":
            if when == "replaced" and data["phase"] == "verified":
                raise dg.DagsterExecutionInterruptedError()
            if when == data["phase"]:
                checkpoint(path, data)
                raise dg.DagsterExecutionInterruptedError()
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(samples.history, "_checkpoint", interrupt)
        stopped = run(target_date=RECENT)
    assert not stopped.success and calls == [RECENT]
    partial = identities(case)
    other = summary(instance, run(target_date=OLDER))
    assert calls == [RECENT, OLDER] and partial == identities(case)
    item, = items(root, stopped.run_id)
    assert (item["raw_status"], item["silver_status"]) == (raw, silver)
    assert other["pending"][RECENT]["reasons"] == {"value": 1}
    assert other["pending"][RECENT]["next_steps"] == ["publish"]
    recovered = run(target_date=RECENT, resume_run_id=stopped.run_id)
    final = summary(instance, recovered)
    assert recovered.success and not final["pending"] and final["days"][RECENT]["resolved"] == 1
    done, = items(root, recovered.run_id)
    assert done["issue_id"] == item["issue_id"]
    assert (done["raw_status"], done["silver_status"]) == ("verified", "verified")
    if raw != "prepared":
        assert partial[0] == identities(case)[0]
    if silver == "verified":
        assert partial[1] == identities(case)[1]
    assert calls == [RECENT, OLDER, RECENT]


def test_cancel_after_receipt_keeps_untouched_target_pending(audit, monkeypatch):
    from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking

    run, instance, root, _, calls = audit
    check = RevisionTracking.check_cancel

    def cancel_after_first(self):
        if self.days:
            raise dg.DagsterExecutionInterruptedError()
        check(self)

    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "check_cancel", cancel_after_first)
        stopped = run()
    assert not stopped.success and calls == [RECENT, RECENT]
    assert not (root / stopped.run_id / OLDER).exists()
    final = summary(instance, run(MONDAY, target_date=FRIDAY))
    assert final["recovered"][0]["days"][RECENT]["resolved"] == 1
    assert set(final["pending"]) == {OLDER} and final["pending"][OLDER]["count"] is None
    assert final["pending"][OLDER]["problems"]["interrupted"]["reason"] == "not_started"
    assert final["pending"][OLDER]["next_steps"] == ["prepare"]
    assert calls == [RECENT, RECENT, FRIDAY]


def test_replay_unchanged_cannot_clear_newer_day_failure(audit):
    run, instance, root, responses, calls = audit
    original = run(target_date=OLDER)
    responses[OLDER] = [RuntimeError("timeout")]
    failed = summary(instance, run(target_date=OLDER))
    replay = run(target_date=OLDER, resume_run_id=original.run_id)
    current = summary(instance, replay)
    assert current["pending"] == failed["pending"] and current["days"][OLDER]["replay"]
    receipt = json.loads((root / replay.run_id / OLDER / "receipt.json").read_bytes())
    assert receipt["observed_at"] == [] and calls == [OLDER, OLDER]


def test_inherited_tag_without_op_is_not_a_new_confirmed_revision(audit, case):
    run, instance, root, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = run(target_date=RECENT)
    parent = instance.get_run_by_id(first.run_id)
    job = dg.Definitions(jobs=[raw_adj_factor_revision_audit_job], resources={
        "lake_root": LakeRootResource(root_path=str(case["lake"])),
        "tushare": TushareResource(token="isolated"),
    }).resolve_job_def(raw_adj_factor_revision_audit_job.name)
    child = instance.create_run_for_job(job, run_config=parent.run_config, tags=parent.tags,
                                        parent_run_id=parent.run_id, root_run_id=parent.run_id)
    instance.report_run_canceled(child)
    after = summary(instance, run(target_date=OLDER))
    assert after["previous_attempt"] == {"run_id": child.run_id, "status": "CANCELED"}
    assert after["previous"]["run_id"] == first.run_id
    assert after["pending"] == summary(instance, first)["pending"]
    assert not (root / child.run_id).exists() and calls == [RECENT, RECENT, OLDER]


def test_changed_confirmed_version_during_merge_cannot_replace_the_index(audit, monkeypatch):
    from orchestrator.defs import adj_factor_revision_tracking as tracking

    run, instance, _, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("timeout")]
    first = run(target_date=RECENT)
    read = tracking._output
    reads = []

    def changed(*args):
        data = read(*args)
        reads.append(data["run_id"])
        return data if len(reads) == 1 else {**data, "sha256": "mismatched"}

    with monkeypatch.context() as patch:
        patch.setattr(tracking, "_output", changed)
        conflict = run(target_date=OLDER)
    assert not conflict.success and reads == [first.run_id, first.run_id]
    final = summary(instance, run(MONDAY, target_date=FRIDAY))
    assert final["previous"]["run_id"] == first.run_id
    assert final["recovered"][0]["run_id"] == conflict.run_id
    assert final["pending"] == summary(instance, first)["pending"]
    assert calls == [RECENT, RECENT, OLDER, FRIDAY]


def test_cancellation_between_pages_cannot_close_existing_items(audit, monkeypatch):
    from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking

    run, instance, _, responses, calls = audit
    responses[RECENT] = [NEW, RuntimeError("timeout"), {f"{i:06d}.SZ": 1.0 for i in range(6000)}]
    previous = summary(instance, run(target_date=RECENT))
    check = RevisionTracking.check_cancel

    def stop(self):
        if self.sources and self.sources[0]:
            raise dg.DagsterExecutionInterruptedError()
        check(self)

    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "check_cancel", stop)
        interrupted = run(target_date=RECENT)
    assert not interrupted.success and calls == [RECENT] * 3
    final = summary(instance, run(target_date=OLDER))
    assert final["pending"][RECENT]["items"] == previous["pending"][RECENT]["items"]
    assert final["pending"][RECENT]["count"] is None
    assert final["pending"][RECENT]["problems"]["interrupted"]["run_id"] == interrupted.run_id


def older_run(case, day=OLDER):
    # §30.11.3: stand in for completed ordinary work and DG cancel polling only.
    # Actual signed DG events and schedule selection are covered in the schedule suite.
    ctx = SimpleNamespace(instance=None, job_name="audit", run_id=case["run_id"], op=SimpleNamespace(name=OP),
                          run=SimpleNamespace(tags={"dagster/schedule_name": "raw_adj_factor_revision_audit_schedule"}))
    state = tracking.RevisionTracking(ctx, case["lake"], case["staging"], ctx.run_id, "2027-01-04")
    state.check_cancel = lambda: None
    state.attempt = {"run_id": state.run_id, "planned_date": "2027-01-04",
                     "targets": {"2026-12-14": 14}, "sha256": "a" * 64,
                     "older_review": {"selected": [day], "excluded": []}}
    state.older_review = {"dates": [day], "days": {}}
    state.days = {"2026-12-14": {"file_status": "unchanged", "failed_step": None}}
    return state


def execute_older(state, provider=samples.pages):
    older.review_older_dates(state, lambda d: state.pages(provider, d), lambda _: True, logging.getLogger(__name__))


def read_older(state, day=OLDER):
    folder = state.directory / "older_review" / day
    raw = (folder / "receipt.json").read_bytes()
    receipt = json.loads(raw)
    digest = receipt.pop("sha256")
    assert digest == hashlib.sha256(json.dumps(
        receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode()).hexdigest()
    assert receipt["run_id"] == state.run_id and receipt["planned_date"] == "2027-01-04"
    assert receipt["day"] == day and receipt["attempt_sha256"] == "a" * 64
    section = "days" if receipt["status"] == "compared" else "incomplete"
    ref = state.older_review[section][day]
    assert ref["sha256"] == hashlib.sha256(raw).hexdigest()
    assert receipt["requests"] == ref["requests"] and receipt["elapsed_seconds"] >= 0
    if "differences" in receipt:
        assert receipt["differences"]["sha256"] == hashlib.sha256((folder / "differences.parquet").read_bytes()).hexdigest()
    return receipt


def test_older_unchanged_receipt_has_no_difference_file(case):
    state = older_run(case)
    before = identities(case, OLDER)
    execute_older(state)
    receipt = read_older(state)
    assert receipt["status"] == "compared" and receipt["counts"] == {} and receipt["requests"] == 1
    assert not state.older_review["remaining"] and not state.sources
    assert before == identities(case, OLDER) == [receipt["inputs"][layer] for layer in ("raw", "silver")]
    assert receipt["observation"]["rows"] == 2
    page, = receipt["observation"]["pages"]
    assert (page["offset"], page["rows"]) == (0, 2) and page["received_at"]
    assert receipt["observation"]["values_sha256"] == hashlib.sha256(
        b'{"300750.SZ":1.9568,"600000.SH":17.3771}'
    ).hexdigest()
    assert not (state.directory / "older_review" / OLDER / "differences.parquet").exists()


def test_older_prior_retirement_and_suspension_are_observations_only(case):
    from tests import test_adj_factor_revision_handoff as handoff

    day = "2026-11-20"
    state = older_run(case, day)
    acceptance = handoff.acceptance(case["staging"], case["lake"])
    evidence = json.loads(acceptance.read_text())["days"][1]
    state.retained[day] = {"operation_id": handoff.OPERATION, "differences": evidence["differences"],
                           "sha256": evidence["differences_sha256"]}
    before = json.dumps(state.retained, sort_keys=True)
    # One previously suspended stock returns at the original price. One new
    # omission has both a suspension and a resumption on the same day.
    # Independent §29.5 acceptance keys, also used to build the sealed handoff sample.
    retired = {"000016.SZ", "002731.SZ", "301139.SZ", "601059.SH", "601198.SH"}
    held = retired | {"600185.SH", "600567.SH", "688121.SH", "688496.SH", "688798.SH"}
    returned = "600185.SH"
    ended = {**dict.fromkeys(retired, "2026-10-23"), "688121.SH": "2026-12-04", "688496.SH": "2026-12-11"}
    life = [(code, "D" if code in ended else "L", "2015-01-01",
             ended.get(code), True) for code in sorted(held | {SPDB})]
    samples.table(samples.silver_stock_lifecycle_path(case["lake"]),
                  "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN", life)
    samples.table(samples.silver_stock_suspend_daily_path(case["lake"], day),
                  "ts_code VARCHAR, trade_date DATE, suspend_type VARCHAR, suspend_timing VARCHAR",
                  [("600567.SH", day, "S", None), (SPDB, day, "S", None), (SPDB, day, "R", None)])
    old = dict.fromkeys(held | {SPDB}, 2.0)
    files(case["lake"], day, old, old)
    execute_older(state, lambda d: [(0, source(d, {returned: 2.0}))])
    receipt = read_older(state, day)
    assert receipt["counts"] == {"source_missing": 10}
    assert receipt["presence"] == {"returned": {returned: 2.0}, "retained_missing": sorted(held - {returned}),
                                    "new_missing": [SPDB]}
    assert receipt["suspension_events"]["600567.SH"] == [["S", None]]
    assert receipt["suspension_events"][SPDB] == [["R", None], ["S", None]]
    assert state.older_review["days"][day]["presence"] == {"returned": 1, "retained_missing": 9, "new_missing": 1}
    assert json.dumps(state.retained, sort_keys=True) == before and not state.pending
    assert returned not in json.dumps(state.older_review)
    with duckdb.connect() as db:
        assert db.execute("""SELECT list_status, delist_date FROM read_parquet(?)
            WHERE ts_code='000016.SZ'""", [str(state.directory / "older_review" / day / "differences.parquet")]
        ).fetchone() == ("D", date(2026, 10, 23))


def test_older_uses_signed_items_for_a_later_retention_without_reopening_it(case):
    state = older_run(case)
    folder = state.directory / OLDER
    folder.mkdir(parents=True)
    samples.table(folder / "items.parquet", "ts_code VARCHAR, state VARCHAR, next_step VARCHAR",
                  [(SPDB, "retained", None), (CATL, "resolved", None)])
    state.retained[OLDER] = {"run_id": state.run_id, "sha256": hashlib.sha256((folder / "items.parquet").read_bytes()).hexdigest()}
    execute_older(state, lambda d: [(0, source(d, {CATL: 1.9568}))])
    data = read_older(state)
    assert data["presence"] == {"returned": {}, "retained_missing": [SPDB], "new_missing": []}
    assert data["inputs"]["suspension"] is None and data["suspension_events"] == {}
    assert not state.pending and OLDER in state.retained


def test_older_sixth_full_page_cannot_confirm_partial_source(case, monkeypatch):
    state = older_run(case)
    state.requests_remaining = 1
    monkeypatch.setattr(samples.history, "PAGE_SIZE", 2)
    calls = []

    def pages(day):
        calls.append(0)
        yield 0, source(day, NEW)
        calls.append(2)
        yield 2, []

    execute_older(state, pages)
    receipt = read_older(state)
    assert calls == [0] and receipt["reason"] == "RevisionRequestLimit" and receipt["requests"] == 1
    assert not state.sources and not state.older_review["days"] and state.older_review["remaining"] == [OLDER]


@pytest.mark.parametrize("failure", ["signature", "details", "storage", "cancel"])
def test_older_cannot_confirm_corrupt_or_interrupted_evidence(case, monkeypatch, failure):
    state = older_run(case)
    checkpoint = older._checkpoint

    def damage(path, data):
        if failure == "storage":
            raise OSError("storage unavailable")
        checkpoint(path, data)
        if failure == "signature":
            path.write_text(json.dumps({**data, "requests": 77}))
        else:
            (path.parent / "differences.parquet").write_bytes(b"invalid")

    def cancel():
        raise dg.DagsterExecutionInterruptedError()

    monkeypatch.setattr(older, "_checkpoint", damage)
    if failure == "cancel":
        state.check_cancel = cancel
    exc = {"cancel": dg.DagsterExecutionInterruptedError, "storage": OSError}.get(failure, ValueError)
    with pytest.raises(exc):
        execute_older(state, lambda day: [(0, source(day, samples.OLD))])
    assert not state.older_review["days"] and not state.sources


def test_older_cancel_status_storage_error_inside_pagination_is_not_a_source_failure(case):
    state = older_run(case)
    calls = []

    def check():
        calls.append(None)
        if len(calls) == 2:  # _read_day_source checks cancellation before requesting page 1.
            raise OSError("DG status unavailable")

    state.check_cancel = check
    with pytest.raises(OSError, match="DG status unavailable"):
        execute_older(state)
    assert not state.older_review["days"] and not state.sources
