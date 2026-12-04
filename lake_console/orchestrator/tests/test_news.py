"""News-flash acceptance on a temporary Lake and the public downloader."""

import json
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import dagster as dg
import pytest
from dagster._core.storage.tags import PARTITION_NAME_TAG
from psycopg2.errors import QueryCanceled

from orchestrator.defs.assets.news import silver_news
from orchestrator.defs.bootstrap.news_history import NewsHistory, plan_history
from orchestrator.defs.bootstrap.news_history_events import reconcile_history_events
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.news_checks import silver_news_file_exists_check
from orchestrator.defs.io import news as io
from orchestrator.defs.io.news_update import checkpoint, initialize_update, update_news
from orchestrator.defs.jobs.news import silver_news_update_job
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.news import NEWS_CHECK, SHANGHAI
from orchestrator.defs.schedules.news import silver_news_update_schedule
from orchestrator.tushare_download.download_api import TushareDownloader

from .tushare_download.test_tushare_download_http_integration import (
    Reply,
    localhost_source,
)

# Based on Tushare 0143, the bounded source samples in LLD §2–3,
# and the six-column RawNews schema. News texts here are synthetic.
FIELDS = ("datetime", "title", "content", "channels", "score")
DAY = date(2026, 12, 2)
SECOND = DAY + timedelta(days=1)


def sh(day, hour=0, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=SHANGHAI)


def response(items, *, fields=FIELDS, code=0, msg=None):
    return Reply(
        200,
        json.dumps(
            {"code": code, "msg": msg, "data": {"fields": fields, "items": items}}
        ).encode(),
    )


def source_env(monkeypatch, url):
    monkeypatch.setenv("TUSHARE_TOKEN", "isolated-news")
    monkeypatch.setenv("TUSHARE_BASE_URL", url)


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "lake"
    root.mkdir()
    (tmp_path / "data_lake_staging").mkdir()
    return io.NewsStore.for_lake(root)


def rows(store, day):
    with store.connection(store.work("test", day)) as connection:
        return connection.execute(
            "SELECT src, news_time, title, content, channels, score, row_key_hash "
            "FROM read_parquet(?, hive_partitioning=false) ORDER BY title, score",
            [str(store.target(day))],
        ).fetchall()


def planned_defs(store):
    return dg.Definitions(
        assets=[silver_news],
        asset_checks=[silver_news_file_exists_check],
        jobs=[
            silver_news_update_job,
            dg.define_asset_job(
                "isolated_news_check",
                selection=dg.AssetSelection.checks_for_assets(silver_news),
            ),
        ],
        schedules=[silver_news_update_schedule],
        resources={"lake_root": LakeRootResource(root_path=str(store.root))},
    )


def test_1500_offset_then_short_page_uses_public_downloader(monkeypatch):
    source_rows = [
        ["2026-12-02 10:01:06", f"title-{index}", None, "快讯", 1]
        for index in range(2252)
    ]

    def fetch(body, _):
        assert body["api_name"] == "news"
        assert set(body["fields"].split(",")) == set(FIELDS)
        params = body["params"]
        assert params["limit"] == 1500
        return response(source_rows[params["offset"] : params["offset"] + 1500])

    with localhost_source(fetch) as (url, requests):
        source_env(monkeypatch, url)
        frame = io.download_window(TushareDownloader.load(), "sina", sh(2), sh(3))
    assert len(frame) == 2252
    assert list(frame["title"]) == [f"title-{index}" for index in range(2252)]
    assert list(frame["src"].unique()) == ["sina"]
    assert [body["params"]["offset"] for _, body, _ in requests] == [0, 1500]
    assert requests[-1][1]["params"]["end_date"] == "2026-12-02 23:59:59"


def test_repeated_full_page_rejected_even_after_valid_empty_tail(monkeypatch):
    first = [
        ["2026-12-02 10:01:06", str(index), None, None, None] for index in range(1500)
    ]

    def fetch(body, _):
        return response(
            {0: first, 1500: first[::-1], 3000: []}[body["params"]["offset"]]
        )

    with localhost_source(fetch) as (url, requests):
        source_env(monkeypatch, url)
        with pytest.raises(io.NewsError, match="repeated full page.*offset=1500"):
            io.download_window(TushareDownloader.load(), "sina", sh(2), sh(3))
    assert [body["params"]["offset"] for _, body, _ in requests] == [0, 1500, 3000]


