"""LLD §30.7.10. Real isolated runs and Parquet. Only Tushare and the date guard are replaced."""

import json

import pytest

from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_handoff as handoff
from tests import test_adj_factor_revision_tracking as checks
from tests.test_adj_factor_revision import (
    BOCOM,
    CATL,
    NEW,
    OLD,
    PLAN,
    RECENT,
    SPDB,
    files,
    identities,
    table,
)

case = samples.case
audit = checks.audit
automatic = handoff.automatic
summary = checks.summary
items = checks.items
MISSING = {CATL: 1.9568}


def suspension(case, events=(("S", None),), day=RECENT, codes=(SPDB,)):
    # Silver contract in suspend_d_checks. S and R can coexist on a single day.
    table(samples.silver_stock_suspend_daily_path(case["lake"], day),
          "ts_code VARCHAR, trade_date DATE, suspend_type VARCHAR, suspend_timing VARCHAR",
          [(code, day, kind, timing) for code in codes for kind, timing in events])


def decision(audit, result, code=SPDB, reason="source_missing", action="retain", day=RECENT):
    _, instance, root, _, _ = audit
    ref = summary(instance, result)["pending"][day]["items"]
    row, = [r for r in items(root, ref["run_id"], day)
            if r["ts_code"] == code and r["reason"] == reason and r["state"] == "open"]
    return {"issue_id": row["issue_id"], "ts_code": code, "reason": reason, "decision": action,
                "evidence_sha256": ref["sha256"], "approved_by": "reviewer", "rationale": "已按原交易日核实",
                "approved_at": "2026-12-13T12:30:00+08:00", "record_ref": "isolated-approval-1"}


def missing(case, audit, *, mix=False):
    run, _, _, responses, _ = audit
    suspension(case)
    files(case["lake"], RECENT, NEW, NEW)
    responses[RECENT] = [{**MISSING, BOCOM: 2.8} if mix else MISSING]
    first = run(target_date=RECENT)
    assert first.success
    return first, decision(audit, first)


def test_one_decision_no_source_no_publish_and_replay(case, audit):
    run, instance, root, _, calls = audit
    first, approve = missing(case, audit, mix=True)
    before = identities(case)
    other, = [r for r in items(root, first.run_id) if r["ts_code"] == BOCOM]
    recorded = run(target_date=RECENT, manual_decision=approve)
    data = summary(instance, recorded)
    assert recorded.success and data["pending"][RECENT]["count"] == 1
    assert data["days"][RECENT]["resolved"] == 1 and data["days"][RECENT]["retained"] == 0
    assert data["retained"][RECENT]["count"] == 1
    assert data["coverage"] == summary(instance, first)["coverage"] and SPDB not in json.dumps(data)
    assert other in items(root, recorded.run_id)
    held, = [r for r in items(root, recorded.run_id) if r["ts_code"] == SPDB]
    assert held["state"] == "retained" and json.loads(held["decision"]) == approve
    proof = json.loads((root / recorded.run_id / RECENT / "receipt.json").read_bytes())
    assert proof["observed_at"] == [] and proof["result"]["latest"]["status"] == "not_requested"
    again = summary(instance, run(target_date=RECENT, manual_decision=approve))
    assert again["days"][RECENT]["resolved"] == 0 and again["pending"] == data["pending"]
    assert again["retained"] == data["retained"] and calls == [RECENT] and before == identities(case)


def test_missing_again_after_source_returns_in_same_run(case, audit):
    run, instance, root, responses, calls = audit
    _, approve = missing(case, audit)
    recorded = run(target_date=RECENT, manual_decision=approve)
    assert not summary(instance, recorded)["pending"]
    responses[RECENT] = [MISSING, {CATL: 1.8928, SPDB: 17.3771}, {CATL: 1.8928}]
    same = summary(instance, run(target_date=RECENT))
    assert same["days"][RECENT]["retained"] == 1 and not same["pending"]
    assert same["retained"] == summary(instance, recorded)["retained"]
    again = run(target_date=RECENT)
    data = summary(instance, again)
    assert not data["retained"] and data["pending"][RECENT]["reasons"] == {"source_missing": 1}
    row, = [r for r in items(root, again.run_id) if r["ts_code"] == SPDB]
    assert row["issue_id"] != approve["issue_id"] and calls == [RECENT] * 4


