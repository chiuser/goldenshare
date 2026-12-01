"""Isolated history preparation and the native Raw publication boundary."""

from decimal import Decimal

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import etf_share_size_history as history
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.etf_share_size_contract import EtfShareSizeError
from orchestrator.defs.io import etf_share_size_raw as raw
from orchestrator.defs.jobs.etf_share_size_history_publish import (
    raw_tushare_etf_share_size_history_publish_job,
)
from orchestrator.defs.paths import (
    etf_share_size_staging_root,
    raw_etf_share_size_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.tushare_download import DownloadCancelled
from tests import test_etf_share_size_raw as raw_fixtures
from tests.test_etf_share_size_raw import (
    ASSET,
    CHECKS,
    PARTITIONS,
    assert_checks,
    row,
    run_day,
)

install_source = raw_fixtures.install_source
isolated = raw_fixtures.isolated

EARLY_DAYS = (
    "2020-01-02",
    "2020-01-03",
    "2020-01-06",
    "2020-01-07",
    "2020-01-08",
    "2020-01-09",
)
FIRST, SECOND = EARLY_DAYS[:2]


def test_partial_year_without_targets_does_not_block_selected_year():
    dates = ("2020-12-31", "2021-01-04", "2021-01-05")
    assert list(history._windows(dates, targets={"2021-01-04"})) == [dates[1:]]


@pytest.fixture
def historical(isolated):
    lake, database, _, instance = isolated
    values = ", ".join(f"('SSE', DATE '{day}', true)" for day in EARLY_DAYS)
    with database.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                f"SELECT * FROM (VALUES {values}) t(exchange, trade_date, is_open)",
                silver_trade_calendar_path(lake),
            )
        )
    return {"instance": instance, "duckdb": database, "lake_root": lake}


def preview(historical, end=SECOND, targets=None):
    return history.plan_etf_share_size_history(
        **historical,
        start=FIRST,
        end=end,
        targets=targets,
    )


def freeze(historical, end=SECOND, targets=None):
    plan = preview(historical, end, targets)
    return history.freeze_etf_share_size_history(**historical, preview=plan), plan[
        "plan"
    ]


def source_rows(params):
    return [
        row(day.replace("-", ""))
        for day in EARLY_DAYS
        if params["start_date"] <= day.replace("-", "") <= params["end_date"]
    ]


def prepare(historical, batch, **options):
    return history.prepare_etf_share_size_history(
        **historical, batch_id=batch, **options
    )


def status(historical, batch):
    return history.etf_share_size_history_status(**historical, batch_id=batch)["dates"]


def register(historical, batch):
    return history.register_etf_share_size_history(
        instance=historical["instance"],
        lake_root=historical["lake_root"],
        batch_id=batch,
    )


def run_year(historical, batch, year=2020):
    return raw_tushare_etf_share_size_history_publish_job.execute_in_process(
        instance=historical["instance"],
        resources={
            "lake_root": LakeRootResource(root_path=str(historical["lake_root"])),
            "duckdb": historical["duckdb"],
        },
        run_config={
            "ops": {
                "etf_share_size_history_publish_op": {
                    "config": {"history_batch_id": batch, "year": year}
                }
            }
        },
        raise_on_error=False,
    )


def annual_evidence(result, instance, days):
    assert result.success, [
        event.event_specific_data.error.to_string()
        for event in result.get_step_failure_events()
    ]
    materials = result.get_asset_materialization_events()
    assert all(event.asset_key == dg.AssetKey(ASSET) for event in materials)
    assert {event.partition for event in materials} == set(days)
    assert len(materials) == len(days)
    checks = result.get_asset_check_evaluations()
    assert len(checks) == len(days) * 2
    assert {(check.partition, check.check_name) for check in checks} == {
        (day, name) for day in days for name in CHECKS
    }
    if not days:
        return
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(ASSET), asset_partitions=list(days)
        ),
        limit=len(days),
    ).records
    assert {record.run_id for record in records} == {result.run_id}
    materialization_ids = {
        record.partition_key: record.storage_id for record in records
    }
    assert all(
        check.passed
        and check.target_materialization_data.run_id == result.run_id
        and check.target_materialization_data.storage_id
        == materialization_ids[check.partition]
        for check in checks
    )


