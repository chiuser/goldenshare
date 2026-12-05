from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace

import dagster as dg

from orchestrator.defs.io.limit_list_d import LimitListStore
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.sensors import limit_list_d_sensor as sensor

DAYS = ("2026-12-01", "2026-12-02")


def test_sensor_is_disabled_and_selects_only_the_oldest_gap(tmp_path, monkeypatch):
    assert (
        sensor.raw_limit_list_d_update_job_sensor.default_status
        == dg.DefaultSensorStatus.STOPPED
    )
    store = LimitListStore((tmp_path / "lake").resolve())
    path = silver_trade_calendar_path(store.root)
    path.parent.mkdir(parents=True)
    path.touch()
    monkeypatch.setattr(sensor, "is_sse_open_day", lambda *_: True)
    monkeypatch.setattr(
        sensor,
        "load_expected_trade_date_window",
        lambda *_, **__: SimpleNamespace(expected_trade_dates=DAYS),
    )
    monkeypatch.setattr(
        sensor,
        "_delivery_states",
        lambda *args: {day: ["missing", "missing"] for day in DAYS},
    )
    instance = SimpleNamespace(
        get_dynamic_partitions=lambda _: DAYS, get_runs=lambda **_: []
    )
    resources = SimpleNamespace(
        lake_root=SimpleNamespace(
            root=lambda: store.root, ensure_available_for_run=lambda: None
        ),
        duckdb=SimpleNamespace(connect=nullcontext),
    )
    context = SimpleNamespace(instance=instance, resources=resources)
    before = datetime(2026, 12, 2, 19, 29, tzinfo=sensor.BEIJING)
    after = datetime(2026, 12, 2, 19, 30, tzinfo=sensor.BEIJING)
    assert isinstance(sensor.evaluate_limit_list_d(context, before), dg.SkipReason)
    result = sensor.evaluate_limit_list_d(context, after)
    assert [run.partition_key for run in result.run_requests] == [DAYS[0]]
    assert result.run_requests[0].run_key == sensor.build_asset_update_run_key(
        subject="raw_limit_list_d", unit_id=DAYS[0]
    )
    instance.get_runs = lambda **_: [
        SimpleNamespace(status=dg.DagsterRunStatus.FAILURE)
    ]
    assert not sensor.evaluate_limit_list_d(context, after).run_requests
    instance.get_dynamic_partitions = lambda _: DAYS[1:]
    assert (
        "未注册"
        in sensor.evaluate_limit_list_d(context, after).skip_reason.skip_message
    )
    monkeypatch.setattr(sensor, "is_sse_open_day", lambda *_: False)
    assert "休市" in sensor.evaluate_limit_list_d(context, after).skip_message


def test_batch_readiness_requires_checks_bound_to_current_events(tmp_path):
    store = LimitListStore((tmp_path / "lake").resolve())
    calls = []
    paths = {}
    for layer, asset, _ in sensor.LAYERS:
        path = store.target(DAYS[0], layer)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"test fixture")
        paths[asset] = path
    check_target = {}

    def checks(keys, *, partition_keys):
        calls.append(("checks", len(keys), tuple(partition_keys)))
        return [
            SimpleNamespace(
                check_key=key,
                partition_key=DAYS[0],
                latest_execution_status=SimpleNamespace(value="SUCCEEDED"),
                latest_target_materialization_storage_id=check_target.get(
                    key.asset_key.to_user_string(), 15
                ),
            )
            for key in keys
        ]

    def ids(asset_key, _event, *, partitions):
        calls.append(("ids", len(partitions)))
        return {DAYS[0]: 15}

    def fetch(filters, *, limit):
        calls.append(("events", limit))
        stat = paths[filters.asset_key.to_user_string()].stat()
        return SimpleNamespace(
            records=[
                SimpleNamespace(
                    partition_key=DAYS[0],
                    asset_materialization=SimpleNamespace(
                        metadata={
                            "goldenshare/file_size": dg.IntMetadataValue(stat.st_size),
                            "goldenshare/file_mtime_ns": dg.IntMetadataValue(
                                stat.st_mtime_ns
                            ),
                        }
                    ),
                )
            ]
        )

    instance = SimpleNamespace(
        event_log_storage=SimpleNamespace(
            get_asset_check_partition_info=checks,
            get_latest_storage_id_by_partition=ids,
        ),
        fetch_materializations=fetch,
    )
    assert sensor._delivery_states(instance, store, DAYS) == {
        DAYS[0]: ["ready", "ready"],
        DAYS[1]: ["missing", "missing"],
    }
    assert calls == [
        ("checks", 2, DAYS),
        ("ids", 2),
        ("events", 1),
        ("ids", 2),
        ("events", 1),
    ]
    check_target[sensor.LAYERS[1][1]] = 14
    assert sensor._delivery_states(instance, store, DAYS)[DAYS[0]] == [
        "ready",
        "conflict",
    ]
