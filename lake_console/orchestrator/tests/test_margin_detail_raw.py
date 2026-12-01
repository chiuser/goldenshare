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
    margin_detail_check_result,
    raw_tushare_margin_detail_partition_coverage_check,
    raw_tushare_margin_detail_source_contract_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import margin_detail_raw
from orchestrator.defs.jobs.margin_detail_history_backfill import (
    raw_tushare_margin_detail_history_backfill_job,
)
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
FIRST_WEEK = ("2013-01-04", "2013-01-07", "2013-01-08", "2013-01-09")
MARKET_BOUNDARY = ("2023-02-10", "2023-02-13")
MARCH_REQUEST_DAYS = ("2023-03-06", "2023-03-07", "2023-03-08")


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
        jobs=[
            raw_tushare_margin_detail_update_job,
            raw_tushare_margin_detail_history_backfill_job,
        ],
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
                ('SSE', DATE '2013-01-04', true, DATE '2012-12-31'),
                ('SSE', DATE '2013-01-07', true, DATE '2013-01-04'),
                ('SSE', DATE '2013-01-08', true, DATE '2013-01-07'),
                ('SSE', DATE '2013-01-09', true, DATE '2013-01-08'),
                ('SSE', DATE '2023-02-10', true, DATE '2023-02-09'),
                ('SSE', DATE '2023-02-11', false, DATE '2023-02-10'),
                ('SSE', DATE '2023-02-13', true, DATE '2023-02-10'),
                ('SSE', DATE '2023-03-06', true, DATE '2023-03-03'),
                ('SSE', DATE '2023-03-07', true, DATE '2023-03-06'),
                ('SSE', DATE '2023-03-08', true, DATE '2023-03-07'),
                ('SSE', DATE '2026-11-26', true, DATE '2026-11-25'),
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
    wrong_date_for=None,
):
    config = ConfigurationSnapshot("fixture", "http://127.0.0.1:1")
    clock = clock or FakeClock()

    def respond(request, _):
        params = dict(request.params)
        code = params.get("ts_code")
        history_request = params["limit"] == 6000
        if code is None:
            matching = rows
            if history_request:
                matching = tuple(
                    item for item in rows if item[0] == params["trade_date"]
                )
            items = matching[params["offset"] : params["offset"] + params["limit"]]
            if history_request and params["trade_date"] == wrong_date_for:
                items = (("20230211", *items[0][1:]), *items[1:])
        else:
            clock.sleep(sample_delay)
            items = tuple(
                item for item in rows if item[1] == code and code != missing_sample
            )
        fields = FIELDS
        if params["offset"] == 1000 or history_request:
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


def history_rows(day, count=2, *, bse=False):
    codes = ["600000.SH", "000001.SZ"]
    if bse:
        codes.append("835185.BJ")
    codes.extend(f"{610000 + i:06d}.SH" for i in range(count - len(codes)))
    return tuple(row(code, None, day.replace("-", "")) for code in codes)


def run_history(isolated, days, *, targets=None, raise_on_error=True):
    _, resources, _, instance = isolated
    return raw_tushare_margin_detail_history_backfill_job.execute_in_process(
        instance=instance,
        resources=resources,
        run_config={
            "ops": {
                "margin_detail_history_backfill_op": {
                    "config": {
                        "start_date": days[0],
                        "end_date": days[-1],
                        "target_dates": list(days if targets is None else targets),
                    }
                }
            }
        },
        raise_on_error=raise_on_error,
    )


def assert_history_delivery(isolated, result, days, rows):
    root, resources, _, instance = isolated
    assert result.success
    assert [
        event.partition for event in result.get_asset_materialization_events()
    ] == list(days)
    evaluations = result.get_asset_check_evaluations()
    assert len(evaluations) == 2 * len(days)
    with resources["duckdb"].connect() as connection:
        for day in days:
            materialization = margin_detail_raw.margin_detail_materialization(
                instance, day
            )
            assert materialization.run_id == result.run_id
            path = raw_margin_detail_path(root, day)
            relation = read_parquet(path, hive_partitioning=False)
            schema = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
            assert [(column[0], column[1]) for column in schema] == list(
                zip(FIELDS, ("VARCHAR",) * 3 + ("DOUBLE",) * 8, strict=True)
            )
            actual = connection.execute(
                f"SELECT * FROM {relation} ORDER BY ts_code"
            ).fetchall()
            assert actual == sorted(
                item for item in rows if item[0] == day.replace("-", "")
            )
            assert {
                evaluation.check_name
                for evaluation in evaluations
                if evaluation.partition == day
            } == {
                "raw_tushare_margin_detail_source_contract_check",
                "raw_tushare_margin_detail_partition_coverage_check",
            }
            for evaluation in (ev for ev in evaluations if ev.partition == day):
                assert evaluation.passed and evaluation.blocking
                assert (
                    evaluation.target_materialization_data.storage_id
                    == materialization.storage_id
                )
                assert evaluation.target_materialization_data.run_id == result.run_id


