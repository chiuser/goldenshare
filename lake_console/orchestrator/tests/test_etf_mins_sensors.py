from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import date, datetime
from inspect import getsource, signature
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import dagster as dg
import pytest
from dagster._core.events import EngineEventData
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG, SENSOR_NAME_TAG
from dagster._utils.error import serializable_error_info_from_exc_info

from orchestrator.defs import paths
from orchestrator.defs.asset_guards.bounded_continuity import (
    ContinuityBatchReadiness,
    ContinuityDateReadiness,
    ContinuityExpectedDateWindow,
    build_registered_gap_status,
)
from orchestrator.defs.asset_guards.etf_mins_lake_readiness import (
    EtfMinsRawMaterializationBatchEvidence,
)
from orchestrator.defs.asset_guards.etf_mins_prod_readiness import (
    EtfMinsProdSourceReadiness,
)
from orchestrator.defs.asset_guards.etf_mins_recovery import select_etf_mins_attempt
from orchestrator.defs.run_contracts.etf_basic import (
    build_etf_basic_silver_snapshot_reference,
)
from orchestrator.defs.run_contracts.etf_mins import (
    ETF_MINS_SOURCE_FREQS,
    EtfMinsRequestableTarget,
    build_etf_mins_prod_coverage_reference,
    compute_etf_mins_expected_code_hash,
)
from orchestrator.defs.sensors import etf_mins_partition_sensor, etf_mins_sensor
from orchestrator.defs.sensors.etf_basic_sensor import (
    raw_etf_basic_update_job_sensor,
    silver_etf_basic_update_job_sensor,
)
from orchestrator.defs.sensors.etf_mins_partition_sensor import (
    etf_mins_trade_day_sensor,
    evaluate_etf_mins_trade_day_sensor,
)
from orchestrator.defs.sensors.etf_mins_sensor import (
    evaluate_raw_etf_mins_sensor,
    evaluate_silver_etf_mins_sensor,
    raw_etf_mins_update_job_sensor,
    silver_etf_mins_update_job_sensor,
)

