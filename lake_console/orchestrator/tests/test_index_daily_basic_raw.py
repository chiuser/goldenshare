"""Isolated Raw tests based on doc 128 and the 2020 listing-boundary source sample."""

import json
from decimal import Decimal
from pathlib import Path

import dagster as dg
import pytest

from orchestrator.defs.assets.index_daily_basic import raw_tushare_index_daily_basic
from orchestrator.defs.bootstrap import index_daily_basic_history as history
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.index_daily_basic_checks import (
    index_daily_basic_raw_checks,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_CHECKS,
    INDEX_DAILY_BASIC_JOB,
    INDEX_DAILY_BASIC_PARTITIONS,
    IndexDailyBasicError,
    index_daily_basic_history_indices,
)
from orchestrator.defs.io import index_daily_basic_raw as raw
from orchestrator.defs.jobs.index_daily_basic_update import (
    raw_tushare_index_daily_basic_update_job,
)
from orchestrator.defs.paths import (
    index_daily_basic_history_staging_path,
    raw_index_daily_basic_path,
    raw_index_daily_basic_staging_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.tushare_download import TushareDownloader
from orchestrator.tushare_download.configuration import ConfigurationSnapshot
from orchestrator.tushare_download.contract_registry import (
    ContractRegistry,
    content_digest,
)
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_api import _build_downloader
from orchestrator.tushare_download.download_errors import (
    DownloadError,
    DownloadErrorCode,
)
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests.tushare_download.fixtures import FakeClock, ScriptTransport

FIELDS = (
    "ts_code",
    "trade_date",
    "total_mv",
    "float_mv",
    "total_share",
    "float_share",
    "free_share",
    "turnover_rate",
    "turnover_rate_f",
    "pe",
    "pe_ttm",
    "pb",
)
CODES = tuple(
    sorted(
        (
            "000001.SH",
            "000005.SH",
            "000006.SH",
            "000016.SH",
            "000300.SH",
            "000688.SH",
            "000852.SH",
            "000905.SH",
            "399001.SZ",
            "399005.SZ",
            "399006.SZ",
            "399016.SZ",
            "399300.SZ",
            "399673.SZ",
            "399905.SZ",
        )
    )
)
MAIN, STAR = "000001.SH", "000688.SH"
EARLY, BEFORE, FIRST, LATER, CLOSED = (
    "2020-01-02",
    "2020-07-22",
    "2020-07-23",
    "2020-07-24",
    "2020-07-25",
)
SOURCE_DAYS = ("20200102", "20200722", "20200723", "20200724")
# Source sample documented in the LLD. Remaining values model nullable, negative and
# exact four-decimal fields without using the writer to compute expected values.
STAR_FIRST = (
    STAR,
    "20200723",
    Decimal("1177304141739.03"),
    Decimal("341037697540.16"),
    23710560750,
    6300977931,
    5519683382,
    Decimal("3.6891"),
    Decimal("4.1633"),
    Decimal("85.7583"),
    Decimal("86.0121"),
    Decimal("8.378"),
)


def row_for(code, day):
    if (code, day) == STAR_FIRST[:2]:
        return STAR_FIRST
    return (
        code,
        day,
        Decimal("101.1234"),
        None,
        102,
        40,
        15,
        Decimal("0.1234"),
        Decimal("0.3534"),
        Decimal("-6.2314"),
        None,
        Decimal("3.7"),
    )


class IsolatedDuckDB(DuckDBResource):
    directory: str

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=Path(self.directory))
        )