def test_history_counts_markets_according_to_bse_launch_date(isolated, source):
    # Date and required markets come from the real 2023-02-10 and 2023-02-13 responses.
    _, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(MARKET_BOUNDARY))
    rows = (
        *history_rows(MARKET_BOUNDARY[1], 3370, bse=True),
        *history_rows(MARKET_BOUNDARY[0], 3345),
    )
    calls = source(rows, reorder_last=True)
    result = run_history(isolated, MARKET_BOUNDARY)
    assert_history_delivery(isolated, result, MARKET_BOUNDARY, rows)
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20230210", "limit": 6000, "offset": 0},
        {"trade_date": "20230213", "limit": 6000, "offset": 0},
    ]


def test_history_one_request_per_day_at_verified_march_market_counts(isolated, source):
    # LLD §11.8 supplies the real day and market counts. The individual rows are
    # synthetic so the regression can run entirely against the isolated transport.
    _, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(MARCH_REQUEST_DAYS))
    rows = tuple(
        row(f"{base + index:06d}.{market}", day=day.replace("-", ""))
        for day, beijing_count in zip(MARCH_REQUEST_DAYS, (54, 53, 53), strict=True)
        for market, base, count in (
            ("SH", 600000, 1648),
            ("SZ", 1, 1703),
            ("BJ", 430000, beijing_count),
        )
        for index in range(count)
    )
    calls = source(rows)
    result = run_history(isolated, MARCH_REQUEST_DAYS)
    assert_history_delivery(isolated, result, MARCH_REQUEST_DAYS, rows)
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20230306", "limit": 6000, "offset": 0},
        {"trade_date": "20230307", "limit": 6000, "offset": 0},
        {"trade_date": "20230308", "limit": 6000, "offset": 0},
    ]
    assert all(request.fields == FIELDS for request in calls)
    for day, count, event in zip(
        MARCH_REQUEST_DAYS,
        (3405, 3404, 3404),
        result.get_asset_materialization_events(),
        strict=True,
    ):
        metadata = event.materialization.metadata
        assert metadata["goldenshare/source_row_count"].value == count
        assert metadata["goldenshare/source_window"].value == {
            "start_date": day,
            "end_date": day,
            "row_count": count,
            "page_count": 1,
            "last_offset": 0,
            "page_size": 6000,
            "request_count": 1,
        }
        assert "goldenshare/source_page_count" not in metadata


def test_one_history_job_requests_only_missing_days_and_preserves_completed_dates(
    isolated, source
):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(FIRST_WEEK))
    source(history_rows(FIRST_WEEK[1]))
    existing = run_history(isolated, (FIRST_WEEK[1],))
    existing_path = raw_margin_detail_path(root, FIRST_WEEK[1])
    original = existing_path.read_bytes()

    rows = tuple(item for day in reversed(FIRST_WEEK) for item in history_rows(day))
    calls = source(rows)
    targets = (FIRST_WEEK[0], *FIRST_WEEK[2:])
    result = run_history(isolated, FIRST_WEEK, targets=targets)
    assert_history_delivery(isolated, result, targets, rows)
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20130104", "limit": 6000, "offset": 0},
        {"trade_date": "20130108", "limit": 6000, "offset": 0},
        {"trade_date": "20130109", "limit": 6000, "offset": 0},
    ]
    assert existing_path.read_bytes() == original
    assert (
        margin_detail_raw.margin_detail_materialization(instance, FIRST_WEEK[1]).run_id
        == existing.run_id
    )


@pytest.mark.parametrize(
    "fault",
    (
        "missing_date",
        "missing_bse",
        "wrong_date",
        "duplicate",
        "missing_name",
        "full_response",
    ),
)
def test_invalid_history_batch_publishes_no_file(isolated, source, fault):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(MARKET_BOUNDARY))
    previous = history_rows(MARKET_BOUNDARY[0], 500)
    launch = history_rows(MARKET_BOUNDARY[1], 505, bse=True)
    rows = (*launch, *previous)
    arguments = {}
    if fault == "missing_date":
        rows = previous
    elif fault == "missing_bse":
        rows = (*history_rows(MARKET_BOUNDARY[1], 505), *previous)
    elif fault == "wrong_date":
        arguments["wrong_date_for"] = "20230213"
    elif fault == "duplicate":
        rows = (*previous, *launch, launch[0])
    elif fault == "missing_name":
        arguments["missing_column"] = "name"
    else:
        rows = (*previous, *history_rows(MARKET_BOUNDARY[1], 6000, bse=True))
    calls = source(rows, **arguments)
    failed = run_history(isolated, MARKET_BOUNDARY, raise_on_error=False)
    assert not failed.success and not failed.get_asset_materialization_events()
    requested_days = ["20230210"]
    if fault != "missing_name":
        requested_days.append("20230213")
    assert [dict(request.params) for request in calls] == [
        {"trade_date": day, "limit": 6000, "offset": 0} for day in requested_days
    ]
    assert all(
        not raw_margin_detail_path(root, day).exists() for day in MARKET_BOUNDARY
    )


