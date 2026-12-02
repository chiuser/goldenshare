"""Validate month-end scheduling, readiness and daemon recovery on an isolated Lake."""

import logging
import sys
from datetime import datetime
from time import perf_counter
from unittest.mock import patch

import dagster as dg
import pytest
from dagster._core.remote_origin import InProcessCodeLocationOrigin
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG
from dagster._core.test_utils import freeze_time
from dagster._core.types.loadable_target_origin import LoadableTargetOrigin
from dagster._core.workspace.context import WorkspaceProcessContext
from dagster._core.workspace.load_target import InProcessWorkspaceLoadTarget
from dagster._daemon.sensor import execute_sensor_iteration
from dagster._time import get_current_datetime
from sqlalchemy import event
from sqlalchemy.engine import Engine

from orchestrator.definitions import defs
from orchestrator.defs.assets.index_weight import raw_tushare_index_weight
from orchestrator.defs.checks.index_weight_checks import index_weight_raw_checks
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_JOB,
    INDEX_WEIGHT_PARTITIONS,
)
from orchestrator.defs.io import index_weight_raw
from orchestrator.defs.jobs.index_weight_update import (
    raw_tushare_index_weight_update_job,
)
from orchestrator.defs.paths import raw_index_weight_path, raw_index_weight_staging_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.sensors import index_weight_sensor as sensor
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.tushare_download import TushareDownloader
from tests.test_index_weight_raw import IsolatedDuckDB
from tests.test_index_weight_raw import source as source  # noqa: PLC0414

MONTH_CODES = (
    "000001.SH",
    "399001.SZ",
    "399006.SZ",
    "000300.SH",
    "000905.SH",
    "000852.SH",
    "000016.SH",
    "000688.SH",
    "899050.BJ",
    "000510.SH",
)
NOV_KEYS = {f"{code}__2026-11" for code in MONTH_CODES}
DAY_ONE = "2026-11-30T19:00:00"
DAY_TWO = "2026-12-01T19:00:00"
DAY_SEVEN = "2026-12-06T19:00:00"
DAY_EIGHT = "2026-12-07T00:00:00"
SENSOR_DEF = sensor.raw_tushare_index_weight_update_job_sensor


def timestamp(value):
    return datetime.fromisoformat(value).replace(tzinfo=CN_A_SENSOR_TIMEZONE)


def evaluate(isolated, when=DAY_ONE, cursor=None):
    _, definitions, instance = isolated
    with dg.build_sensor_context(
        instance=instance, resources=definitions.resources, cursor=cursor
    ) as context:
        return sensor.evaluate_index_weight_update(context, timestamp(when))


def state(result):
    return load_sensor_cursor(result.cursor)["details"]["runtime_state"]


@pytest.fixture(autouse=True)
def guard_formal_resources(monkeypatch):
    def unexpected(*_args, **_kwargs):
        pytest.fail("隔离验收不得使用正式 Dagster 或 Tushare")

    monkeypatch.setattr(dg.DagsterInstance, "get", staticmethod(unexpected))
    monkeypatch.setattr(TushareDownloader, "load", staticmethod(unexpected))


@pytest.fixture
def isolated(tmp_path):
    lake = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    definitions = dg.Definitions(
        assets=[raw_tushare_index_weight],
        asset_checks=[index_weight_raw_checks],
        jobs=[raw_tushare_index_weight_update_job],
        resources={
            "duckdb": IsolatedDuckDB(directory=str(tmp_path / "duckdb")),
            "lake_root": LakeRootResource(root_path=str(lake)),
        },
        sensors=[SENSOR_DEF],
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
        sys.modules[__name__], "MONTHLY_DEFS", definitions, raising=False
    )

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return get_current_datetime().astimezone(tz)

    monkeypatch.setattr(sensor, "datetime", FrozenDateTime)
    origin = InProcessCodeLocationOrigin(
        LoadableTargetOrigin(
            executable_path=sys.executable,
            module_name=__name__,
            attribute="MONTHLY_DEFS",
        ),
        location_name="isolated_index_weight",
    )
    with WorkspaceProcessContext(
        instance, InProcessWorkspaceLoadTarget(origin)
    ) as workspace:
        location = workspace.create_request_context().get_code_location(
            origin.location_name
        )
        remote = location.get_repository(
            definitions.get_repository_def().name
        ).get_sensor(SENSOR_DEF.name)
        with freeze_time(timestamp("2026-11-30T18:57:00")):
            instance.start_sensor(remote)

        def tick(when=DAY_ONE):
            with freeze_time(timestamp(when)):
                return list(
                    execute_sensor_iteration(
                        workspace, logging.getLogger(__name__), None, None
                    )
                )

        yield tick


