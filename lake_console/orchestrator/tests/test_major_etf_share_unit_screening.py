"""Exercise the approved screening rule and DG handoff with an isolated Lake."""

import json
import socket
from datetime import date
from decimal import Decimal
from os import utime

import dagster as dg
import pytest
from dagster._core.storage.dagster_run import DagsterRun
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.definitions import defs
from orchestrator.defs.assets.etf_share_size import raw_tushare_etf_share_size
from orchestrator.defs.checks.etf_share_size_checks import etf_share_size_raw_checks
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.etf_share_size_contract import EtfShareSizeError
from orchestrator.defs.io import major_etf_share_unit_screening as screening
from orchestrator.defs.jobs.etf_share_size_update import (
    raw_tushare_etf_share_size_update_job,
)
from orchestrator.defs.jobs.major_etf_share_unit_screening import (
    major_etf_share_unit_screening_job,
)
from orchestrator.defs.paths import (
    raw_etf_share_size_path,
    silver_etf_adj_factor_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.sensors.major_etf_share_unit_screening_sensor import (
    major_etf_share_unit_screening_sensor,
)
from orchestrator.tushare_download import TushareDownloader
from tests.test_etf_share_size_raw import ASSET, JOB, PARTITIONS, IsolatedDuckDB
from tests.test_etf_share_size_raw import (
    install_source as install_source,  # noqa: PLC0414
)

PREVIOUS = "2026-12-04"
TARGET = "2026-12-07"
NEXT = "2026-12-10"
LISTED = "510300.SH"
OUTSIDER = "512810.SH"
JOB_NAME = "major_etf_share_unit_screening_job"
OP_NAME = "screen_major_etf_share_units"
SENSOR = major_etf_share_unit_screening_sensor
RESULT_PREFIX = "ETF份额单位筛查结果 "
EXPECTED_CODES = (
    "510300.SH",
    "510310.SH",
    "510330.SH",
    "159919.SZ",
    "510050.SH",
    "510500.SH",
    "512500.SH",
    "512100.SH",
    "159845.SZ",
    "560010.SH",
    "159629.SZ",
    "159915.SZ",
    "159977.SZ",
    "588000.SH",
)


@pytest.fixture(autouse=True)
def isolate_network(monkeypatch):
    def forbid_network(_socket, _address):
        pytest.fail("筛查不应连接网络")

    def forbid_source():
        pytest.fail("筛查不应调用 Tushare 下载器")

    monkeypatch.setattr(socket.socket, "connect", forbid_network)
    monkeypatch.setattr(TushareDownloader, "load", staticmethod(forbid_source))


@pytest.fixture
def market(tmp_path):
    lake = tmp_path / "lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    database = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    definitions = dg.Definitions(
        assets=[raw_tushare_etf_share_size, dg.AssetSpec("silver_trade_calendar")],
        jobs=[
            raw_tushare_etf_share_size_update_job,
            major_etf_share_unit_screening_job,
        ],
        asset_checks=[etf_share_size_raw_checks],
        sensors=[SENSOR],
        resources={
            "duckdb": database,
            "lake_root": LakeRootResource(root_path=str(lake)),
        },
        executor=dg.in_process_executor,
    )
    # Production SSE calendar uses DATE columns, including pretrade_date. The artificial
    # holiday and SZSE-only day verify the previous/next calendar semantics.
    calendar = silver_trade_calendar_path(lake)
    calendar.parent.mkdir(parents=True)
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """
            SELECT * FROM (VALUES
                ('SSE', DATE '2026-12-04', DATE '2026-12-03', true),
                ('SSE', DATE '2026-12-05', DATE '2026-12-04', false),
                ('SSE', DATE '2026-12-07', DATE '2026-12-04', true),
                ('SZSE', DATE '2026-12-08', DATE '2026-12-07', true),
                ('SSE', DATE '2026-12-10', DATE '2026-12-07', true)
            ) t(exchange, trade_date, pretrade_date, is_open)
            """,
                calendar,
            )
        )
    storage = tmp_path / "instance"
    storage.mkdir()
    with dg.DagsterInstance.local_temp(
        str(storage), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        instance.add_dynamic_partitions(PARTITIONS, [PREVIOUS, TARGET, NEXT])
        yield lake, database, definitions, instance


def source_records(day):
    # Reuse the confirmed split's literal values (LLD §11.1) in two temporary codes.
    # The remaining rows are ordinary unchanged positions, with one large subscription.
    split = ("51179.17", "1.2098") if day == PREVIOUS else ("102358.35", "0.5983")
    for code in (*EXPECTED_CODES, OUTSIDER):
        share, nav = split if code in (LISTED, OUTSIDER) else ("100", "1")
        if code == "510050.SH" and day == TARGET:
            share, nav = "145", "1.0043"
        yield (
            day.replace("-", ""),
            code,
            "ETF",
            Decimal(share),
            None,
            Decimal(nav),
            Decimal(nav),
            "SSE" if code.endswith(".SH") else "SZSE",
        )


def publish(market, day):
    _, _, definitions, instance = market
    return definitions.resolve_job_def(JOB).execute_in_process(
        instance=instance,
        partition_key=day,
        raise_on_error=False,
        run_config={"ops": {ASSET: {"config": {"history_batch_id": None}}}},
    )


def write_factor(market, day, factor, *, include_both=False):
    lake, database, _, _ = market
    path = silver_etf_adj_factor_path(lake, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT ?::DATE AS trade_date, unnest(?::VARCHAR[]) AS ts_code,
                      ?::DOUBLE AS adj_factor""",
                path,
            ),
            [day, [LISTED, OUTSIDER] if include_both else [LISTED], factor],
        )


def scan(market, run_config=None, *, day=TARGET):
    _, _, definitions, instance = market
    result = definitions.resolve_job_def(JOB_NAME).execute_in_process(
        instance=instance,
        raise_on_error=False,
        run_config=run_config or {"ops": {OP_NAME: {"config": {"trade_date": day}}}},
    )
    messages = [
        r.event_log_entry.user_message
        for r in instance.get_records_for_run(result.run_id).records
    ]
    reports = [
        json.loads(m.removeprefix(RESULT_PREFIX))
        for m in messages
        if m.startswith(RESULT_PREFIX)
    ]
    return result, reports


def tick(market, cursor=None):
    _, _, definitions, instance = market
    with dg.build_sensor_context(
        instance=instance,
        instance_ref=instance.get_ref(),
        cursor=cursor,
        repository_def=definitions.get_repository_def(),
    ) as context:
        return SENSOR.evaluate_tick(context)


@pytest.mark.parametrize(
    ("values", "suspected"),
    [
        (("51179.17", "1.2098", "102358.35", "0.5983"), True),
        (("200", "1", "100", "2"), True),
        (("100", "21", "105", "20"), True),
        (("100", "21", "104.999999", "20"), False),
        (("100", "21", "105", "20.00000001"), False),
        (("100", "2", "200", "0.95"), True),
        (("100", "2", "200", "0.94999999"), False),
        (("100", "2", "200", "1.05"), True),
        (("100", "2", "200", "1.05000001"), False),
        (("100", "1", "104.5132", "0.95464572"), False),
        (("100", "1", "144.858", "1.00425326"), False),
        (("100", "1", "145", "1"), False),
    ],
)
def test_decimal_boundaries_and_direction(values, suspected):
    assert (
        screening.compare_etf_share_units(*map(Decimal, values)) is not None
    ) is suspected


def test_formal_definitions_and_codes_load_outside_the_checkout(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert screening.load_major_etf_codes() == EXPECTED_CODES
    definitions = defs()
    job = definitions.resolve_job_def(JOB_NAME)
    sensor = definitions.get_sensor_def(SENSOR.name)
    assert sensor.default_status == dg.DefaultSensorStatus.STOPPED
    assert sensor.job_name == job.name
    assert job.get_node_named(OP_NAME).definition.output_defs == []
    assert set(job.required_resource_keys) == {"lake_root", "duckdb"}


@pytest.mark.parametrize(
    "bad", [None, [], ["510300.SH"] * 14, [*EXPECTED_CODES[:-1], "BAD"]]
)
def test_rejects_invalid_watchlist(monkeypatch, tmp_path, bad):
    seed = tmp_path / "watchlist.json"
    seed.write_text(json.dumps(bad), encoding="utf-8")
    monkeypatch.setattr(screening, "_WATCHLIST", seed)
    with pytest.raises(ValueError, match="14 个不重复"):
        screening.load_major_etf_codes()


def test_success_tick_only_hands_off_one_date_and_missing_factor_is_retryable(
    market, install_source
):
    lake, _, _, _ = market
    calls = install_source(
        lambda params, _: list(
            source_records(date.fromisoformat(params["trade_date"]).isoformat())
        )
    )
    assert publish(market, PREVIOUS).success
    before = tick(market)
    assert not before.run_requests and before.cursor
    target = publish(market, TARGET)
    assert target.success and len(target.get_asset_check_evaluations()) == 2
    original = [
        raw_etf_share_size_path(lake, day).read_bytes() for day in (PREVIOUS, TARGET)
    ]
    current = tick(market, before.cursor)
    (request,) = current.run_requests
    assert request.run_key == f"{JOB_NAME}:{target.run_id}"
    assert request.run_config["ops"][OP_NAME]["config"] == {
        "trade_date": TARGET,
        "source_run_id": target.run_id,
    }
    assert tick(market, before.cursor).run_requests[0].run_key == request.run_key
    assert not tick(market, current.cursor).run_requests

    write_factor(market, PREVIOUS, 1.0, include_both=True)
    write_factor(market, TARGET, 1.0)
    outcome, (report,) = scan(market, request.run_config)
    assert outcome.success and not outcome.get_asset_materialization_events()
    assert report["source_run_id"] == target.run_id
    assert (
        report["trade_date"],
        report["previous_trade_date"],
        report["next_trade_date"],
    ) == (TARGET, PREVIOUS, NEXT)
    assert (
        report["compared_count"],
        report["suspected_count"],
        report["not_comparable_count"],
    ) == (14, 1, 0)
    assert report["schema_version"] == report["rule_version"] == 1
    (suspect,) = report["details"]
    assert suspect["ts_code"] == LISTED and suspect["status"] == "suspected"
    assert Decimal(suspect["previous_total_share"]) == Decimal("51179.17")
    assert Decimal(suspect["total_share"]) == Decimal("102358.35")
    assert Decimal(suspect["scale_ratio"]).quantize(Decimal("0.000001")) == Decimal(
        "0.989089"
    )
    assert suspect["factors"] == [
        {"trade_date": PREVIOUS, "adj_factor": 1.0},
        {"trade_date": TARGET, "adj_factor": 1.0},
        {"trade_date": NEXT, "reason": "missing_file"},
    ]

    write_factor(market, NEXT, 1.9983)
    repeated, (new_report,) = scan(market)
    assert repeated.success and new_report["compared_count"] == 14
    assert new_report["source_run_id"] is None and new_report["suspected_count"] == 1
    assert new_report["details"][0]["factors"][-1] == {
        "trade_date": NEXT,
        "adj_factor": 1.9983,
    }
    assert [
        raw_etf_share_size_path(lake, day).read_bytes() for day in (PREVIOUS, TARGET)
    ] == original
    assert len(calls) == 2


def test_blocking_check_failure_does_not_trigger_and_target_is_unready(
    market, install_source, monkeypatch
):
    before = tick(market)
    install_source(
        lambda params, _: list(
            source_records(date.fromisoformat(params["trade_date"]).isoformat())
        )
    )
    monkeypatch.setattr(
        "orchestrator.defs.checks.etf_share_size_checks._coverage_reason",
        lambda *_: "isolated mismatch",
    )
    report = publish(market, TARGET)
    assert not report.success
    assert any(not item.passed for item in report.get_asset_check_evaluations())
    assert not tick(market, before.cursor).run_requests
    result, reports = scan(market)
    assert not result.success and reports == []


def test_missing_previous_is_distinct_from_zero_suspects(market, install_source):
    install_source(lambda _params, _: list(source_records(TARGET)))
    assert publish(market, TARGET).success
    result, (report,) = scan(market)
    assert result.success and report["compared_count"] == report["suspected_count"] == 0
    assert report["summary"] == "全部无法比较" and report["not_comparable_count"] == 14
    assert [item["ts_code"] for item in report["details"]] == list(EXPECTED_CODES)
    assert all(
        item["issues"]
        == [
            {
                "trade_date": PREVIOUS,
                "reason": "partition_not_ready",
                "delivery_state": "missing",
            }
        ]
        for item in report["details"]
    )
    closed, reports = scan(market, day="2026-12-05")
    assert not closed.success and reports == []


def test_missing_nav_does_not_hide_other_codes(market, install_source):
    def rows(params, _attempt):
        day = date.fromisoformat(params["trade_date"]).isoformat()
        for row in source_records(day):
            if row[1] == "510310.SH" and day == TARGET:
                yield (*row[:5], None, *row[6:])
            else:
                yield row

    install_source(lambda params, attempt: list(rows(params, attempt)))
    assert publish(market, PREVIOUS).success and publish(market, TARGET).success
    result, (report,) = scan(market)
    assert result.success
    assert (
        report["compared_count"],
        report["suspected_count"],
        report["not_comparable_count"],
    ) == (13, 1, 1)
    assert [item["ts_code"] for item in report["details"]] == [LISTED, "510310.SH"]
    assert report["details"][1]["issues"] == [
        {"trade_date": TARGET, "reason": "invalid_nav"}
    ]


def test_file_version_changed_during_read_fails_without_report(
    market, install_source, monkeypatch
):
    lake, database, _, instance = market
    install_source(
        lambda params, _: list(
            source_records(date.fromisoformat(params["trade_date"]).isoformat())
        )
    )
    assert publish(market, PREVIOUS).success and publish(market, TARGET).success
    original = screening._read_partition_rows

    def change_version(*args):
        rows = original(*args)
        path = raw_etf_share_size_path(lake, TARGET)
        stat = path.stat()
        utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 100_000_000))
        return rows

    monkeypatch.setattr(screening, "_read_partition_rows", change_version)
    with (
        database.connect() as connection,
        pytest.raises(EtfShareSizeError, match="文件版本变化"),
    ):
        screening.screen_etf_share_units(
            connection, instance, lake, TARGET, EXPECTED_CODES
        )


@pytest.mark.parametrize(
    ("row", "issue"),
    [
        (None, "missing_row"),
        ((2, "20261207", Decimal(200), Decimal(1)), "duplicate_key"),
        ((1, "20261204", Decimal(200), Decimal(1)), "date_mismatch"),
        ((1, "20261207", Decimal(0), Decimal(1)), "invalid_total_share"),
        ((1, "20261207", Decimal(200), None), "invalid_nav"),
    ],
)
def test_row_failures(row, issue):
    assert screening._share_issue(row, TARGET) == issue


def test_read_error_for_optional_factor_does_not_discard_candidate(
    market, install_source
):
    lake, _, _, _ = market
    install_source(
        lambda params, _: list(
            source_records(date.fromisoformat(params["trade_date"]).isoformat())
        )
    )
    assert publish(market, PREVIOUS).success and publish(market, TARGET).success
    broken = silver_etf_adj_factor_path(lake, TARGET)
    broken.parent.mkdir(parents=True)
    broken.write_text("not parquet", encoding="utf-8")
    result, (report,) = scan(market)
    assert result.success and report["suspected_count"] == 1
    assert report["factor_read_error"]
    assert report["details"][0]["factors"][1] == {
        "trade_date": TARGET,
        "reason": "unreadable_file",
    }


@pytest.mark.parametrize(
    "selection",
    [
        {"tags": {PARTITION_NAME_TAG: "20261207"}},
        {"asset_selection": set()},
        {"asset_check_selection": set()},
        {"step_keys_to_execute": [ASSET]},
        {"step_keys_to_execute": [etf_share_size_raw_checks.node_def.name]},
        {"op_selection": [ASSET], "resolved_op_selection": {ASSET}},
    ],
)
def test_incomplete_publication_never_creates_request(market, selection):
    _, _, _, instance = market
    args = {"tags": {PARTITION_NAME_TAG: TARGET}, **selection}
    run = DagsterRun(job_name=JOB, status=dg.DagsterRunStatus.SUCCESS, **args)
    context = dg.build_run_status_sensor_context(
        sensor_name=SENSOR.name,
        dagster_instance=instance,
        dagster_run=run,
        dagster_event=dg.DagsterEvent("PIPELINE_SUCCESS", JOB),
    )
    assert isinstance(SENSOR(context), dg.SkipReason)
