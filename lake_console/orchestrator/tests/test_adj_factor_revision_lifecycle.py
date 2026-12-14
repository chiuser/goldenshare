"""LLD §30.7.4. Real publication checkpoints in an isolated Lake, three-column replacement source."""

import json

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.assets.adj_factor import write_silver_adj_factor_partition
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.resources import DuckDBResource
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_tracking as checks
from tests.test_adj_factor_revision import CATL, NEW, OLD, SPDB, files, identities, rows
from tests.test_adj_factor_revision_handoff import FIRST, FRIDAY, NOV24, NOV25, SECOND

case = samples.case
audit = checks.audit
automatic = handoff.automatic
summary = checks.summary


def replace_lifecycle(case, *, conflict=False):
    # Simulate the complete-file replacement from stock_basic_snapshot.publish_projection.
    path = samples.silver_stock_lifecycle_path(case["lake"])
    candidate = path.with_suffix(".candidate.parquet")
    before = history._identity(path)
    with duckdb.connect() as db:
        db.execute("CREATE TABLE stocks AS SELECT * FROM read_parquet(?)", [str(path)])
        if conflict:
            db.execute("UPDATE stocks SET list_date = DATE '2026-12-15' WHERE ts_code='300750.SZ'")
        db.execute(copy_query_to_parquet("SELECT * FROM stocks", candidate))
    candidate.replace(path)
    assert history._identity(path) != before


def interrupt_after_replace(monkeypatch, run, *, layer="raw", verified=True, crash=False, **config):
    checkpoint = history._checkpoint

    def stop(path, data):
        if path.name == f"{layer}-publication.json" and path.parent.name == FRIDAY and data["phase"] == "verified":
            if verified:
                checkpoint(path, data)
            if crash:
                raise dg.DagsterExecutionInterruptedError()
            raise RuntimeError("interrupt publication")
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(history, "_checkpoint", stop)
        result = run(FIRST, **config)
    assert not result.success
    return result


def receipt(root, result):
    return json.loads((root / result.run_id / FRIDAY / "receipt.json").read_bytes())


def operation(case, data):
    return case["staging"] / "adj_factor" / "history_refresh" / data["result"]["operation_id"]


def initial_partial(case, automatic, monkeypatch, **kwargs):
    run, _, _, _, _ = automatic
    files(case["lake"], FRIDAY, OLD, OLD)
    first = interrupt_after_replace(monkeypatch, run, first_planned_date=FIRST, **kwargs)
    assert rows(samples.raw_adj_factor_path(case["lake"], FRIDAY)) == NEW
    if kwargs.get("layer", "raw") == "raw":
        assert rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == OLD
    replace_lifecycle(case)
    return first


@pytest.mark.parametrize(("verified", "crash"), [(True, False), (False, False), (False, True)])
def test_new_lifecycle_replans_only_silver_and_preserves_issue(case, automatic, monkeypatch, verified, crash):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch, verified=verified, crash=crash)
    old_id = json.loads((root / first.run_id / "attempt.json").read_bytes())["operations"][FRIDAY]
    old = case["staging"] / "adj_factor" / "history_refresh" / old_id
    before = identities(case, FRIDAY)
    with pytest.raises(history.AdjFactorHistoryRefreshError, match="File changed since preparation"):
        history.publish_history_refresh(lake=case["lake"], staging=case["staging"],
                                        operation_id=old_id, registered={FRIDAY})
    assert identities(case, FRIDAY) == before
    calls.clear()
    resumed = run(SECOND)
    data = summary(instance, resumed)
    assert resumed.success and not data["pending"]
    assert calls[:2] == [FRIDAY, FRIDAY] and calls.count(FRIDAY) == 2
    assert calls[-2:] == [FIRST, NOV25]
    assert data["days"][FRIDAY]["resolved"] == 1
    final = receipt(root, resumed)
    assert final["result"]["operation_id"] != old_id
    assert final["replaces"]["operation_id"] == old_id
    assert final["replaces"]["layer_progress"] == {"raw": "verified", "silver": "not_started"}
    assert final["result"]["layers"]["raw"]["changed"] is False
    assert final["result"]["layers"]["silver"]["changed"] is True
    assert identities(case, FRIDAY)[0] == before[0]
    assert rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == NEW
    assert json.loads((old / FRIDAY / "raw-publication.json").read_bytes())["phase"] == "verified"
    assert not (old / "published.json").exists()
    opened, = checks.items(root, first.run_id, FRIDAY)
    closed, = checks.items(root, resumed.run_id, FRIDAY)
    assert opened["issue_id"] == closed["issue_id"] and closed["state"] == "resolved"


