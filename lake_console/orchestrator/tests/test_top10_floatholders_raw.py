"""Isolated Dagster, native HTTP adapter with a fake connection, and temporary Parquet."""

import io
import json
import os
from datetime import date, datetime
from itertools import pairwise

import dagster as dg
import duckdb
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs import top10_floatholders_execution as execution
from orchestrator.defs.assets.top10_floatholders import raw_tushare_top10_floatholders
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.checks.top10_floatholders_checks import (
    raw_tushare_top10_floatholders_contract_check,
)
from orchestrator.defs.jobs.top10_floatholders import (
    raw_top10_floatholders_history_job,
    raw_top10_floatholders_update_job,
)
from orchestrator.defs.paths import (
    raw_top10_floatholders_path,
    raw_top10_floatholders_workdir,
    silver_stock_basic_path,
    silver_stock_identity_map_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.top10_floatholders import (
    CHINA_TIME,
    disclosure_periods,
)
from orchestrator.defs.sensors import top10_floatholders_sensor as sensor_module
from orchestrator.defs.sensors.readiness import (
    SILVER_STOCK_BASIC_READINESS_SPEC,
    SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC,
    SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
)
from orchestrator.tushare_download import http_transport

ASSET = "raw_tushare_top10_floatholders"
ANNUAL, Q1 = "2026-12-31", "2027-03-31"
FIELDS = [
    "ts_code",
    "ann_date",
    "end_date",
    "holder_name",
    "hold_amount",
    "hold_ratio",
    "hold_float_ratio",
    "hold_change",
    "holder_type",
]
BUDGET = {
    "account_requests_per_minute": 260,
    "allocated_daily_requests": 20,
    "max_requests": 20,
    "download_seconds": 20,
    "run_seconds": 90,
    "staging_bytes": 32 * 1024**2,
    "memory_limit": "128MB",
}


def _write_input(path, table_columns, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(f"CREATE TEMP TABLE fixture ({table_columns})")
        placeholders = ",".join("?" for _ in values[0])
        connection.executemany(f"INSERT INTO fixture VALUES ({placeholders})", values)
        connection.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(path)])


def _snapshot(instance, spec, path, *, passed=True):
    instance.report_runless_asset_event(
        dg.AssetMaterialization(
            spec.asset_key,
            metadata={"goldenshare/audit_file_version": stat_version(path)},
        )
    )
    target = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=spec.asset_key),
        limit=1,
    ).records[0]
    for name in spec.blocking_check_names:
        instance.report_runless_asset_event(
            dg.AssetCheckEvaluation(
                spec.asset_key,
                name,
                passed,
                blocking=True,
                target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                    storage_id=target.storage_id,
                    run_id=target.run_id,
                    timestamp=target.timestamp,
                ),
            )
        )


def _row(code, day, name="股东－甲"):
    return [code, "20270430", day, name, 9007199254740993, 1.2345, None, 0, None]


def _raw_file(root, period, rows):
    path = raw_top10_floatholders_path(root, period)
    _write_input(path, ",".join(f"{name} VARCHAR" for name in FIELDS), rows)
    return path


