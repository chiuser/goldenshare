"""Run existing checks against a temporary lake and instance, with no external I/O."""

from functools import partial

import dagster as dg
import pytest
from sqlalchemy import text

from orchestrator.defs import paths, resources
from orchestrator.defs.assets import stk_mins
from orchestrator.defs.assets.wealth_market_turnover import gold_wealth_market_turnover
from orchestrator.defs.assets.wealth_market_turnover_prod_core import (
    prod_core_wealth_market_turnover,
)
from orchestrator.defs.bootstrap.stock_daily_history_events import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from orchestrator.defs.checks import stk_mins_checks as rules
from orchestrator.defs.checks.wealth_market_turnover_checks import (
    gold_wealth_market_turnover_integrity_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.jobs.gold_wealth_market_turnover_update import (
    gold_wealth_market_turnover_update_job,
)
from orchestrator.defs.jobs.stock_mins_raw_update import (
    stock_mins_raw_update_from_prod_job,
)
from orchestrator.defs.jobs.stock_mins_silver_update import stock_mins_silver_update_job
from orchestrator.defs.partitions import (
    cn_a_stock_mins_silver_trade_days,
    cn_a_stock_mins_trade_days,
)
from orchestrator.defs.wealth_market_turnover_contract import (
    wealth_market_turnover_source_paths,
    write_gold_wealth_market_turnover_partition,
)

from . import test_stock_daily_history as fixtures

instance = fixtures.instance
DAY, NEXT = "2025-12-29", "2025-12-30"


@dg.resource
def _forbidden(_):
    pytest.fail("Check-only jobs must never initialize an external provider")


def _files(root, duckdb):
    # RAW_STK_MINS_SCHEMA / SILVER_STK_MINS_SCHEMA. Each of two stocks trades
    # one lot at CNY 10 at the open. Daily totals are in lots and thousand yuan.
    with duckdb.connect() as db:
        db.execute("""CREATE TEMP TABLE stocks AS SELECT * FROM
            (VALUES ('000001.SZ','SZSE'),('920001.BJ','BSE')) t(ts_code,exchange)""")
        fixtures.write(
            db,
            paths.silver_stock_daily_path(root, DAY),
            f"SELECT ts_code, DATE '{DAY}' trade_date, 1::DOUBLE vol, 1::DOUBLE amount FROM stocks",
        )
        fixtures.write(
            db,
            paths.silver_stock_lifecycle_path(root),
            "SELECT ts_code, DATE '2020-01-02' list_date, NULL::DATE delist_date, true is_cny_stock FROM stocks",
        )
        fixtures.write(
            db,
            paths.silver_stock_suspend_daily_path(root, DAY),
            "SELECT ts_code, NULL::DATE trade_date, NULL::VARCHAR suspend_type, NULL::VARCHAR suspend_timing FROM stocks WHERE false",
        )
        for f in (1, 5, 15, 30, 60):
            bars = f"""WITH times AS (
                SELECT 0 AS m UNION ALL SELECT i FROM range({f},121,{f}) t(i)
                UNION ALL SELECT i FROM range({210 + f},331,{f}) t(i))
                SELECT ts_code, {f} freq, TIMESTAMP '{DAY} 09:30:00' + m * INTERVAL '1 minute' trade_time,
                10::DOUBLE AS open, 10::DOUBLE AS close, 10::DOUBLE high, 10::DOUBLE low,
                IF(m=0,100,0)::BIGINT vol, IF(m=0,1000,0)::DOUBLE amount, exchange
                FROM stocks CROSS JOIN times ORDER BY ts_code, trade_time"""
            fixtures.write(
                db,
                paths.raw_stk_mins_path(root, f, DAY),
                f"SELECT *,10::DOUBLE vwap FROM ({bars})",
            )
            fixtures.write(
                db,
                paths.silver_stk_mins_path(root, f, DAY),
                f"""SELECT ts_code,freq,DATE '{DAY}' trade_date,trade_time,open,high,low,
                close,vol::DOUBLE vol,amount,exchange FROM ({bars})""",
            )
    write_gold_wealth_market_turnover_partition(
        duckdb_resource=duckdb,
        source_paths=wealth_market_turnover_source_paths(root, DAY),
        partition_key=DAY,
        staging_path=root.parent / "staging" / "gold.parquet",
        target_path=paths.gold_wealth_market_turnover_path(root, DAY),
    )


def _materialize(instance, key, day):
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=key, partition=day)
    )
    return instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=key, asset_partitions=[day]), limit=1
    ).records[0]