TRADE_DATE = "2026-08-28"
NOW = datetime(2026, 8, 31, 21, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
BEFORE_WINDOW = datetime(
    2026,
    8,
    31,
    20,
    59,
    59,
    tzinfo=ZoneInfo("Asia/Shanghai"),
)


class ForbiddenContext:
    @property
    def resources(self):  # type: ignore[no-untyped-def]
        raise AssertionError("outside-window evaluation must not access resources")

    @property
    def instance(self):  # type: ignore[no-untyped-def]
        raise AssertionError("outside-window evaluation must not access Dagster")


class FakeDuckDBResource:
    @contextmanager
    def connect(self):  # type: ignore[no-untyped-def]
        yield object()


def _context() -> SimpleNamespace:
    return SimpleNamespace(
        instance=SimpleNamespace(),
        resources=SimpleNamespace(
            duckdb=FakeDuckDBResource(),
            lake_root=SimpleNamespace(
                ensure_available_for_run=lambda: None,
                root=lambda: Path("/isolated/lake"),
            ),
            prod_postgres=object(),
        ),
    )


def _window() -> ContinuityExpectedDateWindow:
    return ContinuityExpectedDateWindow(
        expected_trade_dates=(TRADE_DATE,),
        min_trade_date="2026-01-01",
        max_trade_date=TRADE_DATE,
        evaluated_at=NOW,
        window_limit=10,
    )


def _lineage() -> EtfMinsRawMaterializationBatchEvidence:
    return EtfMinsRawMaterializationBatchEvidence(
        expected_partition_keys=(TRADE_DATE,),
        evidences_by_partition_and_freq={},
        missing_partition_and_freqs=tuple(
            (TRADE_DATE, source_freq) for source_freq in ETF_MINS_SOURCE_FREQS
        ),
        materialization_query_count=5,
    )


def _batch(*, ready: bool, materialized: bool) -> ContinuityBatchReadiness:
    return ContinuityBatchReadiness(
        expected_trade_dates=(TRADE_DATE,),
        statuses_by_trade_date={
            TRADE_DATE: ContinuityDateReadiness(
                trade_date=TRADE_DATE,
                ready=ready,
                materialized=materialized,
                checks_passed=ready,
                reason="ready" if ready else "missing",
            )
        },
        elapsed_ms=1,
        scanned_file_count=5 if materialized else 0,
    )


def _basic_reference(*, later_listing: bool = False):  # type: ignore[no-untyped-def]
    return build_etf_basic_silver_snapshot_reference(
        raw_snapshot_hash="a" * 64,
        silver_content_hash="b" * 64,
        raw_uri="/isolated/raw-basic.parquet",
        silver_uri="/isolated/silver-basic.parquet",
        raw_observed_at="2026-08-31T08:00:00+08:00",
        silver_observed_at="2026-08-31T08:01:00+08:00",
        eligibility_as_of="2026-08-31",
        requestable_code_count=2 if later_listing else 1,
        # Independent hashes of sorted compact ts_code/list_date/exchange JSON.
        # The second listing date is artificial and after TRADE_DATE.
        requestable_code_hash=(
            "ebeb61307f109639199801593e3988bddb36fa64a4156c6d1483ea91c9f69b6e"
            if later_listing
            else "da717b4997e253365bc16a2b137f4e1a5fda52405e7621392c484d1df2d17f26"
        ),
    )


def test_all_five_etf_sensors_are_stopped_by_default() -> None:
    sensors = (
        etf_mins_trade_day_sensor,
        raw_etf_basic_update_job_sensor,
        silver_etf_basic_update_job_sensor,
        raw_etf_mins_update_job_sensor,
        silver_etf_mins_update_job_sensor,
    )
    assert all(
        sensor.default_status is dg.DefaultSensorStatus.STOPPED for sensor in sensors
    )


def test_partition_sensor_description_declares_shared_etf_quote_dates() -> None:
    assert etf_mins_trade_day_sensor.name == "etf_mins_trade_day_sensor"
    assert "ETF 行情共享交易日分区" in etf_mins_trade_day_sensor.description
    assert "分钟线、日线和复权因子" in etf_mins_trade_day_sensor.description


def test_partition_and_minute_sensors_skip_before_window_without_state_access() -> None:
    context = ForbiddenContext()

    partition_result = evaluate_etf_mins_trade_day_sensor(  # type: ignore[arg-type]
        context,
        evaluated_at=BEFORE_WINDOW.replace(hour=18),
    )
    raw_result = evaluate_raw_etf_mins_sensor(  # type: ignore[arg-type]
        context,
        evaluated_at=BEFORE_WINDOW,
    )
    silver_result = evaluate_silver_etf_mins_sensor(  # type: ignore[arg-type]
        context,
        evaluated_at=BEFORE_WINDOW,
    )

    assert not partition_result.dynamic_partitions_requests
    assert not raw_result.run_requests
    assert not silver_result.run_requests
    assert "19:00" in str(partition_result.skip_reason)
    assert "21:00" in str(raw_result.skip_reason)
    assert "21:00" in str(silver_result.skip_reason)


def test_partition_sensor_enters_calendar_path_at_window_start(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    expected = dg.SensorResult(skip_reason="calendar path reached")
    monkeypatch.setattr(
        etf_mins_partition_sensor,
        "build_calendar_only_partition_registration_result",
        lambda *args, **kwargs: expected,
    )

    result = evaluate_etf_mins_trade_day_sensor(  # type: ignore[arg-type]
        ForbiddenContext(),
        evaluated_at=NOW.replace(hour=19),
    )

    assert result is expected


def _failed_attempt(layer: str, attempt: int, elapsed: int) -> SimpleNamespace:
    # 23 日实际运行标签和结束时间语义。恢复键按已确认的日键加尝试编号。
    name = f"{layer}_etf_mins_update"
    key = f"{name}:{TRADE_DATE}"
    return SimpleNamespace(
        dagster_run=SimpleNamespace(
            run_id=f"auto-{attempt}",
            job_name=name + "_job",
            tags={
                PARTITION_NAME_TAG: TRADE_DATE,
                SENSOR_NAME_TAG: name + "_job_sensor",
                RUN_KEY_TAG: key if attempt == 1 else f"{key}:{attempt}",
            },
            status=dg.DagsterRunStatus.FAILURE,
            is_finished=True,
            parent_run_id=None,
            root_run_id=None,
        ),
        end_time=NOW.timestamp() - elapsed,
    )


def _failed_context(monkeypatch, tmp_path, layer, attempts, elapsed):
    context = _context()
    context.resources.lake_root.root = lambda: tmp_path / "lake"
    monkeypatch.setattr(paths, "DEFAULT_LAKE_STAGING_ROOT", str(tmp_path / "stage"))
    records = [
        _failed_attempt(layer, i, elapsed + (attempts - i) * 600)
        for i in range(attempts, 0, -1)
    ]
    context.instance.get_run_records = lambda **kwargs: records
    # Mirror the engine error from dagster/_grpc/impl.py, before RUN_START.
    event = SimpleNamespace(
        message="Could not load job definition.",
        event_specific_data=SimpleNamespace(error=ImportError()),
    )
    error = SimpleNamespace(event_log_entry=SimpleNamespace(dagster_event=event))

    def events(run_id, *, of_type, limit, ascending=True):
        assert run_id == f"auto-{attempts}"
        if of_type == dg.DagsterEventType.ENGINE_EVENT:
            assert limit == 3 and not ascending
            return SimpleNamespace(records=[error])
        assert limit == 1
        assert dg.DagsterEventType.RUN_START in of_type
        assert dg.DagsterEventType.STEP_START in of_type
        assert dg.DagsterEventType.ASSET_MATERIALIZATION in of_type
        assert dg.DagsterEventType.ASSET_CHECK_EVALUATION in of_type
        return SimpleNamespace(records=[])

    context.engine_error = event
    context.instance.get_records_for_run = events
    return context


@pytest.mark.parametrize("attempts,source_ready", [(0, True), (1, True), (1, False)])
@pytest.mark.parametrize("later_listing", [False, True])
def test_raw_sensor_uses_one_coverage_result_after_batch_readiness(
    monkeypatch,
    tmp_path: Path,
    attempts: int,
    source_ready: bool,
    later_listing: bool,
) -> None:  # type: ignore[no-untyped-def]
    context = _failed_context(monkeypatch, tmp_path, "raw", attempts, 600)
    window = _window()
    gap = build_registered_gap_status(
        expected_trade_dates=(TRADE_DATE,),
        registered_trade_dates=(TRADE_DATE,),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "_load_window_and_lineage",
        lambda *args, **kwargs: (window, (TRADE_DATE,), gap, _lineage()),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_raw_lake_readiness",
        lambda **kwargs: _batch(ready=False, materialized=False),
    )
    reference = _basic_reference(later_listing=later_listing)
    target = EtfMinsRequestableTarget(
        ts_code="510300.SH",
        list_date=date(2012, 5, 28),
        exchange="SH",
    )
    targets = (target,)
    if later_listing:
        targets += (EtfMinsRequestableTarget("159915.SZ", date(2026, 8, 31), "SZ"),)
    monkeypatch.setattr(
        etf_mins_sensor,
        "select_latest_etf_basic_snapshot_reference",
        lambda **kwargs: reference,
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "revalidate_etf_mins_basic_reference",
        lambda **kwargs: (reference, targets),
    )
    coverage = build_etf_mins_prod_coverage_reference(
        trade_date=TRADE_DATE,
        basic_reference_fingerprint=reference.reference_fingerprint,
        expected_code_count=1,
        expected_code_hash=compute_etf_mins_expected_code_hash(
            (target,), trade_date=TRADE_DATE
        ),
        frequency_coverages=(
            (source_freq, 1, 1, 0) for source_freq in ETF_MINS_SOURCE_FREQS
        ),
        coverage_observed_at=NOW.isoformat(),
    )
    coverage_calls = 0

    def ready_source(**kwargs):  # type: ignore[no-untyped-def]
        nonlocal coverage_calls
        coverage_calls += 1
        if not source_ready:
            return EtfMinsProdSourceReadiness(
                ready=False,
                reason_code="prod_etf_mins_code_coverage_incomplete",
                coverage_status=None,
                coverage_reference=None,
            )
        return EtfMinsProdSourceReadiness(
            ready=True,
            reason_code="prod_etf_mins_source_ready",
            coverage_status=None,
            coverage_reference=coverage,
        )

    monkeypatch.setattr(
        etf_mins_sensor,
        "etf_mins_prod_source_ready_for_trade_date",
        ready_source,
    )

    result = evaluate_raw_etf_mins_sensor(context, evaluated_at=NOW)  # type: ignore[arg-type]

    assert coverage_calls == 1
    if not source_ready:
        assert not result.run_requests
        assert "prod_etf_mins_code_coverage_incomplete" in result.cursor
        return
    assert len(result.run_requests or []) == 1
    assert result.run_requests[0].run_key == (
        "raw_etf_mins_update:2026-08-28:2"
        if attempts
        else "raw_etf_mins_update:2026-08-28"
    )
    assert result.run_requests[0].partition_key == TRADE_DATE
    assert len(result.run_requests[0].run_config["ops"]) == 5
    for op in result.run_requests[0].run_config["ops"].values():
        assert op["config"]["prod_coverage_reference"]["expected_code_count"] == 1
        assert op["config"]["basic_snapshot_reference"]["requestable_code_count"] == (
            2 if later_listing else 1
        )
    assert len(result.cursor.encode("utf-8")) < 2048


def test_raw_sensor_does_not_query_prod_when_existing_raw_failed(
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    context = _context()
    window = _window()
    gap = build_registered_gap_status(
        expected_trade_dates=(TRADE_DATE,),
        registered_trade_dates=(TRADE_DATE,),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "_load_window_and_lineage",
        lambda *args, **kwargs: (window, (TRADE_DATE,), gap, _lineage()),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_raw_lake_readiness",
        lambda **kwargs: _batch(ready=False, materialized=True),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "etf_mins_prod_source_ready_for_trade_date",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not query Prod")),
    )

    result = evaluate_raw_etf_mins_sensor(context, evaluated_at=NOW)  # type: ignore[arg-type]

    assert not result.run_requests
    assert "拒绝自动覆盖" in str(result.skip_reason)


def test_silver_sensor_stops_at_raw_failure_without_prod_access(
    monkeypatch,
) -> None:  # type: ignore[no-untyped-def]
    context = _context()
    window = _window()
    gap = build_registered_gap_status(
        expected_trade_dates=(TRADE_DATE,),
        registered_trade_dates=(TRADE_DATE,),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "_load_window_and_lineage",
        lambda *args, **kwargs: (window, (TRADE_DATE,), gap, _lineage()),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_raw_lake_readiness",
        lambda **kwargs: _batch(ready=False, materialized=True),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_silver_lake_readiness",
        lambda **kwargs: _batch(ready=False, materialized=False),
    )

    result = evaluate_silver_etf_mins_sensor(context, evaluated_at=NOW)  # type: ignore[arg-type]

    assert not result.run_requests
    assert "不越过" in str(result.skip_reason)


def test_minute_readiness_contract_has_no_check_history_or_instance_dependency() -> (
    None
):
    readiness_source = getsource(etf_mins_sensor.batch_etf_mins_raw_lake_readiness)
    silver_source = getsource(evaluate_silver_etf_mins_sensor)

    assert "get_asset_check_execution_history" not in readiness_source
    assert "fetch_materializations" not in readiness_source
    assert (
        "instance"
        not in signature(etf_mins_sensor.batch_etf_mins_raw_lake_readiness).parameters
    )
    assert "prod_postgres" not in silver_source
    assert "etf_mins_prod_source_ready_for_trade_date" not in silver_source


def test_load_failure_uses_native_dagster_history(monkeypatch, tmp_path):
    """Reproduce dagster/_grpc/impl.py's worker events without running the job."""
    monkeypatch.setattr(paths, "DEFAULT_LAKE_STAGING_ROOT", str(tmp_path / "stage"))

    @dg.job(name="raw_etf_mins_update_job")
    def job():
        pass

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        run = instance.create_run_for_job(
            job,
            tags={
                PARTITION_NAME_TAG: "2026-12-23",
                SENSOR_NAME_TAG: "raw_etf_mins_update_job_sensor",
                RUN_KEY_TAG: "raw_etf_mins_update:2026-12-23",
            },
        )
        instance.report_engine_event("Started process for run (pid: 1).", run)
        try:
            raise ImportError("cannot import name 'request_failure_facts'")
        except ImportError:
            instance.report_engine_event(
                "Could not load job definition.",
                run,
                EngineEventData.engine_error(
                    serializable_error_info_from_exc_info(sys.exc_info())
                ),
            )
        instance.report_run_failed(run)
        instance.report_engine_event("Process for run exited (pid: 1).", run)
        end = instance.get_run_record_by_id(run.run_id).end_time
        for elapsed, attempt in [(599, None), (600, 2), (601, 2)]:
            decision = select_etf_mins_attempt(
                instance=instance,
                lake_root=tmp_path / "lake",
                layer="raw",
                trade_date="2026-12-23",
                now=datetime.fromtimestamp(end + elapsed, tz=NOW.tzinfo),
            )
            assert decision.attempt == attempt


def _missing_layer(monkeypatch, layer, lineage=None):
    gap = build_registered_gap_status(
        expected_trade_dates=(TRADE_DATE,), registered_trade_dates=(TRADE_DATE,)
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "_load_window_and_lineage",
        lambda *args, **kwargs: (_window(), (TRADE_DATE,), gap, lineage or _lineage()),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_raw_lake_readiness",
        lambda **kwargs: _batch(
            ready=layer == "silver", materialized=layer == "silver"
        ),
    )
    monkeypatch.setattr(
        etf_mins_sensor,
        "batch_etf_mins_silver_lake_readiness",
        lambda **kwargs: _batch(ready=False, materialized=False),
    )
    for name in (
        "select_latest_etf_basic_snapshot_reference",
        "etf_mins_prod_source_ready_for_trade_date",
    ):
        monkeypatch.setattr(
            etf_mins_sensor,
            name,
            lambda **kwargs: pytest.fail("unexpected upstream query"),
        )


@pytest.mark.parametrize(
    "attempts,elapsed,expected",
    [
        (0, 0, "silver_etf_mins_update:2026-08-28"),
        (1, 599, "etf_mins_retry_cooldown"),
        (1, 600, "silver_etf_mins_update:2026-08-28:2"),
        (2, 1799, "etf_mins_retry_cooldown"),
        (2, 1800, "silver_etf_mins_update:2026-08-28:3"),
        (3, 1800, "etf_mins_attempts_exhausted"),
        (4, 1800, "etf_mins_history_conflict"),
    ],
)
def test_silver_requests_one_stable_key_or_waits(
    monkeypatch, tmp_path, attempts, elapsed, expected
):
    _missing_layer(monkeypatch, "silver")
    context = _failed_context(monkeypatch, tmp_path, "silver", attempts, elapsed)
    history = context.instance.get_run_records()

    def records(*, filters, limit):
        assert filters.job_name == "silver_etf_mins_update_job"
        assert filters.tags == {PARTITION_NAME_TAG: TRADE_DATE}
        assert limit == 4
        return history

    context.instance.get_run_records = records
    for _ in range(2):
        result = evaluate_silver_etf_mins_sensor(context, evaluated_at=NOW)
        if expected.startswith("silver_"):
            (request,) = result.run_requests
            assert request.partition_key == TRADE_DATE
            assert request.run_key == expected and not request.run_config
            assert (
                "retry_load_failure" if attempts else "request_run"
            ) in result.cursor
        else:
            assert not result.run_requests and expected in result.cursor


@pytest.mark.parametrize(
    "case,reason",
    [
        ("active", "etf_mins_run_active"),
        ("success", "etf_mins_history_conflict"),
        ("canceled", "etf_mins_history_conflict"),
        ("manual", "etf_mins_history_conflict"),
        ("other_sensor", "etf_mins_history_conflict"),
        ("reexecution", "etf_mins_history_conflict"),
        ("wrong_key", "etf_mins_history_conflict"),
        ("missing_end", "etf_mins_history_conflict"),
        ("missing_first", "etf_mins_history_conflict"),
        ("running_step", "etf_mins_failure_requires_review"),
        ("other_failure", "etf_mins_failure_requires_review"),
        ("no_error", "etf_mins_failure_requires_review"),
        ("no_event", "etf_mins_failure_requires_review"),
        ("raw_file", "etf_mins_partial_files"),
        ("silver_file", "etf_mins_partial_files"),
        ("candidate", "etf_mins_candidate_exists"),
        ("materialized", "etf_mins_partial_materialization"),
        ("cooldown", "etf_mins_retry_cooldown"),
    ],
)
def test_no_automatic_takeover_or_prod_query(monkeypatch, tmp_path, case, reason):
    layer = "silver" if case == "silver_file" else "raw"
    context = _failed_context(
        monkeypatch, tmp_path, layer, 1, 599 if case == "cooldown" else 600
    )
    (record,) = context.instance.get_run_records()
    run = record.dagster_run
    lineage = _lineage()
    if case == "active":
        run.status = dg.DagsterRunStatus.STARTED
        run.is_finished = False
    elif case == "success":
        run.status = dg.DagsterRunStatus.SUCCESS
    elif case == "canceled":
        run.status = dg.DagsterRunStatus.CANCELED
    elif case == "manual":
        del run.tags[SENSOR_NAME_TAG]
        del run.tags[RUN_KEY_TAG]
    elif case == "other_sensor":
        run.tags[SENSOR_NAME_TAG] = "another_sensor"
    elif case == "reexecution":
        run.parent_run_id = "parent"
    elif case == "wrong_key":
        run.tags[RUN_KEY_TAG] = "raw_etf_mins_update:2026-08-27"
    elif case == "missing_first":
        run.tags[RUN_KEY_TAG] = "raw_etf_mins_update:2026-08-28:2"
    elif case == "missing_end":
        record.end_time = None
    elif case == "running_step":
        context.instance.get_records_for_run = lambda *args, **kwargs: SimpleNamespace(
            records=[object()]
        )
    elif case == "no_event":
        context.instance.get_records_for_run = lambda *args, **kwargs: SimpleNamespace(
            records=[]
        )
    elif case == "other_failure":
        context.engine_error.message = "Error while loading environment variables."
    elif case == "no_error":
        context.engine_error.event_specific_data.error = None
    elif case == "materialized":
        lineage.evidences_by_partition_and_freq[(TRADE_DATE, "5min")] = object()
    elif case in {"candidate", "raw_file", "silver_file"}:
        if case == "candidate":
            path = paths.etf_mins_staging_path(
                tmp_path / "stage", run.run_id, layer, 60, TRADE_DATE
            )
        else:
            target = (
                paths.silver_etf_mins_path
                if layer == "silver"
                else paths.raw_etf_mins_path
            )
            path = target(tmp_path / "lake", 60, TRADE_DATE)
        path.parent.mkdir(parents=True)
        path.touch()

    _missing_layer(monkeypatch, layer, lineage)
    evaluate = (
        evaluate_raw_etf_mins_sensor
        if layer == "raw"
        else evaluate_silver_etf_mins_sensor
    )
    result = evaluate(context, evaluated_at=NOW)
    assert not result.run_requests and reason in result.cursor
