"""ETF share-size sensor boundaries from the Raw LLD, using isolated Dagster storage."""

import sys
from contextlib import contextmanager
from datetime import datetime
from math import ceil
from os import utime
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import dagster as dg
import pytest
from dagster._core.definitions.job_base import InMemoryJob
from dagster._core.execution.api import execute_run
from dagster._core.execution.plan.resume_retry import ReexecutionStrategy
from dagster._core.remote_origin import InProcessCodeLocationOrigin
from dagster._core.storage.dagster_run import DagsterRun
from dagster._core.storage.tags import PARTITION_NAME_TAG, PARTITION_SET_TAG
from dagster._core.types.loadable_target_origin import LoadableTargetOrigin
from dagster._core.workspace.context import WorkspaceProcessContext
from dagster._core.workspace.load_target import InProcessWorkspaceLoadTarget
from sqlalchemy import event
from sqlalchemy.engine import Engine

from orchestrator.definitions import defs
from orchestrator.defs.assets.etf_share_size import raw_tushare_etf_share_size
from orchestrator.defs.checks.etf_share_size_checks import etf_share_size_raw_checks
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.jobs.etf_share_size_update import (
    raw_tushare_etf_share_size_update_job,
)
from orchestrator.defs.paths import raw_etf_share_size_path, silver_trade_calendar_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.sensors.etf_share_size_trade_day_sensor import (
    evaluate_etf_share_size_partition_registration,
)
from orchestrator.defs.sensors.raw_tushare_etf_share_size_update_job_sensor import (
    evaluate_etf_share_size_update,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.tushare_download import TushareDownloader
from tests.test_etf_share_size_raw import (
    ASSET,
    JOB,
    PARTITIONS,
    IsolatedDuckDB,
    assert_checks,
    row,
    run_day,
)
from tests.test_etf_share_size_raw import (
    install_source as install_source,  # noqa: PLC0414
)

OPEN_DAYS = tuple(
    f"2026-12-{day:02d}" for day in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14, 15, 16)
)
DEF_REGISTRATION = "etf_share_size_trade_day_sensor"
DEF_UPDATE = "raw_tushare_etf_share_size_update_job_sensor"


@pytest.fixture(autouse=True)
def forbid_real_source(monkeypatch):
    def unexpected():
        pytest.fail(
            "sensor loaded the source downloader outside the isolated transport"
        )

    monkeypatch.setattr(TushareDownloader, "load", staticmethod(unexpected))


@pytest.fixture
def market(tmp_path):
    lake = tmp_path / "lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    silver_trade_calendar_path(lake).parent.mkdir(parents=True)
    database = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    instance_path = tmp_path / "instance"
    instance_path.mkdir()
    (instance_path / "dagster.yaml").write_text("telemetry:\n  enabled: false\n")
    definitions = isolated_definitions(lake, database)
    with dg.DagsterInstance.local_temp(str(instance_path)) as instance:
        fixture = (lake, database, definitions.resolve_job_def(JOB), instance)
        write_calendar(fixture, OPEN_DAYS)
        yield fixture


def isolated_definitions(lake, database):
    return dg.Definitions(
        assets=[raw_tushare_etf_share_size, dg.AssetSpec("silver_trade_calendar")],
        jobs=[raw_tushare_etf_share_size_update_job],
        asset_checks=[etf_share_size_raw_checks],
        resources={
            "lake_root": LakeRootResource(root_path=str(lake)),
            "duckdb": database,
        },
        executor=dg.in_process_executor,
    )


def write_calendar(market, days):
    lake, database, _, _ = market
    calendar = silver_trade_calendar_path(lake)
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """
                SELECT 'SSE' AS exchange, day AS trade_date, true AS is_open
                FROM unnest(?::DATE[]) AS dates(day)
                UNION ALL VALUES ('SSE', DATE '2026-11-30', true),
                    ('SSE', DATE '2026-12-05', false), ('SZSE', DATE '2026-12-05', true)
                """,
                calendar,
            ),
            [list(days)],
        )


