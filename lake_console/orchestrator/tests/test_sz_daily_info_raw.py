"""Isolated source contract, Raw and native event acceptance for sz_daily_info."""

from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

import dagster as dg
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.storage.tags import PARENT_RUN_ID_TAG

from orchestrator.defs.assets.sz_daily_info import raw_tushare_sz_daily_info
from orchestrator.defs.checks.sz_daily_info_checks import (
    raw_tushare_sz_daily_info_partition_coverage_check,
    raw_tushare_sz_daily_info_source_contract_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.io import sz_daily_info_raw
from orchestrator.defs.jobs.sz_daily_info_history_backfill import (
    raw_tushare_sz_daily_info_history_backfill_job,
)
from orchestrator.defs.jobs.sz_daily_info_update import (
    raw_tushare_sz_daily_info_update_job,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.sensors.raw_tushare_sz_daily_info_update_job_sensor import (
    evaluate_sz_daily_info_update,
    raw_tushare_sz_daily_info_update_job_sensor,
)
from orchestrator.defs.sensors.sz_daily_info_trade_day_sensor import (
    evaluate_sz_daily_info_partition_registration,
    sz_daily_info_trade_day_sensor,
)
from orchestrator.defs.source_readiness.sz_daily_info import download_sz_daily_info_day
from orchestrator.tushare_download.configuration import (
    ConfigurationLoader,
    ConfigurationSnapshot,
)
from orchestrator.tushare_download.contract_registry import ContractRegistry
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_api import (
    TushareDownloader,
    _build_downloader,
)
from orchestrator.tushare_download.download_models import SourcePage, SourceRecord

from .tushare_download.fixtures import FakeClock, ScriptTransport

FIELDS = (
    "trade_date",
    "ts_code",
    "count",
    "amount",
    "vol",
    "total_share",
    "total_mv",
    "float_share",
    "float_mv",
)
TYPES = (
    "VARCHAR",
    "VARCHAR",
    "BIGINT",
    "DOUBLE",
    "BIGINT",
    "DOUBLE",
    "DOUBLE",
    "DOUBLE",
    "DOUBLE",
)
PARTITIONS = "cn_a_sz_daily_info_trade_days"
ASSET = dg.AssetKey("raw_tushare_sz_daily_info")
CHECKS = {
    "raw_tushare_sz_daily_info_source_contract_check",
    "raw_tushare_sz_daily_info_partition_coverage_check",
}
NOV26, NOV27 = "2026-11-26", "2026-11-27"
CURRENT_CODES = (
    "ABS",
    "ETF",
    "LOF",
    "不动产基金",
    "主板A股",
    "主板B股",
    "债券",
    "债券回购",
    "债券现券",
    "创业板A股",
    "基金",
    "封闭式基金",
    "期权",
    "股票",
)
EARLY_CODES = (
    "ETF",
    "LOF",
    "中小板",
    "主板A股",
    "主板B股",
    "企业债",
    "债券",
    "债券回购",
    "公司债",
    "分级基金",
    "创业板",
    "可转换债券",
    "国债",
    "基金",
    "封闭式基金",
    "股票",
)


def row(day, code, *, early=False):
    # Field order, category spelling and null/zero examples come from the LLD's
    # real source samples. Other numeric values are independent test fixtures.
    return (
        day.replace("-", ""),
        code,
        0 if code == "封闭式基金" else 10,
        Decimal("0.00") if code == "封闭式基金" else Decimal("100.50"),
        9_090_405_560 if early and code == "股票" else None,
        None,
        Decimal("200.25"),
        None,
        Decimal("125.25"),
    )


def examples(day):
    early = day < "2020-03-20"
    codes = EARLY_CODES if early else CURRENT_CODES
    return [row(day, code, early=early) for code in codes]


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv("DG_SZ_DAILY_INFO_DAILY_START", raising=False)
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    resources = {
        "lake_root": LakeRootResource(root_path=str(root)),
        "duckdb": IsolatedDuckDB(directory=str(tmp_path / "duckdb")),
    }
    definitions = dg.Definitions(
        assets=[raw_tushare_sz_daily_info],
        asset_checks=[
            raw_tushare_sz_daily_info_source_contract_check,
            raw_tushare_sz_daily_info_partition_coverage_check,
        ],
        jobs=[
            raw_tushare_sz_daily_info_update_job,
            raw_tushare_sz_daily_info_history_backfill_job,
        ],
        sensors=[
            sz_daily_info_trade_day_sensor,
            raw_tushare_sz_daily_info_update_job_sensor,
        ],
        resources=resources,
    )
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    with dg.DagsterInstance.local_temp(
        str(instance_dir), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        yield root, resources, definitions, instance


def calendar(isolated, dates, *, closed=()):
    root, resources, _, _ = isolated
    path = silver_trade_calendar_path(root)
    path.parent.mkdir(exist_ok=True, parents=True)
    values = []
    previous = dates[0]
    for day in sorted((*dates, *closed)):
        is_open = day in dates
        values.append(
            f"('SSE', DATE '{day}', {str(is_open).lower()}, DATE '{previous}')"
        )
        if is_open:
            previous = day
    with resources["duckdb"].connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                f"""SELECT * FROM (VALUES {", ".join(values)})
                AS calendar(exchange, trade_date, is_open, pretrade_date)""",
                path,
            )
        )


@pytest.fixture
def source(monkeypatch):
    calls, source_rows, transforms = [], [], {}
    config = ConfigurationSnapshot("fixture", "http://127.0.0.1:1")
    clock = FakeClock()

    def respond(request, _):
        params = dict(request.params)
        assert request.api_name == "sz_daily_info"
        assert request.fields == FIELDS
        if "trade_date" in params:
            rows = [item for item in source_rows if item[0] == params["trade_date"]]
        else:
            rows = [
                item
                for item in source_rows
                if params["start_date"] <= item[0] <= params["end_date"]
            ]
        offset = params["offset"]
        rows = rows[offset : offset + params["limit"]]
        transformation = transforms.get(
            (params.get("trade_date", params.get("start_date")), offset)
        )
        fields, rows = (
            transformation(FIELDS, rows) if transformation else (FIELDS, rows)
        )
        return SourcePage(
            fields,
            tuple(
                SourceRecord(fields, item, request.position.request_input_index)
                for item in rows
            ),
        )

    def build():
        return _build_downloader(
            config,
            ContractRegistry(CONTRACTS),
            DatasetTransportMapping(BINDINGS),
            lambda *_: ScriptTransport(respond, calls),
            clock,
            clock.sleep,
        )

    monkeypatch.setattr(TushareDownloader, "load", staticmethod(build))
    monkeypatch.setattr(
        ConfigurationLoader, "load_configuration", staticmethod(lambda: config)
    )
    return calls, source_rows, transforms


def run_daily(isolated, day, *, raise_on_error=True, tags=None):
    _, _, defs, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, [day])
    return defs.resolve_job_def(
        "raw_tushare_sz_daily_info_update_job"
    ).execute_in_process(
        instance=instance,
        partition_key=day,
        raise_on_error=raise_on_error,
        tags=tags,
    )