def test_failed_history_batch_leaves_earlier_batch_check_results_visible(
    isolated, source
):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(FIRST_WEEK))
    rows = tuple(item for day in FIRST_WEEK[:3] for item in history_rows(day))
    calls = source(rows)
    failed = run_history(isolated, FIRST_WEEK, raise_on_error=False)
    assert not failed.success and len(calls) == 4
    assert [
        event.partition for event in failed.get_asset_materialization_events()
    ] == list(FIRST_WEEK[:3])
    evaluations = failed.get_asset_check_evaluations()
    assert len(evaluations) == 6 and all(
        evaluation.passed for evaluation in evaluations
    )
    assert all(raw_margin_detail_path(root, day).is_file() for day in FIRST_WEEK[:3])
    assert not raw_margin_detail_path(root, FIRST_WEEK[-1]).exists()


def test_history_preflight_keeps_a_file_without_matching_events(isolated, source):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(MARKET_BOUNDARY))
    path = raw_margin_detail_path(root, MARKET_BOUNDARY[1])
    path.parent.mkdir(parents=True)
    path.write_bytes(b"existing file")
    calls = source(())
    failed = run_history(isolated, MARKET_BOUNDARY, raise_on_error=False)
    assert not failed.success and not calls
    assert path.read_bytes() == b"existing file"
    assert not raw_margin_detail_path(root, MARKET_BOUNDARY[0]).exists()


def test_history_preflight_rejects_unregistered_or_out_of_scope_targets(
    isolated, source
):
    _, _, _, instance = isolated
    calls = source(())
    assert not run_history(isolated, FIRST_WEEK[:2], raise_on_error=False).success
    instance.add_dynamic_partitions(PARTITIONS, [*FIRST_WEEK, DAY])
    assert not run_history(isolated, (DAY,), raise_on_error=False).success
    assert not run_history(
        isolated, (FIRST_WEEK[0], MARKET_BOUNDARY[0]), raise_on_error=False
    ).success
    assert not run_history(
        isolated, FIRST_WEEK[:2], targets=FIRST_WEEK[:1], raise_on_error=False
    ).success
    assert not calls


def test_fully_delivered_days_do_not_request_source_again(isolated, source):
    _, _, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(FIRST_WEEK))
    rows = tuple(item for day in FIRST_WEEK for item in history_rows(day))
    source(rows)
    assert run_history(isolated, FIRST_WEEK[:3]).success
    calls = source(rows)
    result = run_history(isolated, FIRST_WEEK, targets=FIRST_WEEK[-1:])
    assert_history_delivery(isolated, result, FIRST_WEEK[-1:], rows)
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20130109", "limit": 6000, "offset": 0}
    ]


def test_coverage_check_accepts_old_window_evidence_and_rejects_wrong_totals(
    isolated, source
):
    root, resources, _, instance = isolated
    instance.add_dynamic_partitions(PARTITIONS, list(MARKET_BOUNDARY))
    rows = (
        *history_rows(MARKET_BOUNDARY[1], 600, bse=True),
        *history_rows(MARKET_BOUNDARY[0], 700),
    )
    source(rows)
    assert run_history(isolated, MARKET_BOUNDARY).success
    day = MARKET_BOUNDARY[0]
    event = margin_detail_raw.margin_detail_materialization(instance, day)
    evidence = {
        key.removeprefix("goldenshare/"): value.value
        for key, value in event.asset_materialization.metadata.items()
    }
    path = raw_margin_detail_path(root, day)
    with resources["duckdb"].connect() as connection:
        audit = margin_detail_raw.audit_margin_detail_file(connection, path, day)
    assert margin_detail_check_result(path, day, audit, evidence, coverage=True).passed
    for change in (
        {"start_date": "2023-02-09"},
        {"row_count": 701},
        {"page_size": 1000},
        {"page_count": 2},
        {"last_offset": 6000},
    ):
        wrong_evidence = {
            **evidence,
            "source_window": {**evidence["source_window"], **change},
        }
        assert not margin_detail_check_result(
            path, day, audit, wrong_evidence, coverage=True
        ).passed

    # Published historical evidence from the former three-day request format does
    # not carry page_size, and its page count derives from the whole window.
    evidence["source_window"] = {
        "start_date": "2023-02-10",
        "end_date": "2023-02-13",
        "row_count": 1300,
        "page_count": 2,
        "last_offset": 1000,
        "request_count": 2,
    }
    assert margin_detail_check_result(path, day, audit, evidence, coverage=True).passed

    evidence["source_window"]["row_count"] = 700
    assert not margin_detail_check_result(
        path, day, audit, evidence, coverage=True
    ).passed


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
    instance.add_dynamic_partitions(PARTITIONS, [FIRST_WEEK[0]])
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