def run_month(isolated, key):
    _, definitions, instance = isolated
    instance.add_dynamic_partitions(INDEX_WEIGHT_PARTITIONS, [key])
    return definitions.resolve_job_def(INDEX_WEIGHT_JOB).execute_in_process(
        partition_key=key,
        instance=instance,
        raise_on_error=False,
    )


def test_project_definitions_select_existing_job_and_stop_by_default():
    repository = defs().get_repository_def()
    definitions = [
        item for item in repository.sensor_defs if "index_weight" in item.name
    ]
    (definition,) = definitions
    assert definition.name == f"{INDEX_WEIGHT_JOB}_sensor"
    assert definition.default_status is dg.DefaultSensorStatus.STOPPED
    assert definition.minimum_interval_seconds == 60
    assert definition.job_name == INDEX_WEIGHT_JOB
    assert definition.tags == {
        "goldenshare/sensor_domain": "quote_data",
        "goldenshare/sensor_target_layer": "raw",
        "goldenshare/sensor_role": "asset_update",
    }
    job = repository.get_job(INDEX_WEIGHT_JOB)
    assert job.partitions_def.name == INDEX_WEIGHT_PARTITIONS
    assert job.asset_layer.executable_asset_keys == {dg.AssetKey(INDEX_WEIGHT_ASSET)}


@pytest.mark.parametrize("when", [DAY_ONE, DAY_TWO, DAY_SEVEN, "2027-01-01T19:00:00"])
def test_month_window_selects_only_the_expected_month(isolated, when):
    result = evaluate(isolated, when)
    month = "2026-12" if when.startswith("2027") else "2026-11"
    expected = {f"{code}__{month}" for code in MONTH_CODES}
    assert {run.partition_key for run in result.run_requests} == expected
    assert set(result.dynamic_partitions_requests[0].partition_keys) == expected
    for run in result.run_requests:
        assert run.run_key == f"{INDEX_WEIGHT_ASSET}:{run.partition_key}__{when[:10]}"
        config = run.run_config["ops"][INDEX_WEIGHT_ASSET]["config"]
        assert config["max_source_requests"] == 4
        assert not config.get("resume_from_checkpoint_only")
        assert not config.get("history_batch_id")


def test_outside_submission_and_decided_rounds_make_no_reads(isolated):
    first = evaluate(isolated)
    closed = evaluate(isolated, DAY_EIGHT, first.cursor)
    _, _, instance = isolated
    with (
        patch.object(instance, "get_runs") as runs,
        patch.object(
            instance.event_log_storage, "get_latest_storage_id_by_partition"
        ) as materializations,
        patch.object(sensor, "raw_index_weight_path") as paths,
    ):
        for when, cursor in (
            ("2026-11-30T18:59:59", None),
            ("2026-12-01T18:59:59", first.cursor),
            ("2026-11-30T19:21:00", first.cursor),
            ("2026-12-08T19:00:00", closed.cursor),
            ("2026-12-31T18:59:59", closed.cursor),
        ):
            result = evaluate(isolated, when, cursor)
            assert not result.run_requests and not result.dynamic_partitions_requests
            assert result.cursor == cursor
        runs.assert_not_called()
        materializations.assert_not_called()
        paths.assert_not_called()


def test_native_daemon_registers_before_enqueue_and_deduplicates_all_ten(
    isolated, daemon
):
    _, _, instance = isolated
    assert not any(daemon("2026-11-30T18:59:00"))
    assert not instance.get_runs()
    submit = instance.submit_run

    def check_registered(run_id, workspace):
        assert set(instance.get_dynamic_partitions(INDEX_WEIGHT_PARTITIONS)) == NOV_KEYS
        return submit(run_id, workspace)

    with (
        patch.object(instance, "submit_run", side_effect=check_registered) as enqueue,
        patch.object(
            instance, "add_dynamic_partitions", wraps=instance.add_dynamic_partitions
        ) as register,
    ):
        assert not any(daemon())
        assert not any(daemon("2026-11-30T19:02:00"))
        register.assert_called_once()
        assert enqueue.call_count == 10
    runs = instance.get_runs()
    assert {run.tags[PARTITION_NAME_TAG] for run in runs} == NOV_KEYS and len(
        runs
    ) == 10
    assert all(run.status is dg.DagsterRunStatus.QUEUED for run in runs)
    assert all(run.tags[RUN_KEY_TAG].endswith("__2026-11-30") for run in runs)