@pytest.mark.parametrize(
    "assets,checks,job,partitions,count",
    [
        (
            stk_mins.RAW_STK_MINS_ASSETS,
            rules.RAW_STK_MINS_CHECK_DEFINITIONS,
            stock_mins_raw_update_from_prod_job,
            cn_a_stock_mins_trade_days,
            15,
        ),
        (
            stk_mins.SILVER_STK_MINS_ASSETS,
            rules.SILVER_STK_MINS_CHECK_DEFINITIONS,
            stock_mins_silver_update_job,
            cn_a_stock_mins_silver_trade_days,
            20,
        ),
        (
            (gold_wealth_market_turnover,),
            (gold_wealth_market_turnover_integrity_check,),
            gold_wealth_market_turnover_update_job,
            cn_a_stock_mins_silver_trade_days,
            1,
        ),
    ],
    ids=["raw", "silver", "turnover"],
)
def test_check_only_after_correction(
    instance, tmp_path, monkeypatch, assets, checks, job, partitions, count
):
    connect = partial(
        connect_configured_duckdb,
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    )
    monkeypatch.setattr(resources, "connect_configured_duckdb", connect)
    monkeypatch.setattr(rules, "connect_configured_duckdb", connect)
    root = tmp_path / "lake"
    duckdb = resources.DuckDBResource()
    _files(root, duckdb)
    instance.add_dynamic_partitions(partitions.name, [DAY, NEXT])
    definitions = dg.Definitions(
        assets=[*assets, *([prod_core_wealth_market_turnover] if count == 1 else [])],
        asset_checks=checks,
        jobs=[job],
        resources={
            "lake_root": resources.LakeRootResource(root_path=str(root)),
            "duckdb": duckdb,
            "tushare": _forbidden,
            "prod_postgres": _forbidden,
            "prod_postgres_write": _forbidden,
        },
    )
    keys = {c.check_key for c in checks}
    assert len(keys) == count
    assert {k.asset_key for k in keys} == {a.key for a in assets}
    assert all(a.partitions_def == partitions for a in assets)
    # Old runless checks are occupied. The latest materialization across all
    # dates is deliberately the wrong one for this repair.
    old = {a.key: _materialize(instance, a.key, DAY) for a in assets}
    for key in keys:
        mat = old[key.asset_key]
        instance.report_runless_asset_event(
            AssetCheckEvaluation(
                asset_key=key.asset_key,
                check_name=key.name,
                partition=DAY,
                passed=True,
                blocking=True,
                target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                    storage_id=mat.storage_id,
                    run_id=mat.run_id,
                    timestamp=mat.timestamp,
                ),
            )
        )
    current = {a.key: _materialize(instance, a.key, DAY) for a in assets}
    for a in assets:
        _materialize(instance, a.key, NEXT)

    subset = definitions.resolve_job_def(job.name).get_subset(
        asset_selection=set(), asset_check_selection=keys
    )
    result = subset.execute_in_process(instance=instance, partition_key=DAY)
    assert (
        result.success
        and result.run_id
        and not result.get_asset_materialization_events()
    )
    evaluations = [
        e.dagster_event.event_specific_data
        for e in instance.all_logs(
            result.run_id, of_type=dg.DagsterEventType.ASSET_CHECK_EVALUATION
        )
    ]
    assert (
        len(evaluations) == count and {e.asset_check_key for e in evaluations} == keys
    )
    assert {e.partition for e in evaluations} == {DAY}
    assert all(c.partitions_def == partitions for c in checks)
    for e in evaluations:
        assert e.passed and e.blocking
        assert (
            e.target_materialization_data.storage_id == current[e.asset_key].storage_id
        )
        assert e.target_materialization_data.run_id == current[e.asset_key].run_id
    with instance.event_log_storage.index_connection() as conn:
        records = conn.execute(
            text(
                "SELECT run_id, check_name, partition, materialization_event_storage_id "
                "FROM asset_check_executions"
            )
        ).all()
    assert len(records) == count * 2
    assert set(records) == {
        (run, key.name, DAY, by_asset[key.asset_key].storage_id)
        for key in keys
        for run, by_asset in (("", old), (result.run_id, current))
    }