@pytest.fixture
def isolated(tmp_path):
    lake = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"))
    calendar = silver_trade_calendar_path(lake)
    calendar.parent.mkdir(parents=True)
    # Unrelated dates are treated as closed in this intentionally small fixture.
    with duckdb.connect() as connection:
        connection.execute(
            copy_query_to_parquet(
                """SELECT 'SSE' AS exchange, cast(day as date) AS trade_date,
                      cast(day as date) IN ('2020-01-02','2020-07-22','2020-07-23','2020-07-24','2026-11-27') AS is_open,
                      cast(NULL as date) AS pretrade_date
               FROM generate_series(DATE '2020-01-02', DATE '2026-11-27', INTERVAL 1 DAY) t(day)""",
                calendar,
            )
        )
    defs = dg.Definitions(
        assets=[raw_tushare_index_daily_basic, dg.AssetSpec("silver_trade_calendar")],
        asset_checks=[index_daily_basic_raw_checks],
        jobs=[raw_tushare_index_daily_basic_update_job],
        resources={
            "duckdb": duckdb,
            "lake_root": LakeRootResource(root_path=str(lake)),
        },
    )
    with dg.DagsterInstance.ephemeral() as instance:
        instance.add_dynamic_partitions(
            INDEX_DAILY_BASIC_PARTITIONS,
            [EARLY, BEFORE, FIRST, LATER, CLOSED, "2019-12-31", "2026-11-30"],
        )
        yield lake, duckdb, defs.resolve_job_def(INDEX_DAILY_BASIC_JOB), instance


def year_rows(params):
    return tuple(
        row_for(params["ts_code"], day)
        for day in SOURCE_DAYS
        if params["start_date"] <= day <= params["end_date"]
    )


def daily_rows(day):
    return tuple(
        row_for(code, day) for code in CODES if code != STAR or day >= "20200723"
    )


@pytest.fixture
def install_source(monkeypatch):
    def install(answer, *, fields=FIELDS):
        calls = []

        def respond(request, attempt):
            produced = answer(dict(request.params), attempt)
            if isinstance(produced, AttemptFailure):
                return produced
            return SourcePage(
                fields, tuple(SourceRecord(fields, row, 0) for row in produced)
            )

        def build():
            clock = FakeClock()
            return _build_downloader(
                ConfigurationSnapshot("isolated", "http://127.0.0.1:1"),
                ContractRegistry(CONTRACTS),
                DatasetTransportMapping(BINDINGS),
                lambda *_: ScriptTransport(respond, calls),
                clock,
                clock.sleep,
            )

        monkeypatch.setattr(TushareDownloader, "load", staticmethod(build))
        return calls

    return install


def plan_for(isolated, days=(BEFORE, FIRST), *, year=2020, through="2020-12-31"):
    lake, duckdb, _, instance = isolated
    options = {
        "instance": instance,
        "duckdb": duckdb,
        "lake_root": lake,
        "year": year,
        "through": through,
        "partitions": days,
    }
    return options, history.plan_index_daily_basic_history(**options)


def prepare(options, plan, max_requests=15, **kwargs):
    return history.prepare_index_daily_basic_history(
        **options,
        batch_id=content_digest(plan),
        max_requests=max_requests,
        **kwargs,
    )


def run_day(isolated, day, batch=None, *, max_source_requests=None):
    _, _, job, instance = isolated
    asset_config = {}
    if batch is not None:
        asset_config["history_batch_id"] = batch
    if max_source_requests is not None:
        asset_config["max_source_requests"] = max_source_requests
    return job.execute_in_process(
        partition_key=day,
        instance=instance,
        run_config={"ops": {INDEX_DAILY_BASIC_ASSET: {"config": asset_config}}},
        raise_on_error=False,
    )


def published_rows(isolated, day):
    lake, duckdb, _, _ = isolated
    with duckdb.connect() as connection:
        query = connection.execute(
            f"SELECT * FROM {read_parquet(raw_index_daily_basic_path(lake, day))} ORDER BY ts_code"
        )
        assert tuple(column[0] for column in query.description) == FIELDS
        return query.fetchall()


