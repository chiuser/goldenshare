"""Isolated Raw tests based on doc 128 and the 2020 listing-boundary source sample."""

import json
import re
import resource
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from time import monotonic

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
    INDEX_DAILY_BASIC_HISTORY_JOB,
    INDEX_DAILY_BASIC_JOB,
    INDEX_DAILY_BASIC_PARTITIONS,
    IndexDailyBasicError,
    index_daily_basic_history_indices,
)
from orchestrator.defs.io import index_daily_basic_raw as raw
from orchestrator.defs.jobs import index_daily_basic_history_backfill as annual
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
    temp_limit: str = "512GB"

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(
                temp_directory=Path(self.directory),
                max_temp_directory_size=self.temp_limit,
            )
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
    with duckdb.connect() as connection:
        plan = history.plan_index_daily_basic_history(
            **{key: value for key, value in options.items() if key != "duckdb"},
            connection=connection,
        )
    return options, plan


def prepare(options, plan, max_requests=15, **kwargs):
    with options["duckdb"].connect() as connection:
        return history.prepare_index_daily_basic_history(
            **options,
            connection=connection,
            batch_id=content_digest(plan),
            max_requests=max_requests,
            **kwargs,
        )


def run_year(
    options, plan, max_requests=15, *, job=None, gap_days=(), confirmed_source_gaps=None
):
    if job is None:
        job = annual.raw_tushare_index_daily_basic_history_backfill_job
    return job.execute_in_process(
        instance=options["instance"],
        resources={
            "duckdb": options["duckdb"],
            "lake_root": LakeRootResource(root_path=str(options["lake_root"])),
        },
        run_config={
            "ops": {
                "index_daily_basic_history_backfill_op": {
                    "config": {
                        "year": options["year"],
                        "through": options["through"],
                        "requested_dates": list(options["partitions"]),
                        "history_batch_id": content_digest(plan),
                        "max_source_requests": max_requests,
                        "gap_days": list(gap_days),
                        "confirmed_source_gaps": confirmed_source_gaps or {},
                    }
                }
            }
        },
        raise_on_error=False,
    )


def run_day(isolated, day, *, max_source_requests=None):
    _, _, job, instance = isolated
    asset_config = {}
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
    calls = install_source(lambda *_: daily_rows("20200102"))
    daily = run_day(isolated, EARLY)
    assert daily.success and len(calls) == 1
    existing = raw_index_daily_basic_path(isolated[0], EARLY)
    inode = existing.stat().st_ino
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated, (EARLY, BEFORE, FIRST))
    assert plan["ready"] == [EARLY] and plan["dates"] == [BEFORE, FIRST]
    output = run_year(options, plan)
    assert output.success and len(output.get_asset_check_evaluations()) == 4
    assert all(entry.passed for entry in output.get_asset_check_evaluations())
    assert existing.stat().st_ino == inode
    records = (
        isolated[3]
        .fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=raw.INDEX_DAILY_BASIC_KEY, asset_partitions=[EARLY]
            ),
            limit=2,
        )
        .records
    )
    assert [record.run_id for record in records] == [daily.run_id]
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
    for day, count in ((BEFORE, 14), (FIRST, 15)):
        assert len(published_rows(isolated, day)) == count
        assert published_rows(isolated, day) == list(daily_rows(day.replace("-", "")))
    replay = run_year(options, plan, max_requests=0)
    assert replay.success and not replay.get_asset_materialization_events()
    assert not replay.get_asset_check_evaluations() and len(calls) == 15
    _, current = plan_for(isolated, (EARLY, BEFORE, FIRST))
    assert current["ready"] == [EARLY, BEFORE, FIRST] and not current["ranges"]


