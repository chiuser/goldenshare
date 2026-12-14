"""Run existing checks against a temporary lake and instance, with no external I/O."""

from functools import partial
from types import SimpleNamespace

import dagster as dg
import pytest
from sqlalchemy import text

from orchestrator.defs import paths, resources
from orchestrator.defs.assets import stk_mins
from orchestrator.defs.assets.wealth_market_turnover import gold_wealth_market_turnover
from orchestrator.defs.assets.wealth_market_turnover_prod_core import (
    prod_core_wealth_market_turnover,
)
from orchestrator.defs.bootstrap import stock_daily_downstream_correction as correction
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

from . import test_stock_daily_downstream as downstream
from . import test_stock_daily_history as fixtures

instance = fixtures.instance
lab, db, prepared = fixtures.lab, fixtures.db, downstream.prepared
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


def test_correction_scope():
    assert len(correction.TARGETS) == 24
    assert correction.TARGETS[DAY] == ("300029.SZ", 1)
    assert correction.TARGETS["2017-11-27"] == ("300727.SZ", 60)
    assert "2023-03-14" not in correction.TARGETS
    assert set(correction.EXTERNAL) == {"2017-11-27", "2021-08-23", "2023-03-14"}
    # One 60-minute stock already in Raw, missing five Silver keys.
    code = "300727.SZ"
    base = {
        "day": "2017-11-27",
        "freq": 60,
        "status": "candidate",
        "pending": 0,
        "missing": {},
        "conflicts": [],
        "excluded_post_close": 0,
        "required": {
            code: ["09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00"]
        },
        "rows": 5,
        "old": 5,
        "frozen": [],
        "candidates": {"silver": "candidate.parquet"},
        "normalization": {
            "missing_source_fallback_row_count": 0,
            "recomputed_row_count": 0,
        },
        "coverage": {
            "actual_count": 10,
            "actual_code_count": 2,
            "missing_count": 0,
            "extra_count": 0,
            "samples": [],
        },
    }
    base["added"] = base["required"]
    assert correction.approve(base["day"], base) == {"raw": 0, "silver": 5}
    for change in (
        {"freq": 1},
        {"day": DAY},
        {"added": {"300344.SZ": []}},
        {"raw_added": {"000001.SZ": ["09:30:00"]}},
        {"excluded_post_close": 1},
        {"pending": 1},
    ):
        with pytest.raises(ValueError):
            correction.approve(base["day"], base | change)
    with pytest.raises(KeyError):
        correction.approve("2025-12-28", base)


@pytest.mark.parametrize("mode", ["ok", "missing", "timeout", "wrong", "twice"])
def test_single_page(tmp_path, mode):
    # Same field order as stk_mins_gap_recovery.COLUMNS. Use the original
    # normalizer, on-disk cache, and a provider with no network access.
    cache = correction.minutes.PageCache(
        SimpleNamespace(operation="lab", directory=tmp_path)
    )
    calls = []

    def call(api, params, fields):
        calls.append(params)
        assert api == "stk_mins" and params == {
            "ts_code": "300727.SZ",
            "freq": "60min",
            "limit": 8000,
            "offset": 0,
            "start_date": "2017-11-27 09:00:00",
            "end_date": "2017-11-27 19:00:00",
        }
        if mode == "timeout":
            raise TimeoutError
        bars = ["09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00"]
        rows = [
            {
                "ts_code": "300727.SZ",
                "freq": "60min",
                "trade_time": "2017-11-27 " + s,
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "vol": 100,
                "amount": 1000.0,
                "exchange": "SZSE",
                "vwap": 10.0,
            }
            for s in bars
        ]
        return SimpleNamespace(
            columns=() if mode == "wrong" else fields,
            rows=rows[:-1] if mode == "missing" else rows,
        )

    send = partial(
        correction.single_page,
        cache,
        provider=SimpleNamespace(call=call),
        cancel=lambda: None,
    )
    with pytest.raises(KeyError):
        send(DAY)
    if mode in ("ok", "twice"):
        a = send("2017-11-27")
        assert a[0]["rows"] == 5
        if mode == "twice":
            assert send("2017-11-27") == a
    else:
        with pytest.raises((TimeoutError, ValueError)):
            send("2017-11-27")
        with pytest.raises(ValueError):
            send("2017-11-27")
    assert len(calls) == 1