class _Response(io.BytesIO):
    status = 200
    chunked = False

    def getheader(self, _key):
        return None

    def isclosed(self):
        return self.closed


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    instance = dg.DagsterInstance.ephemeral()
    specs = (
        SILVER_STOCK_BASIC_READINESS_SPEC,
        SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
        SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC,
    )
    definitions = dg.Definitions(
        assets=[
            raw_tushare_top10_floatholders,
            *(dg.AssetSpec(spec.asset_key) for spec in specs),
        ],
        jobs=[raw_top10_floatholders_history_job, raw_top10_floatholders_update_job],
        asset_checks=[raw_tushare_top10_floatholders_contract_check],
        resources={"lake_root": LakeRootResource(root_path=str(root))},
    )
    listed = silver_stock_basic_path(root)
    stocks = [("600000.SH",), ("600001.SH",), ("600941.SH",)]
    _write_input(listed, "ts_code VARCHAR", stocks)
    _snapshot(instance, specs[0], listed)
    lifecycle = silver_stock_lifecycle_path(root)
    _write_input(
        lifecycle,
        "ts_code VARCHAR, list_status VARCHAR",
        [
            *((code, "L") for (code,) in stocks),
            ("002731.SZ", "D"),
            ("835305.BJ", "L"),
            ("920305.BJ", "L"),
        ],
    )
    _snapshot(instance, specs[1], lifecycle)
    identities = silver_stock_identity_map_path(root)
    _write_input(
        identities,
        "source_ts_code VARCHAR, latest_ts_code VARCHAR",
        [
            ("835305.BJ", "920305.BJ"),
            ("920305.BJ", "920305.BJ"),
        ],
    )
    _snapshot(instance, specs[2], identities)
    clock = {"now": datetime(2027, 5, 15, 23, 59, 59, tzinfo=CHINA_TIME)}
    monkeypatch.setattr(execution, "now_china", lambda: clock["now"])
    monkeypatch.setattr(sensor_module, "now_china", lambda: clock["now"])
    monkeypatch.setenv("TUSHARE_TOKEN", "isolated-fixture")
    monkeypatch.setenv("TUSHARE_BASE_URL", "https://isolated.invalid")
    monkeypatch.setenv("DG_TOP10_FLOAT_HOLDERS_DAILY_START_AT", "00:00")
    monkeypatch.setenv("DG_TOP10_FLOAT_HOLDERS_DAILY_BUDGET", json.dumps(BUDGET))
    requests = []
    behavior = {"response": lambda _: [], "prepare": lambda: None}

    class FakeConnection:
        sock = None

        def __init__(self, host, *_args, **_kwargs):
            assert host == "isolated.invalid"
            behavior["prepare"]()

        def request(self, method, path, body, headers):
            assert method == "POST" and path == "/"
            request = json.loads(body)
            assert request["api_name"] == "top10_floatholders"
            assert request["fields"].split(",") == FIELDS
            params = request["params"]
            requests.append(params)
            response = behavior["response"](params)
            status, items = response if isinstance(response, tuple) else (200, response)
            self.response = _Response(
                json.dumps(
                    {"code": 0, "data": {"fields": FIELDS, "items": items}},
                    ensure_ascii=False,
                ).encode()
            )
            self.response.status = status

        def getresponse(self):
            return self.response

        def close(self):
            pass

    monkeypatch.setattr(http_transport.http.client, "HTTPSConnection", FakeConnection)
    yield root, instance, definitions, clock, requests, behavior
    instance.dispose()


def _daily_config(root):
    return {
        "mode": "daily",
        "budget": BUDGET,
        "business_date": "2027-05-15",
        "periods": [ANNUAL, Q1],
        "page_size": 3,
        "stock_basic_version": stat_version(silver_stock_basic_path(root)),
    }


def _run(isolated, config, *, history=False, raise_on_error=True):
    _, instance, definitions, *_ = isolated
    job = (
        raw_top10_floatholders_history_job
        if history
        else raw_top10_floatholders_update_job
    )
    return definitions.resolve_job_def(job.name).execute_in_process(
        instance=instance,
        run_config={"ops": {ASSET: {"config": config}}},
        raise_on_error=raise_on_error,
    )


def _read(root, period):
    with duckdb.connect() as connection:
        return connection.execute(
            "SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY ts_code, holder_name",
            [str(raw_top10_floatholders_path(root, period))],
        ).fetchall()


@pytest.mark.parametrize(
    ("day", "periods"),
    [
        ("2027-01-01", (ANNUAL,)),
        ("2027-03-31", (ANNUAL,)),
        ("2027-04-01", (ANNUAL, Q1)),
        ("2027-04-30", (ANNUAL, Q1)),
        ("2027-05-01", (ANNUAL, Q1)),
        ("2027-05-15", (ANNUAL, Q1)),
        ("2027-05-16", ()),
        ("2027-07-01", ("2027-06-30",)),
        ("2027-08-31", ("2027-06-30",)),
        ("2027-09-15", ("2027-06-30",)),
        ("2027-09-16", ()),
        ("2027-10-01", ("2027-09-30",)),
        ("2027-10-31", ("2027-09-30",)),
        ("2027-11-15", ("2027-09-30",)),
        ("2027-11-16", ()),
    ],
)
def test_boundaries(day, periods):
    assert disclosure_periods(date.fromisoformat(day)) == periods


