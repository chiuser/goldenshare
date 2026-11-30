"""Independent margin-detail Raw and pagination regression cases."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import dagster as dg
import pytest
from dagster._core.storage.tags import PARENT_RUN_ID_TAG

from orchestrator.defs.assets.margin_detail import raw_tushare_margin_detail
from orchestrator.defs.checks.margin_detail_checks import (
    raw_tushare_margin_detail_partition_coverage_check,
    raw_tushare_margin_detail_source_contract_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import margin_detail_raw
from orchestrator.defs.jobs.margin_detail_update import (
    raw_tushare_margin_detail_update_job,
)
from orchestrator.defs.paths import raw_margin_detail_path, silver_trade_calendar_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.sensors.margin_detail_trade_day_sensor import (
    evaluate_margin_detail_partition_registration,
    margin_detail_trade_day_sensor,
)
from orchestrator.defs.sensors.raw_tushare_margin_detail_update_job_sensor import (
    evaluate_margin_detail_update,
    raw_tushare_margin_detail_update_job_sensor,
)
from orchestrator.defs.source_readiness.margin_detail import download_margin_detail_day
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
from orchestrator.tushare_download.download_errors import (
    DownloadCancelled,
    DownloadErrorCode,
)
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    DownloadControl,
    SourcePage,
    SourceRecord,
)

from .tushare_download.fixtures import FakeClock, ScriptTransport

DAY = "2026-11-27"
PARTITIONS = "cn_a_margin_detail_trade_days"
FIELDS = (
    "trade_date",
    "ts_code",
    "name",
    "rzye",
    "rqye",
    "rzmre",
    "rqyl",
    "rzche",
    "rqchl",
    "rqmcl",
    "rzrqye",
)
SAMPLES = ("600000.SH", "000001.SZ", "920992.BJ")


def row(code, name="融资融券标的", day="20261127"):
    # Synthetic values with independent expected counts. The null-name case follows
    # Tushare doc 59 (names available since 2019-09-10).
    return (
        day,
        code,
        name,
        50000,
        Decimal("19.25"),
        410,
        12,
        311,
        7,
        2,
        Decimal("50019.25"),
    )


def day_rows(count):
    return (
        row(SAMPLES[0], None),
        row(SAMPLES[1]),
        row(SAMPLES[2]),
        *(row(f"{610000 + i:06d}.SH") for i in range(count - 3)),
    )


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


def isolated_definitions(root, duckdb):
    resources = {
        "lake_root": LakeRootResource(root_path=str(root)),
        "duckdb": duckdb,
    }
    return dg.Definitions(
        assets=[raw_tushare_margin_detail],
        asset_checks=[
            raw_tushare_margin_detail_source_contract_check,
            raw_tushare_margin_detail_partition_coverage_check,
        ],
        jobs=[raw_tushare_margin_detail_update_job],
        sensors=[
            margin_detail_trade_day_sensor,
            raw_tushare_margin_detail_update_job_sensor,
        ],
        resources=resources,
    ), resources


@pytest.fixture
def isolated(tmp_path):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    calendar = silver_trade_calendar_path(root)
    calendar.parent.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT * FROM (VALUES
                ('SSE', DATE '2026-11-27', true, DATE '2026-11-26'),
                ('SSE', DATE '2026-11-29', false, DATE '2026-11-27'),
                ('SSE', DATE '2026-11-30', true, DATE '2026-11-27')
            ) AS calendar(exchange, trade_date, is_open, pretrade_date)""",
                calendar,
            )
        )
    definitions, resources = isolated_definitions(root, duckdb)
    instance_path = tmp_path / "instance"
    instance_path.mkdir()
    with dg.DagsterInstance.local_temp(
        str(instance_path),
        overrides={"telemetry": {"enabled": False}},
    ) as instance:
        yield (
            root,
            resources,
            definitions.resolve_job_def("raw_tushare_margin_detail_update_job"),
            instance,
        )


def source_for_rows(
    rows,
    calls,
    *,
    missing_column=None,
    missing_sample=None,
    fail_second_page=None,
    reorder_last=False,
    clock=None,
    sample_delay=0,
):
    config = ConfigurationSnapshot("fixture", "http://127.0.0.1:1")
    clock = clock or FakeClock()

    def respond(request, _):
        params = dict(request.params)
        code = params.get("ts_code")
        if code is None:
            items = rows[params["offset"] : params["offset"] + params["limit"]]
        else:
            clock.sleep(sample_delay)
            items = tuple(
                item for item in rows if item[1] == code and code != missing_sample
            )
        fields = FIELDS
        if params["offset"] == 1000:
            if fail_second_page is not None:
                return fail_second_page
            if missing_column is not None:
                omitted = FIELDS.index(missing_column)
                fields = FIELDS[:omitted] + FIELDS[omitted + 1 :]
                items = tuple(item[:omitted] + item[omitted + 1 :] for item in items)
            elif reorder_last:
                fields = FIELDS[::-1]
                items = tuple(item[::-1] for item in items)
        return SourcePage(
            fields,
            tuple(
                SourceRecord(fields, item, request.position.request_input_index)
                for item in items
            ),
        )

    def downloader():
        return _build_downloader(
            config,
            ContractRegistry(CONTRACTS),
            DatasetTransportMapping(BINDINGS),
            lambda *_: ScriptTransport(respond, calls),
            clock,
            clock.sleep,
        )

    return config, downloader


