"""CCTV LLD acceptance on isolated Lake paths and Dagster storage."""

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256

import dagster as dg
import pytest
from dagster._core.storage.tags import PARTITION_NAME_TAG
from dagster._core.test_utils import freeze_time

from orchestrator.defs.assets.cctv_news import cctv_news_days, silver_cctv_news
from orchestrator.defs.bootstrap.cctv_news_history import CctvNewsHistory, plan_history
from orchestrator.defs.bootstrap.cctv_news_history_cli import main as history_cli
from orchestrator.defs.bootstrap.cctv_news_history_events import (
    reconcile_history_events,
)
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.cctv_news_checks import silver_cctv_news_file_exists_check
from orchestrator.defs.io import cctv_news as cctv_io
from orchestrator.defs.io.cctv_news import (
    CctvNewsError,
    CctvNewsStore,
    transcript_frame,
)
from orchestrator.defs.jobs.cctv_news import silver_cctv_news_update_job
from orchestrator.defs.prod_db.cctv_news import CctvNewsHistorySource
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.cctv_news import CCTV_NEWS_CHECK
from orchestrator.defs.schedules.cctv_news import silver_cctv_news_update_schedule
from orchestrator.tushare_download.download_api import TushareDownloader

from .tushare_download.test_tushare_download_http_integration import (
    Reply,
    localhost_source,
)

# Field names and date forms match the real envelopes and Prod schema audited in
# the CCTV LLD. Text fixtures are independent of the transformation and hash SQL.
DAY = "2026-12-01"
GAP = "2026-12-02"
EMPTY = "2026-12-03"
SOURCE_FIELDS = ["date", "title", "content"]


def _http(rows, *, error_code=0, fields=SOURCE_FIELDS):
    return Reply(
        200,
        json.dumps(
            {"code": error_code, "data": {"fields": fields, "items": rows}}
        ).encode(),
    )


@pytest.fixture
def store(tmp_path):
    root = (tmp_path / "lake").resolve()
    staging = root.parent / "data_lake_staging"
    root.mkdir()
    staging.mkdir()
    return CctvNewsStore.for_lake(root)


def _configured(monkeypatch, url):
    monkeypatch.setenv("TUSHARE_TOKEN", "isolated-token")
    monkeypatch.setenv("TUSHARE_BASE_URL", url)


def _rows(store, day):
    with store.connection(store.work("verification", day)) as connection:
        return connection.execute(
            "SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY content",
            [str(store.target(day))],
        ).fetchall()


def _defs(store):
    check_only = dg.define_asset_job(
        "isolated_cctv_check_only",
        selection=dg.AssetSelection.checks_for_assets(silver_cctv_news),
    )
    return dg.Definitions(
        assets=[silver_cctv_news],
        asset_checks=[silver_cctv_news_file_exists_check],
        jobs=[silver_cctv_news_update_job, check_only],
        schedules=[silver_cctv_news_update_schedule],
        resources={"lake_root": LakeRootResource(root_path=str(store.root))},
    )


def _events(result):
    mats = [
        event.event_specific_data.materialization.partition
        for event in result.get_asset_materialization_events()
    ]
    checks = [
        (event.event_specific_data.partition, event.event_specific_data.passed)
        for event in result.all_events
        if event.event_type_value == "ASSET_CHECK_EVALUATION"
    ]
    return mats, checks


def test_registered_downloader_uses_full_page_then_empty_and_deduplicates(
    store, monkeypatch
):
    payload = [
        ["20261201", "\u3000同题 ", " \u00a0正文甲 "],
        ["20261201", "同题", "正文乙"],
    ] * 50

    def respond(body, _):
        return _http(payload[body["params"]["offset"] : body["params"]["offset"] + 100])

    with localhost_source(respond) as (url, requests):
        _configured(monkeypatch, url)
        result = (
            _defs(store)
            .resolve_job_def("silver_cctv_news_update_job")
            .execute_in_process(partition_key=DAY)
        )

    assert result.success and _events(result) == ([DAY], [(DAY, True)])
    assert [body["params"] for _, body, _ in requests] == [
        {"date": "20261201", "limit": 100, "offset": 0},
        {"date": "20261201", "limit": 100, "offset": 100},
    ]
    assert all(
        b["api_name"] == "cctv_news" and b["fields"] == "date,title,content"
        for _, b, _ in requests
    )
    expected = [
        (
            date(2026, 12, 1),
            "同题",
            text,
            sha256(f'["2026-12-01","同题","{text}"]'.encode()).hexdigest(),
        )
        for text in ("正文乙", "正文甲")
    ]
    assert _rows(store, DAY) == expected