@pytest.mark.parametrize("change", [
    {"evidence_sha256": "stale"}, {"decision": "close_without_change"}, {"ts_code": BOCOM},
    {"reason": "value"}, {"issue_id": "absent"}, {"approved_at": "noon"}, {"record_ref": " "},
    {"approved_by": ""}, {"rationale": ""}, {"decision": "corrected", "record_ref": "missing"},
])
def test_invalid_approval_cannot_change_pending(case, audit, change):
    run, instance, _, _, calls = audit
    first, approve = missing(case, audit)
    submitted = run(target_date=RECENT, manual_decision={**approve, **change})
    data = summary(instance, submitted)
    assert not submitted.success and data["pending"] == summary(instance, first)["pending"]
    assert not data["retained"] and calls == [RECENT]
    assert run(target_date=RECENT, manual_decision=approve).success


@pytest.mark.parametrize("extra", [{"target_date": None}, {"first_planned_date": handoff.FIRST},
                                  {"resume_run_id": "wrong"}, {"difference_sha256": "wrong"}])
def test_decision_does_not_mix_with_execution(case, audit, extra):
    run, instance, root, _, calls = audit
    first, approve = missing(case, audit)
    failed = run(**{"target_date": RECENT, "manual_decision": approve, **extra})
    assert not failed.success and not (root / failed.run_id / "attempt.json").exists()
    assert calls == [RECENT] and summary(instance, first)["pending"]


def test_target_plan_and_stock_evidence_must_still_match(case, audit):
    run, instance, _, responses, calls = audit
    first, approve = missing(case, audit)
    for planned, day in [(PLAN, samples.OLDER), ("2026-12-07", RECENT)]:
        failed = run(planned, target_date=day, manual_decision=approve)
        assert not failed.success and summary(instance, failed)["pending"] == summary(instance, first)["pending"]
    responses[RECENT] = [MISSING]
    recent = run(target_date=RECENT)
    current = decision(audit, recent)
    assert current["issue_id"] == approve["issue_id"] and current["evidence_sha256"] != approve["evidence_sha256"]
    assert not run(target_date=RECENT, manual_decision=approve).success
    revised = {CATL: 1.9568, SPDB: 19.26}
    files(case["lake"], RECENT, revised, revised)
    failed = run(target_date=RECENT, manual_decision=current)
    assert not failed.success and calls == [RECENT, RECENT]
    assert summary(instance, failed)["pending"] == summary(instance, recent)["pending"]


def test_decisions_preserve_other_reasons_whole_day_failure_and_other_days(case, audit):
    run, instance, root, responses, calls = audit
    suspension(case, codes=(CATL,))
    responses[RECENT] = [NEW, {SPDB: 17.3771}, RuntimeError("offline")]
    responses[samples.OLDER] = [RuntimeError("offline")]
    first = run()
    assert not first.success
    failed = run(target_date=RECENT)
    data = summary(instance, failed)
    before = data["pending"][RECENT]
    assert before["problems"]["prepare"] and before["reasons"] == {"source_missing": 1, "value": 1}
    original = items(root, before["items"]["run_id"])
    approve = decision(audit, failed, CATL)
    saved = run(target_date=RECENT, manual_decision=approve)
    assert saved.success and calls == [RECENT, RECENT, samples.OLDER, RECENT]
    after = summary(instance, saved)["pending"]
    assert after[samples.OLDER] == data["pending"][samples.OLDER]
    assert after[RECENT]["reasons"] == {"value": 1} and after[RECENT]["count"] is None
    assert after[RECENT]["problems"] == before["problems"]
    assert next(r for r in original if r["reason"] == "value") in items(root, saved.run_id)


def test_approved_no_change_for_missing_key_does_not_add_it(case, audit):
    run, instance, root, _, calls = audit
    _first, approve = missing(case, audit, mix=True)
    saved = run(target_date=RECENT, manual_decision=approve)
    other = decision(audit, saved, BOCOM, "missing_both", "close_without_change")
    before = identities(case)
    final = run(target_date=RECENT, manual_decision=other)
    data = summary(instance, final)
    assert final.success and not data["pending"] and data["retained"][RECENT]["count"] == 1
    assert {r["ts_code"]: r["state"] for r in items(root, final.run_id)} == {SPDB: "retained", BOCOM: "resolved"}
    assert calls == [RECENT] and identities(case) == before