def test_score_and_text_match_prod_and_key_is_canonical(store, monkeypatch):
    def fetch(_body, _):
        return response(
            [
                ["2026-12-02 00:00:01", " 标\x00题 ", "正文", " 分类 ", 0],
                ["2026-12-02T00:00:01+08:00", "标题", "正文", "分类", "0"],
                ["2026-12-02 00:00:01", "浮点", None, None, 1.25],
                ["2026-12-02 00:00:01", None, None, None, None],
            ]
        )

    with localhost_source(fetch) as (url, _):
        source_env(monkeypatch, url)
        response_frame = io.download_window(
            TushareDownloader.load(), "sina", sh(2), sh(3)
        )
    with store.connection(store.work("test", "mapping")) as conn:
        conn.register("live_rows", response_frame)
        evidence = store.normalize(conn, "live_rows", sh(2), sh(3), source="sina")
        assert evidence["rejected"] == {"empty_title_and_content": 1}
        observed = conn.execute(
            "SELECT title, channels, score, row_key_hash FROM incoming ORDER BY title, score"
        ).fetchall()
        conn.register(
            "prod_rows",
            io.news_frame(
                [
                    ("sina", "2026-12-01T16:00:01+00:00", "标题", "正文", "分类", None),
                ]
            ),
        )
        store.normalize(conn, "prod_rows", sh(2), sh(3))
        (prod_key,) = conn.execute("SELECT row_key_hash FROM incoming").fetchone()

    canonical = '["sina","2026-12-01T16:00:01.000000Z","标题","正文","分类",null]'
    expected = sha256(canonical.encode()).hexdigest()
    assert ("标题", "分类", None, expected) in observed
    assert prod_key == expected
    assert [(r[0], r[1], r[2]) for r in observed if r[3] != expected] == [
        ("标题", "分类", "0"),
        ("浮点", None, "1.25"),
    ]


def test_missing_columns_and_out_of_window_are_not_valid_empty(store, monkeypatch):
    with localhost_source(lambda *_: response([], fields=FIELDS[:-1])) as (url, _):
        source_env(monkeypatch, url)
        with pytest.raises(io.NewsError, match="missing columns"):
            io.download_window(TushareDownloader.load(), "sina", sh(2), sh(3))

    with store.connection(store.work("test", "foreign")) as conn:
        conn.register(
            "wrong_day",
            io.news_frame(
                [
                    ("sina", "2026-12-03 00:00:00", "outside", None, None, None),
                ]
            ),
        )
        with pytest.raises(io.NewsError, match="outside declared"):
            store.normalize(conn, "wrong_day", sh(2), sh(3), source="sina")


class BoundedSource:
    """One day of Prod six-column rows plus a genuine gap."""

    def __init__(self):
        self.attempts = []
        self.timeout = True

    def inventory(self, begin, stop):
        assert (begin, stop) == (sh(2), sh(4))
        return {"2026-12-02": 2}

    def count(self, begin, stop):
        assert (begin, stop) == (sh(3), sh(4))
        return 0

    def batches(self, begin, stop):
        self.attempts.append((begin, stop))
        if self.timeout and begin == sh(2, 12):
            self.timeout = False
            raise QueryCanceled("isolated timeout")
        for published, title in (
            (sh(2, 0, 0, 1), "首段"),
            (sh(2, 13), "后段"),
        ):
            if begin <= published < stop:
                yield io.news_frame(
                    [
                        (
                            "sina",
                            published.astimezone(timezone.utc).isoformat(),
                            title,
                            None,
                            "分类",
                            "1",
                        )
                    ]
                )


def test_by_day_history_recovers_sealed_slice_and_replacement(store, monkeypatch):
    source = BoundedSource()
    history = NewsHistory(
        store, plan_history(store, source, DAY, DAY + timedelta(days=2))
    )
    replace = io.atomic_replace

    def interrupted(candidate, target):
        replace(candidate, target)
        raise OSError("exit after atomic replace")

    monkeypatch.setattr(io, "atomic_replace", interrupted)
    with pytest.raises(OSError, match="after atomic replace"):
        history.apply_range(source, slice_minutes=720)
    assert [r[2] for r in rows(store, DAY.isoformat())] == ["后段", "首段"]
    before = io.fingerprint(store.target(DAY.isoformat()))
    assert source.attempts == [
        (sh(2), sh(2, 12)),
        (sh(2, 12), sh(3)),
        (sh(2, 12), sh(2, 18)),
        (sh(2, 18), sh(3)),
    ]

    monkeypatch.setattr(io, "atomic_replace", replace)
    progress = []
    result = history.apply_range(source, progress=progress.append)
    assert result == {
        "delivered": ["2026-12-02"],
        "gaps": ["2026-12-03"],
        "pending": [],
        "file_state_changes": [],
    }
    assert len(source.attempts) == 4
    assert io.fingerprint(store.target(DAY.isoformat())) == before
    assert progress[-1]["completed"] == progress[-1]["total"] == 2
    progress.clear()
    history.apply_range(source, progress=progress.append)
    assert [row["state"] for row in progress] == ["skipped", "skipped"]
    assert len(source.attempts) == 4

    with dg.DagsterInstance.ephemeral() as instance:
        assert reconcile_history_events(history, DAY.isoformat(), instance)[
            "pending_materialization"
        ]
        assert reconcile_history_events(history, DAY.isoformat(), instance, apply=True)[
            "reporting_complete"
        ]
        assert (
            reconcile_history_events(history, DAY.isoformat(), instance, apply=True)[
                "pending_check"
            ]
            is False
        )
        assert reconcile_history_events(
            history, SECOND.isoformat(), instance, apply=True
        )["gap"]
        assert (
            len(
                instance.fetch_materializations(
                    dg.AssetKey("silver_news"), limit=3
                ).records
            )
            == 1
        )