@pytest.mark.parametrize("verified", [True, False])
def test_both_replaced_only_finish_evidence_and_recheck(case, automatic, monkeypatch, verified):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch, layer="silver", verified=verified)
    before = identities(case, FRIDAY)
    old = operation(case, receipt(root, first))
    assert not (old / "published.json").exists()
    calls.clear()
    later = run(SECOND)
    assert not summary(instance, later)["pending"] and later.success
    assert calls == [FRIDAY, FIRST, NOV25] and identities(case, FRIDAY) == before
    assert operation(case, receipt(root, later)) == old
    assert json.loads((old / "published.json").read_bytes()) == {
        "days": 1, "raw_changed": 1, "silver_changed": 1, "blocked": 0}


def test_recheck_with_changed_lifecycle_keeps_its_original_proof(case, automatic):
    run, instance, root, responses, calls = automatic
    files(case["lake"], FRIDAY, OLD, OLD)
    responses[FRIDAY] = [NEW, RuntimeError("timeout")]
    first = run(FIRST, first_planned_date=FIRST)
    before = identities(case, FRIDAY)
    replace_lifecycle(case)
    later = run(SECOND)
    assert not summary(instance, later)["pending"] and later.success
    assert operation(case, receipt(root, first)) == operation(case, receipt(root, later))
    assert identities(case, FRIDAY) == before and calls == [FRIDAY, FRIDAY, NOV24, FRIDAY, FIRST, NOV25]


def rebuild_from_daily(case, instance):
    # Isolate only the resource paths. Use the real daily candidate, lock, publication
    # and DG partition event, so that a changed file alone cannot satisfy the test.
    @dg.asset(name="silver_adj_factor", partitions_def=dg.StaticPartitionsDefinition([FRIDAY]))
    def daily(context):
        write_silver_adj_factor_partition(
            lake_root=case["lake"], staging_root=case["staging"], partition_key=FRIDAY,
            duckdb=DuckDBResource(), publication_id=context.run.root_run_id or context.run.run_id, overwrite=True,
        )
        return dg.MaterializeResult()

    result = dg.materialize([daily], partition_key=FRIDAY, instance=instance)
    assert result.success and rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == NEW
    return result.run_id


@pytest.mark.parametrize("crash", [False, True])
def test_verified_daily_rebuild_requires_fresh_comparison_but_no_more_replacement(
    case, automatic, monkeypatch, crash,
):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch, crash=crash)
    daily = rebuild_from_daily(case, instance)
    before = identities(case, FRIDAY)
    calls.clear()
    later = run(SECOND)
    data = summary(instance, later)
    assert later.success and not data["pending"] and data["days"][FRIDAY]["resolved"] == 1
    assert calls.count(FRIDAY) == 1 and identities(case, FRIDAY) == before
    proof = receipt(root, later)
    assert proof["result"]["file_status"] == "unchanged" and proof["result"]["latest"]["status"] == "not_requested"
    assert proof["replaces"]["daily_silver"]["run_id"] == daily
    assert proof["replaces"]["run_id"] == first.run_id
    assert proof["replaces"]["layer_progress"]["silver"] == "daily_verified"
    closed, = checks.items(root, later.run_id, FRIDAY)
    assert closed["state"] == "resolved" and closed["silver_status"] == "daily_verified"


@pytest.mark.parametrize("damage", ["raw", "silver", "candidate", "daily_receipt", "old_receipt"])
def test_cannot_prove_prior_commit_blocks_only_that_day(case, automatic, monkeypatch, damage):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    folder = operation(case, receipt(root, first))
    if damage in ("raw", "silver"):
        target = history._targets(case["lake"], FRIDAY)[damage]
        new = target.with_suffix(".other")
        new.write_bytes(target.read_bytes())
        new.replace(target)
    elif damage == "daily_receipt":
        daily = rebuild_from_daily(case, instance)
        path = (case["staging"] / "adj_factor" / "silver" / f"run_id={daily}" /
                f"trade_date={FRIDAY}" / "publication.json")
        evidence = json.loads(path.read_bytes())
        evidence["candidate_sha256"] = "unrelated"
        path.write_text(json.dumps(evidence))
    elif damage == "old_receipt":
        path = folder / FRIDAY / "raw-publication.json"
        evidence = json.loads(path.read_bytes())
        evidence["changed"] = False
        path.write_text(json.dumps(evidence))
    else:
        candidate, = (folder / FRIDAY).glob("attempt-*/silver.parquet")
        candidate.write_bytes(candidate.read_bytes() + b"changed")
    before = identities(case, FRIDAY)
    calls.clear()
    blocked = run(SECOND)
    data = summary(instance, blocked)
    assert not blocked.success and calls == [FIRST, NOV25]
    assert data["days"][FRIDAY]["failed_step"] == "review"
    assert data["pending"][FRIDAY]["next_steps"] == ["review"]
    assert receipt(root, blocked)["replaces"] is None
    assert identities(case, FRIDAY) == before
    assert "successor" not in json.loads((root / first.run_id / FRIDAY / "result.json").read_bytes())
    later = summary(instance, run(handoff.THIRD))
    assert later["pending"][FRIDAY] == data["pending"][FRIDAY] and calls.count(FRIDAY) == 0


