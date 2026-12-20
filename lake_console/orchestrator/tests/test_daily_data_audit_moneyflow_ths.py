"""Daily THS stock coverage against publication and check records."""

from datetime import date, datetime
from hashlib import sha256
from types import SimpleNamespace

import dagster as dg
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.asset_guards.moneyflow_ths_readiness import (
    batch_stock_moneyflow_ths_readiness,
)
from orchestrator.defs.assets import moneyflow_ths as assets
from orchestrator.defs.daily_data_audit import jobs
from orchestrator.defs.daily_data_audit.evidence import (
    DeliveryEvidence,
    load_evidence,
    occupied_runless_checks,
    read_summary,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from tests import test_moneyflow_ths_definitions as definitions
from tests.moneyflow_ths_upstream_support import seed_market
from tests.test_moneyflow_ths_raw_merge import A, B, C, old_target, record

env = definitions.env
DAY = date(2026, 12, 18)
AT = datetime.fromisoformat("2026-12-20T19:01:44+08:00")
RAW = "raw_tushare_moneyflow_ths"
SILVER = "silver_moneyflow_ths"
# Tushare doc 0348 and 12/18 published schema. Deliberately different download and file versions.
FLOW = (
    "net_amount",
    "net_d5_amount",
    "buy_lg_amount",
    "buy_lg_amount_rate",
    "buy_md_amount",
    "buy_md_amount_rate",
    "buy_sm_amount",
    "buy_sm_amount_rate",
)
PROOF = "moneyflow_ths_coverage"


def targets(day):
    return tuple(
        t for t in targets_for_day(day, {day: True}) if t.asset_key in (RAW, SILVER)
    )


def proof(**changes):
    return {
        "trade_date": DAY.isoformat(),
        "file_sha256": "a" * 64,
        "expected_sha256": sha256(b"000001.SZ\n600000.SH").hexdigest(),
        "expected_count": 2,
        "suspended_count": 0,
        "flow_null_counts": dict.fromkeys(FLOW, 0),
        "flow_null_stock_count": 0,
        "source_null_counts": {"name": 2, "pct_change": 2, "latest": 2},
        **changes,
    }


def bundle(
    key, *, publication=None, supplement=None, passed=True, run="producer", **changes
):
    # Mimic load_evidence after binding to the latest materialization. Native path below.
    fields = {
        "file_sha256": ("a" if key == RAW else "b") * 64,
        "raw_sha256": ("d" if key == RAW else "a") * 64,
    }
    if key == RAW:
        fields.update(missing_record_codes=[], null_value_codes=[A, B])
    if publication is not None:
        fields[PROOF] = publication
    count = changes.pop("rows", 2)
    fields.update(changes)
    published = dg.AssetMaterialization(
        asset_key=key,
        partition=DAY.isoformat(),
        metadata={
            "dagster/row_count": count,
            **{
                f"goldenshare/{k}": dg.MetadataValue.json(v)
                if isinstance(v, list)
                else v
                for k, v in fields.items()
            },
        },
    )
    materialization = SimpleNamespace(
        asset_materialization=published,
        timestamp=AT.timestamp(),
        run_id="producer",
        storage_id=11,
    )
    check = SimpleNamespace(
        id=12,
        event=SimpleNamespace(timestamp=AT.timestamp()),
        run_id=run,
        evaluation=SimpleNamespace(
            passed=passed,
            description=None,
            metadata={f"goldenshare/{PROOF}": dg.MetadataValue.json(supplement)}
            if supplement
            else {},
        ),
    )
    name = (
        f"{key}_file_contract_check" if key == RAW else f"{key}_standardization_check"
    )
    return DeliveryEvidence(materialization, {name: check})


def rows(raw, silver=None):
    report = make_summary(
        DAY, AT, targets(DAY)[::-1], {RAW: raw, SILVER: silver or bundle(SILVER)}
    )
    return {r["scope"]["asset_key"]: r for r in report["rows"]}


@pytest.mark.parametrize("legacy", [False, True])
def test_source_nulls_are_reported_separately_on_both_layers(legacy):
    raw = (
        bundle(RAW, supplement=proof(), run="")
        if legacy
        else bundle(RAW, publication=proof())
    )
    result = rows(raw)
    for row in result.values():
        c = row["completeness"]
        assert row["update"]["status"] == "updated"
        assert c["status"] == "complete"
        assert c["actual_count"] == c["expected_count"] == 2
        assert c["missing_count"] == c["extra_count"] == 0
        for field in ("股票名称", "涨跌幅", "最新价"):
            assert f"{field} 2 条" in c["reason"]["message"]
    assert result[SILVER]["version"]["inputs"][0]["target_version"] == "a" * 64


@pytest.mark.parametrize("field", FLOW)
def test_any_missing_flow_field_is_a_gap_on_both_layers(field):
    p = proof(
        flow_null_counts={**dict.fromkeys(FLOW, 0), field: 1}, flow_null_stock_count=1
    )
    for row in rows(bundle(RAW, publication=p)).values():
        c = row["completeness"]
        assert c["status"] == "gap" and c["missing_count"] == 0
        assert "1 只股票" in c["reason"]["message"] and "源端" in c["reason"]["message"]


def test_optional_suspended_return_cannot_replace_missing_stock():
    raw = bundle(RAW, publication=proof(suspended_count=1), missing_record_codes=[B])
    for row in rows(raw).values():
        c = row["completeness"]
        assert c["status"] == "gap"
        assert (
            c["expected_count"],
            c["actual_count"],
            c["missing_count"],
            c["extra_count"],
        ) == (2, 1, 1, 0)
        assert c["samples"] == [{"ts_code": B, "change": "missing"}]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"publication": proof(), "passed": False},
        {"publication": proof(expected_sha256="")},
        {"publication": proof(flow_null_counts={})},
        {"supplement": proof(file_sha256="d" * 64)},
        {"publication": proof(trade_date="2026-12-17")},
        {"publication": proof(), "rows": 3},
        {"publication": proof(expected_count=3), "supplement": proof()},
        {"publication": proof(), "file_sha256": "x" * 64},
        {"publication": proof(source_null_counts={})},
    ],
)
def test_unverified_raw_cannot_confirm_either_layer(changes):
    assert {
        r["completeness"]["status"] for r in rows(bundle(RAW, **changes)).values()
    } == {"pending"}


