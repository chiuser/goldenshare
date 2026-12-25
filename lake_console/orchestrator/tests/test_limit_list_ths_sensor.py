"""THS stock limit list acceptance: real downloader, isolated storage and a scripted transport."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import dagster as dg
import pytest
import sqlalchemy as sa
from dagster._core.storage.event_log.schema import AssetCheckExecutionsTable as Checks

from orchestrator.defs.assets.limit_list_ths import (
    raw_tushare_limit_list_ths,
    silver_limit_list_ths,
)
from orchestrator.defs.checks.limit_list_ths_checks import (
    raw_tushare_limit_list_ths_partition_contract_check,
    silver_limit_list_ths_partition_contract_check,
)
from orchestrator.defs.daily_data_audit import jobs, registry
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.daily_data_audit.evidence import (
    find_audit_changes,
    load_evidence,
)
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.jobs.limit_list_ths import raw_limit_list_ths_update_job
from orchestrator.defs.partitions import cn_a_limit_list_ths_trade_days
from orchestrator.defs.paths import (
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.sensors import limit_list_ths_sensor
from orchestrator.defs.sensors.limit_list_ths_sensor import (
    evaluate_limit_list_ths,
    limit_list_ths_trade_day_partition_sensor,
    raw_limit_list_ths_update_job_sensor,
)
from tests.limit_list_ths_support import (
    AT,
    DATE,
    DAY,
    KEYS,
    KINDS,
    client,
    make_lake,
    sample,
)

lake = pytest.fixture(make_lake)


def isolated_definitions(root):
    return dg.Definitions(
        assets=[
            dg.AssetSpec("silver_trade_calendar"),
            raw_tushare_limit_list_ths,
            silver_limit_list_ths,
        ],
        asset_checks=[
            raw_tushare_limit_list_ths_partition_contract_check,
            silver_limit_list_ths_partition_contract_check,
        ],
        jobs=[raw_limit_list_ths_update_job],
        sensors=[
            limit_list_ths_trade_day_partition_sensor,
            raw_limit_list_ths_update_job_sensor,
        ],
        resources={
            "lake_root": LakeRootResource(root_path=str(root)),
            "duckdb": DuckDBResource(),
        },
    )


def targets(open_day=True):
    return tuple(
        t
        for t in registry.targets_for_day(DATE, {DATE: open_day})
        if t.asset_key in ("raw_tushare_limit_list_ths", "silver_limit_list_ths")
    )


def test_handover_and_first_two_open_days(lake, monkeypatch, tmp_path):
    # Replay the Dec 11 sample on the next two SSE open days. Only the
    # trade date and dates of non-null timestamps are moved for this test.
    def reply(req, index):
        day = dict(req.params)["trade_date"]
        stamp = date.fromisoformat(day).isoformat()
        return [
            (day, *row[1:10], *(v and stamp + v[10:] for v in row[10:14]), *row[14:])
            for row in sample(req, index)
        ]

    assert contract.FIRST_DAY == date(2026, 12, 14)
    calls = client(monkeypatch, reply)
    defs = isolated_definitions(lake)
    job = defs.resolve_job_def("raw_limit_list_ths_update_job")
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )

        def evaluate(at, *, register=False):
            return evaluate_limit_list_ths(ctx, at, register=register)

        assert not any(t.requires_update for t in targets())
        for day in (11, 12, 13):
            at = datetime(2026, 12, day, 19, 30, tzinfo=contract.SHANGHAI)
            assert not evaluate(at, register=True).dynamic_partitions_requests
            assert not evaluate(at).run_requests

        for day in (14, 15):
            at = datetime(2026, 12, day, 19, 30, tzinfo=contract.SHANGHAI)
            key = at.date().isoformat()
            early = at - timedelta(seconds=1)
            (registration,) = evaluate(early, register=True).dynamic_partitions_requests
            assert registration.partitions_def_name == "cn_a_limit_list_ths_trade_days"
            assert list(registration.partition_keys) == [key]
            assert not evaluate(at).run_requests
            instance.add_dynamic_partitions(registration.partitions_def_name, [key])
            assert not evaluate(early).run_requests
            (request,) = evaluate(at).run_requests
            assert request.partition_key == key
            assert request.run_key == f"raw_limit_list_ths:{key}"

            calendar = {at.date(): True}
            due = tuple(
                t
                for t in registry.targets_for_day(at.date(), calendar)
                if t.asset_key in KEYS
            )
            midnight = datetime(2026, 12, day + 1, tzinfo=contract.SHANGHAI)
            assert {t.asset_key for t in due} == KEYS
            assert all(
                t.requires_update
                and t.exact_as_of
                and t.partition == key
                and t.expected_date == at.date()
                and t.deadline_at == midnight
                for t in due
            )
            result = job.execute_in_process(instance=instance, partition_key=key)
            assert result.success
            assert "已交付" in str(evaluate(at).skip_reason)
            observed = max(midnight, datetime.now(contract.SHANGHAI))
            evidence = load_evidence(instance, due, at.date(), observed)
            report = make_summary(at.date(), observed, due, evidence)
            assert len(report["rows"]) == 2
            assert all(
                row["update"]["status"] == "updated"
                and row["completeness"]["status"] == "complete"
                for row in report["rows"]
            )
            assert not select_daily_audit_alerts(report, calendar)
    assert [dict(call.params) for call in calls] == [
        {"trade_date": day, "limit_type": kind, "limit": 4000, "offset": 0}
        for day in ("20261214", "20261215")
        for kind in KINDS
    ]


def test_job_sensor_audit_and_late_refresh(lake, monkeypatch, tmp_path, remount_lake):
    defs = isolated_definitions(lake)
    dg.Definitions.validate_loadable(defs)
    assert all(s.default_status == dg.DefaultSensorStatus.STOPPED for s in defs.sensors)
    monkeypatch.setattr(contract, "FIRST_DAY", None)
    assert len(targets()) == 2 and not any(t.requires_update for t in targets())
    for asset, check in (
        (
            raw_tushare_limit_list_ths,
            raw_tushare_limit_list_ths_partition_contract_check,
        ),
        (silver_limit_list_ths, silver_limit_list_ths_partition_contract_check),
    ):
        (spec,) = check.check_specs
        assert spec.blocking and spec.asset_key == asset.key
        assert (
            spec.partitions_def
            == asset.partitions_def
            == cn_a_limit_list_ths_trade_days
        )
    job = defs.resolve_job_def("raw_limit_list_ths_update_job")
    calls = client(monkeypatch)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )

        def evaluate(at=AT, *, register=False):
            return evaluate_limit_list_ths(ctx, at, register=register)

        assert evaluate(register=True).skip_reason and evaluate().skip_reason
        monkeypatch.setattr(contract, "FIRST_DAY", DATE)
        assert all(t.requires_update and t.exact_as_of for t in targets())
        assert not any(t.requires_update for t in targets(False))
        assert evaluate(AT + timedelta(days=1), register=True).skip_reason
        assert evaluate(AT - timedelta(seconds=1)).skip_reason
        assert "等待" in str(evaluate().skip_reason)
        assert evaluate(register=True).dynamic_partitions_requests[
            0
        ].partition_keys == [DAY]
        instance.add_dynamic_partitions(
            cn_a_limit_list_ths_trade_days.name, [DAY, "2026-12-14"]
        )
        monday = AT + timedelta(days=3)
        req = evaluate(monday).run_requests[0]
        assert (
            req.partition_key == DAY
            and evaluate().run_requests[0].run_key == req.run_key
        )
        assert not calls
        midnight = datetime(2026, 12, 12, tzinfo=contract.SHANGHAI)
        missing = load_evidence(instance, targets(), DATE, AT)
        before = make_summary(DATE, midnight, targets(), missing)
        assert select_daily_audit_alerts(before, {DATE: True}) == {
            k: "overdue" for k in KEYS
        }
        early = make_summary(DATE, midnight - timedelta(seconds=1), targets(), missing)
        assert not select_daily_audit_alerts(early, {DATE: True})
        unknown = make_summary(DATE, midnight, targets(), {})
        assert all(r["update"]["status"] == "unknown" for r in unknown["rows"])
        result = job.execute_in_process(instance=instance, partition_key=DAY)
        assert result.success
        evaluations = result.get_asset_check_evaluations()
        assert len(evaluations) == 2
        assert {
            (v.asset_key.to_user_string(), v.partition) for v in evaluations if v.passed
        } == {(key, DAY) for key in KEYS}
        with instance.event_log_storage.index_connection() as conn:
            checks = conn.execute(
                sa.select(Checks.c.check_name, Checks.c.partition).where(
                    Checks.c.run_id == result.run_id
                )
            ).fetchall()
        assert sorted(checks) == sorted(
            (f"{key}_partition_contract_check", DAY) for key in KEYS
        )
        remount_lake(lake)
        assert len(calls) == 5 and "已交付" in str(evaluate().skip_reason)
        assert evaluate(monday).run_requests[0].partition_key == "2026-12-14"
        observed = max(datetime.now(contract.SHANGHAI), midnight) + timedelta(days=1)
        changed = find_audit_changes(
            instance,
            targets(),
            {r["scope"]["asset_key"]: r for r in before["rows"]},
            DATE,
            observed,
        )
        assert set(changed) == KEYS
        evidence = load_evidence(instance, targets(), DATE, observed)
        final = make_summary(
            DATE, observed, targets(), evidence, previous=before, changed=tuple(changed)
        )
        assert not select_daily_audit_alerts(final, {DATE: True})
        assert len(final["rows"]) == 2
        for row in final["rows"]:
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "complete"
        evidence["silver_limit_list_ths"].checks.clear()
        stale = make_summary(DATE, observed, targets(), evidence)
        assert (
            next(
                row
                for row in stale["rows"]
                if row["scope"]["asset_key"] == "silver_limit_list_ths"
            )["completeness"]["status"]
            == "pending"
        )
        raw_limit_list_ths_path(lake, DAY).touch()
        assert "未齐备" in str(evaluate(monday).skip_reason)
        changed = make_summary(
            DATE,
            observed,
            targets(),
            load_evidence(instance, targets(), DATE, observed),
        )
        assert all(r["completeness"]["status"] != "complete" for r in changed["rows"])
        assert len(calls) == 5


def test_incremental_report_rechecks_both_versions(lake, tmp_path, monkeypatch, remount_lake):
    defs = isolated_definitions(lake)
    calls = client(monkeypatch)
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {DATE: True})
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(lake))
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: targets())
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:

        def report(*changed):
            config = jobs.SummaryConfig(
                business_date=DAY, changed_asset_keys=list(changed)
            )
            result = jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance,
                run_config=dg.RunConfig(ops={"generate_data_audit_summary": config}),
            )
            assert result.success
            return jobs.read_summary(instance, DATE)

        instance.add_dynamic_partitions(cn_a_limit_list_ths_trade_days.name, [DAY])
        assert (
            defs.resolve_job_def("raw_limit_list_ths_update_job")
            .execute_in_process(instance=instance, partition_key=DAY)
            .success
        )
        assert all(r["completeness"]["status"] == "complete" for r in report()["rows"])
        remount_lake(lake)
        assert all(r["completeness"]["status"] == "complete" for r in report(contract.RAW_ASSET)["rows"])
        raw_limit_list_ths_path(lake, DAY).touch()
        stale = report(contract.RAW_ASSET)
        assert {
            r["scope"]["asset_key"]: r["completeness"]["status"] for r in stale["rows"]
        } == dict.fromkeys(KEYS, "pending")
        assert select_daily_audit_alerts(stale, {DATE: True}) == {
            contract.RAW_ASSET: "manual_review"
        }
        assert len(calls) == 5


def test_empty_run_does_not_auto_resubmit_or_skip_a_gap(lake, tmp_path, monkeypatch):
    defs = isolated_definitions(lake)
    calls = client(monkeypatch, lambda *_: [])
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        instance.add_dynamic_partitions(
            cn_a_limit_list_ths_trade_days.name, [DAY, "2026-12-14"]
        )
        job = defs.resolve_job_def("raw_limit_list_ths_update_job")
        assert not job.execute_in_process(
            instance=instance, partition_key=DAY, raise_on_error=False
        ).success
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        result = evaluate_limit_list_ths(ctx, AT + timedelta(days=3))
        assert "已有运行" in str(result.skip_reason)
        assert "Raw、Silver" in str(result.skip_reason)
        assert not result.run_requests and len(calls) == 5
        assert not raw_limit_list_ths_path(lake, DAY).exists()
        assert not silver_limit_list_ths_path(lake, DAY).exists()


def test_sensor_ticks_limit_to_ten_days_and_pick_first_gap(lake, monkeypatch, tmp_path):
    # Synthetic SSE calendar with 11 open days, plus a weekend and a future day.
    # A single registration tick uses MAX_PARTITION_KEYS_PER_TICK (two).
    days = [
        "2026-11-27",
        "2026-11-30",
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-07",
        "2026-12-08",
        "2026-12-09",
        "2026-12-10",
        "2026-12-11",
    ]
    with DuckDBResource().connect() as db:
        db.sql(
            """select 'SSE' as exchange, d::date as trade_date, d <> '2026-12-05' as is_open
            from unnest(?::varchar[]) t(d)""",
            params=[days + ["2026-12-05", "2026-12-14"]],
        ).write_parquet(str(silver_trade_calendar_path(lake)))
    monkeypatch.setattr(contract, "FIRST_DAY", date(2026, 11, 27))
    monkeypatch.setattr(
        limit_list_ths_sensor, "datetime", SimpleNamespace(now=lambda tz: AT)
    )
    defs = isolated_definitions(lake)
    repo = defs.get_repository_def()
    calls = client(monkeypatch)

    def tick(sensor):
        with (
            dg.partition_loading_context(dynamic_partitions_store=instance),
            dg.build_sensor_context(
                instance=instance, repository_def=repo, resources=defs.resources
            ) as ctx,
        ):
            return sensor.evaluate_tick(ctx)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        partition = cn_a_limit_list_ths_trade_days.name
        storage = instance.event_log_storage
        lookup = storage.get_existing_dynamic_partitions
        windows = []

        def bounded(name, keys):
            windows.append((name, tuple(keys)))
            return lookup(name, keys)

        monkeypatch.setattr(storage, "get_existing_dynamic_partitions", bounded)
        for i in (1, 3, 5, 7, 9):
            (req,) = tick(
                limit_list_ths_trade_day_partition_sensor
            ).dynamic_partitions_requests
            assert req.partitions_def_name == partition
            assert list(req.partition_keys) == days[i : i + 2]
            instance.add_dynamic_partitions(partition, req.partition_keys)
        assert not tick(
            limit_list_ths_trade_day_partition_sensor
        ).dynamic_partitions_requests
        requests = [
            tick(raw_limit_list_ths_update_job_sensor).run_requests for _ in range(2)
        ]
        assert all(
            len(batch) == 1 and batch[0].partition_key == "2026-11-30"
            for batch in requests
        )
        assert (
            requests[0][0].run_key
            == requests[1][0].run_key
            == "raw_limit_list_ths:2026-11-30"
        )
        # Five registration batches, one no-op and two update ticks.
        assert windows == [(partition, tuple(days[1:]))] * 8
        assert not calls