@pytest.mark.parametrize("change", ["value", "identity", "resume", "intraday", "file_only", "other_stock"])
def test_retention_depends_on_facts_not_file_version(case, audit, change):
    run, instance, _, responses, _ = audit
    _, approve = missing(case, audit)
    assert run(target_date=RECENT, manual_decision=approve).success
    if change == "value":
        revised = {CATL: 1.9568, SPDB: 19.26}
        files(case["lake"], RECENT, revised, revised)
    elif change == "other_stock":
        files(case["lake"], RECENT, OLD, OLD)
    elif change in ("identity", "file_only"):
        path = samples.silver_stock_lifecycle_path(case["lake"])
        listed = "2000-01-01" if change == "identity" else "1999-11-10"
        table(path, "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN",
              [(CATL, "L", "2018-06-11", None, True), (SPDB, "L", listed, None, True)])
    else:
        suspension(case, (("S", None), ("R", None)) if change == "resume" else (("S", "09:30-10:00"),))
    responses[RECENT] = [MISSING, MISSING]
    data = summary(instance, run(target_date=RECENT))
    if change in ("file_only", "other_stock"):
        assert data["days"][RECENT]["retained"] == 1 and not data["pending"]
    else:
        assert not data["retained"] and data["pending"][RECENT]["reasons"] == {"source_missing": 1}


def test_missing_facts_and_failed_request_keep_original_then_confirm(case, audit):
    run, instance, _, responses, _ = audit
    _, approve = missing(case, audit)
    approved = summary(instance, run(target_date=RECENT, manual_decision=approve))
    responses[RECENT] = [RuntimeError("offline"), MISSING, MISSING, MISSING]
    failed = summary(instance, run(target_date=RECENT))
    assert failed["retained"] == approved["retained"] and not failed["days"][RECENT]["retained"]
    path = samples.silver_stock_suspend_daily_path(case["lake"], RECENT)
    path.rename(path.with_suffix(".absent"))
    for _ in range(2):
        unknown = summary(instance, run(target_date=RECENT))
        assert unknown["days"][RECENT]["retained"] == unknown["days"][RECENT]["new"] == 0
        assert unknown["retained"][RECENT]["unverified"] == 1 and unknown["pending"][RECENT]["count"] == 1
    suspension(case)
    confirmed = summary(instance, run(target_date=RECENT))
    assert confirmed["days"][RECENT]["retained"] == 1 and not confirmed["pending"]


@pytest.mark.parametrize("value", [17.3771, 19.26])
def test_restored_value_revokes_previous_decision_even_if_it_goes_missing_again(case, audit, value):
    run, instance, _, responses, _ = audit
    _, approve = missing(case, audit)
    assert run(target_date=RECENT, manual_decision=approve).success
    restored = {**NEW, SPDB: value}
    responses[RECENT] = [restored] * (1 if value == 17.3771 else 2) + [MISSING]
    back = summary(instance, run(target_date=RECENT))
    assert not back["retained"] and not back["pending"]
    assert all(samples.rows(p) == restored for p in samples.history._targets(case["lake"], RECENT).values())
    later = run(target_date=RECENT)
    assert decision(audit, later)["issue_id"] != approve["issue_id"]
    assert not run(target_date=RECENT, manual_decision=approve).success


RETIRED = ["000016.SZ", "002731.SZ", "301139.SZ", "601059.SH", "601198.SH"]
HALTED = ["600185.SH", "600567.SH", "688121.SH", "688496.SH", "688798.SH"]
NOV19, NOV20 = "2026-11-19", "2026-11-20"


def historical(case, automatic):
    from datetime import date, timedelta

    # Same synthetic original values and list dates as handoff.acceptance, independent expected codes from §29.1.
    _, instance, _, responses, _ = automatic
    instance.add_dynamic_partitions(samples.ADJ_FACTOR_PARTITION_SET, [NOV19, NOV20])
    lake = case["lake"]
    dates = [date(2026, 12, 31) - timedelta(days=i) for i in range(70)]
    table(samples.silver_trade_calendar_path(lake), "exchange VARCHAR, trade_date DATE, is_open BOOLEAN",
          [("SSE", d, d.weekday() < 5) for d in dates])
    ended = {**{code: "2026-10-23" for code in RETIRED}, "688121.SH": "2026-12-04", "688496.SH": "2026-12-11"}
    table(samples.silver_stock_lifecycle_path(lake),
          "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN",
          [(code, "D" if code in ended else "L", "2015-01-01", ended.get(code), True)
           for code in [CATL, SPDB, *RETIRED, *HALTED]])
    for day in (NOV19, NOV20, handoff.FRIDAY, handoff.NOV24):
        values = {**NEW, **dict.fromkeys(HALTED, 2.0)}
        if day in (NOV19, NOV20):
            values.update(dict.fromkeys(RETIRED, 2.0))
        if day == handoff.FRIDAY:
            del values["688121.SH"], values["688496.SH"]
        files(lake, day, values, values)
        response = NEW if day == NOV20 else {k: v for k, v in values.items() if k not in RETIRED}
        responses[day] = [response, response]
    suspension(case, day=NOV20, codes=HALTED)


