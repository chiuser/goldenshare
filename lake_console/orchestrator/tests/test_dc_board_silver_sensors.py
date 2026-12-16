import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.asset_guards.bounded_continuity import (
    ContinuityBatchReadiness,
    ContinuityDateReadiness,
    ContinuityExpectedDateWindow,
    build_registered_gap_status,
)
from orchestrator.defs.assets import dc_board_silver as assets
from orchestrator.defs.checks import dc_board_silver_checks as checks
from orchestrator.defs.jobs import dc_board_silver as jobs
from orchestrator.defs.paths import silver_dc_index_path
from orchestrator.defs.sensors import dc_board_silver_sensor
from tests.test_dc_board_quote_coverage import IsolatedDuckDB, write_calendar
from tests.test_dc_board_raw_io import _daily_row, _index_row, _member_row
from tests.test_dc_board_run_recovery import Instance, record
from tests.test_dc_board_silver import _write_valid_raw


class _FakeInstance:
    def __init__(self, registered):
        self.registered = tuple(registered)

    def get_dynamic_partitions(self, _name):
        return list(self.registered)

    def get_run_records(self, *, filters, limit):
        assert limit in (2, 21)
        return []

    def get_event_records(self, *_args, **_kwargs):
        raise AssertionError("Silver board sensors must not read Dagster event history")


class _FakeDuckDB:
    def __init__(self):
        self.connection_count = 0

    def connect(self):
        self.connection_count += 1

        class _Context:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        return _Context()


def _context(registered):
    duckdb = _FakeDuckDB()
    return SimpleNamespace(
        instance=_FakeInstance(registered),
        resources=SimpleNamespace(
            lake_root=SimpleNamespace(
                ensure_available_for_run=lambda: None,
                root=lambda: Path("/tmp/dc-board-silver-test"),
            ),
            duckdb=duckdb,
        ),
        duckdb_resource=duckdb,
    )


def _window_and_gap(registered):
    window = ContinuityExpectedDateWindow(
        expected_trade_dates=("2026-07-14", "2026-07-15"),
        min_trade_date="2024-12-20",
        max_trade_date="2026-07-15",
        evaluated_at=datetime.now(dc_board_silver_sensor.CN_A_SENSOR_TIMEZONE),
        window_limit=10,
    )
    return (
        window,
        tuple(registered),
        build_registered_gap_status(
            expected_trade_dates=window.expected_trade_dates,
            registered_trade_dates=registered,
        ),
    )


def _batch(statuses):
    return ContinuityBatchReadiness(
        expected_trade_dates=tuple(statuses),
        statuses_by_trade_date=statuses,
        elapsed_ms=3,
        scanned_file_count=sum(status.materialized for status in statuses.values()),
    )


def _ready(date):
    return ContinuityDateReadiness(
        trade_date=date,
        ready=True,
        materialized=True,
        checks_passed=True,
        reason="ready",
    )


def _missing(date, check_name):
    return ContinuityDateReadiness(
        trade_date=date,
        ready=False,
        materialized=False,
        checks_passed=False,
        reason="file is missing",
        missing_check_names=(check_name,),
    )


def _failed(date, check_name):
    return ContinuityDateReadiness(
        trade_date=date,
        ready=False,
        materialized=True,
        checks_passed=False,
        reason="core checks failed",
        failed_check_names=(check_name,),
    )


def _evaluate(context, raw_batch, silver_batch):
    return dc_board_silver_sensor._evaluate_silver_sensor(
        context,
        evaluated_at=datetime.now(dc_board_silver_sensor.CN_A_SENSOR_TIMEZONE),
        sensor_name="silver_dc_index_update_job_sensor",
        job_name="silver_dc_index_update_job",
        min_trade_date="2024-12-20",
        raw_reader=lambda **_kwargs: raw_batch,
        silver_reader=lambda **_kwargs: silver_batch,
        partition_set="cn_a_dc_index_trade_days",
    )