def test_annual_publish_includes_already_ready_dates_without_republishing(
    historical, isolated, install_source
):
    calls = install_source(lambda params, _: source_rows(params))
    sample_batch, _ = freeze(historical, targets=(FIRST,))
    prepare(historical, sample_batch)
    register(historical, sample_batch)
    assert_checks(run_day(isolated, FIRST, batch=sample_batch), isolated, FIRST)
    lake = historical["lake_root"]
    sample_path = raw_etf_share_size_path(lake, FIRST)
    sample_version = raw.stat_version(sample_path)

    batch, plan = freeze(historical, EARLY_DAYS[-1])
    assert FIRST in plan["requested"]
    assert FIRST not in [
        day for window in plan["windows"].values() for day in window["targets"]
    ]
    prepare(historical, batch)
    register(historical, batch)
    assert len(calls) == 3
    assert status(historical, batch)[FIRST]["state"] == "ready"

    instance = historical["instance"]
    prior_runs = instance.get_runs_count()
    result = run_year(historical, batch)
    annual_evidence(result, instance, EARLY_DAYS[1:])
    assert instance.get_runs_count() == prior_runs + 1
    assert raw.stat_version(sample_path) == sample_version
    assert {day: item["state"] for day, item in status(historical, batch).items()} == {
        day: "ready" for day in EARLY_DAYS
    }
    annual_evidence(run_year(historical, batch), instance, ())
    assert len(calls) == 3


def test_annual_preflight_refuses_unsealed_unregistered_and_wrong_year(
    historical, install_source
):
    calls = install_source(lambda params, _: source_rows(params))
    batch, _ = freeze(historical, EARLY_DAYS[-1])
    lake = historical["lake_root"]
    assert not run_year(historical, batch, 2021).success
    assert not run_year(historical, batch).success
    assert not calls

    register(historical, batch)
    assert not run_year(historical, batch).success
    assert not calls
    assert not any(raw_etf_share_size_path(lake, day).exists() for day in EARLY_DAYS)


def test_annual_publish_selects_one_year_from_sealed_plan(historical, install_source):
    later = ("2021-01-04", "2021-01-05")
    dates = (*EARLY_DAYS, *later)
    calendar = silver_trade_calendar_path(historical["lake_root"])
    values = ", ".join(f"('SSE', DATE '{day}', true)" for day in dates)
    with historical["duckdb"].connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                f"SELECT * FROM (VALUES {values}) t(exchange, trade_date, is_open)",
                calendar,
            )
        )
    calls = install_source(
        lambda params, _: [
            row(day.replace("-", ""))
            for day in dates
            if params["start_date"] <= day.replace("-", "") <= params["end_date"]
        ]
    )
    batch, _ = freeze(historical, later[-1])
    prepare(historical, batch)
    register(historical, batch)
    annual_evidence(run_year(historical, batch), historical["instance"], EARLY_DAYS)
    assert all(status(historical, batch)[day]["state"] == "prepared" for day in later)
    annual_evidence(run_year(historical, batch, 2021), historical["instance"], later)
    assert all(item["state"] == "ready" for item in status(historical, batch).values())
    assert len(calls) == 3


def test_annual_preflight_blocks_late_conflict_before_first_promotion(
    historical, install_source
):
    calls = install_source(lambda params, _: source_rows(params))
    batch, _ = freeze(historical, EARLY_DAYS[-1])
    prepare(historical, batch)
    register(historical, batch)
    lake = historical["lake_root"]
    collision = raw_etf_share_size_path(lake, EARLY_DAYS[-1])
    collision.parent.mkdir(parents=True)
    collision.write_bytes(b"unapproved existing data")
    result = run_year(historical, batch)
    assert not result.success and not result.get_asset_materialization_events()
    assert collision.read_bytes() == b"unapproved existing data"
    assert not raw_etf_share_size_path(lake, FIRST).exists()
    assert len(calls) == 2