def test_history_and_update_merge_overlapping_rows_without_rewriting(
    store, monkeypatch
):
    class HistorySource:
        def inventory(self, begin, stop):
            assert (begin, stop) == (sh(2), sh(3))
            return {DAY.isoformat(): 1}

        def batches(self, begin, stop):
            assert (begin, stop) == (sh(2), sh(3))
            yield io.news_frame(
                [
                    ("sina", "2026-12-02T15:45:00+00:00", "既有", "正文", "分类", None),
                ]
            )

    source = HistorySource()
    history = NewsHistory(store, plan_history(store, source, DAY, SECOND))
    history.apply_range(source)
    history.handoff()
    (original,) = rows(store, DAY.isoformat())

    def fetch(body, _):
        params = body["params"]
        if params["src"] != "sina":
            return response([])
        return response(
            [
                item
                for item in (
                    ["2026-12-02 23:45:00", "既有", "正文", "分类", 0],
                    ["2026-12-02 23:45:00", "既有", "正文", "分类", "0"],
                    ["2026-12-03 00:20:00", "今日", "正文", None, 1],
                )
                if params["start_date"] <= item[0] <= params["end_date"]
            ]
        )

    with localhost_source(fetch) as (url, requests):
        source_env(monkeypatch, url)
        update_news(
            store, sh(3).isoformat(), sh(3, 0, 30).isoformat(), TushareDownloader.load
        )
        previous = rows(store, DAY.isoformat())
        assert len(previous) == 2 and original in previous
        assert {record[5] for record in previous} == {None, "0"}
        today = store.target(SECOND.isoformat())
        assert [record[2] for record in rows(store, SECOND.isoformat())] == ["今日"]
        before = today.stat().st_mtime_ns, io.fingerprint(today)
        update_news(
            store,
            sh(3, 0, 30).isoformat(),
            sh(3, 1).isoformat(),
            TushareDownloader.load,
        )
        assert (today.stat().st_mtime_ns, io.fingerprint(today)) == before
    assert len(requests) == 18
    assert checkpoint(store)["through"] == sh(3, 1).isoformat()


def test_near_full_day_is_one_window_per_source_and_resumes_partial_day(
    store, monkeypatch
):
    initialize_update(store, DAY - timedelta(days=1))
    blocked = True

    def fetch(body, _):
        params = body["params"]
        src, start = params["src"], params["start_date"]
        if src == "10jqka" and start == "2026-12-03 00:00:00" and blocked:
            return response([], code=401, msg="permission denied")
        if src != "sina":
            return response([])
        return response(
            [
                ["2026-12-02 00:00:01", "第一日", None, None, None]
                if start == "2026-12-01 23:30:00"
                else ["2026-12-03 23:28:00", "第二日", None, None, None]
            ]
        )

    begin, stop = sh(2).isoformat(), sh(3, 23, 30).isoformat()
    with localhost_source(fetch) as (url, requests):
        source_env(monkeypatch, url)
        with pytest.raises(io.NewsError, match="10jqka"):
            update_news(store, begin, stop, TushareDownloader.load)
        assert checkpoint(store)["through"] == sh(3).isoformat()
        assert not store.target(SECOND.isoformat()).exists()
        before = store.target(DAY.isoformat()).stat().st_mtime_ns
        assert len(requests) == 12
        blocked = False
        update_news(store, begin, stop, TushareDownloader.load)
        assert len(requests) == 19
        outcome = update_news(store, begin, stop, TushareDownloader.load)
        assert outcome["stale"] and len(requests) == 19

    assert checkpoint(store)["through"] == stop
    assert store.target(DAY.isoformat()).stat().st_mtime_ns == before
    assert [r[2] for r in rows(store, SECOND.isoformat())] == ["第二日"]
    assert {
        (body["params"]["start_date"], body["params"]["end_date"])
        for _, body, _ in requests
    } == {
        ("2026-12-01 23:30:00", "2026-12-02 23:59:59"),
        ("2026-12-03 00:00:00", "2026-12-03 23:29:59"),
    }
    assert requests[12][1]["params"]["src"] == "10jqka"