def run_history(isolated, dates, targets=None, *, raise_on_error=True):
    _, _, defs, instance = isolated
    return defs.resolve_job_def(
        "raw_tushare_sz_daily_info_history_backfill_job"
    ).execute_in_process(
        instance=instance,
        run_config={
            "ops": {
                "sz_daily_info_history_backfill_op": {
                    "config": {
                        "year": int(dates[0][:4]),
                        "start_date": dates[0],
                        "end_date": dates[-1],
                        "target_dates": list(dates if targets is None else targets),
                    }
                }
            }
        },
        raise_on_error=raise_on_error,
    )


def raw_path(isolated, day):
    return (
        isolated[0]
        / "raw"
        / "tushare"
        / "sz_daily_info"
        / f"trade_date={day}"
        / "part-000.parquet"
    )


def assert_raw(isolated, day, source_rows):
    with isolated[1]["duckdb"].connect() as connection:
        table = "read_parquet(?, hive_partitioning=false)"
        path = str(raw_path(isolated, day))
        schema = connection.execute(
            f"DESCRIBE SELECT * FROM {table}", [path]
        ).fetchall()
        actual_rows = connection.execute(
            f"SELECT * FROM {table} ORDER BY ts_code", [path]
        ).fetchall()
    assert tuple(item[:2] for item in schema) == tuple(zip(FIELDS, TYPES, strict=True))
    expected = sorted(
        (
            tuple(
                float(value) if isinstance(value, Decimal) else value for value in item
            )
            for item in source_rows
        ),
        key=lambda item: item[1],
    )
    assert actual_rows == expected


