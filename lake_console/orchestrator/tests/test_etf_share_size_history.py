"""Isolated history preparation and the native Raw publication boundary."""

from decimal import Decimal

import pytest

from orchestrator.defs.bootstrap import etf_share_size_history as history
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.etf_share_size_contract import EtfShareSizeError
from orchestrator.defs.io import etf_share_size_raw as raw
from orchestrator.defs.paths import (
    etf_share_size_staging_root,
    raw_etf_share_size_path,
    silver_trade_calendar_path,
)
from orchestrator.tushare_download import DownloadCancelled
from tests import test_etf_share_size_raw as raw_fixtures
from tests.test_etf_share_size_raw import (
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