def test_silver_sensor_requests_first_gap_when_raw_frontier_covers_it(monkeypatch) -> None:
    context = _context(("2026-07-14", "2026-07-15"))
    monkeypatch.setattr(
        dc_board_silver_sensor,
        "_load_window",
        lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")),
    )
    raw = _batch({"2026-07-14": _ready("2026-07-14"), "2026-07-15": _ready("2026-07-15")})
    silver = _batch(
        {
            "2026-07-14": _missing("2026-07-14", "silver_dc_index_core_check"),
            "2026-07-15": _ready("2026-07-15"),
        }
    )
    result = _evaluate(context, raw, silver)
    assert len(result.run_requests) == 1
    assert result.run_requests[0].partition_key == "2026-07-14"
    assert result.run_requests[0].run_key == "silver_dc_index_update:2026-07-14"
    assert context.duckdb_resource.connection_count == 1
    assert len(result.cursor.encode("ascii")) < 8192


def test_silver_sensor_blocks_when_raw_is_not_ready_at_target(monkeypatch) -> None:
    context = _context(("2026-07-14", "2026-07-15"))
    monkeypatch.setattr(
        dc_board_silver_sensor,
        "_load_window",
        lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")),
    )
    raw = _batch(
        {
            "2026-07-14": _missing("2026-07-14", "raw_tushare_dc_index_core_check"),
            "2026-07-15": _ready("2026-07-15"),
        }
    )
    silver = _batch(
        {
            "2026-07-14": _missing("2026-07-14", "silver_dc_index_core_check"),
            "2026-07-15": _ready("2026-07-15"),
        }
    )
    result = _evaluate(context, raw, silver)
    assert not result.run_requests
    assert "raw_not_ready" in result.cursor


def test_silver_sensor_can_process_earlier_gap_when_raw_issue_is_later(monkeypatch) -> None:
    context = _context(("2026-07-14", "2026-07-15"))
    monkeypatch.setattr(
        dc_board_silver_sensor,
        "_load_window",
        lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")),
    )
    raw = _batch(
        {
            "2026-07-14": _ready("2026-07-14"),
            "2026-07-15": _missing("2026-07-15", "raw_tushare_dc_index_core_check"),
        }
    )
    silver = _batch(
        {
            "2026-07-14": _missing("2026-07-14", "silver_dc_index_core_check"),
            "2026-07-15": _ready("2026-07-15"),
        }
    )
    result = _evaluate(context, raw, silver)
    assert len(result.run_requests) == 1
    assert result.run_requests[0].partition_key == "2026-07-14"


def test_silver_sensor_does_not_overwrite_materialized_failed_partition(monkeypatch) -> None:
    context = _context(("2026-07-14", "2026-07-15"))
    monkeypatch.setattr(
        dc_board_silver_sensor,
        "_load_window",
        lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")),
    )
    raw = _batch({"2026-07-14": _ready("2026-07-14"), "2026-07-15": _ready("2026-07-15")})
    silver = _batch(
        {
            "2026-07-14": _failed("2026-07-14", "silver_dc_index_core_check"),
            "2026-07-15": _ready("2026-07-15"),
        }
    )
    result = _evaluate(context, raw, silver)
    assert not result.run_requests
    assert "silver_materialized_check_failed" in result.cursor


def test_silver_sensor_skips_registered_gap_without_batch_scan(monkeypatch) -> None:
    context = _context(())
    monkeypatch.setattr(
        dc_board_silver_sensor,
        "_load_window",
        lambda *args, **kwargs: _window_and_gap(()),
    )
    calls = []

    def _unexpected(**_kwargs):
        calls.append(True)
        raise AssertionError("readiness must not run before registered-gap gate")

    result = dc_board_silver_sensor._evaluate_silver_sensor(
        context,
        evaluated_at=datetime.now(dc_board_silver_sensor.CN_A_SENSOR_TIMEZONE),
        sensor_name="silver_dc_index_update_job_sensor",
        job_name="silver_dc_index_update_job",
        min_trade_date="2024-12-20",
        raw_reader=_unexpected,
        silver_reader=_unexpected,
        partition_set="cn_a_dc_index_trade_days",
    )
    assert not result.run_requests
    assert calls == []