def test_annual_interrupted_after_promotion_resumes_without_rewriting(
    historical, install_source, monkeypatch
):
    calls = install_source(lambda params, _: source_rows(params))
    batch, _ = freeze(historical, EARLY_DAYS[-1])
    prepare(historical, batch)
    register(historical, batch)
    lake = historical["lake_root"]
    stopped_day = EARLY_DAYS[4]
    save = raw._write_json

    def interrupt(path, data):
        if path.name == "checkpoint.json" and data["day"] == stopped_day:
            raise OSError("interrupted after the first promotion in the second window")
        save(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(raw, "_write_json", interrupt)
        failed = run_year(historical, batch)
    assert not failed.success
    assert len(failed.get_asset_check_evaluations()) == 8
    before = status(historical, batch)
    assert [item["state"] for item in before.values()] == [
        "ready",
        "ready",
        "ready",
        "ready",
        "awaiting_checks",
        "prepared",
    ]
    versions = {
        day: raw.stat_version(raw_etf_share_size_path(lake, day))
        for day in EARLY_DAYS[:5]
    }
    resumed = run_year(historical, batch)
    annual_evidence(resumed, historical["instance"], EARLY_DAYS[4:])
    assert versions == {
        day: raw.stat_version(raw_etf_share_size_path(lake, day)) for day in versions
    }
    assert all(item["state"] == "ready" for item in status(historical, batch).values())
    assert len(calls) == 2


def test_preview_freeze_prepare_register_and_publish(
    historical,
    isolated,
    install_source,
):
    lake = historical["lake_root"]
    calls = install_source(lambda params, _: source_rows(params))
    draft = preview(historical, EARLY_DAYS[-1])
    plan = draft["plan"]
    assert [item["days"] for item in plan["windows"].values()] == [
        list(EARLY_DAYS[:4]),
        list(EARLY_DAYS[4:]),
    ]
    assert draft["unregistered"] == list(EARLY_DAYS)
    assert not etf_share_size_staging_root(lake).exists()
    assert not calls
    batch = history.freeze_etf_share_size_history(**historical, preview=draft)
    result = prepare(historical, batch)
    assert result["sends"] == 2 and list(plan["windows"]) == result["completed"]
    assert not result["pending"]
    assert all(
        item["state"] == "prepared" and not item["registered"]
        for item in status(historical, batch).values()
    )
    assert not any(raw_etf_share_size_path(lake, day).exists() for day in EARLY_DAYS)
    assert [{**dict(call.params)} for call in calls] == [
        {"limit": 5000, "offset": 0, "start_date": "20200102", "end_date": "20200107"},
        {"limit": 5000, "offset": 0, "start_date": "20200108", "end_date": "20200109"},
    ]
    assert register(historical, batch) == list(EARLY_DAYS)
    assert register(historical, batch) == []
    assert_checks(run_day(isolated, FIRST, batch=batch), isolated, FIRST)
    assert status(historical, batch)[FIRST]["state"] == "ready"
    assert preview(historical, targets=(FIRST,))["already_ready"] == [FIRST]
    assert prepare(historical, batch)["sends"] == 0 and len(calls) == 2


def test_bad_scope_never_freezes_or_sends(historical, install_source):
    calls = install_source(lambda *_: pytest.fail("bad scope sent a request"))
    with pytest.raises(EtfShareSizeError, match="一个开市日"):
        preview(historical, end=FIRST)
    with pytest.raises(EtfShareSizeError, match="SSE 开市日"):
        preview(historical, end=EARLY_DAYS[2], targets=("2020-01-04",))
    lake = historical["lake_root"]
    draft = preview(historical)
    target = raw_etf_share_size_path(lake, FIRST)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"unapproved existing file")
    with pytest.raises(EtfShareSizeError, match="重做预演"):
        history.freeze_etf_share_size_history(**historical, preview=draft)
    assert not calls and not etf_share_size_staging_root(lake).exists()