def test_sensor_uses_recorded_checks_and_natural_day(isolated):
    root, instance, _, clock, requests, _ = isolated
    sensor = sensor_module.raw_top10_floatholders_update_job_sensor
    assert sensor.default_status == dg.DefaultSensorStatus.STOPPED
    ctx = dg.build_sensor_context(instance=instance)
    first = sensor(ctx)
    assert first.run_key == f"{ASSET}:2027-05-15"
    assert sensor(ctx).run_key == first.run_key
    cfg = first.run_config["ops"][ASSET]["config"]
    assert cfg["periods"] == [ANNUAL, Q1]
    assert cfg["stock_basic_version"] == stat_version(silver_stock_basic_path(root))
    path = silver_stock_basic_path(root)
    _write_input(path, "ts_code VARCHAR", [("600000.SH",)])
    _snapshot(instance, SILVER_STOCK_BASIC_READINESS_SPEC, path, passed=False)
    assert isinstance(sensor(ctx), dg.SkipReason)
    stale = _run(
        isolated,
        {**_daily_config(root), "stock_basic_version": cfg["stock_basic_version"]},
        raise_on_error=False,
    )
    assert not stale.success
    assert not requests
    clock["now"] = datetime(2027, 5, 16, 0, 0, 1, tzinfo=CHINA_TIME)
    assert isinstance(sensor(ctx), dg.SkipReason)


def test_difference_range_and_pages_can_cross_midnight(isolated):
    root, _, _, clock, requests, behavior = isolated
    _raw_file(
        root, ANNUAL, [_row(code, "20261231") for code in ("600000.SH", "600001.SH")]
    )
    _raw_file(root, Q1, [_row("600000.SH", "20270331")])

    def source(params):
        clock["now"] = datetime(2027, 5, 16, 0, 0, 1, tzinfo=CHINA_TIME)
        code = params["ts_code"]
        if code == "600001.SH":
            return [_row(code, "20270331")]
        if params["offset"] == 0:
            return [_row(code, "20270228")] * 3
        if params["offset"] == 3:
            return [_row(code, "20261231"), *([_row(code, "20270331")] * 2)]
        return []

    behavior["response"] = source
    result = _run(isolated, _daily_config(root))
    assert result.success
    assert [check.passed for check in result.get_asset_check_evaluations()] == [True]
    assert requests == [
        {"ts_code": "600001.SH", "period": "20270331", "limit": 3, "offset": 0},
        *(
            {
                "ts_code": "600941.SH",
                "start_date": "20261231",
                "end_date": "20270331",
                "limit": 3,
                "offset": offset,
            }
            for offset in (0, 3, 6)
        ),
    ]
    assert not raw_top10_floatholders_path(root, "2027-02-28").exists()
    rows = _read(root, Q1)
    assert [row[0] for row in rows] == [
        "600000.SH",
        "600001.SH",
        "600941.SH",
        "600941.SH",
    ]
    assert rows[-1][3:9] == ("股东－甲", "9007199254740993", "1.2345", None, "0", None)
    receipt = json.loads(
        (
            raw_top10_floatholders_workdir(root, result.run_id) / "result.json"
        ).read_text()
    )
    assert receipt["excluded_rows"] == 3
    assert receipt["first_request_at"].startswith("2027-05-15")
    assert receipt["finished_at"].startswith("2027-05-16")

    requests.clear()
    clock["now"] = datetime(2027, 5, 15, 23, 59, tzinfo=CHINA_TIME)
    unchanged = _run(isolated, _daily_config(root))
    assert not unchanged.get_asset_materialization_events()
    assert not requests


def test_one_sided_interval_remains_missing_next_day(isolated):
    root, _, _, clock, requests, behavior = isolated
    clock["now"] = datetime(2027, 5, 14, 12, tzinfo=CHINA_TIME)
    for period in (ANNUAL, Q1):
        _raw_file(
            root,
            period,
            [
                _row(code, period.replace("-", ""))
                for code in ("600000.SH", "600001.SH")
            ],
        )
    behavior["response"] = lambda p: (
        [_row(p["ts_code"], "20261231")] if "start_date" in p else []
    )
    first = _run(isolated, {**_daily_config(root), "business_date": "2027-05-14"})
    assert first.success
    assert "start_date" in requests[0]
    clock["now"] = datetime(2027, 5, 15, 12, tzinfo=CHINA_TIME)
    requests.clear()
    second = _run(isolated, _daily_config(root))
    assert second.success and not second.get_asset_materialization_events()
    assert requests == [
        {"ts_code": "600941.SH", "period": "20270331", "limit": 3, "offset": 0}
    ]