@pytest.mark.parametrize("early", [True, False])
def test_accepted_five_and_ten_follow_each_key_through_handoff(case, automatic, early):
    run, instance, root, responses, calls = automatic
    historical(case, automatic)
    if not early:
        start = run(handoff.FIRST, first_planned_date=handoff.FIRST)
        assert start.success and not summary(instance, start)["pending"]
    for day, planned, count in [(NOV19, NOV20, 5), (NOV20, "2026-11-23", 10)]:
        observed = run(planned, target_date=day)
        data = summary(instance, observed)
        assert observed.success and data["days"][day]["retained"] == count and not data["pending"]
        assert data["retained"][day]["count"] == count
        assert not (root / observed.run_id / day / "items.parquet").exists()
    untouched = data["retained"][NOV19]
    responses[NOV20] = [{**NEW, "688121.SH": 2.0}, NEW]
    back = run("2026-12-10", target_date=NOV20)
    partial = summary(instance, back)
    assert back.success and partial["days"][NOV20]["retained"] == 9 and not partial["pending"]
    assert {r["ts_code"] for r in items(root, back.run_id, NOV20)} == set(RETIRED + HALTED) - {"688121.SH"}
    if early:
        start = run(handoff.FIRST, first_planned_date=handoff.FIRST)
        assert start.success and summary(instance, start)["retained"] == partial["retained"]
    later = run("2026-12-10", target_date=NOV20)
    final = summary(instance, later)
    assert final["pending"][NOV20]["count"] == 1 and final["retained"][NOV20]["count"] == 9
    assert final["retained"][NOV19] == untouched and calls.count(NOV20) == 3
    assert decision(automatic, later, "688121.SH", day=NOV20)["ts_code"] == "688121.SH"


def test_historical_missing_suspension_is_unconfirmed_only_for_halted_stocks(case, automatic):
    run, instance, _, _, _ = automatic
    historical(case, automatic)
    assert run(handoff.FIRST, first_planned_date=handoff.FIRST).success
    path = samples.silver_stock_suspend_daily_path(case["lake"], NOV20)
    path.rename(path.with_suffix(".unavailable"))
    failed = summary(instance, run("2026-12-10", target_date=NOV20))
    assert failed["days"][NOV20]["retained"] == 5 and failed["days"][NOV20]["new"] == 0
    assert failed["pending"][NOV20]["count"] == 5 and failed["retained"][NOV20]["unverified"] == 5
    suspension(case, day=NOV20, codes=HALTED)
    complete = summary(instance, run("2026-12-10", target_date=NOV20))
    assert not complete["pending"] and complete["days"][NOV20]["retained"] == 10