def test_full_calendar_year_one_dagster_run(tmp_path, install_source, monkeypatch):
    from orchestrator.definitions import defs

    lake = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (lake / layer).mkdir(parents=True)
    duckdb = IsolatedDuckDB(directory=str(tmp_path / "duckdb"), temp_limit="0B")
    calendar = silver_trade_calendar_path(lake)
    calendar.parent.mkdir(parents=True)
    # Match the documented 2021 volume without reading the formal calendar.
    start, end = date(2021, 1, 4), date(2021, 12, 31)
    weekdays = [
        day
        for offset in range((end - start).days + 1)
        if (day := start + timedelta(days=offset)).weekday() < 5
    ]
    days = [
        day for i, day in enumerate(weekdays) if not (0 < i <= 17 * 15 and i % 15 == 0)
    ]
    assert len(days) == 243 and days[0] == start and days[-1] == end
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE open_days(day DATE)")
        connection.executemany(
            "INSERT INTO open_days VALUES (?)", [(day,) for day in days]
        )
        connection.execute(
            copy_query_to_parquet(
                """SELECT 'SSE' AS exchange, cast(day as date) AS trade_date,
                      cast(day as date) IN (SELECT day FROM open_days) AS is_open,
                      cast(NULL as date) AS pretrade_date
               FROM generate_series(DATE '2021-01-01', DATE '2021-12-31', INTERVAL 1 DAY) t(day)""",
                calendar,
            )
        )
    source_days = [day.strftime("%Y%m%d") for day in days]

    def source_row(code, day):
        row = row_for(code, day)
        # Make values differ across dates/codes so a misaligned slice cannot pass.
        return (*row[:2], Decimal(day) + CODES.index(code), *row[3:])

    calls = install_source(
        lambda params, _: tuple(
            source_row(params["ts_code"], day) for day in source_days
        )
    )
    job = defs().resolve_job_def(INDEX_DAILY_BASIC_HISTORY_JOB)
    instance_root = tmp_path / "instance"
    instance_root.mkdir()
    with dg.DagsterInstance.local_temp(
        str(instance_root), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        options, plan = plan_for(
            (lake, duckdb, None, instance),
            tuple(day.isoformat() for day in days),
            year=2021,
            through=end.isoformat(),
        )
        counters = {
            "duckdb": 0,
            "calendar": 0,
            "plan_loaded": 0,
            "latest_ids": 0,
            "checks": 0,
            "fetch": 0,
        }
        additions = []
        connection_factory = IsolatedDuckDB.connect
        read_calendar = history.index_daily_basic_open_days
        read_plan = history.read_index_daily_basic_history_plan
        latest_ids = instance.event_log_storage.get_latest_storage_id_by_partition
        partition_checks = instance.event_log_storage.get_asset_check_partition_info
        fetch = instance.fetch_materializations
        add = instance.add_dynamic_partitions
        promote = annual.promote_index_daily_basic_candidate

        def count(key, original):
            def counted(*args, **kwargs):
                counters[key] += 1
                return original(*args, **kwargs)

            return counted

        def add_once(name, partitions):
            additions.append((name, list(partitions)))
            return add(name, partitions)

        def after_source(*args, **kwargs):
            assert len(calls) == 15
            return promote(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(
                IsolatedDuckDB, "connect", count("duckdb", connection_factory)
            )
            patch.setattr(
                history, "index_daily_basic_open_days", count("calendar", read_calendar)
            )
            patch.setattr(
                history,
                "read_index_daily_basic_history_plan",
                count("plan_loaded", read_plan),
            )
            patch.setattr(
                instance.event_log_storage,
                "get_latest_storage_id_by_partition",
                count("latest_ids", latest_ids),
            )
            patch.setattr(
                instance.event_log_storage,
                "get_asset_check_partition_info",
                count("checks", partition_checks),
            )
            patch.setattr(instance, "fetch_materializations", count("fetch", fetch))
            patch.setattr(instance, "add_dynamic_partitions", add_once)
            patch.setattr(annual, "promote_index_daily_basic_candidate", after_source)
            started = monotonic()
            result = run_year(options, plan, max_requests=60, job=job)
            elapsed = monotonic() - started
            primary_counts = counters.copy()
            assert result.success and elapsed <= 300
            assert len(instance.get_runs()) == 1
            assert primary_counts == {
                "duckdb": 1,
                "calendar": 1,
                "plan_loaded": 0,
                "latest_ids": 2,
                "checks": 1,
                "fetch": 13,
            }
            assert additions == [
                (INDEX_DAILY_BASIC_PARTITIONS, list(options["partitions"]))
            ]
            assert [dict(call.params) for call in calls] == [
                {
                    "ts_code": code,
                    "start_date": "20210101",
                    "end_date": "20211231",
                    "limit": 3000,
                    "offset": 0,
                }
                for code in CODES
            ]
            assert all(call.fields == FIELDS for call in calls)
            assert len(result.get_asset_materialization_events()) == 243
            evaluations = result.get_asset_check_evaluations()
            assert len(evaluations) == 486
            materializations = fetch(
                dg.AssetRecordsFilter(asset_key=raw.INDEX_DAILY_BASIC_KEY), limit=244
            ).records
            by_day = {
                record.partition_key: record.storage_id for record in materializations
            }
            assert (
                set(by_day) == set(options["partitions"])
                and len(materializations) == 243
            )
            assert all(record.run_id == result.run_id for record in materializations)
            assert all(
                event.passed
                and event.blocking
                and event.target_materialization_data.storage_id
                == by_day[event.partition]
                and event.target_materialization_data.run_id == result.run_id
                for event in evaluations
            )
            assert {(event.partition, event.check_name) for event in evaluations} == {
                (day, name)
                for day in options["partitions"]
                for name in INDEX_DAILY_BASIC_CHECKS
            }
            started = monotonic()
            replay = run_year(options, plan, max_requests=0, job=job)
            replay_elapsed = monotonic() - started
            assert replay.success and len(calls) == 15 and len(additions) == 1
            assert not replay.get_asset_materialization_events()
            assert not replay.get_asset_check_evaluations()
            assert counters["calendar"] == 1 and counters["plan_loaded"] == 1
            assert counters["duckdb"] == 2
            assert (
                sum(
                    counters[key] - primary_counts[key]
                    for key in ("latest_ids", "checks", "fetch")
                )
                == 6
            )

        messages = [event.user_message for event in instance.all_logs(result.run_id)]
        prepared = next(
            message for message in messages if message.startswith("年度准备 ")
        )
        final = next(message for message in messages if "终验通过，243 日" in message)
        monthly = [
            (float(published), float(checked))
            for message in messages
            for published, checked in re.findall(
                r"文件与物化 ([0-9.]+) 秒，检查 ([0-9.]+) 秒", message
            )
        ]
        assert len(monthly) == 12

    paths = sorted((lake / "raw/tushare/index_daily_basic").glob("*/part-000.parquet"))
    assert [path.parent.name for path in paths] == [
        f"trade_date={day}" for day in options["partitions"]
    ]
    with duckdb.connect() as connection:
        query = connection.execute(
            "SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY trade_date, ts_code",
            [[str(path) for path in paths]],
        )
        assert tuple(column[0] for column in query.description) == FIELDS
        assert query.fetchall() == [
            source_row(code, day) for day in source_days for code in CODES
        ]
    staging = raw.index_daily_basic_staging_root(lake)
    batch = index_daily_basic_history_staging_path(staging, content_digest(plan))
    checkpoints = list(batch.glob("trade_date=*/checkpoint.json"))
    receipts = list(batch.glob("units/*/source.parquet"))
    assert len(checkpoints) == 243 and len(receipts) == 15
    assert all(json.loads(path.read_text())["published"] for path in checkpoints)
    spill_bytes = sum(
        path.stat().st_size
        for path in (tmp_path / "duckdb").rglob("*")
        if path.is_file()
    )
    print(
        f"annual={elapsed:.3f}s replay={replay_elapsed:.3f}s event_queries=16 "
        f"raw_bytes={sum(path.stat().st_size for path in paths)} "
        f"source_bytes={sum(path.stat().st_size for path in receipts)} "
        f"staging_bytes={sum(path.stat().st_size for path in batch.rglob('*') if path.is_file())} "
        f"spill_bytes_after_run={spill_bytes}"
    )
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes = peak_rss if sys.platform == "darwin" else peak_rss * 1024
    print(
        f"{prepared}\n{final}\n"
        f"publish={sum(item[0] for item in monthly):.3f}s "
        f"checks={sum(item[1] for item in monthly):.3f}s "
        f"peak_process_rss_bytes={peak_bytes}"
    )


def test_retired_history_entry_points(isolated, monkeypatch, capsys):
    _, _, job, instance = isolated
    with pytest.raises(dg.DagsterInvalidConfigError, match="history_batch_id"):
        job.execute_in_process(
            instance=instance,
            partition_key=FIRST,
            run_config={
                "ops": {INDEX_DAILY_BASIC_ASSET: {"config": {"history_batch_id": "x"}}}
            },
        )
    monkeypatch.setattr(
        "sys.argv",
        [
            "preview",
            "--lake-root",
            str(isolated[0]),
            "--year",
            "2020",
            "--through",
            "2020-12-31",
            "--partition-file",
            "unused",
            "--prepare",
        ],
    )
    with pytest.raises(SystemExit) as error:
        history.main()
    assert (
        error.value.code == 2
        and "unrecognized arguments: --prepare" in capsys.readouterr().err
    )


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
    assert len(calls) == 15 and list(result["facts"]) == [BEFORE]
    assert result["pending"] == {FIRST: [STAR]}
    assert not run_year(options, plan, max_requests=0).success and len(calls) == 15
    assert all(
        not raw_index_daily_basic_path(isolated[0], day).exists()
        for day in (BEFORE, FIRST)
    )
    calls = install_source(
        lambda *_: tuple(row for row in daily_rows("20200723") if row[0] != STAR)
    )
    confirmed_missing = prepare(options, plan, max_requests=1, gap_days=(FIRST,))
    assert len(calls) == 1 and confirmed_missing["pending"] == {FIRST: [STAR]}
    assert prepare(options, plan, max_requests=1)["sends"] == 0 and len(calls) == 1
    calls = install_source(lambda *_: daily_rows("20200723"))
    published = run_year(options, plan, max_requests=1, gap_days=(FIRST,))
    assert published.success and len(calls) == 1
    event = published.get_asset_materialization_events()[-1]
    facts = event.event_specific_data.materialization.metadata[
        "goldenshare/source"
    ].value
    assert len(facts["gap_receipts"]) == 2
    assert published_rows(isolated, FIRST) == list(daily_rows("20200723"))


def test_confirmed_source_gaps_use_saved_receipts_and_publish_only_source_rows(
    isolated, install_source
):
    days = (BEFORE, FIRST, LATER)
    missing_days = ("20200723", "20200724")
    approved = {day: [STAR] for day in (FIRST, LATER)}
    options, plan = plan_for(isolated, days)
    annual_calls = install_source(
        lambda params, _: tuple(
            row
            for row in year_rows(params)
            if not (row[0] == STAR and row[1] in missing_days)
        )
    )
    initial = run_year(options, plan)
    assert not initial.success and not initial.get_asset_materialization_events()
    assert len(annual_calls) == 15
    assert not run_year(options, plan, 0, confirmed_source_gaps=approved).success
    assert len(annual_calls) == 15

    daily_calls = install_source(
        lambda params, _: tuple(
            row for row in daily_rows(params["trade_date"]) if row[0] != STAR
        )
    )
    checked = run_year(options, plan, 2, gap_days=(FIRST, LATER))
    assert not checked.success and not checked.get_asset_materialization_events()
    assert [dict(call.params)["trade_date"] for call in daily_calls] == list(
        missing_days
    )
    mismatch = run_year(options, plan, 0, confirmed_source_gaps={FIRST: [MAIN]})
    assert not mismatch.success and not mismatch.get_asset_materialization_events()

    released = run_year(options, plan, 0, confirmed_source_gaps=approved)
    assert released.success and len(daily_calls) == 2 and len(annual_calls) == 15
    materializations = {
        event.event_specific_data.materialization.partition: event.event_specific_data.materialization.metadata
        for event in released.get_asset_materialization_events()
    }
    assert set(materializations) == set(days)
    assert all(
        meta["dagster/row_count"].value == 14 for meta in materializations.values()
    )
    source_for = {
        day: meta["goldenshare/source"].value for day, meta in materializations.items()
    }
    assert "confirmed_missing_codes" not in source_for[BEFORE]
    for day in (FIRST, LATER):
        assert source_for[day]["confirmed_missing_codes"] == [STAR]
        assert source_for[day]["gap_receipts"][0]["params"] == {
            "trade_date": day.replace("-", "")
        }
        assert published_rows(isolated, day) == [
            row for row in daily_rows(day.replace("-", "")) if row[0] != STAR
        ]
    evaluations = released.get_asset_check_evaluations()
    assert len(evaluations) == 6 and all(item.passed for item in evaluations)
    assert {
        item.partition: item.metadata["goldenshare/confirmed_missing_codes"].value
        for item in evaluations
        if "goldenshare/confirmed_missing_codes" in item.metadata
    } == approved

    replay = run_year(options, plan, 0, confirmed_source_gaps=approved)
    assert replay.success and not replay.get_asset_materialization_events()
    assert len(daily_calls) == 2
    _, new_plan = plan_for(isolated, days)
    assert new_plan["ready"] == list(days) and not new_plan["conflicts"]


def test_budget_preserves_completed_code_units_and_restarts_only_missing(
    isolated, install_source
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    with pytest.raises(IndexDailyBasicError, match="达到本次请求预算"):
        prepare(options, plan, max_requests=0)
    assert not calls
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
    options, plan = plan_for(isolated, (EARLY, BEFORE, FIRST))
    write = history.write_index_daily_basic_candidate

    def stop_on_first_day(*args, **kwargs):
        if args[4] == FIRST:
            raise OSError("candidate interrupted")
        return write(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(history, "write_index_daily_basic_candidate", stop_on_first_day)
        with pytest.raises(OSError, match="interrupted"):
            prepare(options, plan)
    result = prepare(options, plan, max_requests=0)
    assert result["sends"] == 0 and len(calls) == 15
    save = raw.save_index_daily_basic_record

    def stop_after_rename(path, facts):
        if facts["published"] and facts["date"] == FIRST:
            raise OSError("promoted but no event")
        save(path, facts)

    with monkeypatch.context() as patch:
        patch.setattr(raw, "save_index_daily_basic_record", stop_after_rename)
        interrupted = run_year(options, plan, max_requests=0)
    target = raw_index_daily_basic_path(isolated[0], FIRST)
    inode, sha = target.stat().st_ino, raw.index_daily_basic_file_sha(target)
    assert not interrupted.success
    assert [
        event.event_specific_data.materialization.partition
        for event in interrupted.get_asset_materialization_events()
    ] == [EARLY, BEFORE]
    assert [event.partition for event in interrupted.get_asset_check_evaluations()] == [
        EARLY,
        EARLY,
    ]
    early_file = raw_index_daily_basic_path(isolated[0], EARLY)
    early_inode = early_file.stat().st_ino
    resumed = run_year(options, plan, max_requests=0)
    assert resumed.success and len(calls) == 15
    assert (
        target.stat().st_ino == inode and raw.index_daily_basic_file_sha(target) == sha
    )
    assert early_file.stat().st_ino == early_inode
    assert len(resumed.get_asset_materialization_events()) == 2
    assert [event.partition for event in resumed.get_asset_check_evaluations()] == [
        BEFORE,
        BEFORE,
        FIRST,
        FIRST,
    ]
    records = (
        isolated[3]
        .fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=raw.INDEX_DAILY_BASIC_KEY, asset_partitions=[EARLY]
            ),
            limit=2,
        )
        .records
    )
    assert [record.run_id for record in records] == [interrupted.run_id]


def test_target_conflict_and_missing_batch_keep_source_and_raw_untouched(
    isolated, install_source
):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    prepare(options, plan)
    target = raw_index_daily_basic_path(isolated[0], FIRST)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"independent existing file")
    assert not run_year(options, plan, max_requests=0).success
    assert not run_year(options, {**plan, "identity": {}}).success
    assert target.read_bytes() == b"independent existing file" and len(calls) == 15
    _, conflicted = plan_for(isolated)
    assert conflicted["conflicts"] == [FIRST]


def test_changed_source_interval_cannot_publish_or_resume(isolated, install_source):
    calls = install_source(lambda params, _: year_rows(params))
    options, plan = plan_for(isolated)
    prepare(options, plan)
    lake = isolated[0]
    candidate = raw_index_daily_basic_staging_path(
        raw.index_daily_basic_staging_root(lake),
        FIRST,
        history_batch_id=content_digest(plan),
    )
    checkpoint = candidate.with_name("checkpoint.json")
    facts = json.loads(checkpoint.read_text(encoding="utf-8"))
    facts["source"]["units"][STAR]["params"]["start_date"] = "20200722"
    raw.save_index_daily_basic_record(checkpoint, facts)
    assert not run_year(options, plan, max_requests=0).success
    with pytest.raises(IndexDailyBasicError, match="源请求区间或分页记录不符"):
        prepare(options, plan)
    assert not raw_index_daily_basic_path(lake, FIRST).exists() and len(calls) == 15


def test_missing_source_field_stops_before_publication(isolated, install_source):
    calls = install_source(lambda *_: (STAR_FIRST[:-1],), fields=FIELDS[:-1])
    result = run_day(isolated, FIRST)
    assert not result.success and not result.get_asset_materialization_events()
    assert len(calls) == 1
    assert not raw_index_daily_basic_path(isolated[0], FIRST).exists()