@pytest.mark.parametrize(
    ("interrupt_after_register", "first_tick", "resumed_tick"),
    [
        (True, DAY_ONE, "2026-11-30T19:02:00"),
        (False, DAY_ONE, "2026-11-30T19:02:00"),
        (False, "2026-12-06T23:59:00", DAY_EIGHT),
    ],
)
def test_native_daemon_resumes_interrupted_registration_or_partial_enqueue(
    isolated,
    daemon,
    interrupt_after_register,
    first_tick,
    resumed_tick,
):
    _, _, instance = isolated
    if interrupt_after_register:
        register = instance.add_dynamic_partitions

        def stop_after_register(*args):
            register(*args)
            raise KeyboardInterrupt

        interruption = patch.object(
            instance, "add_dynamic_partitions", side_effect=stop_after_register
        )
    else:
        submit = instance.submit_run

        def stop_during_enqueue(run_id, workspace):
            if any(
                run.status is dg.DagsterRunStatus.QUEUED for run in instance.get_runs()
            ):
                raise KeyboardInterrupt
            return submit(run_id, workspace)

        interruption = patch.object(
            instance, "submit_run", side_effect=stop_during_enqueue
        )

    with interruption, pytest.raises(KeyboardInterrupt):
        daemon(first_tick)
    before = instance.get_runs()
    assert len(before) == (0 if interrupt_after_register else 2)
    assert set(instance.get_dynamic_partitions(INDEX_WEIGHT_PARTITIONS)) == NOV_KEYS
    assert not any(daemon(resumed_tick))
    after = instance.get_runs()
    assert (
        len(after) == 10 and {run.tags[PARTITION_NAME_TAG] for run in after} == NOV_KEYS
    )
    assert {run.run_id for run in before} <= {run.run_id for run in after}
    assert all(run.status is dg.DagsterRunStatus.QUEUED for run in after)
    assert all(run.tags[RUN_KEY_TAG].endswith(f"__{first_tick[:10]}") for run in after)
    if resumed_tick == DAY_EIGHT:
        assert not any(daemon("2026-12-07T00:02:00"))
        assert {run.run_id for run in instance.get_runs()} == {
            run.run_id for run in after
        }


def test_only_incomplete_partitions_retry_and_closeout_preserves_inflight(
    isolated, source
):
    lake, _, instance = isolated
    ready, old_checks, empty, checkpoint, running = sorted(NOV_KEYS)[:5]
    for key in (ready, old_checks):
        code = key.split("__")[0]
        source({0: ((code, "600519.SH", "20261130", None),)})
        assert run_month(isolated, key).success
    instance.report_runless_asset_event(
        dg.AssetMaterialization(INDEX_WEIGHT_ASSET, partition=old_checks)
    )
    calls = source({0: ()})
    failed = run_month(isolated, empty)
    assert (
        not failed.success
        and len(calls) == 1
        and not raw_index_weight_path(lake, empty).exists()
    )
    interrupted = instance.create_run_for_job(
        isolated[1].resolve_job_def(INDEX_WEIGHT_JOB),
        tags={PARTITION_NAME_TAG: checkpoint},
        status=dg.DagsterRunStatus.FAILURE,
    )
    staging = index_weight_raw.index_weight_staging_root(lake)
    candidate = raw_index_weight_staging_path(
        staging, checkpoint, run_id=interrupted.run_id
    )
    candidate.parent.mkdir(parents=True)
    candidate.with_name("checkpoint.json").write_text("{}")
    inflight = instance.create_run_for_job(
        isolated[1].resolve_job_def(INDEX_WEIGHT_JOB),
        tags={PARTITION_NAME_TAG: running},
        status=dg.DagsterRunStatus.STARTED,
    )

    earlier = evaluate(isolated)
    next_day = evaluate(isolated, DAY_TWO, earlier.cursor)
    expected = NOV_KEYS - {ready, old_checks, checkpoint, running}
    assert {request.partition_key for request in next_day.run_requests} == expected
    assert all(
        request.run_key.endswith("__2026-12-01") for request in next_day.run_requests
    )
    first_status = state(next_day)
    assert first_status["ready"] == [ready]
    assert first_status["pending"][old_checks]["reason"] == "delivery_requires_review"
    assert first_status["pending"][checkpoint] == {
        "reason": "checkpoint_available",
        "run_id": interrupted.run_id,
    }
    assert first_status["pending"][running] == {
        "reason": "run_in_progress",
        "run_id": inflight.run_id,
    }

    closed = evaluate(isolated, DAY_EIGHT, next_day.cursor)
    assert not closed.run_requests and not closed.dynamic_partitions_requests
    assert state(closed)["closed"] and state(closed)["ready"] == [ready]
    assert state(closed)["pending"][running]["reason"] == "run_in_progress"
    assert state(closed)["pending"][empty]["run_id"] == failed.run_id
    assert len(calls) == 1