def test_expired_before_first_http_and_manual_period_refresh(isolated):
    root, _, _, clock, requests, behavior = isolated

    def advance_during_preparation():
        clock["now"] = datetime(2027, 5, 16, 0, 0, 1, tzinfo=CHINA_TIME)

    behavior["prepare"] = advance_during_preparation
    stale = _run(isolated, _daily_config(root))
    assert (
        stale.success and not requests and not stale.get_asset_materialization_events()
    )
    _raw_file(root, Q1, [_row("600000.SH", "20270331"), _row("600941.SH", "20270331")])
    behavior["response"] = lambda p: [_row(p["ts_code"], "20270331", "更正")]
    refreshed = _run(
        isolated,
        {"mode": "period", "period": Q1, "ts_codes": ["600000.SH"], "budget": BUDGET},
    )
    assert refreshed.success
    assert [(row[0], row[3]) for row in _read(root, Q1)] == [
        ("600000.SH", "更正"),
        ("600941.SH", "股东－甲"),
    ]


def test_replay_after_replace_uses_exact_frozen_units_from_page_zero(
    isolated, monkeypatch
):
    root, _, _, clock, requests, behavior = isolated
    _raw_file(
        root, ANNUAL, [_row(code, "20261231") for code in ("600000.SH", "600001.SH")]
    )
    _raw_file(root, Q1, [_row("600000.SH", "20270331")])
    behavior["response"] = lambda p: [
        *([_row(p["ts_code"], "20261231")] if "start_date" in p else []),
        _row(p["ts_code"], "20270331"),
    ]
    real_replace = os.replace
    target = raw_top10_floatholders_path(root, ANNUAL)

    def crash_after_rename(source, destination):
        real_replace(source, destination)
        if destination == target:
            raise RuntimeError("injected crash after replace and before receipt")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", crash_after_rename)
        failed = _run(isolated, _daily_config(root), raise_on_error=False)
    assert not failed.success
    receipt_path = (
        raw_top10_floatholders_workdir(root, failed.run_id)
        / "publication"
        / f"{ANNUAL}.json"
    )
    assert json.loads(receipt_path.read_text()).get("published") is None
    assert [row[0] for row in _read(root, ANNUAL)] == [
        "600000.SH",
        "600001.SH",
        "600941.SH",
    ]
    original_requests = requests.copy()
    requests.clear()

    _write_input(silver_stock_basic_path(root), "ts_code VARCHAR", [("600000.SH",)])
    clock["now"] = datetime(2027, 5, 16, 1, tzinfo=CHINA_TIME)
    replayed = _run(
        isolated, {"mode": "replay", "original_run_id": failed.run_id, "budget": BUDGET}
    )
    assert replayed.success
    assert requests == original_requests
    assert all(request["offset"] == 0 and request["limit"] == 3 for request in requests)
    assert [row[0] for row in _read(root, Q1)] == [
        "600000.SH",
        "600001.SH",
        "600941.SH",
    ]


def test_history_retains_nonquarter_and_maps_old_bj_code_once(isolated):
    root, _, _, _, requests, behavior = isolated
    behavior["response"] = lambda p: [_row(p["ts_code"], "20190614")]
    result = _run(
        isolated,
        {
            "mode": "history",
            "ts_codes": ["002731.SZ", "835305.BJ", "920305.BJ"],
            "budget": BUDGET,
        },
        history=True,
    )
    assert result.success
    assert requests == [
        {"ts_code": code, "limit": 1000, "offset": 0}
        for code in ("002731.SZ", "920305.BJ")
    ]
    assert [row[0] for row in _read(root, "2019-06-14")] == ["002731.SZ", "920305.BJ"]


def test_foreign_source_period_fails_without_publish(isolated):
    root, _, _, _, _, behavior = isolated
    behavior["response"] = lambda p: [_row(p["ts_code"], "20270630")]
    result = _run(
        isolated,
        {"mode": "period", "period": Q1, "ts_codes": ["600000.SH"], "budget": BUDGET},
        raise_on_error=False,
    )
    assert not result.success
    assert not raw_top10_floatholders_path(root, Q1).exists()