@pytest.mark.parametrize(
    "changes",
    [
        {"raw_sha256": "d" * 64},
        {"passed": False},
        {"run": "older"},
        {"file_sha256": ""},
        {"rows": 1},
    ],
)
def test_silver_needs_same_raw_and_own_passing_standardization(changes):
    result = rows(bundle(RAW, publication=proof()), bundle(SILVER, **changes))
    assert result[RAW]["completeness"]["status"] == "complete"
    assert result[SILVER]["completeness"]["status"] == "pending"


@pytest.mark.usefixtures("isolated_moneyflow_transport")
def test_native_publications_and_incremental_report(env, monkeypatch):
    # Real local events and production SQL. Only the upstream, resources, date and scope are isolated.
    day = date.fromisoformat(definitions.DAY)
    seed_market(env.instance, env.lake, env.staging, (definitions.DAY,), suspended=(C,))
    old_target(env, [record(A)])
    definitions.set_rows(
        env,
        [
            dict(
                record(A, "0", name=None), latest=None, pct_change=None, net_amount=None
            ),
            dict(record(B, "-2"), latest=None),
            record(C, None),
        ],
    )
    raw = definitions.run(env, RAW + "_update_job")
    assert raw.success and definitions.run(env, SILVER + "_update_job").success
    md = raw.get_asset_materialization_events()[
        0
    ].event_specific_data.materialization.metadata
    assert md["goldenshare/null_value_codes"].value == [C, B]
    assert md[f"goldenshare/{PROOF}"].value == proof(
        trade_date=definitions.DAY,
        file_sha256=md["goldenshare/file_sha256"].value,
        suspended_count=1,
        source_null_counts={"name": 1, "pct_change": 2, "latest": 3},
    )
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(env.lake))
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {day: True})
    selected = targets(day)
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: selected)
    monkeypatch.setattr(jobs.dc_member_refresh, "enabled", lambda _: False)
    observed = []
    load = jobs.load_evidence

    def capture(instance, selected, *args):
        observed.append({t.asset_key for t in selected})
        return load(instance, selected, *args)

    monkeypatch.setattr(jobs, "load_evidence", capture)

    def refresh(changed):
        config = {"business_date": day.isoformat(), "changed_asset_keys": changed}
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=env.instance,
            run_config={"ops": {"generate_data_audit_summary": {"config": config}}},
        )
        assert result.success and observed[-1] == {RAW, SILVER}
        report = read_summary(env.instance, day)
        return {r["scope"]["asset_key"]: r["completeness"] for r in report["rows"]}

    first = refresh([])
    assert set(first) == {RAW, SILVER}
    for c in first.values():
        assert (
            c["status"] == "complete" and c["expected_count"] == c["actual_count"] == 2
        )
        assert "最新价 3 条" in c["reason"]["message"]
    # A revised file no longer has source nulls. The old Silver still points at the earlier Raw.
    definitions.set_rows(env, [record(A, "3"), record(B, "4")])
    assert definitions.run(env, RAW + "_update_job").success
    revised = refresh([RAW])
    assert (
        revised[RAW]["status"] == "complete"
        and "源端" not in revised[RAW]["reason"]["message"]
    )
    assert revised[SILVER]["status"] == "pending"
    assert definitions.run(env, SILVER + "_update_job").success
    for c in refresh([SILVER]).values():
        assert c["status"] == "complete" and "源端" not in c["reason"]["message"]