def assert_bound_events(isolated, result, dates):
    instance = isolated[3]
    materials = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=ASSET, asset_partitions=list(dates)),
        limit=len(dates),
    ).records
    ids = {
        item.partition_key: item.storage_id
        for item in materials
        if item.run_id == result.run_id
    }
    assert set(ids) == set(dates)
    checks = [
        item.asset_check_evaluation_data
        for item in result.all_events
        if item.event_type == dg.DagsterEventType.ASSET_CHECK_EVALUATION
    ]
    assert len(checks) == 2 * len(dates)
    assert {(check.partition, check.check_name) for check in checks} == {
        (day, name) for day in dates for name in CHECKS
    }
    for check in checks:
        assert check.passed and check.blocking
        assert check.target_materialization_data.storage_id == ids[check.partition]
        assert check.target_materialization_data.run_id == result.run_id
    return {
        item.partition_key: item.asset_materialization.metadata for item in materials
    }


@pytest.mark.parametrize(
    "day, optional_category",
    [(NOV27, None), ("2013-01-04", None), (NOV27, "不动产基金")],
)
def test_point_raw_keeps_source_rows_and_nullable_integers(
    isolated, source, day, optional_category
):
    calls, rows, _ = source
    rows.extend(item for item in examples(day) if item[1] != optional_category)
    result = run_daily(isolated, day)
    assert result.success
    assert [dict(call.params) for call in calls] == [
        {"trade_date": day.replace("-", ""), "limit": 2000, "offset": 0}
    ]
    assert_raw(isolated, day, rows)
    metadata = assert_bound_events(isolated, result, (day,))[day]
    assert metadata["goldenshare/categories"].value == sorted(item[1] for item in rows)
    assert metadata["goldenshare/source_row_count"].value == len(rows)


def omit_field(name):
    index = FIELDS.index(name)
    return lambda fields, rows: (
        fields[:index] + fields[index + 1 :],
        [item[:index] + item[index + 1 :] for item in rows],
    )


def test_full_page_fetches_empty_terminal_and_checks_its_columns(isolated, source):
    calls, rows, transforms = source
    rows.extend(examples(NOV27))
    rows.extend(row(NOV27, f"额外分类{n}") for n in range(2000 - len(rows)))
    transforms[("20261127", 2000)] = omit_field("vol")
    failed = run_daily(isolated, NOV27, raise_on_error=False)
    assert not failed.success and not raw_path(isolated, NOV27).exists()
    assert [dict(call.params)["offset"] for call in calls] == [0, 2000]
    transforms.clear()
    calls.clear()
    downloaded, evidence = download_sz_daily_info_day(NOV27)
    assert len(downloaded) == 2000
    assert evidence == {
        "source_page_count": 2,
        "last_offset": 2000,
        "source_request_count": 2,
    }


@pytest.mark.parametrize(
    "fault",
    [
        "missing_field",
        "missing_category",
        "missing_day",
        "duplicate",
        "wrong_day",
        "cap",
        "fraction",
    ],
)
def test_bad_history_window_leaves_no_raw_files_or_events(isolated, source, fault):
    days = ("2013-01-04", "2013-01-07")
    calendar(isolated, days, closed=("2013-01-06",))
    calls, rows, transforms = source
    rows.extend(item for day in days for item in examples(day))
    if fault == "missing_field":
        transforms[("20130104", 0)] = omit_field("float_mv")
    if fault == "missing_category":
        rows[:] = [
            item for item in rows if (item[0], item[1]) != ("20130107", "创业板")
        ]
    if fault == "missing_day":
        rows[:] = examples(days[0])
    if fault == "duplicate":
        rows.append(rows[0])
    if fault == "wrong_day":
        rows.append(row("2013-01-06", "主板A股"))
    if fault == "cap":
        rows.extend(row(days[1], f"额外分类{n}") for n in range(2000 - len(rows)))
    if fault == "fraction":
        rows[0] = (*rows[0][:4], Decimal("0.5"), *rows[0][5:])
    result = run_history(isolated, days, raise_on_error=False)
    assert not result.success
    assert len(calls) == 1
    assert not any(raw_path(isolated, day).exists() for day in days)
    assert not isolated[3].fetch_materializations(ASSET, limit=2).records
    assert not any(
        event.event_type == dg.DagsterEventType.ASSET_CHECK_EVALUATION
        for event in result.all_events
    )