def test_latest_source_controls_both_layers_and_no_old_candidate_is_reused(case, automatic, monkeypatch):
    run, instance, root, responses, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    old = operation(case, receipt(root, first))
    candidate, = (old / FRIDAY).glob("attempt-*/silver.parquet")
    saved = candidate.read_bytes()
    changed = {CATL: 2.1234, SPDB: 17.3771}
    responses[FRIDAY] = [changed, changed]
    calls.clear()
    fixed = run(SECOND)
    assert not summary(instance, fixed)["pending"] and fixed.success
    assert calls == [FRIDAY, FRIDAY, FIRST, NOV25]
    assert rows(samples.raw_adj_factor_path(case["lake"], FRIDAY)) == changed
    assert rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == changed
    assert candidate.read_bytes() == saved and not (old / "published.json").exists()


@pytest.mark.parametrize("reason", ["missing_both", "source_missing", "lifecycle_conflict"])
def test_fresh_comparison_preserves_keys_and_blocks_identity_conflict(case, automatic, monkeypatch, reason):
    run, instance, root, responses, calls = automatic
    initial_partial(case, automatic, monkeypatch)
    if reason == "lifecycle_conflict":
        replace_lifecycle(case, conflict=True)
    elif reason == "source_missing":
        responses[FRIDAY] = [{SPDB: 17.3771}]
    else:
        responses[FRIDAY] = [{**NEW, samples.BOCOM: 2.8}] * 2
    calls.clear()
    before = identities(case, FRIDAY)
    later = run(SECOND)
    data = summary(instance, later)
    assert data["pending"][FRIDAY]["reasons"][reason] == 1
    assert data["days"][FRIDAY]["resolved"] == int(reason == "missing_both")
    assert "publish" not in data["pending"][FRIDAY]["next_steps"]
    assert calls.count(FRIDAY) == (2 if reason == "missing_both" else 1)
    if reason != "missing_both":
        assert before == identities(case, FRIDAY)
    for path in history._targets(case["lake"], FRIDAY).values():
        assert set(rows(path)) == {CATL, SPDB}
    assert any(r["reason"] == reason and r["state"] == "open" for r in checks.items(root, later.run_id, FRIDAY))


def test_original_dg_id_resumes_replacement_after_second_interruption(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    before = identities(case, FRIDAY)
    calls.clear()
    second = interrupt_after_replace(monkeypatch, run, target_date=FRIDAY, resume_run_id=first.run_id, crash=True)
    assert calls == [FRIDAY]
    attempt = json.loads((root / second.run_id / "attempt.json").read_bytes())
    replacement = attempt["work"][FRIDAY]["original"]
    assert replacement != first.run_id
    fixed = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    data = summary(instance, fixed)
    assert fixed.success and not data["pending"]
    assert calls == [FRIDAY, FRIDAY] and receipt(root, fixed)["result"]["run_id"] == replacement
    assert before[0] == identities(case, FRIDAY)[0] and rows(samples.silver_adj_factor_path(case["lake"], FRIDAY)) == NEW
    replay = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert summary(instance, replay)["days"][FRIDAY]["replay"] and calls == [FRIDAY, FRIDAY]


def test_original_dg_id_requires_actual_replacement_digest_for_recheck(case, automatic, monkeypatch):
    run, instance, root, responses, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    responses[FRIDAY] = [NEW, RuntimeError("timeout")]
    second = run(SECOND)
    assert not second.success and summary(instance, second)["pending"][FRIDAY]["next_steps"] == ["recheck"]
    before = identities(case, FRIDAY)
    old = receipt(root, first)["result"]["difference_sha256"]
    new = receipt(root, second)["result"]["difference_sha256"]
    assert old != new
    calls.clear()
    assert not run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id, difference_sha256=old).success
    assert not calls
    fixed = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id, difference_sha256=new)
    assert not summary(instance, fixed)["pending"] and fixed.success
    assert before == identities(case, FRIDAY) and calls == [FRIDAY]