@pytest.mark.parametrize("status", [dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED,
    dg.DagsterRunStatus.SUCCESS, dg.DagsterRunStatus.QUEUED, dg.DagsterRunStatus.CANCELING])
def test_silver_stops_on_own_failure_cancel_contradiction_or_manual_active(monkeypatch, status):
    context = _context(("2026-07-14", "2026-07-15"))
    stored = record(manual=True, job="silver_dc_index_update_job", status=status)
    instance = Instance(records=[] if status in (dg.DagsterRunStatus.QUEUED, dg.DagsterRunStatus.CANCELING) else [stored],
        active=[stored] if status in (dg.DagsterRunStatus.QUEUED, dg.DagsterRunStatus.CANCELING) else [])
    instance.get_records_for_run = lambda *_args, **_kwargs: pytest.fail("Silver must not request retry failure facts")
    context.instance = instance
    monkeypatch.setattr(dc_board_silver_sensor, "_load_window", lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")))
    raw = _batch({"2026-07-14": _ready("2026-07-14"), "2026-07-15": _ready("2026-07-15")})
    silver = _batch({"2026-07-14": _missing("2026-07-14", "silver_dc_index_core_check"), "2026-07-15": _ready("2026-07-15")})
    result = _evaluate(context, raw, silver)
    assert not result.run_requests
    assert any(reason in result.cursor for reason in ("failed_requires_review", "canceled_requires_review", "success_file_missing", "active_run"))


def test_silver_ready_files_take_priority_over_old_failure(monkeypatch):
    context = _context(("2026-07-14", "2026-07-15"))
    context.instance.get_run_records = lambda **_: pytest.fail("ready Silver must not query runs")
    monkeypatch.setattr(dc_board_silver_sensor, "_load_window", lambda *args, **kwargs: _window_and_gap(("2026-07-14", "2026-07-15")))
    ready = _batch({"2026-07-14": _ready("2026-07-14"), "2026-07-15": _ready("2026-07-15")})
    result = _evaluate(context, ready, ready)
    assert not result.run_requests and "all_ready" in result.cursor


DAY = "2026-07-14"
NEXT = "2026-07-15"
INDEX_SET = "cn_a_dc_index_trade_days"


@pytest.fixture(params=["member", "daily"])
def downstream(request, tmp_path, monkeypatch):
    """Use the decorated sensors, an isolated instance and the real calendar reader."""
    kind = request.param
    sensor = getattr(dc_board_silver_sensor, f"silver_dc_{kind}_update_job_sensor")
    monkeypatch.setattr(dc_board_silver_sensor, "datetime",
                        SimpleNamespace(now=lambda tz: datetime(2026, 7, 15, 16, tzinfo=tz)))
    write_calendar(tmp_path, [DAY, NEXT])
    resources = {
        "duckdb": IsolatedDuckDB(),
        "lake_root": SimpleNamespace(root=lambda: tmp_path, ensure_available_for_run=lambda: None),
    }
    defs = dg.Definitions(
        assets=[getattr(assets, f"silver_dc_{kind}")],
        asset_checks=[getattr(checks, f"silver_dc_{kind}_core_check")],
        jobs=[getattr(jobs, f"silver_dc_{kind}_update_job")],
        resources=resources,
    )
    with dg.DagsterInstance.ephemeral() as instance, dg.partition_loading_context(
        dynamic_partitions_store=instance
    ):
        instance.add_dynamic_partitions(f"cn_a_dc_{kind}_trade_days", [DAY, NEXT])
        with dg.build_sensor_context(
            instance=instance, resources=resources, repository_def=defs.get_repository_def()
        ) as context:
            yield kind, sensor.evaluate_tick, context


def _raw_inputs(root, kind):
    # Raw schemas from asset_column_schemas.py and the existing three-category source fixture.
    boards = [("行业板块", "BK0001.DC"), ("概念板块", "BK0002.DC"), ("地域板块", "BK0003.DC")]
    _write_valid_raw(root, "dc_index", [tuple(_index_row(t, c).values()) for t, c in boards])
    rows = [_member_row(c) if kind == "member" else _daily_row(t, c) for t, c in boards]
    _write_valid_raw(root, f"dc_{kind}", [tuple(row.values()) for row in rows])


def _assert_index_skip(result, kind, reason):
    assert not result.run_requests
    assert DAY in result.skip_message
    cursor = json.loads(result.cursor)
    assert cursor["decision"] == "skip" and cursor["target_date"] == DAY
    assert (cursor["selected_count"], cursor["blocked_count"], cursor["sample_keys"]) == (0, 1, [])
    assert cursor["details"]["reason_code"] == reason
    assert cursor["details"]["blocked_component"] == "silver_dc_index"
    assert cursor["details"]["partition_set"] == f"cn_a_dc_{kind}_trade_days"
    assert len(result.cursor.encode("utf-8")) < 8192
    assert len(json.dumps(cursor, ensure_ascii=True).encode("ascii")) < 8192


def test_downstream_waits_for_target_index_then_requests_earliest_gap(downstream, tmp_path, monkeypatch):
    # Same missing-list order as 2026-12-03. The later Raw gap must not block the earlier day.
    kind, sensor, context = downstream
    _raw_inputs(tmp_path, kind)
    context.instance.add_dynamic_partitions(INDEX_SET, [DAY])
    calls = []
    read = dc_board_silver_sensor.batch_silver_dc_index_lake_readiness

    def read_index(**kwargs):
        calls.append((kwargs["expected_trade_dates"], kwargs["registered_trade_days"]))
        return read(**kwargs)

    monkeypatch.setattr(dc_board_silver_sensor, "batch_silver_dc_index_lake_readiness", read_index)
    _assert_index_skip(sensor(context), kind, "upstream_index_not_ready")
    assert not silver_dc_index_path(tmp_path, DAY).exists()
    assets.write_silver_dc_index_partition(lake_root_path=tmp_path, duckdb=IsolatedDuckDB(), partition_key=DAY)
    result = sensor(context)
    (request,) = result.run_requests
    assert request.partition_key == DAY
    assert json.loads(result.cursor)["details"]["job_name"] == f"silver_dc_{kind}_update_job"
    assert request.run_key == f"silver_dc_{kind}_update:2026-07-14"
    assert len(result.cursor.encode("ascii")) < 8192
    assert context.resources.duckdb.connections == 2
    assert calls == [((DAY,), (DAY,))] * 2

    # Persist the actual key in this ephemeral instance without launching the job.
    context.instance.create_run_for_job(
        context.repository_def.get_job(f"silver_dc_{kind}_update_job"),
        tags={**request.tags, "dagster/run_key": request.run_key},
    )
    monkeypatch.setattr(context.instance, "has_dynamic_partition", _unexpected_lookup)
    blocked = sensor(context)
    assert not blocked.run_requests
    assert json.loads(blocked.cursor)["details"]["reason_code"] == "active_run"
    assert len(calls) == 2


def _unexpected_lookup(*args, **kwargs):
    pytest.fail("No extra board list lookup is allowed here")


def test_downstream_requires_own_index_registration_before_reading(downstream, tmp_path, monkeypatch):
    kind, sensor, context = downstream
    _raw_inputs(tmp_path, kind)
    assets.write_silver_dc_index_partition(
        lake_root_path=tmp_path, duckdb=IsolatedDuckDB(), partition_key=DAY
    )
    context.instance.add_dynamic_partitions(INDEX_SET, [NEXT])
    monkeypatch.setattr(dc_board_silver_sensor, "batch_silver_dc_index_lake_readiness", _unexpected_lookup)
    _assert_index_skip(sensor(context), kind, "missing_registered_partition")

    def unavailable(*args, **kwargs):
        raise OSError("registration lookup failed")

    monkeypatch.setattr(context.instance, "has_dynamic_partition", unavailable)
    _assert_index_skip(sensor(context), kind, "scan_error")


def test_downstream_never_treats_a_request_error_as_a_list_delay(downstream, tmp_path, monkeypatch):
    kind, sensor, context = downstream
    _raw_inputs(tmp_path, kind)
    context.instance.add_dynamic_partitions(INDEX_SET, [DAY])
    assets.write_silver_dc_index_partition(
        lake_root_path=tmp_path, duckdb=IsolatedDuckDB(), partition_key=DAY
    )

    def broken_request(**kwargs):
        raise ValueError("invalid request")

    monkeypatch.setattr(dc_board_silver_sensor, "build_run_request", broken_request)
    with pytest.raises(ValueError, match="invalid request"):
        sensor(context)


@pytest.mark.parametrize("error", ["empty", "wrong_date", "duplicate", "unreadable"])
def test_downstream_rejects_invalid_index_file(downstream, tmp_path, error):
    kind, sensor, context = downstream
    _raw_inputs(tmp_path, kind)
    context.instance.add_dynamic_partitions(INDEX_SET, [DAY, NEXT])
    path = silver_dc_index_path(tmp_path, DAY)
    assets.write_silver_dc_index_partition(
        lake_root_path=tmp_path, duckdb=IsolatedDuckDB(), partition_key=DAY
    )
    original = path.rename(tmp_path / "original.parquet")
    if error == "unreadable":
        path.write_bytes(b"broken")
    else:
        query = {
            "empty": "SELECT * FROM boards LIMIT 0",
            "wrong_date": "SELECT * REPLACE (DATE '2026-07-15' AS trade_date) FROM boards",
            "duplicate": "SELECT * FROM boards UNION ALL SELECT * FROM boards",
        }[error]
        with IsolatedDuckDB().connect() as connection:
            connection.execute(
                "CREATE TEMP TABLE boards AS SELECT * FROM read_parquet(?)", [str(original)]
            )
            connection.execute(f"COPY ({query}) TO ? (FORMAT PARQUET)", [str(path)])
    before = path.read_bytes()
    reason = "scan_error" if error == "unreadable" else "materialized_check_failed"
    _assert_index_skip(sensor(context), kind, reason)
    assert path.read_bytes() == before


@pytest.mark.parametrize("reason", [
    "missing_registered_partition", "raw_not_ready", "silver_materialized_check_failed",
    "all_ready", "failed_requires_review",
])
def test_downstream_early_exit_never_queries_index(downstream, monkeypatch, reason):
    kind, sensor, context = downstream
    monkeypatch.setattr(context.instance, "has_dynamic_partition", _unexpected_lookup)
    monkeypatch.setattr(dc_board_silver_sensor, "batch_silver_dc_index_lake_readiness", _unexpected_lookup)
    if reason == "missing_registered_partition":
        context.instance.delete_dynamic_partition(f"cn_a_dc_{kind}_trade_days", DAY)
    raw = {DAY: _ready(DAY), NEXT: _ready(NEXT)}
    silver = dict(raw)
    if reason != "all_ready":
        silver[DAY] = _missing(DAY, f"silver_dc_{kind}_core_check")
    if reason == "raw_not_ready":
        raw[DAY] = _missing(DAY, f"raw_tushare_dc_{kind}_core_check")
    elif reason == "silver_materialized_check_failed":
        silver[DAY] = _failed(DAY, f"silver_dc_{kind}_core_check")
    elif reason == "failed_requires_review":
        failed = record(job=f"silver_dc_{kind}_update_job", legacy=True)
        monkeypatch.setattr(context.instance, "get_run_records", Instance([failed]).get_run_records)
    monkeypatch.setattr(dc_board_silver_sensor, f"batch_raw_dc_{kind}_lake_readiness",
                        lambda **kwargs: _batch(raw))
    monkeypatch.setattr(dc_board_silver_sensor, f"batch_silver_dc_{kind}_lake_readiness",
                        lambda **kwargs: _batch(silver))
    result = sensor(context)
    assert not result.run_requests
    assert json.loads(result.cursor)["details"]["reason_code"] == reason