def test_retry_after_midnight_uses_same_scope_and_offset(isolated):
    root, _, _, clock, requests, behavior = isolated
    for period in (ANNUAL, Q1):
        _raw_file(
            root,
            period,
            [
                _row(code, period.replace("-", ""))
                for code in ("600000.SH", "600001.SH")
            ],
        )

    def source(params):
        if len(requests) == 1:
            clock["now"] = datetime(2027, 5, 16, 0, 0, 1, tzinfo=CHINA_TIME)
            return 503, []
        return [_row(params["ts_code"], "20270331")]

    behavior["response"] = source
    result = _run(isolated, _daily_config(root))
    assert result.success
    assert len(requests) == 2 and requests[0] == requests[1]
    assert requests[0]["offset"] == 0 and requests[0]["end_date"] == "20270331"
    receipt = json.loads(
        (
            raw_top10_floatholders_workdir(root, result.run_id) / "result.json"
        ).read_text()
    )
    assert receipt["retries"] == 1
    assert receipt["requests"] == 2
    assert receipt["per_period"][ANNUAL]["empty"] == 1


def test_insufficient_request_budget_sends_nothing(isolated):
    root, _, _, _, requests, _ = isolated
    result = _run(
        isolated,
        {
            **_daily_config(root),
            "budget": {**BUDGET, "allocated_daily_requests": 2},
        },
        raise_on_error=False,
    )
    assert not result.success
    assert requests == []
    assert not raw_top10_floatholders_path(root, ANNUAL).exists()


def test_replay_discards_pages_staged_before_download_failure(isolated):
    root, _, _, clock, requests, behavior = isolated
    for period in (ANNUAL, Q1):
        _raw_file(
            root,
            period,
            [
                _row(code, period.replace("-", ""))
                for code in ("600000.SH", "600001.SH")
            ],
        )

    def source(params):
        if params["offset"] == 3:
            return 403, []
        return [_row(params["ts_code"], "20270331", "旧页")] * 3

    behavior["response"] = source
    failed = _run(isolated, _daily_config(root), raise_on_error=False)
    assert not failed.success
    assert [request["offset"] for request in requests] == [0, 3]
    assert all(row[0] != "600941.SH" for row in _read(root, Q1))
    assert not (
        raw_top10_floatholders_workdir(root, failed.run_id) / "publication"
    ).exists()

    requests.clear()
    clock["now"] = datetime(2027, 5, 16, 0, 10, tzinfo=CHINA_TIME)
    behavior["response"] = lambda p: [_row(p["ts_code"], "20270331", "新页")]
    result = _run(
        isolated, {"mode": "replay", "original_run_id": failed.run_id, "budget": BUDGET}
    )
    assert result.success and [request["offset"] for request in requests] == [0]
    assert [row[3] for row in _read(root, Q1) if row[0] == "600941.SH"] == ["新页"]


def test_actual_sends_stay_spaced_when_request_preparation_varies(
    isolated, monkeypatch
):
    _, _, _, _, requests, behavior = isolated
    ticks = [0.0]
    sends = []
    real_session = execution.BoundedCodePageRequestSession

    def monotonic():
        return ticks[0]

    def sleep(seconds):
        ticks[0] += seconds

    def session_with_clock(**kwargs):
        kwargs.setdefault("clock", monotonic)
        return real_session(sleep_fn=sleep, **kwargs)

    def prepare():
        if not requests:
            ticks[0] += 0.2

    def source(params):
        sends.append(ticks[0])
        if params["ts_code"] == "600000.SH" and params["offset"] == 0:
            return [_row(params["ts_code"], "20270331")] * 3
        return [_row(params["ts_code"], "20270331")]

    behavior.update(prepare=prepare, response=source)
    monkeypatch.setattr(execution, "monotonic", monotonic)
    monkeypatch.setattr(execution, "BoundedCodePageRequestSession", session_with_clock)
    result = _run(
        isolated,
        {
            "mode": "period",
            "period": Q1,
            "ts_codes": ["600000.SH", "600001.SH"],
            "page_size": 3,
            "budget": BUDGET,
        },
    )
    assert result.success
    assert [(req["ts_code"], req["offset"]) for req in requests] == [
        ("600000.SH", 0),
        ("600000.SH", 3),
        ("600001.SH", 0),
    ]
    gaps = [right - left for left, right in pairwise(sends)]
    assert gaps == pytest.approx([60 / 260, 60 / 260], abs=1e-10)