def test_interruption_after_replacement_registration_can_resume_from_original_id(
    case, automatic, monkeypatch,
):
    from orchestrator.defs.adj_factor_revision_tracking import RevisionTracking

    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    before = identities(case, FRIDAY)
    calls.clear()

    def stop_before_link(*_):
        raise dg.DagsterExecutionInterruptedError()

    with monkeypatch.context() as patch:
        patch.setattr(RevisionTracking, "_link_replacement", stop_before_link)
        stopped = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert not stopped.success and not calls and identities(case, FRIDAY) == before
    task = json.loads((root / stopped.run_id / "attempt.json").read_bytes())["work"][FRIDAY]
    assert task["replaces"]["run_id"] == first.run_id
    fixed = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert fixed.success and not summary(instance, fixed)["pending"]
    assert receipt(root, fixed)["result"]["run_id"] == task["original"]
    assert calls == [FRIDAY, FRIDAY] and identities(case, FRIDAY)[0] == before[0]


def test_failed_fresh_request_uses_replacement_id_on_next_automatic_run(case, automatic, monkeypatch):
    run, instance, root, responses, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    responses[FRIDAY] = [RuntimeError("cannot fetch"), NEW, NEW]
    calls.clear()
    before = identities(case, FRIDAY)
    retry = run(SECOND)
    data = summary(instance, retry)
    assert not retry.success and data["pending"][FRIDAY]["next_steps"] == ["prepare"]
    assert before == identities(case, FRIDAY) and calls == [FRIDAY, FIRST, NOV25]
    plan = receipt(root, retry)["result"]["run_id"]
    assert plan != first.run_id
    fixed = run(handoff.THIRD)
    assert fixed.success and not summary(instance, fixed)["pending"]
    assert receipt(root, fixed)["result"]["run_id"] == plan
    assert calls[3:] == [FRIDAY, FRIDAY, SECOND, handoff.NOV26]
    assert identities(case, FRIDAY)[0] == before[0]