@pytest.fixture
def source(monkeypatch):
    def install(rows, **options):
        calls = []
        config, downloader = source_for_rows(rows, calls, **options)
        monkeypatch.setattr(
            ConfigurationLoader, "load_configuration", staticmethod(lambda: config)
        )
        monkeypatch.setattr(TushareDownloader, "load", staticmethod(downloader))
        return calls

    return install


@pytest.mark.parametrize(
    ("count", "last_empty", "reorder_last"),
    ((1005, False, False), (1005, False, True), (1000, True, False)),
)
def test_job_reconciles_short_or_empty_last_page(
    isolated,
    source,
    count,
    last_empty,
    reorder_last,
):
    root, resources, job, instance = isolated
    calls = source(day_rows(count), reorder_last=reorder_last)
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    result = job.execute_in_process(partition_key=DAY, instance=instance)
    assert result.success
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20261127", "limit": 1000, "offset": offset}
        for offset in (0, 1000)
    ]
    assert all(request.fields == FIELDS for request in calls)
    assert {key.to_user_string() for key in job.asset_layer.executable_asset_keys} == {
        "raw_tushare_margin_detail"
    }
    checks = result.get_asset_check_evaluations()
    assert len(checks) == 2 and all(
        check.passed and check.partition == DAY for check in checks
    )
    (event,) = result.get_asset_materialization_events()
    assert event.partition == DAY
    assert event.materialization.metadata["goldenshare/last_offset"].value == 1000
    assert event.materialization.metadata["goldenshare/source_row_count"].value == count
    if last_empty:
        unit = download_margin_detail_day(DAY)
        assert unit.statistics.empty_page_count == 1
    with resources["duckdb"].connect() as connection:
        relation = read_parquet(
            raw_margin_detail_path(root, DAY), hive_partitioning=False
        )
        cursor = connection.execute(f"SELECT * FROM {relation} ORDER BY ts_code")
        assert tuple(column[0] for column in cursor.description) == FIELDS
        assert cursor.fetchall() == sorted(day_rows(count), key=lambda entry: entry[1])


@pytest.mark.parametrize("missing_column", ["name", "rqchl"])
def test_later_page_missing_column_never_writes_partition(
    isolated, source, missing_column
):
    root, _, job, instance = isolated
    calls = source(day_rows(1001), missing_column=missing_column)
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    result = job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert len(calls) == 2
    assert not result.success
    assert not result.get_asset_materialization_events()
    assert not raw_margin_detail_path(root, DAY).exists()


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (row(SAMPLES[0]), row(SAMPLES[1])),
        (row(SAMPLES[0]), row(SAMPLES[1]), row(SAMPLES[2], day="20261126")),
        (*day_rows(3), row(SAMPLES[0])),
    ],
)
def test_bad_business_key_or_missing_market_prevents_publication(
    isolated, source, rows
):
    root, _, job, instance = isolated
    source(rows)
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    assert not job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    ).success
    assert not raw_margin_detail_path(root, DAY).exists()


def test_sensors_select_previous_trade_day_and_probe_only_samples(isolated, source):
    _, resources, _, instance = isolated
    calls = source(day_rows(3), missing_sample=SAMPLES[-1])
    timezone = ZoneInfo("Asia/Shanghai")
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        assert not evaluate_margin_detail_update(
            context, datetime(2026, 11, 30, 8, 29, tzinfo=timezone)
        ).run_requests
        assert not evaluate_margin_detail_update(
            context, datetime(2026, 11, 29, 8, 30, tzinfo=timezone)
        ).run_requests
        assert not calls
        now = datetime(2026, 11, 30, 8, 30, tzinfo=timezone)
        (added,) = evaluate_margin_detail_partition_registration(
            context, now
        ).dynamic_partitions_requests
        assert added.partitions_def_name == PARTITIONS and added.partition_keys == [DAY]
        instance.add_dynamic_partitions(PARTITIONS, [DAY])
        waiting = evaluate_margin_detail_update(context, now)
        assert not waiting.run_requests
        assert (
            load_sensor_cursor(waiting.cursor)["details"]["evidence"]["blocked_code"]
            == SAMPLES[-1]
        )
        assert tuple(dict(request.params)["ts_code"] for request in calls) == SAMPLES
        calls = source(day_rows(3))
        requests = evaluate_margin_detail_update(
            context, now.replace(minute=35)
        ).run_requests
        (selected,) = requests
        assert selected.partition_key == DAY
        assert selected.run_key == build_asset_update_run_key(
            subject="raw_tushare_margin_detail", unit_id=DAY
        )
        assert tuple(dict(request.params)["ts_code"] for request in calls) == SAMPLES
    assert (
        margin_detail_trade_day_sensor.default_status == dg.DefaultSensorStatus.STOPPED
    )
    assert (
        raw_tushare_margin_detail_update_job_sensor.default_status
        == dg.DefaultSensorStatus.STOPPED
    )


