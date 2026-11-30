"""Margin source fixtures and DG tests with all I/O isolated under pytest's temp root."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import dagster as dg
import pytest
from dagster._core.definitions.partitions.context import partition_loading_context
from dagster._core.storage.asset_check_execution_record import (
    AssetCheckExecutionResolvedStatus,
)
from dagster._core.storage.tags import PARENT_RUN_ID_TAG, PARTITION_NAME_TAG

from orchestrator.defs import tushare_api_io
from orchestrator.defs.assets.margin import raw_tushare_margin
from orchestrator.defs.checks.margin_checks import (
    raw_tushare_margin_partition_coverage_check,
    raw_tushare_margin_source_contract_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import margin_raw
from orchestrator.defs.jobs import margin_history_backfill as margin_history
from orchestrator.defs.jobs.margin_update import raw_tushare_margin_update_job
from orchestrator.defs.partitions import cn_a_margin_trade_days
from orchestrator.defs.paths import (
    raw_margin_path,
    raw_margin_staging_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.sensors.margin_trade_day_sensor import (
    evaluate_margin_partition_registration,
    margin_trade_day_sensor,
)
from orchestrator.defs.sensors.raw_tushare_margin_update_job_sensor import (
    evaluate_margin_update,
    raw_tushare_margin_update_job_sensor,
)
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
FIELDS = (
    "trade_date",
    "exchange_id",
    "rzye",
    "rzmre",
    "rzche",
    "rqye",
    "rqmcl",
    "rzrqye",
    "rqyl",
)
CHECKS = {
    "raw_tushare_margin_source_contract_check",
    "raw_tushare_margin_partition_coverage_check",
}
HISTORY_DAYS = ("2023-02-10", "2023-02-13")
# Source: the single Tushare margin range response from 2023-02-10 through 2023-02-13.
RANGE_RECORDS = (
    (
        "20230213",
        "SZSE",
        701789561356,
        41012867783,
        37673400176,
        35982045844,
        160270108,
        737771607200,
        3125716248,
    ),
    (
        "20230213",
        "SSE",
        775115514066,
        34203591703,
        31334748681,
        60336878016,
        493899094,
        835452392082,
        6521528525,
    ),
    ("20230213", "BSE", 3651184, 3723085, 69395, 0, 0, 3651184, 0),
    (
        "20230210",
        "SZSE",
        698455516595,
        33934845865,
        32876092727,
        33802493980,
        142652931,
        732258010575,
        2974790939,
    ),
    (
        "20230210",
        "SSE",
        772176553297,
        28454742865,
        30396371144,
        55593188787,
        260768168,
        827769742084,
        6038188008,
    ),
)
# Exact native HTTP values captured with the shared downloader on 2026-11-30.
RECORDS = (
    (
        "20261127",
        "BSE",
        7139911244,
        692280392,
        538998479,
        262969,
        15800,
        7140174213,
        21800,
    ),
    (
        "20261127",
        "SSE",
        1106187770027,
        100065891407,
        94920427876,
        18698655372,
        74349044,
        1124886425399,
        3278628260,
    ),
    (
        "20261127",
        "SZSE",
        1000924218485,
        83143193069,
        79709072759,
        10784729648,
        39841352,
        1011708948133,
        1357243260,
    ),
)


def _now(hour, minute, day=30):
    return datetime(2026, 11, day, hour, minute, tzinfo=ZoneInfo("Asia/Shanghai"))


def _cursor_reason(result):
    return load_sensor_cursor(result.cursor)["details"]["reason_code"]


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    monkeypatch.setattr(tushare_api_io, "connect_configured_duckdb", duckdb.connect)
    resources = {"duckdb": duckdb, "lake_root": LakeRootResource(root_path=str(root))}
    date_path = silver_trade_calendar_path(root)
    date_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """
                SELECT * FROM (VALUES
                    ('SSE', DATE '2013-03-21', true, DATE '2013-03-20'),
                    ('SSE', DATE '2013-03-22', true, DATE '2013-03-21'),
                    ('SSE', DATE '2023-02-09', true, DATE '2023-02-08'),
                    ('SSE', DATE '2023-02-10', true, DATE '2023-02-09'),
                    ('SSE', DATE '2023-02-11', false, DATE '2023-02-10'),
                    ('SSE', DATE '2023-02-12', false, DATE '2023-02-10'),
                    ('SSE', DATE '2023-02-13', true, DATE '2023-02-10'),
                    ('SSE', DATE '2026-11-26', true, DATE '2026-11-25'),
                    ('SSE', DATE '2026-11-27', true, DATE '2026-11-26'),
                    ('SSE', DATE '2026-11-28', false, DATE '2026-11-27'),
                    ('SSE', DATE '2026-11-29', false, DATE '2026-11-27'),
                    ('SSE', DATE '2026-11-30', true, DATE '2026-11-27'),
                    ('SSE', DATE '2026-12-01', true, DATE '2026-11-30'),
                    ('SZSE', DATE '2026-11-30', true, DATE '2026-11-27')
                ) AS dates(exchange, trade_date, is_open, pretrade_date)
                """,
                date_path,
            )
        )
    defs = dg.Definitions(
        assets=[raw_tushare_margin],
        asset_checks=[
            raw_tushare_margin_source_contract_check,
            raw_tushare_margin_partition_coverage_check,
        ],
        jobs=[raw_tushare_margin_update_job],
        sensors=[margin_trade_day_sensor, raw_tushare_margin_update_job_sensor],
        resources=resources,
    )
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    with dg.DagsterInstance.local_temp(
        str(instance_dir),
        overrides={"telemetry": {"enabled": False}},
    ) as instance:
        yield (
            root,
            resources,
            defs.resolve_job_def("raw_tushare_margin_update_job"),
            instance,
        )


@pytest.fixture
def source(monkeypatch):
    calls = []
    config = ConfigurationSnapshot("isolated", "http://127.0.0.1:1")
    monkeypatch.setattr(
        ConfigurationLoader,
        "load_configuration",
        staticmethod(lambda: config),
    )

    def install(rows=RECORDS, *, fields=FIELDS, clock=None, fail_first_after=None):
        clock = clock or FakeClock()

        def respond(request, attempt):
            if attempt == 1 and fail_first_after is not None:
                clock.sleep(fail_first_after)
                return AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
            # Transport alone is replaced. The real downloader uses both production registries.
            return SourcePage(
                fields,
                tuple(
                    SourceRecord(
                        fields,
                        (
                            *row[:2],
                            *(
                                Decimal(value) if value is not None else None
                                for value in row[2:]
                            ),
                        ),
                        request.position.request_input_index,
                    )
                    for row in rows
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

        monkeypatch.setattr(TushareDownloader, "load", staticmethod(downloader))
        return calls

    return install


def _rows_for_date(day, exchanges):
    values_by_exchange = {row[1]: row[2:] for row in RECORDS}
    return tuple(
        (day.replace("-", ""), exchange, *values_by_exchange[exchange])
        for exchange in exchanges
    )


def _run_range(isolated, days, *, targets=None, resume=None, raise_on_error=True):
    _, resources, _, instance = isolated
    config = {
        "start_date": days[0],
        "end_date": days[-1],
        "target_dates": list(days if targets is None else targets),
        "resume_run_id": resume,
    }
    return margin_history.raw_tushare_margin_history_backfill_job.execute_in_process(
        instance=instance,
        resources=resources,
        run_config={"ops": {"margin_history_backfill_op": {"config": config}}},
        raise_on_error=raise_on_error,
    )


def _assert_history_events(isolated, result, days):
    root, resources, _, instance = isolated
    assert result.success
    assert [
        event.partition for event in result.get_asset_materialization_events()
    ] == list(days)
    evaluations = result.get_asset_check_evaluations()
    assert len(evaluations) == 2 * len(days)
    for day in days:
        materialization = margin_raw.margin_materialization(instance, day)
        assert materialization.run_id == result.run_id
        with resources["duckdb"].connect() as con:
            path = raw_margin_path(root, day)
            schema = con.execute(
                "DESCRIBE SELECT * FROM read_parquet(?, hive_partitioning=false)",
                [str(path)],
            ).fetchall()
            actual = con.execute(
                "SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY exchange_id",
                [str(path)],
            ).fetchall()
        assert [row[0] for row in schema] == list(FIELDS)
        assert [row[1] for row in schema] == ["VARCHAR", "VARCHAR", *(["DOUBLE"] * 7)]
        assert actual == sorted(
            row for row in RANGE_RECORDS if row[0] == day.replace("-", "")
        )
        assert (
            "goldenshare/source_request_count"
            not in materialization.asset_materialization.metadata
        )
        assert {
            check.check_name for check in evaluations if check.partition == day
        } == CHECKS
        for check in (item for item in evaluations if item.partition == day):
            assert check.passed and check.blocking
            assert (
                check.target_materialization_data.storage_id
                == materialization.storage_id
            )
            assert check.target_materialization_data.run_id == result.run_id
    job = margin_history.raw_tushare_margin_history_backfill_job
    assert job.tags["dagster/priority"] == "-1"
    asset = dg.AssetKey("raw_tushare_margin")
    assert set(instance.event_log_storage.get_materialized_partitions(asset)) == set(
        days
    )
    check_keys = [
        (dg.AssetCheckKey(asset, name), cn_a_margin_trade_days) for name in CHECKS
    ]
    with partition_loading_context(dynamic_partitions_store=instance):
        states = instance.event_log_storage.get_asset_check_state(check_keys)
    assert set(states) == {key for key, _ in check_keys}
    for state in states.values():
        succeeded = state.subsets[AssetCheckExecutionResolvedStatus.SUCCEEDED].value
        assert set(succeeded.get_partition_keys()) == set(days)


def test_history_range_uses_one_shared_request_and_preserves_daily_checks(
    isolated, source
):
    _, _, _, instance = isolated
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    calls = source(RANGE_RECORDS)
    result = _run_range(isolated, HISTORY_DAYS)
    _assert_history_events(isolated, result, HISTORY_DAYS)
    (request,) = calls
    assert dict(request.params) == {"start_date": "20230210", "end_date": "20230213"}
    assert request.fields == FIELDS
    repeated = _run_range(isolated, HISTORY_DAYS)
    assert repeated.success and len(calls) == 1
    assert not repeated.get_asset_materialization_events()
    assert not repeated.get_asset_check_evaluations()


def test_history_range_keeps_an_already_accepted_interior_date(isolated, source):
    root, _, daily_job, instance = isolated
    days = ("2023-02-09", *HISTORY_DAYS)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(days))
    source(tuple(row for row in RANGE_RECORDS if row[0] == "20230210"))
    first = daily_job.execute_in_process(partition_key="2023-02-10", instance=instance)
    assert first.success
    original = raw_margin_path(root, "2023-02-10").read_bytes()
    calls = source((*_rows_for_date("2023-02-09", ("SSE", "SZSE")), *RANGE_RECORDS))
    second = _run_range(isolated, days, targets=("2023-02-09", "2023-02-13"))
    assert second.success and len(calls) == 2
    assert dict(calls[-1].params) == {"start_date": "20230209", "end_date": "20230213"}
    assert [event.partition for event in second.get_asset_materialization_events()] == [
        "2023-02-09",
        "2023-02-13",
    ]
    assert raw_margin_path(root, "2023-02-10").read_bytes() == original
    assert (
        margin_raw.margin_materialization(instance, "2023-02-10").run_id == first.run_id
    )


@pytest.mark.parametrize(
    ("rows", "fields"),
    (
        (RANGE_RECORDS[:3], FIELDS),
        (RANGE_RECORDS[1:], FIELDS),
        ((*RANGE_RECORDS, RANGE_RECORDS[0]), FIELDS),
        ((*RANGE_RECORDS, ("20230211", *RANGE_RECORDS[-1][1:])), FIELDS),
        ((*RANGE_RECORDS, ("20230214", *RANGE_RECORDS[-1][1:])), FIELDS),
        (tuple(row[:-1] for row in RANGE_RECORDS), FIELDS[:-1]),
        ((RANGE_RECORDS[0],) * 4000, FIELDS),
    ),
    ids=(
        "missing-day",
        "missing-market",
        "duplicate",
        "closed-day",
        "outside-range",
        "missing-field",
        "truncated",
    ),
)
def test_bad_range_does_not_publish_any_day(isolated, source, rows, fields):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    calls = source(rows, fields=fields)
    result = _run_range(isolated, HISTORY_DAYS, raise_on_error=False)
    assert not result.success and len(calls) == 1
    assert not result.get_asset_materialization_events()
    assert all(not raw_margin_path(root, day).exists() for day in HISTORY_DAYS)


def test_range_requires_open_registered_targets_inside_history(isolated, source):
    _, _, _, instance = isolated
    calls = source(RANGE_RECORDS)
    assert not _run_range(isolated, HISTORY_DAYS, raise_on_error=False).success
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    assert not _run_range(
        isolated, HISTORY_DAYS, targets=HISTORY_DAYS[:1], raise_on_error=False
    ).success
    assert not _run_range(isolated, (DAY,), raise_on_error=False).success
    assert not _run_range(
        isolated, ("2023-02-11", "2023-02-13"), raise_on_error=False
    ).success
    assert not calls


def test_range_fills_a_registered_partition_from_a_canceled_daily_run(isolated, source):
    _, _, daily_job, instance = isolated
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    old_run = instance.create_run_for_job(
        daily_job, tags={PARTITION_NAME_TAG: HISTORY_DAYS[0]}
    )
    instance.report_run_canceled(old_run)
    assert instance.get_run_by_id(old_run.run_id).status == dg.DagsterRunStatus.CANCELED
    calls = source(RANGE_RECORDS)
    result = _run_range(isolated, HISTORY_DAYS)
    _assert_history_events(isolated, result, HISTORY_DAYS)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "boundary",
    ("before_candidate", "before_replace", "after_replace", "after_first_check"),
)
def test_range_resumes_missing_files_and_checks_without_duplicate_events(
    isolated, source, monkeypatch, boundary
):
    root, _, _, instance = isolated
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    calls = source(RANGE_RECORDS)
    last_path = raw_margin_path(root, HISTORY_DAYS[1])
    with monkeypatch.context() as patch:
        if boundary == "before_candidate":
            original = margin_raw.write_verified_tushare_raw_candidate

            def before_candidate(**kwargs):
                if kwargs["target_path"].parent.name == last_path.parent.name:
                    raise InterruptedError("before last candidate")
                return original(**kwargs)

            patch.setattr(
                margin_raw, "write_verified_tushare_raw_candidate", before_candidate
            )
        elif boundary == "before_replace":
            original = margin_raw.os.replace

            def before_replace(src, dst):
                if dst == last_path:
                    raise InterruptedError("before last promotion")
                return original(src, dst)

            patch.setattr(margin_raw.os, "replace", before_replace)
        elif boundary == "after_replace":
            original = margin_raw._verify_file

            def after_replace(duckdb, path, day, evidence, connection=None):
                if path == last_path:
                    raise InterruptedError("after last promotion")
                return original(duckdb, path, day, evidence, connection)

            patch.setattr(margin_raw, "_verify_file", after_replace)
        else:
            original = margin_history.margin_check_result

            def after_first_check(path, day, audit, evidence, *, coverage):
                if day == HISTORY_DAYS[0] and coverage:
                    raise InterruptedError(
                        "after first check and before coverage check"
                    )
                return original(path, day, audit, evidence, coverage=coverage)

            patch.setattr(margin_history, "margin_check_result", after_first_check)
        failed = _run_range(isolated, HISTORY_DAYS, raise_on_error=False)
    assert not failed.success
    assert len(calls) == 1
    saved = margin_raw.margin_materialization(instance, HISTORY_DAYS[0])
    assert saved.run_id == failed.run_id
    resumed = _run_range(isolated, HISTORY_DAYS, resume=failed.run_id)
    expected_requests = 2 if boundary == "before_candidate" else 1
    assert resumed.success and len(calls) == expected_requests
    assert (
        margin_raw.margin_materialization(instance, HISTORY_DAYS[0]).storage_id
        == saved.storage_id
    )
    evaluations = resumed.get_asset_check_evaluations()
    assert len(evaluations) == (3 if boundary == "after_first_check" else 4)
    assert {(row.partition, row.check_name) for row in evaluations} | {
        (row.partition, row.check_name) for row in failed.get_asset_check_evaluations()
    } == {(day, name) for day in HISTORY_DAYS for name in CHECKS}
    for evaluation in evaluations:
        record = margin_raw.margin_materialization(instance, evaluation.partition)
        assert evaluation.target_materialization_data.storage_id == record.storage_id
        assert evaluation.target_materialization_data.run_id == record.run_id
    again = _run_range(isolated, HISTORY_DAYS)
    assert again.success and len(calls) == expected_requests
    assert not again.get_asset_materialization_events()


def test_range_leaves_an_unidentified_file_untouched(isolated, source):
    root, _, _, instance = isolated
    calls = source(RANGE_RECORDS)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", list(HISTORY_DAYS))
    target = raw_margin_path(root, HISTORY_DAYS[-1])
    target.parent.mkdir(parents=True)
    target.write_bytes(b"unknown history file")
    result = _run_range(isolated, HISTORY_DAYS, raise_on_error=False)
    assert (
        not result.success
        and not calls
        and not result.get_asset_materialization_events()
    )
    assert target.read_bytes() == b"unknown history file"
    assert not raw_margin_path(root, HISTORY_DAYS[0]).exists()


@pytest.mark.parametrize(
    ("day", "exchanges"),
    (
        ("2013-01-04", ("SSE", "SZSE")),
        ("2023-02-10", ("SSE", "SZSE")),
        ("2023-02-13", ("BSE", "SSE", "SZSE")),
    ),
)
def test_historical_job_enforces_the_exchanges_active_on_the_date(
    isolated, source, day, exchanges
):
    # Coverage agrees with the verified Tushare responses and the BSE launch date.
    root, resources, job, instance = isolated
    rows = _rows_for_date(day, exchanges)
    calls = source(rows)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [day])
    result = job.execute_in_process(partition_key=day, instance=instance)
    assert result.success
    (request,) = calls
    assert dict(request.params) == {"trade_date": day.replace("-", "")}
    assert request.fields == FIELDS

    (event,) = result.get_asset_materialization_events()
    assert event.partition == day
    assert event.materialization.metadata["goldenshare/exchanges"].value == list(
        exchanges
    )
    checks = result.get_asset_check_evaluations()
    assert {check.check_name for check in checks} == CHECKS
    assert all(check.passed and check.partition == day for check in checks)

    with resources["duckdb"].connect() as connection:
        path = raw_margin_path(root, day)
        relation = read_parquet(path, hive_partitioning=False)
        cursor = connection.execute(f"SELECT * FROM {relation} ORDER BY exchange_id")
        assert tuple(column[0] for column in cursor.description) == FIELDS
        assert tuple(cursor.fetchall()) == rows


@pytest.mark.parametrize(
    ("day", "row_day", "exchanges"),
    (
        ("2013-01-04", "2013-01-04", ("SSE",)),
        ("2013-01-04", "2013-01-04", ("SSE", "SSE", "SZSE")),
        ("2013-01-04", "2013-01-07", ("SSE", "SZSE")),
        ("2023-02-10", "2023-02-10", ("BSE", "SSE", "SZSE")),
        ("2023-02-13", "2023-02-13", ("SSE", "SZSE")),
    ),
)
def test_incorrect_historical_coverage_stops_publication(
    isolated, source, day, row_day, exchanges
):
    root, _, job, instance = isolated
    calls = source(_rows_for_date(row_day, exchanges))
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [day])
    outcome = job.execute_in_process(
        partition_key=day, instance=instance, raise_on_error=False
    )
    assert not outcome.success and not outcome.get_asset_materialization_events()
    assert not raw_margin_path(root, day).exists()
    assert len(calls) == 1


def test_historical_registration_leaves_the_daily_target_unchanged(isolated, source):
    _, resources, job, instance = isolated
    partitions = "cn_a_margin_trade_days"
    next_day = "2026-11-30"
    calls = source()
    instance.add_dynamic_partitions(partitions, [DAY])
    assert job.execute_in_process(partition_key=DAY, instance=instance).success
    instance.add_dynamic_partitions(partitions, ["2013-01-04"])
    now = datetime(2026, 12, 1, 8, 30, tzinfo=ZoneInfo("Asia/Shanghai"))

    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        (entry,) = evaluate_margin_partition_registration(
            context, now
        ).dynamic_partitions_requests
        assert entry.partitions_def_name == partitions and entry.partition_keys == [
            next_day
        ]
        result = evaluate_margin_update(context, now)
        assert _cursor_reason(result) == "missing_partition"
        assert load_sensor_cursor(result.cursor)["target_date"] == next_day
        assert len(calls) == 1

        instance.add_dynamic_partitions(partitions, [next_day])
        source(_rows_for_date(next_day, ("BSE", "SSE", "SZSE")))
        (request,) = evaluate_margin_update(context, now).run_requests
        assert request.partition_key == next_day
        assert [dict(call.params)["trade_date"] for call in calls] == [
            "20261127",
            "20261130",
        ]


def test_previous_open_day_sensor_and_no_repeat_delivery(isolated, source):
    root, resources, job, instance = isolated
    calls = source()
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(8, 29)))
            == "outside_window"
        )
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(9, 31)))
            == "outside_window"
        )
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(8, 30, 29)))
            == "no_open_day"
        )
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(8, 30)))
            == "missing_partition"
        )
        assert not calls
        registration = evaluate_margin_partition_registration(context, _now(8, 30))
        (entry,) = registration.dynamic_partitions_requests
        assert not registration.run_requests
        assert (entry.partitions_def_name, entry.partition_keys) == (
            "cn_a_margin_trade_days",
            [DAY],
        )
        instance.add_dynamic_partitions(entry.partitions_def_name, entry.partition_keys)
        update = evaluate_margin_update(context, _now(8, 30))
        assert not update.dynamic_partitions_requests
        (request,) = update.run_requests
        assert request.partition_key == DAY
        assert request.run_key == build_asset_update_run_key(
            subject="raw_tushare_margin", unit_id=DAY
        )
        assert len(calls) == 1
        assert calls[0].fields == FIELDS
        assert dict(calls[0].params) == {"trade_date": "20261127"}

        result = job.execute_in_process(partition_key=DAY, instance=instance)
        assert result.success
        assert {
            key.to_user_string() for key in job.asset_layer.executable_asset_keys
        } == {"raw_tushare_margin"}
        assert {
            evaluation.check_name for evaluation in result.get_asset_check_evaluations()
        } == CHECKS
        assert all(
            evaluation.passed for evaluation in result.get_asset_check_evaluations()
        )
        (event,) = result.get_asset_materialization_events()
        assert event.partition == DAY
        assert event.materialization.metadata["goldenshare/source_row_count"].value == 3
        file = raw_margin_path(root, DAY)
        with resources["duckdb"].connect() as connection:
            relation = read_parquet(file, hive_partitioning=False)
            cursor = connection.execute(
                f"SELECT * FROM {relation} ORDER BY exchange_id"
            )
            assert tuple(column[0] for column in cursor.description) == FIELDS
            assert tuple(cursor.fetchall()) == RECORDS
            assert tuple(str(column[1]) for column in cursor.description) == (
                "VARCHAR",
                "VARCHAR",
                *("DOUBLE",) * 7,
            )
        assert _cursor_reason(evaluate_margin_update(context, _now(8, 35))) == "ready"
        timestamp = file.stat().st_mtime_ns
        assert job.execute_in_process(partition_key=DAY, instance=instance).success
        assert file.stat().st_mtime_ns == timestamp
        assert len(calls) == 2

        file.write_bytes(b"unexpected")
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(8, 40)))
            == "delivery_requires_review"
        )
        assert len(calls) == 2


@pytest.mark.parametrize(
    ("rows", "fields"),
    [
        (RECORDS[1:], FIELDS),
        (RECORDS[:2], FIELDS),
        ((), FIELDS),
        (RECORDS + RECORDS[:1], FIELDS),
        ((("20261126", *RECORDS[0][1:]), *RECORDS[1:]), FIELDS),
        (tuple(row[:-1] for row in RECORDS), FIELDS[:-1]),
        (tuple((*row[:4], *row[5:]) for row in RECORDS), (*FIELDS[:4], *FIELDS[5:])),
    ],
    ids=[
        "missing-bse",
        "missing-szse",
        "empty",
        "duplicate",
        "wrong-day",
        "missing-rqyl",
        "missing-rzche",
    ],
)
def test_bad_source_waits_and_cannot_publish(isolated, source, rows, fields):
    root, resources, job, instance = isolated
    source(rows, fields=fields)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        tick = evaluate_margin_update(context, _now(8, 30))
        assert _cursor_reason(tick) == "source_not_ready"
        assert not tick.run_requests

    result = job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert not result.success
    assert not raw_margin_path(root, DAY).exists()
    assert not result.get_asset_materialization_events()


def test_null_and_fractional_source_values_are_preserved(isolated, source):
    root, resources, job, instance = isolated
    modified = (*RECORDS[:2], (*RECORDS[2][:7], Decimal("1011708948133.25"), None))
    source(modified)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    assert job.execute_in_process(partition_key=DAY, instance=instance).success
    with resources["duckdb"].connect() as connection:
        relation = read_parquet(raw_margin_path(root, DAY), hive_partitioning=False)
        assert connection.execute(
            f"SELECT rzrqye, rqyl FROM {relation} WHERE exchange_id = 'SZSE'"
        ).fetchone() == (1011708948133.25, None)


def test_download_cancellation_sends_no_request(source):
    calls = source()
    with pytest.raises(DownloadCancelled):
        margin_raw.download_margin_day(
            DAY, control=DownloadControl(is_cancelled=lambda: True)
        )
    assert not calls


@pytest.mark.parametrize(("elapsed", "sends"), [(3, 2), (16, 1)])
def test_sensor_retries_only_within_probe_budget(
    isolated, source, monkeypatch, elapsed, sends
):
    _, resources, _, instance = isolated
    prefix = "orchestrator.defs.sensors.raw_tushare_margin_update_job_sensor."
    clock = FakeClock()
    monkeypatch.setattr(prefix + "monotonic", clock.monotonic)
    monkeypatch.setattr(prefix + "default_sensor_grpc_timeout", lambda: 60)
    calls = source(clock=clock, fail_first_after=elapsed)
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        result = evaluate_margin_update(context, _now(8, 30))
    assert len(calls) == sends
    assert bool(result.run_requests) == (sends == 2)


def test_sensor_waits_for_pending_market_then_delegates_to_job(isolated, source):
    _, resources, job, instance = isolated
    calls = source(RECORDS[1:])
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    with dg.build_sensor_context(instance=instance, resources=resources) as context:
        incomplete = evaluate_margin_update(context, _now(8, 30))
        assert _cursor_reason(incomplete) == "source_not_ready"
        assert "BSE" in incomplete.skip_reason.skip_message
        source()
        assert evaluate_margin_update(context, _now(8, 35)).run_requests
        assert len(calls) == 2
        instance.create_run_for_job(job, tags={PARTITION_NAME_TAG: DAY})
        assert (
            _cursor_reason(evaluate_margin_update(context, _now(8, 40)))
            == "run_in_progress"
        )
        assert len(calls) == 2


@pytest.mark.parametrize(
    ("projection", "where_clause", "schema_passes"),
    [
        ("* EXCLUDE (rqyl)", "", False),
        ("* REPLACE (CAST(rqyl AS BIGINT) AS rqyl)", "", False),
        ("*", "WHERE exchange_id <> 'BSE'", True),
        ("* REPLACE ('20261126' AS trade_date)", "", True),
    ],
    ids=["missing-column", "wrong-physical-type", "missing-market", "wrong-date"],
)
def test_physical_checks_reject_bad_delivery(
    isolated,
    source,
    projection,
    where_clause,
    schema_passes,
):
    root, resources, job, instance = isolated
    calls = source()
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    assert job.execute_in_process(partition_key=DAY, instance=instance).success
    target = raw_margin_path(root, DAY)
    original = root.parent / "original.parquet"
    target.rename(original)
    with resources["duckdb"].connect() as connection:
        relation = read_parquet(original, hive_partitioning=False)
        connection.execute(
            copy_query_to_parquet(
                f"SELECT {projection} FROM {relation} {where_clause}", target
            )
        )

    checks_job = job.get_subset(
        asset_check_selection={
            dg.AssetCheckKey(dg.AssetKey("raw_tushare_margin"), name) for name in CHECKS
        },
    )
    result = checks_job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert {
        evaluation.check_name: evaluation.passed
        for evaluation in result.get_asset_check_evaluations()
    } == {
        "raw_tushare_margin_source_contract_check": schema_passes,
        "raw_tushare_margin_partition_coverage_check": False,
    }
    assert len(calls) == 1


def test_full_staging_device_does_not_start_source_download(
    isolated, source, monkeypatch
):
    root, _, job, instance = isolated
    calls = source()
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    statvfs = margin_raw.os.statvfs
    monkeypatch.setattr(
        margin_raw.os,
        "statvfs",
        lambda path: (
            SimpleNamespace(f_bavail=0) if path == root.parent else statvfs(path)
        ),
    )
    result = job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert not result.success
    assert not raw_margin_path(root, DAY).exists()
    assert not calls


@pytest.mark.parametrize(
    "interruption", ["before_candidate", "before_replace", "after_replace"]
)
def test_retry_recovers_one_day_at_the_interrupted_boundary(
    isolated, source, monkeypatch, interruption
):
    root, _, job, instance = isolated
    calls = source()
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    target = raw_margin_path(root, DAY)
    if interruption == "before_candidate":

        def stop(*args, **kwargs):
            raise InterruptedError("before candidate")

        name = "write_verified_tushare_raw_candidate"
    elif interruption == "before_replace":
        original_replace = margin_raw.os.replace

        def stop(src, dst):
            if dst == target:
                raise InterruptedError("before Raw replace")
            return original_replace(src, dst)

        name = None
    else:
        original_verify = margin_raw._verify_file

        def stop(duckdb, path, day, evidence, connection=None):
            if path == target:
                raise InterruptedError("after Raw replace")
            return original_verify(duckdb, path, day, evidence, connection)

        name = "_verify_file"

    with monkeypatch.context() as patch:
        patch.setattr(margin_raw if name else margin_raw.os, name or "replace", stop)
        failed = job.execute_in_process(
            partition_key=DAY, instance=instance, raise_on_error=False
        )
    assert not failed.success
    assert not failed.get_asset_materialization_events()
    assert target.exists() == (interruption == "after_replace")
    candidate = raw_margin_staging_path(
        root.parent / "data_lake_staging", failed.run_id, DAY
    )
    assert candidate.exists() == (interruption == "before_replace")
    assert candidate.with_name("checkpoint.json").exists() == (
        interruption != "before_candidate"
    )

    resumed = job.execute_in_process(
        partition_key=DAY,
        instance=instance,
        tags={PARENT_RUN_ID_TAG: failed.run_id},
    )
    assert resumed.success
    assert target.is_file()
    assert len(resumed.get_asset_check_evaluations()) == 2
    assert len(calls) == (2 if interruption == "before_candidate" else 1)


def test_unidentified_raw_file_is_not_overwritten(isolated, source):
    root, _, job, instance = isolated
    calls = source()
    instance.add_dynamic_partitions("cn_a_margin_trade_days", [DAY])
    target = raw_margin_path(root, DAY)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"unknown")
    result = job.execute_in_process(
        partition_key=DAY, instance=instance, raise_on_error=False
    )
    assert not result.success
    assert not result.get_asset_materialization_events()
    assert target.read_bytes() == b"unknown"
    assert not calls