def test_history_skips_existing_and_preserves_early_integer(isolated, source):
    days = ("2013-01-04", "2013-01-07", "2013-04-01", "2013-04-02")
    calendar(isolated, days)
    calls, rows, _ = source
    rows.extend(item for day in days for item in examples(day))
    january = run_history(isolated, days[:1])
    assert january.success
    old = raw_path(isolated, days[0]).stat().st_mtime_ns

    calls.clear()
    result = run_history(isolated, days, days[1:])
    assert result.success and raw_path(isolated, days[0]).stat().st_mtime_ns == old
    assert [dict(call.params) for call in calls] == [
        {"start_date": "20130104", "end_date": "20130331", "limit": 2000, "offset": 0},
        {"start_date": "20130401", "end_date": "20130402", "limit": 2000, "offset": 0},
    ]
    metadata = assert_bound_events(isolated, result, days[1:])
    for day in days:
        assert_raw(isolated, day, examples(day))
    sample = metadata[days[1]]
    assert sample["goldenshare/source_window"].value["row_count"] == 32
    assert sample["goldenshare/source_row_count"].value == 16
    calls.clear()
    assert run_history(isolated, days, ()).success
    assert not calls


def test_history_rejects_out_of_scope_targets_and_conflicting_file(
    isolated, source, monkeypatch
):
    days = (NOV26, NOV27)
    calendar(isolated, days)
    assert not run_history(isolated, days, (NOV27,), raise_on_error=False).success
    monkeypatch.setenv("DG_SZ_DAILY_INFO_DAILY_START", NOV27)
    assert not run_history(isolated, days, raise_on_error=False).success
    monkeypatch.delenv("DG_SZ_DAILY_INFO_DAILY_START")
    target = raw_path(isolated, NOV26)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"foreign file")
    assert not run_history(isolated, days, raise_on_error=False).success
    assert target.read_bytes() == b"foreign file"
    assert not source[0]


def test_sensors_start_at_1900_and_request_the_same_trade_date(
    isolated, source, monkeypatch
):
    calendar(isolated, (NOV26, NOV27, "2026-11-30"), closed=("2026-11-29",))
    calls, rows, _ = source
    rows.extend(examples(NOV27))
    _, resources, _, instance = isolated

    def tick(day, hour):
        return datetime.fromisoformat(f"2026-11-{day:02d}T{hour}").replace(
            tzinfo=ZoneInfo("Asia/Shanghai")
        )

    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        now = tick(27, "19:00")
        assert not evaluate_sz_daily_info_partition_registration(
            context, now
        ).dynamic_partitions_requests
        assert not evaluate_sz_daily_info_update(context, now).run_requests
        monkeypatch.setenv("DG_SZ_DAILY_INFO_DAILY_START", NOV27)
        for blocked_at in (
            tick(26, "19:00"),
            tick(27, "18:59"),
            tick(29, "19:00"),
            tick(30, "00:00"),
        ):
            assert not evaluate_sz_daily_info_partition_registration(
                context, blocked_at
            ).dynamic_partitions_requests
            assert not evaluate_sz_daily_info_update(context, blocked_at).run_requests
        assert not evaluate_sz_daily_info_update(context, now).run_requests
        assert not calls
        registration = evaluate_sz_daily_info_partition_registration(
            context, now
        ).dynamic_partitions_requests
        assert len(registration) == 1 and registration[0].partition_keys == [NOV27]
        instance.add_dynamic_partitions(PARTITIONS, [NOV27])
        result = evaluate_sz_daily_info_update(context, now)
        assert len(result.run_requests) == 1
        assert result.run_requests[0].run_key == f"raw_tushare_sz_daily_info:{NOV27}"
        assert result.run_requests[0].partition_key == NOV27
        params = {"trade_date": "20261127", "limit": 2000, "offset": 0}
        assert [dict(call.params) for call in calls] == [params]
        assert not raw_path(isolated, NOV27).exists()
        run = run_daily(isolated, NOV27)
        assert run.success
        assert [dict(call.params) for call in calls] == [params, params]
        assert_raw(isolated, NOV27, rows)
        assert_bound_events(isolated, run, (NOV27,))
        calls.clear()
        assert not evaluate_sz_daily_info_update(context, now).run_requests
        assert not calls