def test_scope_cutoff_and_closed_days(isolated):
    assert tuple(index_daily_basic_history_indices()) == CODES
    entry = get_lake_asset_catalog_entry(INDEX_DAILY_BASIC_ASSET)
    assert entry.blocking_check_names == INDEX_DAILY_BASIC_CHECKS
    assert (
        entry.source_api == "index_dailybasic"
        and entry.event_policy.value == "dagster_run_only"
    )
    assert tuple(column.name for column in entry.column_schema) == FIELDS
    _, plan = plan_for(isolated, (BEFORE, FIRST))
    assert plan["ranges"][MAIN] == [EARLY, "2020-12-31"]
    assert plan["ranges"][STAR] == [FIRST, "2020-12-31"]
    assert plan["expected_codes"][BEFORE] == [code for code in CODES if code != STAR]
    assert plan["expected_codes"][FIRST] == list(CODES)
    _, before_listing = plan_for(isolated, (BEFORE,))
    assert STAR not in before_listing["ranges"]
    _, clipped = plan_for(isolated, ("2026-11-27",), year=2026, through="2026-11-27")
    assert clipped["ranges"][MAIN] == ["2026-01-01", "2026-11-27"]
    for days in ((CLOSED,), (EARLY, "2021-01-04"), (EARLY, EARLY)):
        with pytest.raises(IndexDailyBasicError):
            plan_for(isolated, days)


def test_daily_input_and_publication_keep_source_codes(isolated, install_source):
    extra = row_for("000999.SH", "20200723")
    calls = install_source(lambda *_: (*daily_rows("20200723"), extra))
    result = run_day(isolated, FIRST)
    assert result.success and len(result.get_asset_check_evaluations()) == 2
    assert all(check.passed for check in result.get_asset_check_evaluations())
    assert [dict(call.params) for call in calls] == [
        {"trade_date": "20200723", "limit": 3000, "offset": 0}
    ]
    assert calls[0].api_name == "index_dailybasic" and calls[0].fields == FIELDS
    assert published_rows(isolated, FIRST) == sorted((*daily_rows("20200723"), extra))
    for invalid in (CLOSED, "2019-12-31", "2026-11-30"):
        assert not run_day(isolated, invalid).success
    assert len(calls) == 1


def test_first_open_day_keeps_all_14_rows(isolated, install_source):
    calls = install_source(lambda *_: daily_rows("20200102"))
    result = run_day(isolated, EARLY)
    assert result.success and all(
        entry.passed for entry in result.get_asset_check_evaluations()
    )
    assert len(calls) == 1 and dict(calls[0].params)["trade_date"] == "20200102"
    assert published_rows(isolated, EARLY) == list(daily_rows("20200102"))


def test_annual_prepare_and_published_candidate_use_same_14_and_15_rows(
    isolated, install_source
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated, (BEFORE, FIRST))
    result = prepare(options, plan)
    assert result["sends"] == 15 and not result["pending"]
    assert [dict(call.params) for call in calls] == [
        {
            "ts_code": code,
            "start_date": "20200723" if code == STAR else "20200102",
            "end_date": "20201231",
            "limit": 3000,
            "offset": 0,
        }
        for code in CODES
    ]
    lake, _, _, _ = isolated
    assert not raw_index_daily_basic_path(lake, FIRST).exists()
    for day, count in ((BEFORE, 14), (FIRST, 15)):
        output = run_day(isolated, day, result["batch_id"])
        assert output.success and all(
            entry.passed for entry in output.get_asset_check_evaluations()
        )
        assert len(published_rows(isolated, day)) == count
        assert published_rows(isolated, day) == list(daily_rows(day.replace("-", "")))
    assert run_day(isolated, FIRST, result["batch_id"]).success and len(calls) == 15
    assert prepare(options, plan)["sends"] == 0
    _, current = plan_for(isolated, (BEFORE, FIRST))
    assert current["ready"] == [BEFORE, FIRST] and not current["ranges"]


def test_full_page_and_empty_tail(isolated, install_source):
    full = tuple(row_for(f"{i:06}.SH", "20200722") for i in range(3000))
    calls = install_source(lambda params, _: full if params["offset"] == 0 else ())
    out = run_day(isolated, BEFORE)
    assert out.success
    assert [dict(call.params)["offset"] for call in calls] == [0, 3000]
    (event,) = out.get_asset_materialization_events()
    receipt = event.event_specific_data.materialization.metadata[
        "goldenshare/source"
    ].value
    assert (
        receipt["pages"] == [[0, 3000], [3000, 0]] and receipt["termination"] == "empty"
    )