@pytest.mark.usefixtures("isolated_moneyflow_transport")
def test_historical_raw_check_binds_original_without_invalidating_delivery(
    env, monkeypatch
):
    # Reproduce the original event shape without changing the original file check.
    day = date.fromisoformat(definitions.DAY)
    selected = targets(day)
    update = assets.update_daily_moneyflow_raw

    def legacy(**kwargs):
        result = update(**kwargs)
        del result[PROOF]
        return result

    monkeypatch.setattr(assets, "update_daily_moneyflow_raw", legacy)
    seed_market(env.instance, env.lake, env.staging, (definitions.DAY,), codes=(A, B))
    definitions.set_rows(
        env,
        [
            dict(record(code, name=None), latest=None, pct_change=None)
            for code in (A, B)
        ],
    )
    assert definitions.run(env, RAW + "_update_job").success
    assert definitions.run(env, SILVER + "_update_job").success
    now = datetime.now(AT.tzinfo)
    initial = load_evidence(env.instance, selected, day, now)
    assert make_summary(day, now, selected, initial)["summary"]["pending"] == 2
    source = initial[RAW].materialization
    digest = source.asset_materialization.metadata["goldenshare/file_sha256"].value
    name = RAW + "_file_contract_check"
    slots = {(RAW, definitions.DAY, name)}
    assert not occupied_runless_checks(env.instance, slots)
    env.instance.report_runless_asset_event(
        AssetCheckEvaluation(
            asset_key=dg.AssetKey(RAW),
            partition=definitions.DAY,
            check_name=name,
            passed=True,
            blocking=True,
            metadata={
                **initial[RAW].checks[name].evaluation.metadata,
                f"goldenshare/{PROOF}": dg.MetadataValue.json(
                    proof(trade_date=definitions.DAY, file_sha256=digest)
                ),
            },
            target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                storage_id=source.storage_id,
                run_id=source.run_id,
                timestamp=source.timestamp,
            ),
        )
    )
    assert occupied_runless_checks(env.instance, slots) == slots
    ready = batch_stock_moneyflow_ths_readiness(
        env.instance, env.lake, (definitions.DAY,)
    )
    assert all(ready[layer][definitions.DAY].ready for layer in ("raw", "silver"))
    now = datetime.now(AT.tzinfo)
    after = load_evidence(env.instance, selected, day, now)
    assert after[RAW].materialization.storage_id == source.storage_id
    assert make_summary(day, now, selected, after)["summary"]["complete"] == 2