def test_all_ten_ready_closes_month_early(isolated, source):
    for code in MONTH_CODES:
        source({0: ((code, "600519.SH", "20261130", None),)})
        assert run_month(isolated, f"{code}__2026-11").success
    result = evaluate(isolated)
    assert not result.run_requests and state(result)["closed"]
    assert set(state(result)["ready"]) == NOV_KEYS
    with patch.object(isolated[2], "get_runs") as queries:
        assert not evaluate(isolated, DAY_TWO, result.cursor).run_requests
        queries.assert_not_called()


def test_lake_or_state_read_failure_cannot_start_work(isolated):
    root, _, instance = isolated
    with (
        patch.object(instance, "get_runs", side_effect=OSError("storage unavailable")),
        pytest.raises(OSError, match="storage unavailable"),
    ):
        evaluate(isolated)
    (root / "raw").rmdir()
    with pytest.raises(index_weight_raw.IndexWeightError, match="Raw 目录不可用"):
        evaluate(isolated)
    assert not instance.get_runs() and not instance.get_dynamic_partitions(
        INDEX_WEIGHT_PARTITIONS
    )


def test_inflight_query_overflow_cannot_start_work(isolated):
    _, definitions, instance = isolated
    job = definitions.resolve_job_def(INDEX_WEIGHT_JOB)
    for key in (*NOV_KEYS, min(NOV_KEYS)):
        instance.create_run_for_job(job, tags={PARTITION_NAME_TAG: key})
    with pytest.raises(
        index_weight_raw.IndexWeightError, match="在途作业数超过目标分区数"
    ):
        evaluate(isolated)
    assert len(instance.get_runs()) == 11
    assert not instance.get_dynamic_partitions(INDEX_WEIGHT_PARTITIONS)


def test_ten_key_closeout_stays_within_read_budget(isolated):
    _, _, instance = isolated
    key = min(NOV_KEYS)
    instance.report_runless_asset_event(
        dg.AssetMaterialization(INDEX_WEIGHT_ASSET, partition=key)
    )
    storage = instance.event_log_storage
    durations = []

    def start_query(_conn, _cursor, _sql, _params, context, _executemany):
        context._index_weight_test_started = perf_counter()

    def stop_query(_conn, _cursor, sql, _params, context, _executemany):
        durations.append(
            (
                perf_counter() - context._index_weight_test_started,
                sql.strip().split()[0],
            )
        )

    event.listen(Engine, "before_cursor_execute", start_query)
    event.listen(Engine, "after_cursor_execute", stop_query)
    try:
        start = perf_counter()
        with (
            patch.object(instance, "get_runs", wraps=instance.get_runs) as runs,
            patch.object(
                storage,
                "get_latest_storage_id_by_partition",
                wraps=storage.get_latest_storage_id_by_partition,
            ) as materializations,
            patch.object(
                storage,
                "get_asset_check_partition_info",
                wraps=storage.get_asset_check_partition_info,
            ) as checks,
            patch.object(
                sensor, "raw_index_weight_path", wraps=raw_index_weight_path
            ) as paths,
        ):
            result = evaluate(isolated, DAY_EIGHT)
        elapsed = perf_counter() - start
    finally:
        event.remove(Engine, "before_cursor_execute", start_query)
        event.remove(Engine, "after_cursor_execute", stop_query)
    assert not result.run_requests and state(result)["closed"]
    count = runs.call_count + materializations.call_count + checks.call_count
    assert count == 13 and paths.call_count == 10
    assert (
        set(runs.call_args_list[0].kwargs["filters"].tags[PARTITION_NAME_TAG])
        == NOV_KEYS
    )
    assert all(call.kwargs["limit"] == 1 for call in runs.call_args_list[1:])
    assert elapsed < SENSOR_DEF.minimum_interval_seconds
    slowest, statement = max(durations)
    print(
        f"month closeout: {count} Dagster reads, {len(durations)} SQL statements, 10 paths, "
        f"{elapsed:.3f}s total, slowest {statement} {slowest:.4f}s"
    )