@pytest.mark.parametrize("short_page", [True, False])
def test_daily_sample_budget_counts_retries_and_stops_before_next_page(
    isolated, install_source, short_page
):
    day = "20200722"
    rows = (
        daily_rows(day)
        if short_page
        else tuple(row_for(f"{index:06}.SH", day) for index in range(3000))
    )
    failure = AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
    calls = install_source(lambda _, attempt: failure if attempt < 4 else rows)

    result = run_day(isolated, BEFORE, max_source_requests=4)

    assert [dict(call.params)["offset"] for call in calls] == [0, 0, 0, 0]
    assert result.success == short_page
    target = raw_index_daily_basic_path(isolated[0], BEFORE)
    assert target.exists() == short_page
    if short_page:
        (event,) = result.get_asset_materialization_events()
        receipt = event.event_specific_data.materialization.metadata[
            "goldenshare/source"
        ].value
        assert receipt["request_count"] == 4
        assert published_rows(isolated, BEFORE) == list(rows)
    else:
        assert not result.get_asset_materialization_events()


@pytest.mark.parametrize(
    "invalid",
    (
        (),
        (row_for(MAIN, "20200722"),),
        (STAR_FIRST, STAR_FIRST),
        (STAR_FIRST[:2] + (Decimal("1.00005"),) + STAR_FIRST[3:],),
    ),
)
def test_daily_bad_source_preserves_existing_file(isolated, install_source, invalid):
    install_source(lambda *_: (STAR_FIRST,))
    assert run_day(isolated, FIRST).success
    path = raw_index_daily_basic_path(isolated[0], FIRST)
    before = path.read_bytes()
    install_source(lambda *_: invalid)
    fail = run_day(isolated, FIRST)
    assert (
        not fail.success
        and not fail.get_asset_materialization_events()
        and path.read_bytes() == before
    )


def test_gap_is_per_day_and_explicitly_approved(isolated, install_source):
    calls = install_source(
        lambda params, _: tuple(
            row for row in year_rows(params) if row[:2] != (STAR, "20200723")
        )
    )
    options, plan = plan_for(isolated)
    result = prepare(options, plan)
    assert len(calls) == 15 and result["prepared"] == [BEFORE]
    assert result["pending"] == {FIRST: [STAR]}
    assert not run_day(isolated, FIRST, result["batch_id"]).success and len(calls) == 15
    calls = install_source(
        lambda *_: tuple(row for row in daily_rows("20200723") if row[0] != STAR)
    )
    confirmed_missing = prepare(options, plan, max_requests=1, gap_days=(FIRST,))
    assert len(calls) == 1 and confirmed_missing["pending"] == {FIRST: [STAR]}
    assert prepare(options, plan, max_requests=1)["sends"] == 0 and len(calls) == 1
    calls = install_source(lambda *_: daily_rows("20200723"))
    corrected = prepare(options, plan, max_requests=1, gap_days=(FIRST,))
    assert not corrected["pending"] and corrected["sends"] == 1
    published = run_day(isolated, FIRST, result["batch_id"])
    assert published.success and len(calls) == 1
    (event,) = published.get_asset_materialization_events()
    facts = event.event_specific_data.materialization.metadata[
        "goldenshare/source"
    ].value
    assert len(facts["gap_receipts"]) == 2
    assert published_rows(isolated, FIRST) == list(daily_rows("20200723"))


