"""Isolated history verification, with five pools and an empty calendar month."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import limit_list_ths_history as history
from orchestrator.defs.bootstrap.limit_list_ths_history_events import event_batch
from orchestrator.defs.daily_data_audit.evidence import load_evidence
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io import ths_index
from orchestrator.defs.paths import (
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.sensors.limit_list_ths_sensor import _deliveries
from tests.limit_list_ths_support import KEYS, SAMPLES, client

FIRST = "2023-11-01"
SECOND = "2023-11-02"
NEXT = "2024-01-02"
END = date.fromisoformat(NEXT)


def live():
    return False


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    (tmp_path / "data_lake_staging").mkdir()
    cal = silver_trade_calendar_path(root)
    cal.parent.mkdir(parents=True)

    # Synthetic calendar with just three deliveries and two batches. Values
    # from the 2026-12-11 stock list fixtures, moved to these dates for restart tests.
    def reply(req, _):
        day = dict(req.params)["trade_date"]
        stamp = date.fromisoformat(day).isoformat()
        return [
            (day, *row[1:10], *(v and stamp + v[10:] for v in row[10:14]), *row[14:])
            for row in SAMPLES
            if row[7] == dict(req.params)["limit_type"]
        ]

    calls = client(monkeypatch, reply)
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp_path / "duckdb")
    ) as db:
        db.sql("""select 'SSE' exchange,d::date trade_date,
            d::date in (date '2023-11-01',date '2023-11-02',date '2024-01-02') as is_open
            from generate_series(date '2023-11-01',date '2024-01-02',interval 1 day) t(d)""").write_parquet(
            str(cal)
        )
        plan = history.plan_history(db, root, END)
        yield db, root, plan, calls


def args(command, **kw):
    return SimpleNamespace(
        command=command,
        end=END,
        first=kw.get("first", False),
        all_months=kw.get("all_months", False),
        month=kw.get("month"),
        apply=kw.get("apply"),
    )


def test_dry_run_and_approval_boundaries(setup, monkeypatch):
    db, root, plan, calls = setup
    assert plan["days"] == [FIRST, SECOND, NEXT]
    assert list(history.months(plan["days"])) == [[FIRST, SECOND], [NEXT]]
    before = set(root.parent.rglob("*"))
    history.execute(db, root, args("plan"), live)
    history.execute(db, root, args("publish", first=True), live)
    with pytest.raises(ValueError, match="不匹配"):
        history.execute(db, root, args("publish", first=True, apply="bad"), live)
    with pytest.raises(ValueError, match="首日"):
        history.execute(
            db, root, args("publish", all_months=True, apply=plan["plan_id"]), live
        )
    assert before == set(root.parent.rglob("*")) and not calls
    with pytest.raises(ValueError, match="月份"):
        history.execute(
            db, root, args("publish", month="2023-12", apply=plan["plan_id"]), live
        )
    with pytest.raises(ValueError, match="日历"):
        history.plan_history(db, root, END + timedelta(days=1))
    monkeypatch.setattr(contract, "FIRST_DAY", END)
    with pytest.raises(ValueError, match="日更"):
        history.plan_history(db, root, END)


def test_same_plan_rename_resume_and_monthly_audit(setup, monkeypatch):
    db, root, plan, calls = setup
    command = args("publish", first=True, apply=plan["plan_id"])
    original = ths_index.replace_file

    def crash(a, b):
        original(a, b)
        raise InterruptedError

    with monkeypatch.context() as m:
        m.setattr(ths_index, "replace_file", crash)
        with pytest.raises(InterruptedError):
            history.execute(db, root, command, live)
    assert len(calls) == 5 and raw_limit_list_ths_path(root, FIRST).exists()
    history.execute(db, root, command, live)
    assert len(calls) == 5
    with pytest.raises(ValueError, match="全范围"):
        history.execute(db, root, args("events", first=True), live)
    with pytest.raises(InterruptedError):
        history.execute(
            db,
            root,
            args("publish", all_months=True, apply=plan["plan_id"]),
            lambda: True,
        )
    for _ in range(2):
        history.execute(
            db, root, args("publish", all_months=True, apply=plan["plan_id"]), live
        )
    history.execute(db, root, args("audit", all_months=True), live)
    assert [dict(call.params)["trade_date"] for call in calls] == [
        d for d in ("20231101", "20231102", "20240102") for _ in range(5)
    ]
    assert history.preview(root, plan)["missing_files"] == 0
    extra = raw_limit_list_ths_path(root, "2023-11-04")
    extra.parent.mkdir()
    extra.write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="清单外"):
        history.execute(db, root, args("audit", all_months=True), live)
    assert len(calls) == 15


def test_one_changed_price_with_matching_digest_and_no_false_checks(setup, tmp_path):
    db, root, plan, calls = setup
    records = history.write_month(db, root, plan, [FIRST, SECOND], live)
    target = silver_limit_list_ths_path(root, SECOND)
    target.write_bytes(silver_limit_list_ths_path(root, FIRST).read_bytes())
    with pytest.raises(ValueError, match="检查点"):
        history.audit_month(db, root, plan, [FIRST, SECOND], live)
    # An invalid Silver and a falsified digest must still fail the set comparison.
    db.read_parquet(
        str(silver_limit_list_ths_path(root, FIRST)), hive_partitioning=False
    ).project(
        "* replace (date '2023-11-02' as trade_date, (price+1)::decimal(18,4) as price)"
    ).write_parquet(str(target))
    receipt = records[SECOND]["silver"]
    receipt["file_sha256"] = history.fingerprint(target)
    history.save_record(history.checkpoint(root, plan, SECOND, "silver"), receipt)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        with pytest.raises(ValueError, match="字段不一致"):
            event_batch(db, root, plan, [FIRST, SECOND], instance, live, apply=True)
        assert not instance.get_dynamic_partitions("cn_a_limit_list_ths_trade_days")
    assert len(calls) == 10


def test_partial_events_idempotent_binding_and_daily_audit(
    setup, tmp_path, monkeypatch
):
    db, root, plan, calls = setup
    days = [FIRST, SECOND]
    history.write_month(db, root, plan, days, live)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:

        def run(**kw):
            return event_batch(db, root, plan, days, instance, live, **kw)[1]

        preview = run()
        assert preview["partitions"] == days
        assert len(preview["checks"]) == len(preview["materializations"]) == 4
        assert not instance.get_dynamic_partitions("cn_a_limit_list_ths_trade_days")
        with pytest.raises(ValueError, match="不完整"):
            run(verify=True)
        send = instance.report_runless_asset_event

        def fail_check(event):
            if not isinstance(event, dg.AssetMaterialization):
                raise InterruptedError
            send(event)

        with monkeypatch.context() as m:
            m.setattr(instance, "report_runless_asset_event", fail_check)
            with pytest.raises(InterruptedError):
                run(apply=True)
        after = run(apply=True)
        assert (
            not after["materializations"]
            and not after["partitions"]
            and len(after["checks"]) == 4
        )
        assert not any(run(apply=True).values()) and not any(run(verify=True).values())
        assert _deliveries(instance, root, days) == {
            day: ["ready", "ready"] for day in days
        }
        day = date.fromisoformat(FIRST)
        # Simulate the same audit consumer without changing the production handover.
        monkeypatch.setattr(contract, "FIRST_DAY", day)
        targets = tuple(
            t for t in targets_for_day(day, {day: True}) if t.asset_key in KEYS
        )
        now = datetime.now(contract.SHANGHAI) + timedelta(days=1)
        evidence = load_evidence(instance, targets, day, now)
        report = make_summary(day, now, targets, evidence)
        assert len(report["rows"]) == 2
        assert all(
            row["update"]["status"] == "updated"
            and row["completeness"]["status"] == "complete"
            for row in report["rows"]
        )
        instance.report_runless_asset_event(
            dg.AssetMaterialization(asset_key="silver_limit_list_ths", partition=FIRST)
        )
        with pytest.raises(ValueError, match="物化"):
            run(apply=True)
        assert len(calls) == 10


def test_whole_month_replay_skips_publish_and_catches_extra_weekend(
    setup, monkeypatch, tmp_path
):
    from contextlib import nullcontext

    db, root, plan, calls = setup
    selected = plan["plan_id"]

    def run(command, **kwargs):
        history.execute(db, root, args(command, **kwargs), live)

    run("publish", first=True, apply=selected)
    run("publish", all_months=True, apply=selected)

    def forbid(*a, **kw):
        pytest.fail("completed dates must use the monthly audit")

    monkeypatch.setattr(history, "publish", forbid)
    run("publish", all_months=True, apply=selected)
    assert len(calls) == 15
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        monkeypatch.setattr(
            history,
            "_events_context",
            lambda apply: nullcontext(
                instance if apply else instance.event_log_storage
            ),
        )
        run("events", all_months=True)
        assert not instance.get_dynamic_partitions("cn_a_limit_list_ths_trade_days")
        with pytest.raises(ValueError, match="不完整"):
            run("events", all_months=True, apply=selected)
        run("events", first=True, apply=selected)
        run("events", all_months=True, apply=selected)
        run("verify", all_months=True)
        assert set(
            instance.get_dynamic_partitions("cn_a_limit_list_ths_trade_days")
        ) == set(plan["days"])
        # The synthetic calendar deliberately contains an entire closed month.
        instance.add_dynamic_partitions(
            "cn_a_limit_list_ths_trade_days", ["2023-12-08"]
        )
        with pytest.raises(ValueError, match="非开市日"):
            run("verify", all_months=True)
        instance.add_dynamic_partitions(
            "cn_a_limit_list_ths_trade_days", ["2024-01-01"]
        )
        with pytest.raises(ValueError, match="非开市日"):
            run("verify", month="2024-01")
        assert len(calls) == 15


def test_passed_silver_check_against_another_raw_version(setup, tmp_path, monkeypatch):
    from orchestrator.defs.bootstrap import limit_list_ths_history_events as events

    db, root, plan, _ = setup
    days = [FIRST, SECOND]
    history.write_month(db, root, plan, days, live)
    original = events._metadata

    # Simulate a previously checked Silver whose source has since been superseded.
    def previous(pair, layer):
        mat, check = original(pair, layer)
        if layer == "silver":
            mat["goldenshare/raw_sha256"] = "0" * 64
            check["goldenshare/audit_coverage"]["inputs"][contract.RAW_ASSET] = "0" * 64
        return mat, check

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        with monkeypatch.context() as m:
            m.setattr(events, "_metadata", previous)
            event_batch(db, root, plan, days, instance, live, apply=True)
        assert _deliveries(instance, root, days)[FIRST] == ["ready", "conflict"]
        day = date.fromisoformat(FIRST)
        monkeypatch.setattr(contract, "FIRST_DAY", day)
        targets = tuple(
            t for t in targets_for_day(day, {day: True}) if t.asset_key in KEYS
        )
        now = datetime.now(contract.SHANGHAI) + timedelta(days=1)
        report = make_summary(
            day, now, targets, load_evidence(instance, targets, day, now)
        )
        assert {
            r["scope"]["asset_key"]: r["completeness"]["status"] for r in report["rows"]
        } == {contract.RAW_ASSET: "complete", contract.SILVER_ASSET: "pending"}


def test_interrupt_at_month_boundary_and_resume(setup, monkeypatch):
    db, root, plan, calls = setup
    approved = plan["plan_id"]
    history.execute(db, root, args("publish", first=True, apply=approved), live)
    all_months = args("publish", all_months=True, apply=approved)
    original = history.write_month

    def interrupted(db, root, plan, days, cancelled):
        if days == [NEXT]:
            raise InterruptedError
        return original(db, root, plan, days, cancelled)

    with monkeypatch.context() as m:
        m.setattr(history, "write_month", interrupted)
        with pytest.raises(InterruptedError):
            history.execute(db, root, all_months, live)
    assert len(calls) == 10
    history.execute(db, root, all_months, live)
    assert len(calls) == 15 and all(
        dict(req.params)["trade_date"] == "20240102" for req in calls[10:]
    )


@pytest.mark.parametrize("failure", ["wrong_id", "failed_check"])
def test_bad_check_cannot_be_repaired_by_appending(
    setup, tmp_path, monkeypatch, failure
):
    from dagster._core.definitions.asset_checks.asset_check_evaluation import (
        AssetCheckEvaluation,
        AssetCheckEvaluationTargetMaterializationData,
    )

    db, root, plan, _ = setup
    days = [FIRST, SECOND]
    history.write_month(db, root, plan, days, live)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        send = instance.report_runless_asset_event

        def wrong(event):
            if not isinstance(event, dg.AssetMaterialization):
                target = event.target_materialization_data
                event = AssetCheckEvaluation(
                    asset_key=event.asset_key,
                    check_name=event.check_name,
                    passed=failure != "failed_check",
                    partition=event.partition,
                    metadata=event.metadata,
                    blocking=event.blocking,
                    target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                        storage_id=target.storage_id + int(failure == "wrong_id"),
                        run_id=target.run_id,
                        timestamp=target.timestamp,
                    ),
                )
            send(event)

        with monkeypatch.context() as m:
            m.setattr(instance, "report_runless_asset_event", wrong)
            with pytest.raises(ValueError, match="物化"):
                event_batch(db, root, plan, days, instance, live, apply=True)
        with pytest.raises(ValueError, match="物化"):
            event_batch(db, root, plan, days, instance, live, verify=True)
        day = date.fromisoformat(FIRST)
        monkeypatch.setattr(contract, "FIRST_DAY", day)
        targets = tuple(
            t for t in targets_for_day(day, {day: True}) if t.asset_key in KEYS
        )
        now = datetime.now(contract.SHANGHAI) + timedelta(days=1)
        evidence = load_evidence(instance, targets, day, now)
        report = make_summary(day, now, targets, evidence)
        assert len(report["rows"]) == 2
        assert all(
            row["completeness"]["status"] != "complete" for row in report["rows"]
        )