def evaluate(market, evaluator, stamp, *, cursor=None):
    lake, database, _, instance = market
    with dg.build_sensor_context(
        instance=instance,
        cursor=cursor,
        resources={
            "lake_root": LakeRootResource(root_path=str(lake)),
            "duckdb": database,
        },
    ) as context:
        return evaluator(
            context, datetime.fromisoformat(stamp).replace(tzinfo=CN_A_SENSOR_TIMEZONE)
        )


def diagnostics(result, reason, day=None):
    cursor = load_sensor_cursor(result.cursor)
    assert cursor["details"]["reason_code"] == reason
    assert cursor["target_date"] == day
    assert cursor["details"]["summary"] and cursor["details"]["next_action"]
    assert len(cursor["sample_keys"]) <= 2
    assert not result.run_requests or len(result.run_requests) == 1
    return cursor


def remember_run(instance, day, status, job=JOB):
    run = DagsterRun(
        job_name=job,
        status=status,
        tags={PARTITION_NAME_TAG: day, PARTITION_SET_TAG: f"{job}_partition_set"},
    )
    instance.add_run(run)
    return run


def test_registration_selects_distinct_earliest_days_even_outside_update_window(market):
    *_, instance = market
    write_calendar(market, (*OPEN_DAYS, OPEN_DAYS[0]))
    instance.add_dynamic_partitions(PARTITIONS, [OPEN_DAYS[1]])
    with patch.object(
        instance, "get_dynamic_partitions", wraps=instance.get_dynamic_partitions
    ) as read:
        result = evaluate(
            market, evaluate_etf_share_size_partition_registration, "2026-12-16T16:00"
        )
    read.assert_called_once_with(PARTITIONS)
    cursor = diagnostics(result, "register_partitions", OPEN_DAYS[0])
    (request,) = result.dynamic_partitions_requests
    assert request.partitions_def_name == PARTITIONS
    assert list(request.partition_keys) == [OPEN_DAYS[0], OPEN_DAYS[2]]
    assert cursor["selected_count"] == 2 and not result.run_requests
    assert instance.get_dynamic_partitions(PARTITIONS) == [OPEN_DAYS[1]]


def test_registration_respects_1600_and_sse_calendar(market):
    *_, instance = market
    instance.add_dynamic_partitions(PARTITIONS, OPEN_DAYS[:3])
    evaluator = evaluate_etf_share_size_partition_registration
    diagnostics(evaluate(market, evaluator, "2026-12-04T15:59"), "already_registered")
    result = evaluate(market, evaluator, "2026-12-04T16:00")
    assert list(result.dynamic_partitions_requests[0].partition_keys) == ["2026-12-04"]
    instance.add_dynamic_partitions(PARTITIONS, ["2026-12-04"])
    diagnostics(evaluate(market, evaluator, "2026-12-05T16:00"), "already_registered")


def test_update_friday_is_first_eligible_saturday_at_0835(market):
    *_, instance = market
    write_calendar(market, ["2026-12-04", "2026-12-07"])
    instance.add_dynamic_partitions(PARTITIONS, ["2026-12-04", "2026-12-07"])
    evaluator = evaluate_etf_share_size_update
    diagnostics(evaluate(market, evaluator, "2026-12-05T08:34"), "no_target")
    result = evaluate(market, evaluator, "2026-12-05T08:35")
    diagnostics(result, "request_run", "2026-12-04")
    (request,) = result.run_requests
    assert request.partition_key == "2026-12-04"
    assert request.run_key == "raw_tushare_etf_share_size:2026-12-04"
    assert not request.run_config and not result.dynamic_partitions_requests
    repeated = evaluate(market, evaluator, "2026-12-05T08:36", cursor=result.cursor)
    assert repeated.run_requests[0].run_key == request.run_key
    before_gate = evaluate(market, evaluator, "2026-12-08T08:34")
    assert (
        diagnostics(before_gate, "request_run", "2026-12-04")["details"]["frontier"][
            "date_count"
        ]
        == 1
    )


