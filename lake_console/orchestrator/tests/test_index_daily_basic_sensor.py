"""Exercise the daily sensor with an isolated Dagster daemon and Raw fixtures."""

import logging
import sys
from datetime import datetime, timedelta
from time import perf_counter
from unittest.mock import Mock, patch

import dagster as dg
import pytest
from dagster._core.definitions.job_base import InMemoryJob
from dagster._core.execution.api import execute_run
from dagster._core.remote_origin import InProcessCodeLocationOrigin
from dagster._core.scheduler.instigation import TickStatus
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG
from dagster._core.test_utils import freeze_time
from dagster._core.types.loadable_target_origin import LoadableTargetOrigin
from dagster._core.workspace.context import WorkspaceProcessContext
from dagster._core.workspace.load_target import InProcessWorkspaceLoadTarget
from dagster._daemon.sensor import execute_sensor_iteration
from dagster._time import get_current_datetime

from orchestrator.definitions import defs
from orchestrator.defs.assets.index_daily_basic import raw_tushare_index_daily_basic
from orchestrator.defs.checks.index_daily_basic_checks import (
    index_daily_basic_raw_checks,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.jobs.index_daily_basic_update import (
    raw_tushare_index_daily_basic_update_job,
)
from orchestrator.defs.paths import (
    raw_index_daily_basic_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.sensors import index_daily_basic_sensor as sensor_module
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.tushare_download import TushareDownloader
from tests.test_index_daily_basic_raw import (
    FIELDS,
    IsolatedDuckDB,
    daily_rows,
    published_rows,
)
from tests.test_index_daily_basic_raw import (
    install_source as install_source,  # noqa: PLC0414
)

ASSET = "raw_tushare_index_daily_basic"
JOB = "raw_tushare_index_daily_basic_update_job"
PARTITIONS = "cn_a_index_daily_basic_trade_days"
SENSOR = "raw_tushare_index_daily_basic_update_job_sensor"
SENSOR_DEFINITION = sensor_module.raw_tushare_index_daily_basic_update_job_sensor
DAY = "2020-07-23"
NEXT = "2020-07-24"
CLOSED = "2020-07-25"
MISSING = "2020-07-26"


def timestamp(day=DAY, clock="18:30:00"):
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=CN_A_SENSOR_TIMEZONE)


def evaluate(instance, resources, *, when=None, cursor=None):
    with dg.build_sensor_context(
        instance=instance, resources=resources, cursor=cursor
    ) as context:
        return sensor_module.evaluate_index_daily_basic_update(
            context, when or timestamp()
        )


def reason(result):
    return load_sensor_cursor(result.cursor)["details"]["reason_code"]


@pytest.fixture(autouse=True)
def guard_formal_resources(monkeypatch):
    def unexpected(*_args, **_kwargs):
        pytest.fail("测试不得发现正式 Dagster instance 或创建真实源下载器")

    monkeypatch.setattr(dg.DagsterInstance, "get", staticmethod(unexpected))
    monkeypatch.setattr(TushareDownloader, "load", staticmethod(unexpected))


@pytest.fixture
def isolated(tmp_path):
    lake = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    calendar = silver_trade_calendar_path(lake)
    calendar.parent.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT * FROM (VALUES
                    ('SSE', DATE '2020-07-23', true),
                    ('SSE', DATE '2020-07-24', true),
                    ('SSE', DATE '2020-07-25', false),
                    ('SZSE', DATE '2020-07-25', true)
                ) AS calendar(exchange, trade_date, is_open)""",
                calendar,
            )
        )
    definitions = dg.Definitions(
        assets=[raw_tushare_index_daily_basic, dg.AssetSpec("silver_trade_calendar")],
        asset_checks=[index_daily_basic_raw_checks],
        jobs=[raw_tushare_index_daily_basic_update_job],
        resources={
            "duckdb": duckdb,
            "lake_root": LakeRootResource(root_path=str(lake)),
        },
        sensors=[SENSOR_DEFINITION],
        executor=dg.in_process_executor,
    )
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    (instance_dir / "dagster.yaml").write_text(
        "telemetry:\n  enabled: false\n"
        "run_coordinator:\n  module: dagster._core.run_coordinator\n"
        "  class: QueuedRunCoordinator\n  config:\n    max_concurrent_runs: 1\n"
    )
    with dg.DagsterInstance.local_temp(str(instance_dir)) as instance:
        yield lake, definitions, instance


@pytest.fixture
def daemon(isolated, monkeypatch):
    _, definitions, instance = isolated
    monkeypatch.setattr(
        sys.modules[__name__], "ISOLATED_SENSOR_DEFS", definitions, raising=False
    )

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return get_current_datetime().astimezone(tz)

    monkeypatch.setattr(sensor_module, "datetime", FrozenDateTime)
    origin = InProcessCodeLocationOrigin(
        LoadableTargetOrigin(
            executable_path=sys.executable,
            module_name=__name__,
            attribute="ISOLATED_SENSOR_DEFS",
        ),
        location_name="isolated_index_daily_basic",
    )
    with WorkspaceProcessContext(
        instance, InProcessWorkspaceLoadTarget(origin)
    ) as workspace:
        code_location = workspace.create_request_context().get_code_location(
            origin.location_name
        )
        repository = code_location.get_repository(definitions.get_repository_def().name)
        sensor = repository.get_sensor(SENSOR)
        with freeze_time(timestamp(clock="18:28:00")):
            instance.start_sensor(sensor)

        def tick(when):
            with freeze_time(when):
                return list(
                    execute_sensor_iteration(
                        workspace, logging.getLogger(__name__), None, None
                    )
                )

        yield instance, sensor, tick


def test_project_definitions_have_one_stopped_raw_update_sensor():
    repository = defs().get_repository_def()
    names = {
        sensor.name
        for sensor in repository.sensor_defs
        if "index_daily_basic" in sensor.name
    }
    assert names == {SENSOR}
    definition = repository.get_sensor_def(SENSOR)
    assert definition.job_name == JOB
    assert definition.default_status is dg.DefaultSensorStatus.STOPPED
    assert definition.minimum_interval_seconds == 60
    assert definition.tags == {
        "goldenshare/sensor_domain": "quote_data",
        "goldenshare/sensor_target_layer": "raw",
        "goldenshare/sensor_role": "asset_update",
    }
    assert repository.get_job(JOB).partitions_def.name == PARTITIONS
    assert repository.get_job(JOB).asset_layer.executable_asset_keys == {
        dg.AssetKey(ASSET)
    }


def test_native_daemon_assigns_partition_before_enqueue_and_keeps_one_run(daemon):
    instance, sensor, tick = daemon
    assert not any(tick(timestamp(clock="18:29:00")))
    assert instance.get_dynamic_partitions(PARTITIONS) == [] and not instance.get_runs()
    submit_run = instance.submit_run

    def submit_registered_run(run_id, workspace):
        assert instance.has_dynamic_partition(PARTITIONS, DAY)
        return submit_run(run_id, workspace)

    with patch.object(
        instance, "submit_run", side_effect=submit_registered_run
    ) as submit:
        assert not any(tick(timestamp()))
        assert not any(tick(timestamp(clock="18:32:00")))
        submit.assert_called_once()

    (run,) = instance.get_runs()
    assert run.job_name == JOB and run.status is dg.DagsterRunStatus.QUEUED
    assert run.tags[PARTITION_NAME_TAG] == DAY
    assert run.tags[RUN_KEY_TAG] == f"{ASSET}:{DAY}"
    assert instance.get_dynamic_partitions(PARTITIONS) == [DAY]
    ticks = instance.get_ticks(sensor.get_remote_origin_id(), sensor.selector_id)
    submitted = next(item for item in ticks if item.status is TickStatus.SUCCESS)
    assert submitted.run_ids == [run.run_id]
    assert submitted.dynamic_partitions_request_results[0].added_partitions == [DAY]


def test_registration_failure_never_creates_run_and_can_recover(daemon):
    instance, sensor, tick = daemon
    with patch.object(
        instance,
        "add_dynamic_partitions",
        side_effect=OSError("temporary registration failure"),
    ):
        assert any(tick(timestamp()))
    assert not instance.get_runs() and instance.get_dynamic_partitions(PARTITIONS) == []
    (failed,) = instance.get_ticks(sensor.get_remote_origin_id(), sensor.selector_id)
    assert failed.status is TickStatus.FAILURE
    assert "temporary registration failure" in failed.error.message
    assert not any(tick(timestamp(clock="18:32:00")))
    assert (
        instance.get_dynamic_partitions(PARTITIONS) == [DAY]
        and len(instance.get_runs()) == 1
    )


def test_stop_after_registration_resumes_using_existing_partition(daemon):
    instance, _, tick = daemon
    register = instance.add_dynamic_partitions

    def register_then_stop(*args, **kwargs):
        register(*args, **kwargs)
        raise KeyboardInterrupt

    with (
        patch.object(
            instance, "add_dynamic_partitions", side_effect=register_then_stop
        ),
        pytest.raises(KeyboardInterrupt),
    ):
        tick(timestamp())
    assert (
        instance.get_dynamic_partitions(PARTITIONS) == [DAY] and not instance.get_runs()
    )
    with patch.object(
        instance, "add_dynamic_partitions", wraps=register
    ) as register_again:
        assert not any(tick(timestamp(clock="18:32:00")))
        register_again.assert_not_called()
    (run,) = instance.get_runs()
    assert (
        run.tags[PARTITION_NAME_TAG] == DAY and run.status is dg.DagsterRunStatus.QUEUED
    )


def test_stop_after_run_creation_resumes_same_run_id(daemon):
    instance, _, tick = daemon
    with (
        patch.object(instance, "submit_run", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        tick(timestamp())
    (pending,) = instance.get_runs()
    assert pending.status is dg.DagsterRunStatus.NOT_STARTED
    assert not any(tick(timestamp(clock="18:32:00")))
    assert not any(tick(timestamp(clock="18:34:00")))
    (enqueued,) = instance.get_runs()
    assert enqueued.run_id == pending.run_id
    assert enqueued.status is dg.DagsterRunStatus.QUEUED


@pytest.mark.parametrize(
    ("day", "clock", "expected"),
    [
        (DAY, "18:29:59", "before_start"),
        (CLOSED, "18:30:00", "closed_day"),
        (MISSING, "18:30:00", "calendar_incomplete"),
    ],
)
def test_only_after_cutoff_with_present_open_sse_date(isolated, day, clock, expected):
    _, definitions, instance = isolated
    result = evaluate(instance, definitions.resources, when=timestamp(day, clock))
    assert reason(result) == expected
    assert not result.run_requests and not result.dynamic_partitions_requests
    assert not instance.get_runs()


def test_missing_calendar_waits_without_registering(isolated):
    lake, definitions, instance = isolated
    silver_trade_calendar_path(lake).unlink()
    result = evaluate(instance, definitions.resources)
    assert reason(result) == "calendar_missing"
    assert not result.run_requests and not result.dynamic_partitions_requests


def test_cursor_only_suppresses_same_day_and_active_run_only_blocks_its_partition(
    isolated,
    daemon,
):
    _, definitions, instance = isolated
    _, _, tick = daemon
    first = evaluate(instance, definitions.resources)
    assert first.run_requests[0].partition_key == DAY
    assert not any(tick(timestamp()))
    in_flight = evaluate(instance, definitions.resources)
    assert reason(in_flight) == "run_in_progress" and not in_flight.run_requests
    midnight = evaluate(
        instance,
        definitions.resources,
        when=timestamp(NEXT, "00:00:00"),
        cursor=first.cursor,
    )
    assert reason(midnight) == "before_start" and not midnight.run_requests
    next_day = evaluate(
        instance, definitions.resources, when=timestamp(NEXT), cursor=first.cursor
    )
    assert next_day.run_requests[0].partition_key == NEXT
    assert next_day.dynamic_partitions_requests[0].partition_keys == [NEXT]


def test_raw_requires_both_current_checks_and_existing_file(
    isolated, daemon, install_source
):
    lake, definitions, instance = isolated
    _, _, tick = daemon
    path = raw_index_daily_basic_path(lake, DAY)
    path.parent.mkdir(parents=True)
    path.touch()
    result = evaluate(instance, definitions.resources)
    assert reason(result) == "delivery_requires_review" and not result.run_requests
    path.unlink()

    calls = install_source(lambda params, _: daily_rows(params["trade_date"]))
    assert not any(tick(timestamp()))
    (queued,) = instance.get_runs()
    assert queued.status is dg.DagsterRunStatus.QUEUED and not calls
    # Simulate dequeue without starting a worker process. Execute the actual run
    # that the daemon created, with its partition tags and asset/check selection.
    instance.report_dagster_event(
        dg.DagsterEvent(dg.DagsterEventType.PIPELINE_STARTING.value, job_name=JOB),
        run_id=queued.run_id,
    )
    job = definitions.resolve_job_def(JOB)
    run = execute_run(InMemoryJob(job), instance.get_run_by_id(queued.run_id), instance)
    assert run.success and run.run_id == queued.run_id
    assert len(calls) == 1 and calls[0].fields == FIELDS
    assert dict(calls[0].params) == {
        "trade_date": "20200723",
        "limit": 3000,
        "offset": 0,
    }
    assert published_rows(
        (lake, definitions.resources["duckdb"], job, instance), DAY
    ) == list(daily_rows("20200723"))
    checks = run.get_asset_check_evaluations()
    assert {item.check_name for item in checks} == {
        "raw_tushare_index_daily_basic_source_contract_check",
        "raw_tushare_index_daily_basic_partition_coverage_check",
    }
    assert all(item.passed and item.blocking for item in checks)
    result = evaluate(instance, definitions.resources)
    assert reason(result) == "ready" and not result.run_requests

    instance.report_runless_asset_event(dg.AssetMaterialization(ASSET, partition=DAY))
    result = evaluate(instance, definitions.resources)
    assert reason(result) == "delivery_requires_review" and not result.run_requests
    path.unlink()
    result = evaluate(instance, definitions.resources)
    assert reason(result) == "delivery_requires_review" and not result.run_requests
    assert len(calls) == 1


def test_evaluation_reads_only_today_and_stops_reading_after_decision(isolated):
    _, definitions, instance = isolated
    open_days = sensor_module.index_daily_basic_open_days
    executions = []

    def observe_calendar(connection, root, start, end):
        current = Mock(wraps=connection)
        try:
            return open_days(current, root, start, end)
        finally:
            executions.extend(current.execute.call_args_list)

    with (
        patch.object(
            sensor_module, "index_daily_basic_open_days", side_effect=observe_calendar
        ) as calendar,
        patch.object(instance, "get_runs", wraps=instance.get_runs) as runs,
        patch.object(
            instance, "fetch_materializations", wraps=instance.fetch_materializations
        ) as materializations,
        patch.object(
            instance, "has_dynamic_partition", wraps=instance.has_dynamic_partition
        ) as partitions,
    ):
        before = evaluate(
            instance, definitions.resources, when=timestamp(clock="18:29:59")
        )
        assert reason(before) == "before_start"
        assert not any(
            mock.called for mock in (calendar, runs, materializations, partitions)
        )

        started = perf_counter()
        first = evaluate(instance, definitions.resources)
        first_ms = (perf_counter() - started) * 1000
        assert first.run_requests and len(executions) == 1
        assert calendar.call_args.args[-2:] == (DAY, DAY)
        assert [mock.call_count for mock in (runs, materializations, partitions)] == [
            1,
            1,
            1,
        ]
        assert (
            runs.call_args.kwargs["limit"]
            == materializations.call_args.kwargs["limit"]
            == 1
        )
        assert runs.call_args.kwargs["filters"].tags == {PARTITION_NAME_TAG: DAY}
        assert partitions.call_args.args == (PARTITIONS, DAY)

        started = perf_counter()
        repeat = evaluate(
            instance,
            definitions.resources,
            when=timestamp() + timedelta(minutes=2),
            cursor=first.cursor,
        )
        repeat_ms = (perf_counter() - started) * 1000
        assert not repeat.run_requests and not repeat.dynamic_partitions_requests
        assert len(executions) == 1
        assert [mock.call_count for mock in (runs, materializations, partitions)] == [
            1,
            1,
            1,
        ]

        started = perf_counter()
        closed = evaluate(instance, definitions.resources, when=timestamp(CLOSED))
        closed_ms = (perf_counter() - started) * 1000
        assert reason(closed) == "closed_day" and len(executions) == 2
        assert [mock.call_count for mock in (runs, materializations, partitions)] == [
            1,
            1,
            1,
        ]
        assert max(first_ms, repeat_ms, closed_ms) < 60_000
        print(
            f"隔离评估毫秒：首次 {first_ms:.2f}，已提交 {repeat_ms:.2f}，休市 {closed_ms:.2f}"
        )