def test_new_lifecycle_during_replacement_never_republishes_in_same_run(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    before = identities(case, FRIDAY)
    calls.clear()
    original = history.publish_history_refresh

    def swap(**kwargs):
        if FRIDAY in kwargs["registered"]:
            replace_lifecycle(case)
        return original(**kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(history, "publish_history_refresh", swap)
        failed = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert not failed.success and summary(instance, failed)["pending"][FRIDAY]["next_steps"] == ["publish"]
    assert calls == [FRIDAY] and before == identities(case, FRIDAY)
    second = receipt(root, failed)["result"]["run_id"]
    later = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert later.success and not summary(instance, later)["pending"]
    assert receipt(root, later)["replaces"]["run_id"] == second
    assert receipt(root, later)["result"]["run_id"] not in (first.run_id, second)
    assert calls == [FRIDAY, FRIDAY, FRIDAY] and identities(case, FRIDAY)[0] == before[0]
    again = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert summary(instance, again)["days"][FRIDAY]["replay"] and calls.count(FRIDAY) == 3


def test_changed_calendar_does_not_authorize_new_plan_or_use_old_candidate(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    path = samples.silver_trade_calendar_path(case["lake"])
    copy = path.with_suffix(".new")
    copy.write_bytes(path.read_bytes())
    copy.replace(path)
    before = identities(case, FRIDAY)
    calls.clear()
    later = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert not later.success and summary(instance, later)["days"][FRIDAY]["failed_step"] == "review"
    assert not calls and identities(case, FRIDAY) == before and receipt(root, later)["replaces"] is None


def test_unconfirmed_publication_is_not_bypassed_when_another_plan_is_due(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    initial_partial(case, automatic, monkeypatch)
    target = samples.silver_adj_factor_path(case["lake"], FRIDAY)
    new = target.with_suffix(".other")
    new.write_bytes(target.read_bytes())
    new.replace(target)
    blocked = run(SECOND)
    assert not blocked.success and summary(instance, blocked)["pending"][FRIDAY]["next_steps"] == ["review"]
    before = identities(case, FRIDAY)
    calls.clear()
    again = run("2026-12-31")
    data = summary(instance, again)
    assert not again.success and data["days"][FRIDAY]["failed_step"] == "review"
    assert calls == ["2026-12-30"] and before == identities(case, FRIDAY)
    assert receipt(root, again)["replaces"] is None


def test_targeted_comparison_cannot_ignore_interrupted_publication(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    pending = summary(instance, first)["pending"][FRIDAY]
    before = identities(case, FRIDAY)
    calls.clear()
    comparison = run(FIRST, target_date=FRIDAY)
    assert not comparison.success and not calls and before == identities(case, FRIDAY)
    assert summary(instance, comparison)["pending"][FRIDAY] == pending
    fixed = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert fixed.success and receipt(root, fixed)["replaces"]["run_id"] == first.run_id
    assert calls == [FRIDAY, FRIDAY]


@pytest.mark.parametrize("explicit", [False, True])
def test_replacement_retry_must_confirm_original_inputs(case, automatic, monkeypatch, explicit):
    run, instance, root, responses, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    responses[FRIDAY] = [RuntimeError("cannot fetch"), NEW, NEW]
    interrupted = run(SECOND)
    assert not interrupted.success
    target = samples.silver_adj_factor_path(case["lake"], FRIDAY)
    new = target.with_suffix(".other")
    new.write_bytes(target.read_bytes())
    new.replace(target)
    before = identities(case, FRIDAY)
    calls.clear()
    retry = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id) if explicit else run(handoff.THIRD)
    assert not retry.success and FRIDAY not in calls and identities(case, FRIDAY) == before
    assert summary(instance, retry)["pending"][FRIDAY]["next_steps"] == ["review"]
    assert receipt(root, retry)["result"]["run_id"] == receipt(root, interrupted)["result"]["run_id"]


def test_crash_does_not_use_unconfirmed_raw_keys_when_rebuilding_receipt(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch, crash=True, verified=False)
    target = samples.raw_adj_factor_path(case["lake"], FRIDAY)
    target.write_bytes(b"unrelated replacement")
    calls.clear()
    blocked = run(SECOND)
    data = summary(instance, blocked)
    assert not blocked.success and FRIDAY not in calls and FIRST in calls and NOV25 in calls
    assert data["pending"][FRIDAY]["next_steps"] == ["review"]
    assert checks.items(root, first.run_id, FRIDAY)[0]["ts_code"] == CATL
    assert target.read_bytes() == b"unrelated replacement"


def test_missing_seal_never_triggers_new_preparation_on_explicit_retry(case, automatic, monkeypatch):
    run, instance, root, _, calls = automatic
    first = initial_partial(case, automatic, monkeypatch)
    seal = operation(case, receipt(root, first)) / "sealed.json"
    seal.rename(seal.with_suffix(".missing"))
    before = identities(case, FRIDAY)
    calls.clear()
    blocked = run(SECOND)
    assert summary(instance, blocked)["pending"][FRIDAY]["next_steps"] == ["review"]
    retry = run(FIRST, target_date=FRIDAY, resume_run_id=first.run_id)
    assert FRIDAY not in calls and before == identities(case, FRIDAY)
    assert summary(instance, retry)["days"][FRIDAY]["reason"] == "missing_original_seal"
    assert not seal.exists()


def test_stop_before_raw_move_does_not_publish_obsolete_candidates(case, automatic, monkeypatch):
    run, instance, root, responses, calls = automatic
    files(case["lake"], FRIDAY, OLD, OLD)
    before = identities(case, FRIDAY)
    checkpoint = history._checkpoint

    def stop(path, data):
        checkpoint(path, data)
        if path.name == "raw-publication.json" and path.parent.name == FRIDAY and data["phase"] == "prepared":
            raise dg.DagsterExecutionInterruptedError()

    with monkeypatch.context() as patch:
        patch.setattr(history, "_checkpoint", stop)
        first = run(FIRST, first_planned_date=FIRST)
    assert not first.success and identities(case, FRIDAY) == before and calls == [FRIDAY]
    replace_lifecycle(case)
    responses[FRIDAY] = [OLD]
    calls.clear()
    later = run(SECOND)
    assert later.success and not summary(instance, later)["pending"]
    assert calls.count(FRIDAY) == 1 and identities(case, FRIDAY) == before
    proof = receipt(root, later)
    assert proof["replaces"]["layer_progress"] == {"raw": "prepared", "silver": "not_started"}
    assert proof["result"]["file_status"] == "unchanged"
    old = operation(case, receipt(root, first))
    assert not (old / "published.json").exists()
    for layer in ("raw", "silver"):
        candidate, = (old / FRIDAY).glob(f"attempt-*/{layer}.parquet")
        assert rows(candidate) == NEW