def test_update_limits_window_and_waits_for_earliest_registration(market):
    *_, instance = market
    instance.add_dynamic_partitions(PARTITIONS, OPEN_DAYS[3:])
    with patch.object(instance, "get_runs", wraps=instance.get_runs) as runs:
        result = evaluate(market, evaluate_etf_share_size_update, "2026-12-17T08:35")
    cursor = diagnostics(result, "missing_partition", OPEN_DAYS[2])
    assert cursor["details"]["frontier"]["date_count"] == 10
    assert cursor["blocked_count"] == 1 and not result.run_requests
    runs.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        dg.DagsterRunStatus.FAILURE,
        dg.DagsterRunStatus.SUCCESS,
        dg.DagsterRunStatus.CANCELED,
    ],
)
def test_existing_terminal_run_needs_review_and_blocks_later_days(market, status):
    *_, instance = market
    instance.add_dynamic_partitions(PARTITIONS, OPEN_DAYS[:2])
    run = remember_run(instance, OPEN_DAYS[0], status)
    with patch.object(instance, "get_runs", wraps=instance.get_runs) as reads:
        result = evaluate(market, evaluate_etf_share_size_update, "2026-12-03T08:35")
    cursor = diagnostics(result, "delivery_requires_review", OPEN_DAYS[0])
    assert cursor["details"]["evidence"] == {
        "run_id": run.run_id,
        "run_status": status.value,
    }
    assert not result.run_requests and reads.call_count == 2
    for call in reads.call_args_list:
        assert call.kwargs["limit"] == 1
        filters = call.kwargs["filters"]
        assert filters.job_name == JOB and filters.tags == {
            PARTITION_NAME_TAG: OPEN_DAYS[0]
        }


def test_only_selected_job_and_partition_can_block_first_submission(market):
    *_, instance = market
    instance.add_dynamic_partitions(PARTITIONS, OPEN_DAYS[:2])
    remember_run(instance, OPEN_DAYS[1], dg.DagsterRunStatus.STARTED)
    remember_run(instance, OPEN_DAYS[0], dg.DagsterRunStatus.STARTED, job="other_job")
    result = evaluate(market, evaluate_etf_share_size_update, "2026-12-03T08:35")
    diagnostics(result, "request_run", OPEN_DAYS[0])


@pytest.mark.parametrize(
    "evaluator",
    [evaluate_etf_share_size_partition_registration, evaluate_etf_share_size_update],
)
def test_calendar_missing_skips_without_dagster_queries(market, evaluator):
    lake, _, _, instance = market
    silver_trade_calendar_path(lake).unlink()
    with patch.object(
        instance, "get_dynamic_partitions", wraps=instance.get_dynamic_partitions
    ) as read:
        result = evaluate(market, evaluator, "2026-12-17T16:00")
    diagnostics(result, "calendar_missing")
    assert not result.run_requests and not result.dynamic_partitions_requests
    read.assert_not_called()


def test_source_empty_requires_manual_complete_reexecution(
    market, install_source, monkeypatch
):
    lake, database, job, instance = market
    day = OPEN_DAYS[0]
    instance.add_dynamic_partitions(PARTITIONS, [day])
    complete = False

    def source(_params, _attempt):
        return [row(day=day.replace("-", ""))] if complete else []

    calls = install_source(source)
    failed = run_day(market, day=day)
    assert not failed.success and not raw_etf_share_size_path(lake, day).exists()
    result = evaluate(market, evaluate_etf_share_size_update, "2026-12-02T08:35")
    diagnostics(result, "delivery_requires_review", day)
    assert not result.run_requests and len(calls) == 1
    complete = True
    parent = instance.get_run_by_id(failed.run_id)
    definitions = isolated_definitions(lake, database)
    monkeypatch.setattr(
        sys.modules[__name__], "ETF_SENSOR_TEST_DEFS", definitions, raising=False
    )
    origin = InProcessCodeLocationOrigin(
        LoadableTargetOrigin(
            executable_path=sys.executable,
            module_name=__name__,
            attribute="ETF_SENSOR_TEST_DEFS",
        ),
        location_name="etf_share_size_isolated",
    )
    with WorkspaceProcessContext(
        instance, InProcessWorkspaceLoadTarget(origin)
    ) as workspace:
        request_context = workspace.create_request_context()
        location = request_context.get_code_location(origin.location_name)
        repository = location.get_repository(definitions.get_repository_def().name)
        retry = instance.create_reexecuted_run(
            request_context=request_context,
            parent_run=parent,
            code_location=location,
            remote_job=repository.get_full_job(JOB),
            strategy=ReexecutionStrategy.ALL_STEPS,
            use_parent_run_tags=True,
        )
        retried = execute_run(InMemoryJob(job), retry, instance, raise_on_error=False)
    assert_checks(retried, market, day)
    assert instance.get_run_by_id(retried.run_id).get_parent_run_id() == failed.run_id
    assert len(calls) == 2
    diagnostics(
        evaluate(market, evaluate_etf_share_size_update, "2026-12-02T08:35"),
        "ready",
        day,
    )