@pytest.mark.parametrize("missing_codes", [("股票",), ("主板A股",), ("创业板A股",)])
def test_sensor_waits_for_required_categories(
    isolated, source, monkeypatch, missing_codes
):
    calendar(isolated, (NOV26, NOV27))
    monkeypatch.setenv("DG_SZ_DAILY_INFO_DAILY_START", NOV27)
    calls, rows, _ = source
    rows.extend(item for item in examples(NOV27) if item[1] not in missing_codes)
    _, resources, _, instance = isolated
    now = datetime(2026, 11, 27, 19, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    instance.add_dynamic_partitions(PARTITIONS, [NOV27])
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        result = evaluate_sz_daily_info_update(context, now)
        assert not result.run_requests
        assert "必需统计分类缺失" in result.skip_reason.skip_message
        params = {"trade_date": "20261127", "limit": 2000, "offset": 0}
        assert [dict(call.params) for call in calls] == [params]
        assert not raw_path(isolated, NOV27).exists()

        rows[:] = examples(NOV27)
        result = evaluate_sz_daily_info_update(context, now + timedelta(minutes=5))
        assert [request.partition_key for request in result.run_requests] == [NOV27]
        assert [dict(call.params) for call in calls] == [params, params]


def test_sensors_prioritize_an_earlier_gap_and_skip_an_active_run(
    isolated, source, monkeypatch
):
    monday = "2026-11-30"
    calendar(isolated, (NOV26, NOV27, monday))
    monkeypatch.setenv("DG_SZ_DAILY_INFO_DAILY_START", NOV27)
    calls, rows, _ = source
    rows.extend((*examples(NOV27), *examples(monday)))
    _, resources, definitions, instance = isolated
    now = datetime(2026, 11, 30, 19, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        for day in (NOV27, monday):
            result = evaluate_sz_daily_info_partition_registration(context, now)
            assert [
                request.partition_keys for request in result.dynamic_partitions_requests
            ] == [[day]]
            instance.add_dynamic_partitions(PARTITIONS, [day])
        result = evaluate_sz_daily_info_update(context, now)
        assert [request.partition_key for request in result.run_requests] == [NOV27]
        assert [dict(call.params)["trade_date"] for call in calls] == ["20261127"]
        assert run_daily(isolated, NOV27).success
        calls.clear()
        result = evaluate_sz_daily_info_update(context, now)
        assert [request.partition_key for request in result.run_requests] == [monday]
        assert [dict(call.params)["trade_date"] for call in calls] == ["20261130"]

        instance.create_run_for_job(
            definitions.resolve_job_def("raw_tushare_sz_daily_info_update_job"),
            status=dg.DagsterRunStatus.STARTED,
            tags={"dagster/partition": monday},
        )
        calls.clear()
        assert not evaluate_sz_daily_info_update(context, now).run_requests
        assert not calls


def test_annual_event_reads_scale_by_window(isolated, source, monkeypatch):
    # Synthetic calendar at the existing representative-year workload (243 days).
    first = date(2025, 1, 2)
    weekdays = (first + timedelta(days=n) for n in range(364))
    dates = tuple(day.isoformat() for day in weekdays if day.weekday() < 5)[:243]
    calendar(isolated, dates)
    calls, rows, _ = source
    rows.extend(item for day in dates for item in examples(day))
    instance = isolated[3]
    storage = instance.event_log_storage
    lookups = Counter()

    def count_calls(obj, name):
        original = getattr(obj, name)

        def counted(*args, **kwargs):
            lookups[name] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(obj, name, counted)

    for name in (
        "get_latest_storage_id_by_partition",
        "get_asset_check_partition_info",
    ):
        count_calls(storage, name)
    for name in ("add_dynamic_partitions", "fetch_materializations"):
        count_calls(instance, name)

    started = monotonic()
    result = run_history(isolated, dates)
    elapsed = monotonic() - started
    assert result.success and len(calls) == 4
    assert lookups == {
        "get_latest_storage_id_by_partition": 7,
        "get_asset_check_partition_info": 1,
        "add_dynamic_partitions": 1,
        "fetch_materializations": 6,
    }
    assert set(instance.get_dynamic_partitions(PARTITIONS)) == set(dates)
    assert len(
        list(
            (isolated[0] / "raw" / "tushare" / "sz_daily_info").glob(
                "*/part-000.parquet"
            )
        )
    ) == len(dates)
    observed_lookups = dict(lookups)
    assert_bound_events(isolated, result, dates)
    print(
        f"Annual isolated: {len(dates)} days, {len(calls)} source calls, {elapsed:.2f} s, {observed_lookups}"
    )


def test_coverage_rejects_a_successful_check_bound_to_a_different_partition(
    isolated, source
):
    dates = (NOV26, NOV27)
    calendar(isolated, dates)
    calls, rows, _ = source
    rows.extend(item for day in dates for item in examples(day))
    assert run_history(isolated, dates).success
    instance = isolated[3]
    other = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=ASSET, asset_partitions=[NOV27]),
        limit=1,
    ).records[0]

    @dg.op(out={})
    def emit_wrong_binding():
        yield dg.AssetCheckEvaluation(
            asset_key=ASSET,
            check_name="raw_tushare_sz_daily_info_partition_coverage_check",
            passed=True,
            partition=NOV26,
            target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                storage_id=other.storage_id,
                run_id=other.run_id,
                timestamp=other.event_log_entry.timestamp,
            ),
        )

    @dg.job
    def stale_check():
        emit_wrong_binding()

    assert stale_check.execute_in_process(instance=instance).success
    calls.clear()
    assert not run_history(isolated, dates, (), raise_on_error=False).success
    assert not calls


