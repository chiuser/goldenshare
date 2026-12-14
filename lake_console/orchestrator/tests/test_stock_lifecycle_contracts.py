import tempfile
import unittest
from datetime import date
from pathlib import Path

import pytest

from orchestrator.defs.checks import stock_lifecycle_checks as checks
from orchestrator.defs.duckdb_sql import (
    copy_query_to_parquet,
    silver_stock_lifecycle_select,
)
from orchestrator.defs.paths import silver_stock_lifecycle_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_STOCK_BASIC_SCHEMA,
    SILVER_STOCK_LIFECYCLE_SCHEMA,
)

FULL_SILVER_STOCK_LIFECYCLE_COLUMNS = (
    "ts_code",
    "symbol",
    "name",
    "exchange",
    "market",
    "curr_type",
    "is_cny_stock",
    "list_status",
    "list_date",
    "delist_date",
)


def _column_types(schema) -> dict[str, str]:
    return {column.name: column.type for column in schema}


def _write_rows(
    path: Path,
    *,
    column_types: dict[str, str],
    rows: list[dict[str, object]],
    order_by: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = tuple(column_types)
    with DuckDBResource().connect() as connection:
        column_defs = ", ".join(
            f'"{column}" {column_types[column]}' for column in columns
        )
        connection.execute(f"CREATE TEMP TABLE rows_to_write ({column_defs})")
        if rows:
            placeholders = ", ".join("?" for _column in columns)
            values = [[row.get(column) for column in columns] for row in rows]
            connection.executemany(
                f"INSERT INTO rows_to_write VALUES ({placeholders})",
                values,
            )
        select_columns = ", ".join(
            f'CAST("{column}" AS {column_types[column]}) AS "{column}"'
            for column in columns
        )
        connection.execute(
            copy_query_to_parquet(
                f"""
                SELECT {select_columns}
                FROM rows_to_write
                ORDER BY {order_by}
                """,
                path,
            )
        )


def _raw_stock_basic_row(
    *,
    ts_code: str,
    symbol: str,
    name: str,
    curr_type: str = "CNY",
    list_status: str = "L",
    list_date: str = "19910101",
    delist_date: str | None = None,
) -> dict[str, object]:
    return {
        "ts_code": ts_code,
        "symbol": symbol,
        "name": name,
        "area": "深圳",
        "industry": "样本",
        "fullname": f"{name}股份有限公司",
        "enname": f"{symbol} Sample Co., Ltd.",
        "cnspell": symbol,
        "market": "主板",
        "exchange": "SZSE" if ts_code.endswith(".SZ") else "SSE",
        "curr_type": curr_type,
        "list_status": list_status,
        "list_date": list_date,
        "delist_date": delist_date,
        "is_hs": "",
        "act_name": "样本",
        "act_ent_type": "样本",
    }


def _lifecycle_row(
    *,
    ts_code: str = "000001.SZ",
    symbol: str = "000001",
    name: str = "平安银行",
    market: str | None = "主板",
    curr_type: str = "CNY",
    is_cny_stock: bool = True,
    list_status: str = "L",
    list_date: date | None = date(1991, 4, 3),
    delist_date: date | None = None,
) -> dict[str, object]:
    return {
        "ts_code": ts_code,
        "symbol": symbol,
        "name": name,
        "exchange": "SZSE" if ts_code.endswith(".SZ") else "SSE",
        "market": market,
        "curr_type": curr_type,
        "is_cny_stock": is_cny_stock,
        "list_status": list_status,
        "list_date": list_date,
        "delist_date": delist_date,
    }


def _check_function(check_definition):
    if not hasattr(check_definition, "node_def"):
        return check_definition
    return check_definition.node_def.compute_fn.decorated_fn


def _metadata_value(metadata: dict[str, object], key: str) -> object:
    value = metadata[key]
    if hasattr(value, "value"):
        return value.value
    if hasattr(value, "data"):
        return value.data
    return value


class StockLifecycleContractTests(unittest.TestCase):
    def test_lifecycle_schema_is_stable(self) -> None:
        raw_types = _column_types(RAW_TUSHARE_STOCK_BASIC_SCHEMA)
        lifecycle_types = _column_types(SILVER_STOCK_LIFECYCLE_SCHEMA)

        self.assertEqual(
            tuple(column.name for column in SILVER_STOCK_LIFECYCLE_SCHEMA),
            FULL_SILVER_STOCK_LIFECYCLE_COLUMNS,
        )
        for column_name in (
            "ts_code",
            "symbol",
            "name",
            "exchange",
            "market",
            "curr_type",
            "list_status",
        ):
            self.assertEqual(lifecycle_types[column_name], raw_types[column_name])
        self.assertEqual(lifecycle_types["is_cny_stock"], "BOOLEAN")
        self.assertEqual(lifecycle_types["list_date"], "DATE")
        self.assertEqual(lifecycle_types["delist_date"], "DATE")

    def test_lifecycle_select_keeps_historical_cny_stock_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            raw_path = Path(temp_dir) / "raw_stock_basic.parquet"
            _write_rows(
                raw_path,
                column_types=_column_types(RAW_TUSHARE_STOCK_BASIC_SCHEMA),
                rows=[
                    _raw_stock_basic_row(
                        ts_code="000001.SZ",
                        symbol="000001",
                        name="当前上市样本",
                    ),
                    _raw_stock_basic_row(
                        ts_code="000638.SZ",
                        symbol="000638",
                        name="退市样本",
                        list_status="D",
                        list_date="19961126",
                        delist_date="20260413",
                    ),
                    _raw_stock_basic_row(
                        ts_code="000002.SZ",
                        symbol="000002",
                        name="暂停上市样本",
                        list_status="P",
                    ),
                    _raw_stock_basic_row(
                        ts_code="000003.SZ",
                        symbol="000003",
                        name="其他状态样本",
                        list_status="G",
                    ),
                    _raw_stock_basic_row(
                        ts_code="200001.SZ",
                        symbol="200001",
                        name="B股样本",
                        curr_type="HKD",
                    ),
                ],
                order_by="ts_code",
            )

            with DuckDBResource().connect() as connection:
                cursor = connection.execute(
                    f"""
                    SELECT *
                    FROM ({silver_stock_lifecycle_select(raw_path)})
                    ORDER BY ts_code
                    """
                )
                columns = tuple(description[0] for description in cursor.description)
                rows = cursor.fetchall()

        self.assertEqual(columns, FULL_SILVER_STOCK_LIFECYCLE_COLUMNS)
        self.assertEqual(
            [row[0] for row in rows],
            ["000001.SZ", "000002.SZ", "000003.SZ", "000638.SZ"],
        )
        delisted_row = dict(zip(columns, rows[-1], strict=True))
        self.assertEqual(delisted_row["ts_code"], "000638.SZ")
        self.assertEqual(delisted_row["list_status"], "D")
        self.assertTrue(delisted_row["is_cny_stock"])
        self.assertEqual(delisted_row["list_date"], date(1996, 11, 26))
        self.assertEqual(delisted_row["delist_date"], date(2026, 4, 13))

    def test_required_columns_check_fails_missing_column(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            column_types = _column_types(SILVER_STOCK_LIFECYCLE_SCHEMA)
            column_types.pop("list_status")
            _write_rows(
                silver_stock_lifecycle_path(root),
                column_types=column_types,
                rows=[
                    {
                        key: value
                        for key, value in _lifecycle_row().items()
                        if key in column_types
                    }
                ],
                order_by="ts_code",
            )

            check_fn = _check_function(
                checks.silver_stock_lifecycle_required_columns_and_types_check
            )
            result = check_fn(LakeRootResource(root_path=str(root)), DuckDBResource())

        self.assertFalse(result.passed)
        self.assertIn(
            "list_status",
            _metadata_value(result.metadata, "goldenshare/missing_columns"),
        )

    def test_dates_valid_check_fails_invalid_lifecycle_range(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _write_rows(
                silver_stock_lifecycle_path(root),
                column_types=_column_types(SILVER_STOCK_LIFECYCLE_SCHEMA),
                rows=[
                    _lifecycle_row(
                        ts_code="000638.SZ",
                        symbol="000638",
                        name="退市样本",
                        list_status="D",
                        list_date=date(2026, 4, 14),
                        delist_date=date(2026, 4, 13),
                    )
                ],
                order_by="ts_code",
            )

            check_fn = _check_function(checks.silver_stock_lifecycle_dates_valid_check)
            result = check_fn(LakeRootResource(root_path=str(root)), DuckDBResource())

        self.assertFalse(result.passed)
        self.assertEqual(
            _metadata_value(
                result.metadata,
                "goldenshare/invalid_lifecycle_date_count",
            ),
            1,
        )

    def test_cny_universe_check_fails_non_cny_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _write_rows(
                silver_stock_lifecycle_path(root),
                column_types=_column_types(SILVER_STOCK_LIFECYCLE_SCHEMA),
                rows=[
                    _lifecycle_row(
                        ts_code="200001.SZ",
                        symbol="200001",
                        name="B股样本",
                        curr_type="HKD",
                        is_cny_stock=False,
                    )
                ],
                order_by="ts_code",
            )

            check_fn = _check_function(
                checks.silver_stock_lifecycle_cny_stock_universe_check
            )
            result = check_fn(LakeRootResource(root_path=str(root)), DuckDBResource())

        self.assertFalse(result.passed)
        self.assertEqual(
            _metadata_value(result.metadata, "goldenshare/non_cny_row_count"),
            1,
        )

    def test_required_fields_check_fails_null_required_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _write_rows(
                silver_stock_lifecycle_path(root),
                column_types=_column_types(SILVER_STOCK_LIFECYCLE_SCHEMA),
                rows=[
                    _lifecycle_row(
                        ts_code="000001.SZ",
                        symbol="000001",
                        name="平安银行",
                        list_date=None,
                    )
                ],
                order_by="ts_code",
            )

            check_fn = _check_function(
                checks.silver_stock_lifecycle_required_fields_non_null_check
            )
            result = check_fn(LakeRootResource(root_path=str(root)), DuckDBResource())

        self.assertFalse(result.passed)
        self.assertEqual(
            _metadata_value(result.metadata, "goldenshare/null_row_count"),
            1,
        )

    def test_required_fields_check_allows_null_market_for_historical_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _write_rows(
                silver_stock_lifecycle_path(root),
                column_types=_column_types(SILVER_STOCK_LIFECYCLE_SCHEMA),
                rows=[
                    _lifecycle_row(
                        ts_code="T600018.SH",
                        symbol="600018",
                        name="上港集箱(退)",
                        market=None,
                        list_status="D",
                        list_date=date(2000, 7, 19),
                        delist_date=date(2006, 10, 20),
                    )
                ],
                order_by="ts_code",
            )

            check_fn = _check_function(
                checks.silver_stock_lifecycle_required_fields_non_null_check
            )
            result = check_fn(LakeRootResource(root_path=str(root)), DuckDBResource())

        self.assertTrue(result.passed)
        self.assertNotIn(
            "market",
            _metadata_value(
                result.metadata,
                "goldenshare/required_non_null_columns",
            ),
        )


if __name__ == "__main__":
    unittest.main()


@pytest.mark.parametrize(
    "scenario", ["ready", "late_delisting", "true_gap", "no_stocks", "close_timeout"]
)
def test_stock_snapshot_stages_publish_and_check_their_own_source(
    tmp_path, monkeypatch, scenario
):
    """Run real jobs and checks with local storage, fake source data, calendar and clock."""
    from datetime import datetime, timedelta
    from functools import partial
    from types import SimpleNamespace

    import dagster as dg
    from dagster._core.test_utils import freeze_time
    from requests.exceptions import Timeout

    from orchestrator.defs import resources, tushare_api_io
    from orchestrator.defs.asset_guards import stock_limit_streak as ladder
    from orchestrator.defs.asset_guards.stk_limit_recovery import (
        latest_price_run,
        pending_reason,
    )
    from orchestrator.defs.assets import stk_limit as prices
    from orchestrator.defs.assets import stock_basic
    from orchestrator.defs.assets.stock_basic import (
        raw_tushare_stock_basic,
        silver_stock_basic,
    )
    from orchestrator.defs.assets.stock_lifecycle import silver_stock_lifecycle
    from orchestrator.defs.checks import stk_limit_checks as price_checks
    from orchestrator.defs.checks import stock_basic_checks
    from orchestrator.defs.daily_data_audit.evidence import load_evidence, metadata
    from orchestrator.defs.daily_data_audit.registry import targets_for_day
    from orchestrator.defs.duckdb_connection import (
        DuckDBConnectionSettings,
        connect_configured_duckdb,
    )
    from orchestrator.defs.io.stk_limit import StkLimitStore
    from orchestrator.defs.jobs.stk_limit import raw_stk_limit_update_job
    from orchestrator.defs.jobs.stock_basic_update import (
        raw_stock_basic_update_job,
        silver_stock_basic_update_job,
    )
    from orchestrator.defs.partitions import (
        cn_a_stock_current_trade_days,
        cn_a_stock_trade_days,
    )
    from orchestrator.defs.paths import raw_stock_basic_path, silver_stock_basic_path
    from orchestrator.defs.resources import TushareResource, TushareResult
    from orchestrator.defs.sensors import stk_limit_sensor as price_sensor
    from orchestrator.defs.sensors import stock_basic_sensor as sensors
    from orchestrator.defs.sensors.readiness import (
        CN_A_SENSOR_TIMEZONE,
        stock_basic_ready_for_trade_date,
    )
    from orchestrator.defs.source_readiness.stk_limit import StkLimitProbe

    connect = partial(
        connect_configured_duckdb,
        DuckDBConnectionSettings(temp_directory=tmp_path.resolve()),
        temp_policy="existing_no_spill",
    )
    for module in (resources, tushare_api_io, stock_basic, stock_basic_checks):
        monkeypatch.setattr(module, "connect_configured_duckdb", connect)
    first_price_complete = scenario in ("ready", "close_timeout")
    late_delisting = scenario == "late_delisting"
    needs_refresh = scenario in ("late_delisting", "true_gap")
    calls = []
    day = "2026-12-14"
    lake = tmp_path / "lake"
    lake.mkdir()
    (tmp_path / "data_lake_staging").mkdir()
    monkeypatch.setattr(LakeRootResource, "ensure_available_for_run", lambda self: None)

    def page(self, api_name, params, fields):
        assert api_name == "stock_basic"
        assert params == {"list_status": "L,D,P,G", "limit": 6000, "offset": 0}
        calls.append(api_name)
        if scenario == "close_timeout" and len(calls) == 2:
            raise Timeout("隔离测试的盘后源端超时")
        # 12/14 before and after source correction. The on-time case uses the same data twice.
        stale = (late_delisting and len(calls) == 1) or scenario == "true_gap"
        rows = [
            _raw_stock_basic_row(ts_code="000001.SZ", symbol="000001", name="正常样本"),
            _raw_stock_basic_row(
                ts_code="002717.SZ",
                symbol="002717",
                name="退市样本",
                list_status="L" if stale else "D",
                list_date="20140718",
                delist_date=None if stale else "20261214",
            ),
        ]
        return TushareResult(rows=rows, columns=tuple(fields), metadata={})

    monkeypatch.setattr(TushareResource, "call", page)
    price_calls = []

    def download(day, **kwargs):
        price_calls.append(day)
        if scenario == "no_stocks" and len(price_calls) == 1:
            raise prices.StkLimitPending("当日没有股票记录")
        return (
            [
                {
                    "trade_date": "20261214",
                    "ts_code": "000001.SZ",
                    "pre_close": 10,
                    "up_limit": 11,
                    "down_limit": 9,
                    "exchange": "SZSE",
                    "asset_type": "STK",
                }
            ],
            0,
            SimpleNamespace(request_count=1, retry_count=0, accepted_page_count=1),
        )

    monkeypatch.setattr(prices, "download_day", download)
    monkeypatch.setattr(price_sensor, "is_sse_open_day", lambda *_: True)
    monkeypatch.setattr(
        price_sensor,
        "load_expected_trade_date_window",
        lambda *args, **kw: SimpleNamespace(expected_trade_dates=(day,)),
    )
    job_defs = dg.Definitions(
        assets=[
            raw_tushare_stock_basic,
            silver_stock_basic,
            silver_stock_lifecycle,
            prices.raw_tushare_stk_limit,
            prices.silver_stk_limit,
        ],
        asset_checks=[
            price_checks.raw_tushare_stk_limit_partition_contract_check,
            price_checks.silver_stk_limit_partition_contract_check,
            stock_basic_checks.raw_stock_basic_contract_check,
            stock_basic_checks.raw_stock_basic_key_integrity_check,
            stock_basic_checks.silver_stock_basic_contract_check,
            stock_basic_checks.silver_stock_basic_key_integrity_check,
            stock_basic_checks.silver_stock_basic_current_listed_domain_check,
            checks.silver_stock_lifecycle_contract_check,
            checks.silver_stock_lifecycle_key_integrity_check,
            checks.silver_stock_lifecycle_domain_check,
        ],
        jobs=[
            raw_stock_basic_update_job,
            silver_stock_basic_update_job,
            raw_stk_limit_update_job,
        ],
        resources={
            "lake_root": LakeRootResource(root_path=str(lake)),
            "duckdb": DuckDBResource(),
            "tushare": TushareResource(token="isolated"),
        },
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance,
            cursor=None,
            resources=SimpleNamespace(
                lake_root=LakeRootResource(root_path=str(lake)),
                duckdb=DuckDBResource(),
            ),
        )

        def moment(hour, minute):
            at = datetime(2026, 12, 14, hour, minute, tzinfo=CN_A_SENSOR_TIMEZONE)
            clock = SimpleNamespace(now=at.astimezone)
            monkeypatch.setattr(sensors, "datetime", clock)
            monkeypatch.setattr(prices, "datetime", clock)
            monkeypatch.setattr(
                "orchestrator.defs.io.stock_basic_snapshot.datetime", clock
            )
            return at

        d = date.fromisoformat(day)
        days = (date(2026, 12, 1) + timedelta(days=i) for i in range(31))
        calendar = {dt: dt.weekday() < 5 for dt in days}
        snapshots = (
            "raw_tushare_stock_basic",
            "silver_stock_basic",
            "silver_stock_lifecycle",
        )
        audit_targets = tuple(
            t for t in targets_for_day(d, calendar) if t.asset_key in snapshots
        )
        assert len(audit_targets) == 3

        def refresh(stage, raw_attempt=1):
            for sensor in (
                sensors.raw_stock_basic_update_job_sensor,
                sensors.silver_stock_basic_update_job_sensor,
            ):
                decision = sensor._raw_fn(ctx)
                assert len(decision.run_requests) == 1, decision.skip_reason
                (request,) = decision.run_requests
                attempt = (
                    raw_attempt
                    if sensor is sensors.raw_stock_basic_update_job_sensor
                    else 1
                )
                assert request.run_key.endswith(f":{day}:{stage}:{attempt}")
                assert (
                    job_defs.resolve_job_def(sensor.job_name)
                    .execute_in_process(
                        instance=instance,
                        run_config=request.run_config,
                        tags={
                            "dagster/run_key": request.run_key,
                            "dagster/sensor_name": sensor.name,
                        },
                    )
                    .success
                )
                assert not sensor._raw_fn(ctx).run_requests
            assert stock_basic_ready_for_trade_date(instance, day).ready == (
                stage == "afternoon"
            )
            assert stock_basic_ready_for_trade_date(
                instance, day, morning=True
            ).ready == (stage != "afternoon")
            observed = datetime.now(CN_A_SENSOR_TIMEZONE) + timedelta(seconds=1)
            bundles = load_evidence(instance, audit_targets, d, observed)
            if stage == "afternoon":
                sources = set()
                for item in audit_targets:
                    evidence = bundles[item.asset_key]
                    assert ladder.checked_id(item, evidence)
                    fields = metadata(evidence.materialization.asset_materialization)
                    assert fields["stock_basic_stage"] == "afternoon"
                    sources.add(fields["stock_basic_raw_sha256"])
                assert len(sources) == 1
            else:
                assert all(not b.materialization for b in bundles.values())

        def evaluate(at):
            return price_sensor.evaluate_stk_limit(
                ctx, at, probe=lambda *args, **kwargs: StkLimitProbe("ready", 1)
            )

        def submit_price(at, key):
            decision = evaluate(at)
            assert len(decision.run_requests) == 1, decision
            (request,) = decision.run_requests
            assert request.run_key == key
            return job_defs.resolve_job_def(
                raw_stk_limit_update_job.name
            ).execute_in_process(
                instance=instance,
                partition_key=day,
                run_config=request.run_config,
                raise_on_error=False,
                tags={
                    "dagster/run_key": key,
                    "dagster/sensor_name": "raw_stk_limit_update_job_sensor",
                },
            )

        instance.add_dynamic_partitions(cn_a_stock_current_trade_days.name, [day])
        with freeze_time(moment(8, 29)):
            assert not sensors.raw_stock_basic_update_job_sensor._raw_fn(
                ctx
            ).run_requests
        with freeze_time(moment(8, 30)):
            refresh("morning")
        with freeze_time(at := moment(9, 0)):
            first = submit_price(at, "raw_stk_limit:2026-12-14")
            assert first.success == first_price_complete
            assert price_calls == [day]
        with freeze_time(at := moment(9, 9)):
            assert not sensors.raw_stock_basic_update_job_sensor._raw_fn(
                ctx
            ).run_requests
            assert isinstance(evaluate(at), dg.SkipReason)
        with freeze_time(at := moment(9, 11)):
            if needs_refresh:
                previous = latest_price_run(instance, day)
                assert previous.dagster_run.status == dg.DagsterRunStatus.FAILURE
                assert (
                    pending_reason(instance, previous, day) == "stk_limit_missing_codes"
                )
                assert not StkLimitStore(lake).target(day, "raw").exists()
                assert isinstance(evaluate(at), dg.SkipReason)
                refresh("morning_recheck")
                assert (
                    submit_price(at, "raw_stk_limit:2026-12-14:1").success
                    == late_delisting
                )
                if scenario == "true_gap":
                    assert not StkLimitStore(lake).target(day, "raw").exists()
            if scenario == "no_stocks":
                assert not sensors.raw_stock_basic_update_job_sensor._raw_fn(
                    ctx
                ).run_requests
                assert submit_price(at, "raw_stk_limit:2026-12-14:1").success
            assert not sensors.raw_stock_basic_update_job_sensor._raw_fn(
                ctx
            ).run_requests
            assert isinstance(evaluate(at), dg.SkipReason)
        with freeze_time(at := moment(9, 22)):
            assert not sensors.raw_stock_basic_update_job_sensor._raw_fn(
                ctx
            ).run_requests
            if scenario == "true_gap":
                (retry,) = evaluate(at).run_requests
                assert retry.run_key == "raw_stk_limit:2026-12-14:2"
                with freeze_time(moment(10, 0)):
                    queued = job_defs.resolve_job_def(
                        raw_stk_limit_update_job.name
                    ).execute_in_process(
                        instance=instance,
                        partition_key=day,
                        run_config=retry.run_config,
                        raise_on_error=False,
                    )
                    assert not queued.success
                    assert "10:00" in str(
                        queued.get_step_failure_events()[0].event_specific_data.error
                    )
                    assert not StkLimitStore(lake).target(day, "raw").exists()
        instance.add_dynamic_partitions(cn_a_stock_trade_days.name, [day])
        if scenario == "close_timeout":
            with freeze_time(at := moment(17, 0)):
                raw = sensors.raw_stock_basic_update_job_sensor
                (request,) = raw._raw_fn(ctx).run_requests
                failure = job_defs.resolve_job_def(raw.job_name).execute_in_process(
                    instance=instance,
                    run_config=request.run_config,
                    raise_on_error=False,
                    tags={
                        "dagster/run_key": request.run_key,
                        "dagster/sensor_name": raw.name,
                    },
                )
                assert not failure.success
                assert not sensors.silver_stock_basic_update_job_sensor._raw_fn(
                    ctx
                ).run_requests
                assert not stock_basic_ready_for_trade_date(instance, day).ready
                assert all(
                    not b.materialization
                    for b in load_evidence(instance, audit_targets, d, at).values()
                )
        with freeze_time(at := moment(17, 5)):
            refresh("afternoon", raw_attempt=2 if scenario == "close_timeout" else 1)
            assert isinstance(evaluate(at), dg.SkipReason)
            # Use the same evidence reader and binding check as the 19:30 ladder.
            item = ladder.target("silver_stk_limit", day)
            bundle = ladder.load_batch(instance, (item,), at)[item.asset_key, day]
            if scenario == "true_gap":
                with pytest.raises(ValueError, match="尚未物化"):
                    ladder.checked_id(item, bundle)
            else:
                assert ladder.checked_id(item, bundle)
            if scenario == "ready":
                # Identical metadata on a new event cannot reuse the two old Raw checks.
                raw_key = raw_tushare_stock_basic.key
                latest = instance.get_latest_materialization_event(raw_key)
                instance.report_runless_asset_event(latest.asset_materialization)
                assert not sensors.stock_snapshot_statuses(
                    instance, day, ("afternoon",), raw_only=True
                )[0].ready
    assert price_calls == [day] * (1 if first_price_complete else 2)
    assert calls == ["stock_basic"] * (
        3 if needs_refresh or scenario == "close_timeout" else 2
    )
    with DuckDBResource().connect() as db:
        for path, rows in (
            (raw_stock_basic_path(lake), 2),
            (silver_stock_basic_path(lake), 2 if scenario == "true_gap" else 1),
            (silver_stock_lifecycle_path(lake), 2),
        ):
            assert db.execute(
                "SELECT count(*) FROM read_parquet(?)", [str(path)]
            ).fetchone() == (rows,)
        assert db.execute(
            "SELECT delist_date FROM read_parquet(?) WHERE ts_code='002717.SZ'",
            [str(silver_stock_lifecycle_path(lake))],
        ).fetchone() == (None if scenario == "true_gap" else date(2026, 12, 14),)
    assert not list(lake.rglob("*.tmp"))