def test_update_surfaces_storage_failure_without_submitting_a_run(market):
    *_, instance = market
    instance.add_dynamic_partitions(PARTITIONS, [OPEN_DAYS[0]])
    with (
        patch.object(
            instance, "get_runs", side_effect=OSError("isolated storage unavailable")
        ),
        pytest.raises(OSError, match="isolated storage unavailable"),
    ):
        evaluate(market, evaluate_etf_share_size_update, "2026-12-02T08:35")
    assert not instance.get_runs()


def test_repeat_materialization_preserves_other_days_and_stale_checks_cannot_clear_gap(
    market, install_source, remount_lake
):
    lake, _, _, instance = market
    instance.add_dynamic_partitions(PARTITIONS, OPEN_DAYS[:2])
    calls = install_source(lambda params, _: [row(day=params["trade_date"])])
    for day in (OPEN_DAYS[0], OPEN_DAYS[1], OPEN_DAYS[0]):
        assert_checks(run_day(market, day=day), market, day)
    remount_lake(lake)
    diagnostics(
        evaluate(market, evaluate_etf_share_size_update, "2026-12-03T08:35"),
        "ready",
        OPEN_DAYS[1],
    )
    previous = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(ASSET), asset_partitions=[OPEN_DAYS[0]]
        ),
        limit=1,
    ).records[0]
    instance.report_runless_asset_event(
        dg.AssetMaterialization(
            ASSET,
            partition=OPEN_DAYS[0],
            metadata=previous.asset_materialization.metadata,
        )
    )
    result = evaluate(market, evaluate_etf_share_size_update, "2026-12-03T08:35")
    diagnostics(result, "delivery_requires_review", OPEN_DAYS[0])
    assert not result.run_requests and len(calls) == 3


def test_project_definitions_load_expected_stopped_sensors_and_job_selection():
    repository = defs().get_repository_def()
    registration = repository.get_sensor_def(DEF_REGISTRATION)
    update = repository.get_sensor_def(DEF_UPDATE)
    for sensor, interval, layer, role in (
        (registration, 600, "partition", "partition_registration"),
        (update, 300, "raw", "asset_update"),
    ):
        assert sensor.default_status is dg.DefaultSensorStatus.STOPPED
        assert sensor.minimum_interval_seconds == interval
        assert sensor.tags == {
            "goldenshare/sensor_domain": "quote_data",
            "goldenshare/sensor_target_layer": layer,
            "goldenshare/sensor_role": role,
        }
    assert not registration.targets
    assert update.job_name == JOB
    job = repository.get_job(JOB)
    assert job.partitions_def.name == PARTITIONS
    assert job.asset_layer.executable_asset_keys == {dg.AssetKey(ASSET)}


def test_dagster_resolves_the_run_request_to_the_registered_raw_partition(market):
    lake, database, _, instance = market
    day = OPEN_DAYS[0]
    instance.add_dynamic_partitions(PARTITIONS, [day])
    repository = defs().get_repository_def()
    sensor = repository.get_sensor_def(DEF_UPDATE)
    timestamp = datetime(2026, 12, 2, 8, 35, tzinfo=CN_A_SENSOR_TIMEZONE)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return timestamp.astimezone(tz)

    with (
        patch(
            "orchestrator.defs.sensors.raw_tushare_etf_share_size_update_job_sensor.datetime",
            FrozenDateTime,
        ),
        dg.build_sensor_context(
            instance=instance,
            instance_ref=instance.get_ref(),
            repository_def=repository,
            resources={
                "lake_root": LakeRootResource(root_path=str(lake)),
                "duckdb": database,
            },
        ) as context,
    ):
        data = sensor.evaluate_tick(context)
    (request,) = data.run_requests
    assert request.partition_key == day
    assert request.tags[PARTITION_NAME_TAG] == day
    assert request.run_key == f"{ASSET}:{day}"
    assert not data.dynamic_partitions_requests and not instance.get_runs()