def test_budget_preserves_completed_code_units_and_restarts_only_missing(
    isolated, install_source
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    with pytest.raises(IndexDailyBasicError, match="达到本次请求预算"):
        prepare(options, plan, max_requests=2)
    assert [dict(call.params)["ts_code"] for call in calls] == list(CODES[:2])
    root = index_daily_basic_history_staging_path(
        raw.index_daily_basic_staging_root(isolated[0]), content_digest(plan)
    )
    assert sorted(path.name for path in (root / "units").iterdir()) == list(CODES[:2])
    calls = install_source(lambda params, _: year_rows(params))
    assert prepare(options, plan, max_requests=13)["sends"] == 13
    assert [dict(call.params)["ts_code"] for call in calls] == list(CODES[2:])


def test_failed_page_restarts_that_scope_from_zero(isolated, install_source):
    rows = (
        row_for(MAIN, "20200102"),
    ) * 3000  # Deliberately not a publishable annual result.
    failure = AttemptFailure(DownloadErrorCode.UNCLASSIFIED_SOURCE)
    calls = install_source(lambda params, _: rows if params["offset"] == 0 else failure)
    options, plan = plan_for(isolated)
    with pytest.raises(DownloadError):
        prepare(options, plan)
    assert [dict(call.params)["offset"] for call in calls] == [0, 3000]
    calls = install_source(lambda params, _: year_rows(params))
    assert prepare(options, plan)["sends"] == 15
    assert calls[0].position.offset == 0 and dict(calls[0].params)["ts_code"] == MAIN


def test_resume_after_day_candidate_and_after_rename_without_event(
    isolated, install_source, monkeypatch
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    write = history.write_index_daily_basic_candidate

    def stop_on_first_day(*args, **kwargs):
        if args[4] == FIRST:
            raise OSError("candidate interrupted")
        return write(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(history, "write_index_daily_basic_candidate", stop_on_first_day)
        with pytest.raises(OSError, match="interrupted"):
            prepare(options, plan)
    result = prepare(options, plan)
    assert result["sends"] == 0 and len(calls) == 15
    save = raw.save_index_daily_basic_record

    def stop_after_rename(path, facts):
        if facts["published"]:
            raise OSError("promoted but no event")
        save(path, facts)

    with monkeypatch.context() as patch:
        patch.setattr(raw, "save_index_daily_basic_record", stop_after_rename)
        interrupted = run_day(isolated, FIRST, result["batch_id"])
    assert (
        not interrupted.success and not interrupted.get_asset_materialization_events()
    )
    assert run_day(isolated, FIRST, result["batch_id"]).success and len(calls) == 15


def test_target_conflict_and_missing_batch_keep_source_and_raw_untouched(
    isolated, install_source
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    result = prepare(options, plan)
    target = raw_index_daily_basic_path(isolated[0], FIRST)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"independent existing file")
    assert not run_day(isolated, FIRST, result["batch_id"]).success
    assert not run_day(isolated, BEFORE, "0" * 64).success
    assert target.read_bytes() == b"independent existing file" and len(calls) == 15
    _, conflicted = plan_for(isolated)
    assert conflicted["conflicts"] == [FIRST]


def test_changed_source_interval_cannot_publish_or_resume(isolated, install_source):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    result = prepare(options, plan)
    lake = isolated[0]
    candidate = raw_index_daily_basic_staging_path(
        raw.index_daily_basic_staging_root(lake),
        FIRST,
        history_batch_id=result["batch_id"],
    )
    checkpoint = candidate.with_name("checkpoint.json")
    facts = json.loads(checkpoint.read_text(encoding="utf-8"))
    facts["source"]["units"][STAR]["params"]["start_date"] = "20200722"
    raw.save_index_daily_basic_record(checkpoint, facts)
    assert not run_day(isolated, FIRST, result["batch_id"]).success
    with pytest.raises(IndexDailyBasicError, match="源请求区间或分页记录不符"):
        prepare(options, plan)
    assert not raw_index_daily_basic_path(lake, FIRST).exists() and len(calls) == 15


def test_missing_source_field_stops_before_publication(isolated, install_source):
    calls = install_source(lambda *_: (STAR_FIRST[:-1],), fields=FIELDS[:-1])
    result = run_day(isolated, FIRST)
    assert not result.success and not result.get_asset_materialization_events()
    assert len(calls) == 1
    assert not raw_index_daily_basic_path(isolated[0], FIRST).exists()