def test_optional_output_missing_day_and_check_only_no_parquet_read(store, monkeypatch):
    with localhost_source(lambda *_: _http([])) as (url, requests):
        _configured(monkeypatch, url)
        with dg.DagsterInstance.ephemeral() as instance:
            defs = _defs(store)
            result = defs.resolve_job_def(
                "silver_cctv_news_update_job"
            ).execute_in_process(
                partition_key=EMPTY,
                instance=instance,
                raise_on_error=False,
            )
            assert not result.success and _events(result) == ([], [(EMPTY, False)])
            assert not store.target(EMPTY).exists()
            check_only = defs.resolve_job_def("isolated_cctv_check_only")
            missing = check_only.execute_in_process(
                tags={PARTITION_NAME_TAG: EMPTY},
                instance=instance,
                raise_on_error=False,
            )
            assert not missing.success and _events(missing) == ([], [(EMPTY, False)])

            file = store.target(EMPTY)
            file.parent.mkdir(parents=True)
            file.write_bytes(b"existence-only fixture; not a Parquet file")
            exists = check_only.execute_in_process(
                tags={PARTITION_NAME_TAG: EMPTY}, instance=instance
            )
            assert exists.success and _events(exists) == ([], [(EMPTY, True)])
            info = instance.event_log_storage.get_asset_check_partition_info(
                [dg.AssetCheckKey(silver_cctv_news.key, CCTV_NEWS_CHECK)],
                partition_keys=[EMPTY],
            )
            assert [item.partition_key for item in info] == [EMPTY]
        assert len(requests) == 1


def test_wrong_broadcast_day_preserves_existing_file(store, monkeypatch):
    with localhost_source(lambda *_: _http([["20261201", "标题", "原稿"]])) as (url, _):
        _configured(monkeypatch, url)
        original = cctv_io.update_transcript_day(
            store, TushareDownloader.load(), DAY, "original"
        )
    before = original["candidate"]
    with localhost_source(lambda *_: _http([["20261202", "标题", "错日期"]])) as (
        url,
        _,
    ):
        _configured(monkeypatch, url)
        with pytest.raises(CctvNewsError, match="out-of-range"):
            cctv_io.update_transcript_day(
                store, TushareDownloader.load(), DAY, "bad-date"
            )
    assert cctv_io.fingerprint(store.target(DAY)) == before


def test_daily_merge_and_empty_replay_keep_old_and_new_transcripts(store, monkeypatch):
    pages = [
        [["20261201", "同题", "原稿"]],
        [["20261201", "同题", "原稿"], ["20261201", "同题", "新增段"]],
        [],
    ]
    with localhost_source(lambda body, index: _http(pages[index - 1])) as (url, _):
        _configured(monkeypatch, url)
        for name in ("initial", "merge", "empty"):
            result = cctv_io.update_transcript_day(
                store, TushareDownloader.load(), DAY, name
            )
    assert result["state"] == "existing"
    assert {row[2] for row in _rows(store, DAY)} == {"原稿", "新增段"}


def test_source_failure_is_not_an_empty_capture(store, monkeypatch):
    def error(*_):
        return Reply(200, b'{"code":-2001,"msg":"permission denied","data":null}')

    with localhost_source(error) as (url, _):
        _configured(monkeypatch, url)
        result = (
            _defs(store)
            .resolve_job_def("silver_cctv_news_update_job")
            .execute_in_process(
                partition_key=DAY,
                raise_on_error=False,
            )
        )
    assert not result.success and _events(result) == ([], [])
    assert not store.target(DAY).exists()
    assert not (store.work("update", result.run_id) / "capture.json").exists()


def test_schedule_targets_current_shanghai_day_and_is_stopped(store, monkeypatch):
    scheduled = datetime(2026, 12, 6, 4, 35, tzinfo=timezone(timedelta(hours=14)))
    definitions = _defs(store)
    tick = silver_cctv_news_update_schedule.evaluate_tick(
        dg.build_schedule_context(
            scheduled_execution_time=scheduled,
            repository_def=definitions.get_repository_def(),
        )
    )
    (request,) = tick.run_requests
    assert request.partition_key == "2026-12-05"
    assert request.run_key == "silver_cctv_news:2026-12-05"
    assert (
        silver_cctv_news_update_schedule.default_status
        == dg.DefaultScheduleStatus.STOPPED
    )
    assert silver_cctv_news_update_schedule.cron_schedule == "35 22 * * *"
    assert silver_cctv_news_update_schedule.execution_timezone == "Asia/Shanghai"
    with (
        freeze_time(scheduled),
        localhost_source(lambda *_: _http([["20261205", "当日标题", "当日正文"]])) as (
            url,
            requests,
        ),
    ):
        assert cctv_news_days.get_last_partition_key() == "2026-12-05"
        _configured(monkeypatch, url)
        job = definitions.resolve_job_def(silver_cctv_news_update_schedule.job_name)
        result = job.execute_in_process(
            partition_key=request.partition_key,
            run_config=request.run_config,
            tags=request.tags,
        )
    assert [body["params"]["date"] for _, body, _ in requests] == ["20261205"]
    assert result.success and _events(result) == (["2026-12-05"], [("2026-12-05", True)])
    assert store.target("2026-12-05").is_file()
    assert not store.target("2026-12-04").exists()
    entry = get_lake_asset_catalog_entry("silver_cctv_news")
    assert entry.blocking_check_names == (CCTV_NEWS_CHECK,)
    assert entry.default_daily_ingestion_source.value == "tushare_api"