def test_implemented_sensor_performance_budget(market, install_source):
    lake, database, _, instance = market
    calendar = silver_trade_calendar_path(lake)
    with database.connect() as connection:
        connection.execute(
            """
            CREATE TEMP TABLE sample_calendar AS
            WITH dates AS (
                SELECT d::DATE AS trade_date, dayofweek(d) BETWEEN 1 AND 5 AS weekday
                FROM generate_series(DATE '1990-12-19', DATE '2027-12-31', INTERVAL 1 DAY) t(d)
            ), counts AS (
                SELECT *, sum(weekday::INT) OVER (ORDER BY trade_date) AS weekday_number,
                       sum(weekday::INT) OVER () AS weekdays
                FROM dates
            )
            SELECT 'SSE' AS exchange, trade_date,
                   weekday AND weekday_number > weekdays - 9040 AS is_open
            FROM counts
            """
        )
        connection.execute(
            copy_query_to_parquet("SELECT * FROM sample_calendar", calendar)
        )
        counts = connection.execute(
            "SELECT count(*), count(*) FILTER (WHERE is_open) FROM sample_calendar"
        ).fetchone()
        history = [
            day.isoformat()
            for (day,) in connection.execute(
                """SELECT trade_date FROM sample_calendar
               WHERE is_open AND trade_date <= DATE '2026-11-30'
               ORDER BY trade_date DESC LIMIT 1674"""
            ).fetchall()
        ]
    assert counts == (13527, 9040) and len(history) == 1674

    first_ten = OPEN_DAYS[:10]
    instance.add_dynamic_partitions(PARTITIONS, [*history, *first_ten])
    calls = install_source(lambda params, _: [row(day=params["trade_date"])])
    for day in (*first_ten, first_ten[0]):
        assert_checks(run_day(market, day=day), market, day)
    assert len(calls) == 11

    statements = []
    query_times = []
    calendar_reads = []
    target_paths = set()
    connect = IsolatedDuckDB.connect
    path_stat = Path.stat
    targets_root = raw_etf_share_size_path(lake, OPEN_DAYS[0]).parent.parent

    def before_sql(_conn, _cursor, query, params, context, _many):
        sql = " ".join(query.lower().split())
        if sql.startswith(("select ", "with ")):
            statements.append((sql, params))
            context.etf_started_at = perf_counter()

    def after_sql(_conn, _cursor, _query, _params, context, _many):
        if hasattr(context, "etf_started_at"):
            query_times.append((perf_counter() - context.etf_started_at) * 1000)

    @contextmanager
    def track_calendar(resource):
        with connect(resource) as connection:

            class CalendarReader:
                def execute(self, statement, params):
                    assert "read_parquet" in statement and "LIMIT ?" in statement
                    assert params[-1] in {2, 10}
                    started = perf_counter()
                    self.rows = connection.execute(statement, params).fetchall()
                    calendar_reads.append(
                        (len(self.rows), (perf_counter() - started) * 1000)
                    )
                    assert len(self.rows) <= params[-1]
                    return self

                def fetchall(self):
                    return self.rows

            yield CalendarReader()

    def track_targets(path, *args, **kwargs):
        if path.name == "part-000.parquet" and path.is_relative_to(targets_root):
            target_paths.add(path)
        return path_stat(path, *args, **kwargs)

    def profile(
        label,
        evaluator,
        stamp,
        reason,
        day,
        sqlite_selects,
        run_selects,
        calendar_dates,
    ):
        timings = []
        slowest_sql = 0.0
        slowest_calendar = 0.0
        event.listen(Engine, "before_cursor_execute", before_sql)
        event.listen(Engine, "after_cursor_execute", after_sql)
        try:
            for iteration in range(23):
                statements.clear()
                query_times.clear()
                calendar_reads.clear()
                target_paths.clear()
                with (
                    patch.object(IsolatedDuckDB, "connect", track_calendar),
                    patch.object(Path, "stat", track_targets),
                ):
                    started = perf_counter()
                    result = evaluate(market, evaluator, stamp)
                    elapsed_ms = (perf_counter() - started) * 1000
                cursor = diagnostics(result, reason, day)
                if evaluator is evaluate_etf_share_size_partition_registration:
                    registered_dates = [
                        key
                        for request in result.dynamic_partitions_requests
                        for key in request.partition_keys
                    ]
                    assert registered_dates == calendar_dates
                    assert not result.run_requests
                    returned_dates = len(calendar_dates)
                    assert not target_paths
                else:
                    assert cursor["details"]["frontier"]["date_count"] == calendar_dates
                    assert not result.dynamic_partitions_requests
                    returned_dates = calendar_dates
                    assert len(target_paths) == returned_dates
                assert [count for count, _ in calendar_reads] == (
                    [] if reason == "calendar_missing" else [returned_dates]
                )
                assert len(statements) == sqlite_selects
                runs = [
                    (sql, params) for sql, params in statements if "from runs " in sql
                ]
                assert len(runs) == run_selects
                assert all(" limit " in sql and params[-2] == 1 for sql, params in runs)
                if iteration >= 3:
                    timings.append(elapsed_ms)
                    slowest_sql = max(slowest_sql, *query_times, 0.0)
                    slowest_calendar = max(
                        slowest_calendar, *(ms for _, ms in calendar_reads), 0.0
                    )
        finally:
            event.remove(Engine, "before_cursor_execute", before_sql)
            event.remove(Engine, "after_cursor_execute", after_sql)
        p95 = sorted(timings)[ceil(0.95 * len(timings)) - 1]
        print(
            f"\n{label}: p50={median(timings):.2f}ms p95={p95:.2f}ms max={max(timings):.2f}ms "
            f"sqlite_selects={sqlite_selects} run_selects={run_selects} "
            f"slowest_sqlite={slowest_sql:.2f}ms slowest_calendar={slowest_calendar:.2f}ms"
        )
        assert p95 < 5_000

    registration = evaluate_etf_share_size_partition_registration
    update = evaluate_etf_share_size_update
    profile(
        "registration_complete",
        registration,
        "2026-12-14T16:00",
        "already_registered",
        None,
        1,
        0,
        [],
    )
    profile(
        "registration_backlog",
        registration,
        "2027-12-31T16:00",
        "register_partitions",
        OPEN_DAYS[10],
        1,
        0,
        list(OPEN_DAYS[10:12]),
    )
    profile(
        "update_ready", update, "2026-12-15T08:35", "ready", first_ten[-1], 13, 0, 10
    )
    instance.add_dynamic_partitions(PARTITIONS, [OPEN_DAYS[10]])
    profile(
        "update_first_due",
        update,
        "2026-12-16T08:35",
        "request_run",
        OPEN_DAYS[10],
        15,
        2,
        10,
    )

    first = first_ten[0]
    path = raw_etf_share_size_path(lake, first)
    file_stat = path.stat()
    utime(path, ns=(file_stat.st_atime_ns, file_stat.st_mtime_ns + 1_000_000_000))
    for _ in history:
        remember_run(instance, first, dg.DagsterRunStatus.FAILURE)
    assert (
        instance.get_runs_count(
            filters=dg.RunsFilter(job_name=JOB, tags={PARTITION_NAME_TAG: first})
        )
        == 1676
    )
    profile(
        "update_conflict_failed",
        update,
        "2026-12-15T08:35",
        "delivery_requires_review",
        first,
        15,
        2,
        10,
    )
    active = remember_run(instance, first, dg.DagsterRunStatus.STARTED)
    remember_run(instance, first, dg.DagsterRunStatus.FAILURE)
    profile(
        "update_conflict_in_flight",
        update,
        "2026-12-15T08:35",
        "run_in_progress",
        first,
        14,
        1,
        10,
    )
    result = evaluate(market, update, "2026-12-15T08:35")
    assert (
        diagnostics(result, "run_in_progress", first)["details"]["evidence"]["run_id"]
        == active.run_id
    )
    calendar.unlink()
    profile(
        "update_calendar_missing",
        update,
        "2026-12-15T08:35",
        "calendar_missing",
        None,
        0,
        0,
        0,
    )
    assert len(calls) == 11