@pytest.mark.parametrize("after_receipt", [True, False])
def test_interrupted_decision_replays_only_a_complete_receipt(case, audit, monkeypatch, after_receipt):
    import dagster as dg

    from orchestrator.defs import adj_factor_revision_tracking as tracking

    run, instance, root, _, calls = audit
    _, approve = missing(case, audit)
    checkpoint = tracking._checkpoint

    def stop(path, data):
        if path.name == "receipt.json":
            if after_receipt:
                checkpoint(path, data)
            raise dg.DagsterExecutionInterruptedError()
        checkpoint(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(tracking, "_checkpoint", stop)
        failed = run(target_date=RECENT, manual_decision=approve)
    assert not failed.success
    assert (root / failed.run_id / RECENT / "receipt.json").exists() == after_receipt
    later = run(target_date=RECENT, manual_decision=approve)
    data = summary(instance, later)
    assert later.success and not data["pending"] and calls == [RECENT]
    assert data["days"][RECENT]["resolved"] == int(not after_receipt)
    assert bool(data["recovered"][0]["days"]) == after_receipt
    assert data["retained"][RECENT]["count"] == 1


def correction(case, changed_code, damage):
    """§29.5 acceptance fields from 2026-12-09. Use real candidate, readback and publication receipts."""
    from datetime import datetime, timezone

    operation = case["run_id"]
    changed = {**NEW, changed_code: 2.1234}
    kwargs = {"lake": case["lake"], "staging": case["staging"], "operation_id": operation, "registered": {RECENT}}
    samples.history.prepare_history_refresh(
        **kwargs, start=RECENT, end=RECENT, pages=lambda day: [(0, samples.source(day, changed))],
    )
    samples.history.publish_history_refresh(**kwargs)
    folder = case["staging"] / "adj_factor" / "history_refresh" / operation
    diff, = (folder / RECENT).glob("attempt-*/differences.parquet")
    layers = {}
    latest = {"day": RECENT, "requested_at": datetime.now(timezone.utc).isoformat(),
              "same_as_sealed": damage != "source", "layers": {}}
    for layer, target in samples.history._targets(case["lake"], RECENT).items():
        assert samples.rows(target) == {**NEW, changed_code: 2.1234}
        proof = folder / RECENT / f"{layer}-publication.json"
        layers[layer] = {"receipt": str(proof.relative_to(folder)), "receipt_sha256": handoff.digest(proof),
                         "published_sha256": handoff.digest(target)}
        latest["layers"][layer] = {"file_sha256": handoff.digest(target), "changed": 0}
    if damage == "receipt":
        layers["silver"]["receipt_sha256"] = "unrelated"
    report = folder / "acceptance.json"
    report.write_text(json.dumps({"operation_id": operation, "lake_root": str(case["lake"]), "days": [
        {"day": RECENT, "status": "通过", "differences": str(diff.relative_to(folder)),
         "differences_sha256": handoff.digest(diff), "layers": layers, "latest_source": latest},
    ]}))
    return {"record_ref": operation, "acceptance_sha256": handoff.digest(report)}


@pytest.mark.parametrize("damage", [None, "other_stock", "receipt", "source", "digest"])
def test_separate_correction_requires_verified_key_and_both_layers(case, audit, damage):
    run, instance, _, responses, calls = audit
    responses[RECENT] = [NEW, {SPDB: 17.3771}]
    first = run(target_date=RECENT)
    approve = decision(audit, first, CATL, "value", "corrected")
    approve.update(correction(case, SPDB if damage == "other_stock" else CATL, damage))
    if damage == "digest":
        approve["acceptance_sha256"] = "unknown"
    before = identities(case)
    result = run(target_date=RECENT, manual_decision=approve)
    data = summary(instance, result)
    assert result.success == (damage is None)
    assert calls == [RECENT, RECENT] and identities(case) == before
    if damage:
        assert data["pending"] == summary(instance, first)["pending"]
    else:
        assert data["pending"][RECENT]["reasons"] == {"source_missing": 1}
        assert data["days"][RECENT]["resolved"] == 1


def test_missing_approval_evidence_survives_without_implicit_recheck(case, audit):
    run, instance, root, _, calls = audit
    first, approve = missing(case, audit)
    path = root / first.run_id / RECENT / "items.parquet"
    saved = path.read_bytes()
    path.write_bytes(saved + b"changed")
    bad = run(target_date=RECENT, manual_decision=approve)
    assert not bad.success and summary(instance, bad)["pending"] == summary(instance, first)["pending"]
    path.write_bytes(saved)
    assert run(target_date=RECENT, manual_decision=approve).success and calls == [RECENT]


def test_a_matching_suspension_flag_alone_does_not_prove_unchanged_facts(case, audit):
    run, instance, _, _, calls = audit
    first, approve = missing(case, audit)
    suspension(case, (("S", None), ("R", None)))
    result = run(target_date=RECENT, manual_decision=approve)
    assert not result.success and calls == [RECENT]
    assert summary(instance, result)["pending"] == summary(instance, first)["pending"]


def test_no_retention_when_both_local_keys_disappear(case, automatic):
    run, instance, root, _, _ = automatic
    historical(case, automatic)
    assert run(handoff.FIRST, first_planned_date=handoff.FIRST).success
    # Neither local layer nor Tushare now contains the approved delisted key.
    remaining = {**NEW, **dict.fromkeys(RETIRED[1:] + HALTED, 2.0)}
    files(case["lake"], NOV20, remaining, remaining)
    before = identities(case, NOV20)
    result = run("2026-12-10", target_date=NOV20)
    data = summary(instance, result)
    assert data["days"][NOV20]["retained"] == 9 and data["pending"][NOV20]["reasons"] == {"missing_both": 1}
    item, = [r for r in items(root, result.run_id, NOV20) if r["ts_code"] == RETIRED[0]]
    assert item["state"] == "open" and item["next_step"] == "review"
    assert identities(case, NOV20) == before


def test_damaged_retention_evidence_blocks_only_that_day(case, automatic):
    run, instance, _, _, calls = automatic
    historical(case, automatic)
    first = summary(instance, run(handoff.FIRST, first_planned_date=handoff.FIRST))
    ref = first["retained"][NOV20]
    path = case["staging"] / "adj_factor" / "history_refresh" / ref["operation_id"] / ref["differences"]
    path.write_bytes(path.read_bytes() + b"changed")
    calls.clear()
    target = run("2026-12-10", target_date=NOV20)
    assert not target.success and calls == []
    assert summary(instance, target)["retained"] == first["retained"]
    assert run(NOV20, target_date=NOV19).success and calls == [NOV19]