def test_cancelled_download_has_no_requests(source):
    calls = source(day_rows(3))
    with pytest.raises(DownloadCancelled):
        download_margin_detail_day(
            DAY, control=DownloadControl(is_cancelled=lambda: True)
        )
    assert not calls


def test_private_samples_stop_at_tick_deadline(isolated, source, monkeypatch):
    _, resources, _, instance = isolated
    clock = FakeClock()
    calls = source(day_rows(3), clock=clock, sample_delay=16)
    prefix = "orchestrator.defs.sensors.raw_tushare_margin_detail_update_job_sensor."
    monkeypatch.setattr(prefix + "monotonic", clock.monotonic)
    monkeypatch.setattr(prefix + "default_sensor_grpc_timeout", lambda: 60)
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        tick = evaluate_margin_detail_update(
            context,
            datetime(2026, 11, 30, 8, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
        )
    assert not tick.run_requests
    assert len(calls) == 1


def test_old_source_name_column_may_be_null(source):
    # Tushare doc 59 and the existing 2018-08-02 explicit-field sample.
    source((row("000001.SZ", None, day="20180802"),))
    (record,) = download_margin_detail_day("2018-08-02").records
    assert record.values[:3] == ("20180802", "000001.SZ", None)


@pytest.mark.parametrize(
    ("selection", "filter_clause", "schema_ok"),
    (
        ("* EXCLUDE (name)", "", False),
        ("*", "WHERE ts_code NOT LIKE '%.BJ'", True),
        ("* REPLACE (rzye + 1 AS rzye)", "", True),
    ),
)
def test_checks_reject_altered_physical_file(
    isolated, source, selection, filter_clause, schema_ok
):
    root, resources, job, instance = isolated
    calls = source(day_rows(3))
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    assert job.execute_in_process(partition_key=DAY, instance=instance).success
    target = raw_margin_detail_path(root, DAY)
    original = root.parent / "original.parquet"
    target.rename(original)
    with resources["duckdb"].connect() as connection:
        relation = read_parquet(original, hive_partitioning=False)
        connection.execute(
            copy_query_to_parquet(
                f"SELECT {selection} FROM {relation} {filter_clause}",
                target,
            )
        )
    check_names = {
        "raw_tushare_margin_detail_source_contract_check": schema_ok,
        "raw_tushare_margin_detail_partition_coverage_check": False,
    }
    checks_job = job.get_subset(
        asset_check_selection={
            dg.AssetCheckKey(dg.AssetKey("raw_tushare_margin_detail"), name)
            for name in check_names
        }
    )
    result = checks_job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert {
        check.check_name: check.passed for check in result.get_asset_check_evaluations()
    } == check_names
    assert len(calls) == 1


@pytest.mark.parametrize(
    "when", ["before-checkpoint", "after-checkpoint", "after-replace"]
)
def test_reexecute_recovers_one_partition(isolated, source, monkeypatch, when):
    root, _, job, instance = isolated
    target = raw_margin_detail_path(root, DAY)
    calls = source(day_rows(3))
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    original = margin_detail_raw.os.replace

    def interrupted(src, dst):
        if when == "before-checkpoint" and dst.name == "checkpoint.json":
            raise InterruptedError("interrupted before saving checkpoint")
        if dst == target:
            if when == "after-checkpoint":
                raise InterruptedError("interrupted before promotion")
            original(src, dst)
            raise InterruptedError("interrupted after promotion")
        return original(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(margin_detail_raw.os, "replace", interrupted)
        first = job.execute_in_process(
            partition_key=DAY, instance=instance, raise_on_error=False
        )
    assert not first.success and not first.get_asset_materialization_events()
    assert target.exists() == (when == "after-replace")
    resumed = job.execute_in_process(
        partition_key=DAY,
        instance=instance,
        tags={PARENT_RUN_ID_TAG: first.run_id},
    )
    assert resumed.success
    assert all(check.passed for check in resumed.get_asset_check_evaluations())
    assert len(calls) == (2 if when == "before-checkpoint" else 1)
    before = target.stat().st_mtime_ns
    assert job.execute_in_process(partition_key=DAY, instance=instance).success
    assert target.stat().st_mtime_ns == before


def test_partial_download_failure_cannot_produce_a_file(isolated, source):
    root, _, job, instance = isolated
    calls = source(
        day_rows(1001),
        fail_second_page=AttemptFailure(DownloadErrorCode.PERMISSION_OR_PARAMETER),
    )
    instance.add_dynamic_partitions(PARTITIONS, [DAY])
    result = job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert not result.success and not result.get_asset_materialization_events()
    assert not raw_margin_detail_path(root, DAY).exists()
    assert len(calls) == 2