def test_accepted_empty_day_requires_verification_and_remains_unpublished(
    historical,
    isolated,
    install_source,
):
    calls = install_source(lambda params, _: source_rows(params)[:1])
    batch, plan = freeze(historical)
    (window,) = plan["windows"]
    result = prepare(historical, batch)
    assert result["pending"] == {window: [SECOND]} and result["sends"] == 1
    assert prepare(historical, batch)["sends"] == 0
    verify = {
        "duckdb": historical["duckdb"],
        "lake_root": historical["lake_root"],
        "batch_id": batch,
        "window_id": window,
        "start": FIRST,
        "end": SECOND,
    }
    acceptance = {
        "lake_root": historical["lake_root"],
        "batch_id": batch,
        "window_id": window,
        "verification_id": f"{FIRST}_{SECOND}",
        "day": SECOND,
    }
    with pytest.raises(EtfShareSizeError, match="不可读取"):
        history.accept_etf_share_size_empty_day(**acceptance)
    checked = history.verify_etf_share_size_gap(**verify)
    assert checked["differences"] == [0, 0] and checked["still_empty"] == [SECOND]
    assert checked["row_counts"] == {FIRST: [1, 1], SECOND: [0, 0]}
    history.accept_etf_share_size_empty_day(**acceptance)
    assert prepare(historical, batch)["sends"] == 0 and len(calls) == 2
    assert status(historical, batch)[SECOND]["state"] == "source_empty"
    register(historical, batch)
    assert_checks(run_day(isolated, FIRST, batch=batch), isolated, FIRST)
    assert not run_day(isolated, SECOND, batch=batch).success
    assert not raw_etf_share_size_path(historical["lake_root"], SECOND).exists()


def test_preview_read_only_and_overlap_difference_blocks_all_candidates(
    historical,
    isolated,
    install_source,
):
    install_source(lambda params, _: source_rows(params))
    first_batch, _ = freeze(historical, targets=(FIRST,))
    prepare(historical, first_batch)
    register(historical, first_batch)
    assert_checks(run_day(isolated, FIRST, batch=first_batch), isolated, FIRST)
    next_draft = preview(historical)
    assert next_draft["already_ready"] == [FIRST]
    assert next(iter(next_draft["plan"]["windows"].values())) == {
        "days": [FIRST, SECOND],
        "targets": [SECOND],
    }
    batch = history.freeze_etf_share_size_history(**historical, preview=next_draft)

    def changed(params, _):
        first, second = source_rows(params)
        return [first[:5] + (Decimal("0.12345679"),) + first[6:], second]

    install_source(changed)
    with pytest.raises(EtfShareSizeError, match="文件与封存源不符"):
        prepare(historical, batch)
    assert status(historical, batch)[SECOND]["state"] == "pending"
    install_source(lambda params, _: source_rows(params))
    assert prepare(historical, batch)["sends"] == 1
    assert status(historical, batch)[SECOND]["state"] == "prepared"


def test_recheck_with_new_rows_reports_difference_then_retries_original(
    historical,
    install_source,
):
    install_source(lambda params, _: source_rows(params)[:1])
    batch, plan = freeze(historical)
    (window,) = plan["windows"]
    assert prepare(historical, batch)["pending"] == {window: [SECOND]}
    calls = install_source(lambda params, _: source_rows(params))
    facts = history.verify_etf_share_size_gap(
        duckdb=historical["duckdb"],
        lake_root=historical["lake_root"],
        batch_id=batch,
        window_id=window,
        start=FIRST,
        end=SECOND,
    )
    assert facts["differences"] == [0, 1] and facts["still_empty"] == []
    with pytest.raises(EtfShareSizeError, match="未证明"):
        history.accept_etf_share_size_empty_day(
            lake_root=historical["lake_root"],
            batch_id=batch,
            window_id=window,
            verification_id=facts["verification_id"],
            day=SECOND,
        )
    assert prepare(historical, batch, retry_windows=[window])["sends"] == 1
    assert len(calls) == 2 and status(historical, batch)[SECOND]["state"] == "prepared"