class FixtureHistorySource:
    def __init__(self):
        self.reads = 0
        self.interrupt = False

    def counts(self, start, end):
        assert (start, end) == (date(2026, 12, 1), date(2026, 12, 4))
        return {DAY: 3}

    def batches(self, *_):
        self.reads += 1
        yield transcript_frame([(date(2026, 12, 1), "一", "第一段")])
        if self.interrupt:
            raise InterruptedError("simulated unsealed read")
        yield transcript_frame(
            [
                (date(2026, 12, 1), "一", "第一段"),
                (date(2026, 12, 1), "一", "第二段"),
            ]
        )


def test_history_keeps_gap_and_resumes_after_capture_and_replace(store, monkeypatch):
    source = FixtureHistorySource()
    plan = plan_history(store, source, date(2026, 12, 1), date(2026, 12, 4))
    history = CctvNewsHistory(store, plan)
    assert not store.work().exists()
    source.interrupt = True
    with pytest.raises(InterruptedError, match="unsealed"):
        history.capture(DAY, source)
    assert not (history.directory(DAY) / "capture.json").exists()
    source.interrupt = False
    assert history.capture(DAY, source)["row_count"] == 3
    assert history.capture(DAY, source)["row_count"] == 3 and source.reads == 2

    def respond(body, _):
        if body["params"]["date"] == "20261202":
            return _http([["20261202", "补回", "补回正文"]])
        return _http([])

    with localhost_source(respond) as (url, requests):
        _configured(monkeypatch, url)
        assert history.build(DAY, TushareDownloader.load) == {
            "prepared": 2,
            "missing": 1,
        }
        assert [b["params"]["date"] for _, b, _ in requests] == ["20261202", "20261203"]
    assert not list(store.root.rglob("*.parquet"))
    assert history.audit(DAY)["counts"] == {"prepared": 2, "missing": 1}

    replace = cctv_io.durable_replace

    def cut(candidate, target):
        replace(candidate, target)
        raise InterruptedError("simulated replaced file without receipt")

    with monkeypatch.context() as patch:
        patch.setattr(cctv_io, "durable_replace", cut)
        with pytest.raises(InterruptedError, match="without receipt"):
            history.promote(DAY)
    existing = store.target(DAY)
    assert existing.is_file()
    before = existing.stat().st_mtime_ns
    assert history.promote(DAY) == {"committed": 2, "missing": 1}
    assert existing.stat().st_mtime_ns == before
    assert len(_rows(store, DAY)) == 2 and len(_rows(store, GAP)) == 1
    gaps = history.status(DAY)["gaps"]
    assert [g["day"] for g in gaps] == [EMPTY] and gaps[0][
        "reason"
    ] == "source_returned_zero_rows"
    assert not store.target(EMPTY).exists() and source.reads == 2

    with dg.DagsterInstance.ephemeral() as instance:
        assert reconcile_history_events(history, DAY, instance) == {
            "committed_dates": 2,
            "pending_materializations": 2,
            "pending_checks": 2,
        }
        assert not instance.fetch_materializations(
            silver_cctv_news.key, limit=3
        ).records
        report = instance.report_runless_asset_event

        def stop_after_event(event):
            report(event)
            raise InterruptedError("simulated event inserted before receipt")

        with monkeypatch.context() as patch:
            patch.setattr(instance, "report_runless_asset_event", stop_after_event)
            with pytest.raises(InterruptedError, match="event inserted"):
                reconcile_history_events(history, DAY, instance, apply=True)
        resumed = reconcile_history_events(history, DAY, instance, apply=True)
        assert resumed["pending_materializations"] == 1
        assert reconcile_history_events(history, DAY, instance, apply=True) == {
            "committed_dates": 2,
            "pending_materializations": 0,
            "pending_checks": 0,
            "reporting_complete": True,
        }
        events = instance.fetch_materializations(silver_cctv_news.key, limit=10).records
        assert Counter(e.asset_materialization.partition for e in events) == {
            DAY: 1,
            GAP: 1,
        }


def test_promote_conflict_keeps_new_file_and_cli_requires_apply(store, monkeypatch):
    source = FixtureHistorySource()
    history = CctvNewsHistory(
        store, plan_history(store, source, date(2026, 12, 1), date(2026, 12, 4))
    )
    history.capture(DAY, source)
    with localhost_source(lambda *_: _http([])) as (url, _):
        _configured(monkeypatch, url)
        history.build(DAY, TushareDownloader.load)
    history.audit(DAY)
    target = store.target(DAY)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"another writer")
    with pytest.raises(CctvNewsError, match="conflicts"):
        history.promote(DAY)
    assert target.read_bytes() == b"another writer"
    with pytest.raises(SystemExit, match="2"):
        history_cli(["promote", "--plan-file", "unused", "--batch", DAY])


def test_prod_history_refuses_unbounded_date_ranges():
    source = CctvNewsHistorySource(
        object()
    )  # no database call is permitted in this test
    with pytest.raises(ValueError, match="at most 30 days"):
        source.counts(date(2026, 10, 1), date(2026, 12, 1))