def test_daily_retry_reuses_a_file_promoted_before_event_registration(
    isolated, source, monkeypatch
):
    calls, rows, _ = source
    rows.extend(examples(NOV27))
    original = sz_daily_info_raw._write_verified_checkpoint

    def fail_after_promotion(*_):
        raise OSError("isolated failure after atomic replace")

    monkeypatch.setattr(
        sz_daily_info_raw, "_write_verified_checkpoint", fail_after_promotion
    )
    failed = run_daily(isolated, NOV27, raise_on_error=False)
    assert not failed.success and raw_path(isolated, NOV27).is_file()
    assert not isolated[3].fetch_materializations(ASSET, limit=1).records
    monkeypatch.setattr(sz_daily_info_raw, "_write_verified_checkpoint", original)
    calls.clear()

    recovered = run_daily(isolated, NOV27, tags={PARENT_RUN_ID_TAG: failed.run_id})
    assert recovered.success and not calls
    assert_bound_events(isolated, recovered, (NOV27,))


def test_daily_retry_can_replace_a_previously_valid_file_after_failed_promotion(
    isolated, source, monkeypatch
):
    calls, rows, _ = source
    rows.extend(examples(NOV27))
    assert run_daily(isolated, NOV27).success
    target = raw_path(isolated, NOV27)
    original_replace = sz_daily_info_raw.os.replace
    old_bytes = target.read_bytes()
    rows[0] = (*rows[0][:8], Decimal("42.25"), *rows[0][9:])

    def fail_replace(original, destination):
        if destination == target:
            raise OSError("isolated failure before atomic replace")
        return original_replace(original, destination)

    with monkeypatch.context() as fault:
        fault.setattr(sz_daily_info_raw.os, "replace", fail_replace)
        failed = run_daily(isolated, NOV27, raise_on_error=False)
    assert not failed.success and target.read_bytes() == old_bytes
    calls.clear()
    retry = run_daily(isolated, NOV27, tags={PARENT_RUN_ID_TAG: failed.run_id})
    assert retry.success and len(calls) == 1
    assert_raw(isolated, NOV27, rows)
    assert_bound_events(isolated, retry, (NOV27,))