def test_resume_materialization_and_check(instance, tmp_path, monkeypatch):
    db_connect = partial(
        connect_configured_duckdb,
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    )
    monkeypatch.setattr(resources, "connect_configured_duckdb", db_connect)
    monkeypatch.setattr(rules, "connect_configured_duckdb", db_connect)
    root = tmp_path / "lake"
    db = resources.DuckDBResource()
    _files(root, db)
    instance.add_dynamic_partitions(cn_a_stock_mins_trade_days.name, [DAY])
    asset = "raw_stk_mins_1m"
    key = dg.AssetKey(asset)
    old = _materialize(instance, key, DAY)
    target = paths.raw_stk_mins_path(root, 1, DAY)
    folder = tmp_path / "correction"
    batch = SimpleNamespace(operation="isolated", staging=tmp_path)
    subset = correction.check_job(asset)
    assert not subset.asset_layer.executable_asset_keys
    # Only change the production path and resources. Use the real single-asset subset.
    defs = dg.Definitions(
        assets=stk_mins.RAW_STK_MINS_ASSETS,
        asset_checks=rules.RAW_STK_MINS_CHECK_DEFINITIONS,
        jobs=[stock_mins_raw_update_from_prod_job],
        resources={
            "lake_root": resources.LakeRootResource(root_path=str(root)),
            "duckdb": db,
            "tushare": _forbidden,
            "prod_postgres": _forbidden,
        },
    )
    job = defs.resolve_job_def(stock_mins_raw_update_from_prod_job.name).get_subset(
        asset_selection=set(),
        asset_check_selection={
            dg.AssetCheckKey(key, n) for n in correction.checks(asset)
        },
    )
    monkeypatch.setattr(correction, "check_job", lambda a: job)
    work = correction.work
    state = {
        "target": str(target),
        "after": work.files.required_version(target),
        "sha256": work.io._digest(target),
        "result": {"freq": 1, "layer": "raw", "daily_id": 100, "rows": 482},
    }

    def stop():
        if (folder / "events.json").exists():
            raise InterruptedError

    args = (instance, batch, DAY, asset, folder, state, old.storage_id)
    with pytest.raises(InterruptedError):
        correction.register(*args, stop)
    new = correction.latest(instance, DAY, asset)
    assert new.storage_id != old.storage_id
    record = correction.register(*args, lambda: None)
    assert record["current"] == new.storage_id and len(record["check_ids"]) == 3
    assert (
        correction.register(*args, lambda: pytest.fail("unexpected resubmit")) == record
    )
    assert len(instance.get_runs()) == 1
    _materialize(instance, key, DAY)
    with pytest.raises(ValueError, match="占用"):
        correction.register(*args, lambda: None)


def test_bse_single_retry_is_bound_to_failed_request(tmp_path):
    # The 2023-03-14 failed request's key, parameters and mapped code come
    # from its original night-started / night-errors receipts.
    cache = correction.minutes.PageCache(
        SimpleNamespace(operation="isolated", directory=tmp_path)
    )
    day = "2023-03-14"
    old = "eac703ff6fca10bf967075a6"
    request = {
        "ts_code": "832802.BJ",
        "freq": "1min",
        "offset": 0,
        "limit": 8000,
        "start_date": day + " 09:00:00",
        "end_date": day + " 19:00:00",
    }
    failure = cache.checkpoint(
        "night-errors",
        old,
        error="TushareResponseError",
        task=[1, "920802.BJ", "832802.BJ", [day]],
        valid={},
    )
    calls = []

    def send(api, params, fields):
        calls.append((api, params))
        raise TimeoutError

    fetch = partial(
        correction.single_page, cache, day, SimpleNamespace(call=send), lambda: None
    )
    cache.checkpoint("night-started", old, request={**request, "freq": "5min"})
    with pytest.raises(ValueError, match="原失败请求"):
        fetch()
    assert not calls
    cache.checkpoint("night-started", old, request=request)
    with pytest.raises(TimeoutError):
        fetch()
    with pytest.raises(ValueError, match="禁止重发"):
        fetch()
    assert calls == [("stk_mins", request)]
    assert cache.state("night-errors", old) == failure
    assert cache.state("night-started", old)["request"] == request


def test_correction_scope_with_existing_raw(prepared, lab):
    # In the daily repair fixture, 000012.SZ was the effective source
    # identifier of 000002.SZ on 2025-04-07. 000003.SZ is also in the
    # original daily scope, but this correction only selects 000002.SZ.
    batch, entry = downstream.minute_setup(prepared, lab)
    clocks = ["09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00"]
    sql = " UNION ALL ".join(
        downstream.raw_sql(60, code, t)
        for code in ("000012.SZ", "000003.SZ")
        for t in clocks
    )
    downstream.minute_files(lab, 60, sql)
    day = downstream.DAY
    before = correction.work.files.required_version(
        paths.raw_stk_mins_path(batch.lake, 60, day)
    )
    unit = correction.minutes.MinuteDay(
        lab.db, batch, day, entry, correction_code="000002.SZ"
    )
    unit.directory = batch.directory / day / "correction" / "test"
    result = unit.build(60, downstream.noop)
    assert result["status"] == "candidate"
    assert result["added"] == {"000002.SZ": clocks}
    assert set(result["candidates"]) == {"silver"}
    assert (
        correction.work.files.required_version(
            paths.raw_stk_mins_path(batch.lake, 60, day)
        )
        == before
    )
    assert not (batch.directory / day / "minutes" / "60" / "latest.json").exists()