@pytest.mark.parametrize("prior_day_present", [False, True])
def test_regular_cross_midnight_schedule_and_event_linkage(
    store, monkeypatch, prior_day_present
):
    repository = planned_defs(store)
    context_args = {
        "scheduled_execution_time": sh(2, 0, 30),
        "repository_def": repository.get_repository_def(),
        "resources": {"lake_root": LakeRootResource(root_path=str(store.root))},
    }
    with dg.build_schedule_context(**context_args) as ctx:
        assert not silver_news_update_schedule.evaluate_tick(ctx).run_requests
    initialize_update(store, DAY - timedelta(days=1))
    with dg.build_schedule_context(**context_args) as ctx:
        (request,) = silver_news_update_schedule.evaluate_tick(ctx).run_requests
    assert (
        silver_news_update_schedule.default_status == dg.DefaultScheduleStatus.STOPPED
    )
    assert request.run_config["ops"]["silver_news"]["config"] == {
        "expected_boundary": sh(2).isoformat(),
        "scheduled_boundary": sh(2, 0, 30).isoformat(),
    }

    def fetch(body, _):
        if body["params"]["src"] != "sina":
            return response([])
        items = [["2026-12-02 00:00:01", "today", None, None, None]]
        if prior_day_present:
            items.append(["2026-12-01 23:59:59", "previous day", None, None, None])
        return response(items)

    with (
        localhost_source(fetch) as (url, requests),
        dg.DagsterInstance.ephemeral() as instance,
    ):
        source_env(monkeypatch, url)
        job = repository.resolve_job_def("silver_news_update_job")
        result = job.execute_in_process(
            instance=instance,
            tags=request.tags,
            run_config=request.run_config,
            raise_on_error=False,
        )
        assert result.success is prior_day_present
        checks = [
            event.event_specific_data
            for event in result.all_events
            if event.event_type_value == "ASSET_CHECK_EVALUATION"
        ]
        assert {check.partition: check.passed for check in checks} == {
            "2026-12-01": prior_day_present,
            "2026-12-02": True,
        }
        materials = instance.fetch_materializations(
            dg.AssetKey("silver_news"), limit=3
        ).records
        by_day = {material.partition_key: material.storage_id for material in materials}
        assert set(by_day) == {check.partition for check in checks if check.passed}
        for check in checks:
            if check.passed:
                assert (
                    check.target_materialization_data.storage_id
                    == by_day[check.partition]
                )
                assert check.target_materialization_data.run_id == result.run_id
        assert [body["params"]["end_date"] for _, body, _ in requests] == [
            "2026-12-02 00:29:59"
        ] * 9


def test_no_empty_file_until_confirmed_full_day(store, monkeypatch):
    initialize_update(store, DAY - timedelta(days=1))
    with localhost_source(lambda *_: response([])) as (url, requests):
        source_env(monkeypatch, url)
        update_news(
            store, sh(2).isoformat(), sh(2, 0, 30).isoformat(), TushareDownloader.load
        )
        assert not store.target(DAY.isoformat()).exists()
        update_news(
            store, sh(2, 0, 30).isoformat(), sh(3).isoformat(), TushareDownloader.load
        )
    assert len(requests) == 18
    assert store.target(DAY.isoformat()).is_file()
    assert rows(store, DAY.isoformat()) == []


def test_file_check_only_reads_path_and_catalog_uses_news_contract(store):
    target = store.target(DAY.isoformat())
    target.parent.mkdir(parents=True)
    target.write_bytes(b"Deliberately not Parquet")
    job = planned_defs(store).resolve_job_def("isolated_news_check")
    result = job.execute_in_process(tags={PARTITION_NAME_TAG: DAY.isoformat()})
    assert result.success
    catalog = get_lake_asset_catalog_entry("silver_news")
    assert catalog.blocking_check_names == (NEWS_CHECK,)
    assert target.relative_to(store.root) == Path(
        "silver/news/news/news_date=2026-12-02/part-000.parquet"
    )
    with pytest.raises(io.NewsError, match="separate Lake and staging"):
        io.NewsStore(
            Path(DEFAULT_LAKE_ROOT) / "test_news",
            Path(DEFAULT_LAKE_STAGING_ROOT) / "test_news",
        )