def test_two_day_gap_can_use_approved_adjacent_day(historical, install_source):
    def missing_one(params, _):
        return [record for record in source_rows(params) if record[0] != "20200108"]

    calls = install_source(missing_one)
    batch, plan = freeze(historical, EARLY_DAYS[-1])
    window = list(plan["windows"])[-1]
    assert prepare(historical, batch)["pending"] == {window: [EARLY_DAYS[-2]]}
    checked = history.verify_etf_share_size_gap(
        duckdb=historical["duckdb"],
        lake_root=historical["lake_root"],
        batch_id=batch,
        window_id=window,
        start="2020-01-07",
        end="2020-01-08",
    )
    assert checked["row_counts"] == {"2020-01-08": [0, 0]}
    assert checked["differences"] == [0, 0] and checked["still_empty"] == ["2020-01-08"]
    assert dict(calls[-1].params) == {
        "start_date": "20200107",
        "end_date": "20200108",
        "limit": 5000,
        "offset": 0,
    }


def test_cancelled_window_restarts_at_offset_zero_without_refetching_completed(
    historical,
    install_source,
):
    batch, plan = freeze(historical, EARLY_DAYS[-1])
    first, last = plan["windows"]
    cancelled = False

    def stop_during_second_window(params, _):
        nonlocal cancelled
        if params["start_date"] == "20200108":
            cancelled = True
        return source_rows(params)

    calls = install_source(stop_during_second_window)
    with pytest.raises(DownloadCancelled):
        prepare(historical, batch, is_cancelled=lambda: cancelled)
    assert status(historical, batch)[FIRST]["state"] == "prepared"
    assert status(historical, batch)[EARLY_DAYS[-1]]["state"] == "pending"
    followup = install_source(lambda params, _: source_rows(params))
    resumed = prepare(historical, batch)
    assert resumed["completed"] == [first, last] and resumed["sends"] == 1
    assert len(calls) == 2 and len(followup) == 1
    assert dict(followup[0].params)["offset"] == 0
    assert dict(followup[0].params)["start_date"] == "20200108"


def test_resume_preserves_published_file_before_event_and_uses_no_source(
    historical,
    isolated,
    install_source,
    monkeypatch,
):
    calls = install_source(lambda params, _: source_rows(params))
    batch, _ = freeze(historical)
    prepare(historical, batch)
    register(historical, batch)
    save = raw._write_json

    def stop_at_checkpoint(path, data):
        if path.name == "checkpoint.json":
            raise OSError("interrupted after atomic promotion")
        save(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(raw, "_write_json", stop_at_checkpoint)
        result = run_day(isolated, FIRST, batch=batch)
    assert not result.success and not result.get_asset_materialization_events()
    assert status(historical, batch)[FIRST]["state"] == "awaiting_checks"
    assert prepare(historical, batch)["sends"] == 0
    assert_checks(run_day(isolated, FIRST, batch=batch), isolated, FIRST)
    assert status(historical, batch)[FIRST]["state"] == "ready"
    assert FIRST in historical["instance"].get_dynamic_partitions(PARTITIONS)
    checkpoint = (
        etf_share_size_staging_root(historical["lake_root"])
        / "history"
        / batch
        / f"trade_date={FIRST}"
        / "checkpoint.json"
    )
    checkpoint.unlink()
    assert status(historical, batch)[FIRST]["state"] == "awaiting_checks"
    assert_checks(run_day(isolated, FIRST, batch=batch), isolated, FIRST)
    assert status(historical, batch)[FIRST]["state"] == "ready"
    assert len(calls) == 1
