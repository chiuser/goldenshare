"""Approved long-form news contracts on isolated Lake and Dagster storage."""

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import dagster as dg
import pytest
from dagster._core.storage.tags import (
    ASSET_PARTITION_RANGE_END_TAG,
    ASSET_PARTITION_RANGE_START_TAG,
    PARTITION_NAME_TAG,
)

from orchestrator.defs.assets.major_news import silver_major_news
from orchestrator.defs.bootstrap.major_news_history import (
    MajorNewsHistory,
    plan_history,
)
from orchestrator.defs.bootstrap.major_news_history_events import (
    reconcile_history_events,
)
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.major_news_checks import (
    silver_major_news_file_exists_check,
)
from orchestrator.defs.io import major_news as io
from orchestrator.defs.io import major_news_update as update
from orchestrator.defs.io.major_news import (
    MajorNewsError,
    MajorNewsStore,
    download_window,
    fingerprint,
    news_frame,
)
from orchestrator.defs.jobs.major_news import silver_major_news_update_job
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.major_news import MAJOR_NEWS_CHECK, SHANGHAI
from orchestrator.defs.schedules.major_news import silver_major_news_update_schedule
from orchestrator.tushare_download.download_api import TushareDownloader

from .tushare_download.test_tushare_download_http_integration import (
    Reply,
    localhost_source,
)

# Independently observed contract in LLD sections 2 and 3. Text values are synthetic.
FIELDS = ("src", "pub_time", "title", "content", "url")
SOURCE = "新浪财经"
DAY = date(2026, 12, 1)
AFTER = DAY + timedelta(days=1)


def sh(day, hour=0, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=SHANGHAI)


def reply(rows, *, fields=FIELDS, code=0, msg=None):
    return Reply(
        200,
        json.dumps(
            {"code": code, "msg": msg, "data": {"fields": fields, "items": rows}}
        ).encode(),
    )


def env(monkeypatch, url):
    monkeypatch.setenv("TUSHARE_TOKEN", "test-major-news")
    monkeypatch.setenv("TUSHARE_BASE_URL", url)


@pytest.fixture
def store(tmp_path):
    root = (tmp_path / "lake").resolve()
    root.mkdir()
    (root.parent / "data_lake_staging").mkdir()
    return MajorNewsStore.for_lake(root)


def rows(store, day):
    with store.connection(store.work("test", day)) as connection:
        return connection.execute(
            "SELECT src, pub_time, title, content, url, row_key_hash FROM read_parquet(?) ORDER BY title, url",
            [str(store.target(day))],
        ).fetchall()


def defs(store):
    return dg.Definitions(
        assets=[silver_major_news],
        asset_checks=[silver_major_news_file_exists_check],
        jobs=[
            silver_major_news_update_job,
            dg.define_asset_job(
                "isolated_major_news_check",
                selection=dg.AssetSelection.checks_for_assets(silver_major_news),
            ),
        ],
        schedules=[silver_major_news_update_schedule],
        resources={"lake_root": LakeRootResource(root_path=str(store.root))},
    )


def test_split_parent_fields_are_discarded_and_leaf_fields_are_mapped(monkeypatch):
    def source(body, _):
        params = body["params"]
        left, right = params["start_date"], params["end_date"]
        if left != right:
            return reply(
                [[SOURCE, left, "父窗", None]] * 400,
                fields=("src", "pub_time", "title", "url"),
            )
        return reply(
            [[left, "子窗", None, "正文", SOURCE]],
            fields=("pub_time", "title", "url", "content", "src"),
        )

    with localhost_source(source) as (url, requests):
        env(monkeypatch, url)
        result = download_window(
            TushareDownloader.load(), SOURCE, sh(1, 10, 30), sh(1, 10, 30, 2)
        )
    assert list(result["pub_time"]) == ["2026-12-01 10:30:00", "2026-12-01 10:30:01"]
    assert list(result["content"]) == ["正文", "正文"]
    params = [body["params"] for _, body, _ in requests]
    assert [(p["start_date"][-8:], p["end_date"][-8:]) for p in params] == [
        ("10:30:00", "10:30:01"),
        ("10:30:00", "10:30:00"),
        ("10:30:01", "10:30:01"),
    ]
    assert all(
        p["offset"] == 0 and p["limit"] == 400 and p["src"] == SOURCE for p in params
    )
    assert all(body["fields"] == ",".join(FIELDS) for _, body, _ in requests)


@pytest.mark.parametrize(
    ("bad_reply", "reason"),
    [
        (
            reply(
                [[SOURCE, "2026-12-01 10:30:00", "标题", None]],
                fields=("src", "pub_time", "title", "url"),
            ),
            "missing columns",
        ),
        (
            reply([[SOURCE, "2026-12-01 10:30:00", "标题", "正文", None]] * 400),
            "exceeded one second",
        ),
    ],
)
def test_final_page_missing_content_and_single_second_saturation(
    monkeypatch, bad_reply, reason
):
    with localhost_source(lambda *_: bad_reply) as (url, requests):
        env(monkeypatch, url)
        with pytest.raises(MajorNewsError, match=reason):
            download_window(
                TushareDownloader.load(), SOURCE, sh(1, 10, 30), sh(1, 10, 30, 1)
            )
    assert len(requests) == 1


class HistorySource:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
        self.fail_hour = None

    def count(self, start, stop):
        return len(self._matching(start, stop))

    def _matching(self, start, stop):
        return [row for row in self.payload if start <= row[1] < stop]

    def batches(self, start, stop):
        self.calls.append(start.hour)
        if self.fail_hour == start.hour:
            raise RuntimeError("interrupted capture")
        for row in self._matching(start, stop):
            yield news_frame([row])


def history_fixture(store):
    stamp = datetime(2026, 11, 30, 16, 5, tzinfo=timezone.utc)
    first = (SOURCE, stamp, " 标题甲 ", None, " https://example.test/a ")
    source = HistorySource(
        [
            first,
            first,
            (SOURCE, sh(1, 0, 5), "标题甲", "正文", "https://example.test/b"),
            (SOURCE, sh(1, 13), None, None, None),
        ]
    )
    return source, MajorNewsHistory(store, plan_history(store, source, DAY, AFTER))


def test_prod_history_normalizes_shanghai_day_and_resumes(store, monkeypatch):
    source, history = history_fixture(store)
    day = DAY.isoformat()
    source.fail_hour = 12
    with pytest.raises(RuntimeError, match="interrupted capture"):
        history.capture(day, source, slice_minutes=720)
    source.fail_hour = None
    assert history.capture(day, source, slice_minutes=360)["rows"] == 4
    assert source.calls == [0, 12, 12, 18]
    assert history.build(day)["rejected"] == {"empty_title_and_content": 1}
    history.audit(day)
    replace = io.atomic_replace

    def interrupt_after_replace(candidate, target):
        replace(candidate, target)
        raise RuntimeError("interrupted promotion")

    with monkeypatch.context() as patch:
        patch.setattr(io, "atomic_replace", interrupt_after_replace)
        with pytest.raises(RuntimeError, match="interrupted promotion"):
            history.promote(day)
    mtime = store.target(day).stat().st_mtime_ns
    assert history.promote(day)["state"] == "committed"
    assert store.target(day).stat().st_mtime_ns == mtime
    keys = [
        sha256(text.encode()).hexdigest()
        for text in (
            '["新浪财经","2026-11-30T16:05:00.000000Z","标题甲",null,"https://example.test/a"]',
            '["新浪财经","2026-11-30T16:05:00.000000Z","标题甲","正文","https://example.test/b"]',
        )
    ]
    assert [(row[3], row[5]) for row in rows(store, day)] == [
        (None, keys[0]),
        ("正文", keys[1]),
    ]
    assert history.status()["delivered"] == [day]
    assert history.handoff()["through"] == "2026-12-02T00:00:00+08:00"
    with dg.DagsterInstance.ephemeral() as instance:
        assert reconcile_history_events(history, day, instance)[
            "pending_materialization"
        ]
        assert reconcile_history_events(history, day, instance, apply=True)[
            "reporting_complete"
        ]
        assert not reconcile_history_events(history, day, instance)["pending_check"]


def test_prod_gap_and_concurrent_writer_preserve_target(store):
    source = HistorySource([])
    history = MajorNewsHistory(store, plan_history(store, source, DAY, AFTER))
    day = DAY.isoformat()
    history.capture(day, source)
    assert history.build(day)["state"] == "missing"
    history.audit(day)
    assert history.promote(day)["state"] == "missing"
    assert history.status()["gaps"] == [day]
    assert not store.target(day).exists()
    with pytest.raises(MajorNewsError, match="last day's file"):
        history.handoff()
    store.target(day).parent.mkdir(parents=True)
    store.target(day).write_bytes(b"another writer's file")
    with pytest.raises(MajorNewsError, match="target changed"):
        history.promote(day)
    assert store.target(day).read_bytes() == b"another writer's file"


def test_all_rejected_and_failed_source_do_not_advance_and_reuse_sealed(
    store, monkeypatch
):
    update.initialize_update(store, DAY)
    calls = []
    failure = True

    def fetch(downloader, source, start, stop, **_):
        calls.append(source)
        if source == "同花顺" and failure:
            return news_frame([(source, sh(2, 0, 1), None, None, None)])
        if source == SOURCE:
            return news_frame([(source, sh(2, 0, 1), "只有标题", None, None)])
        return news_frame([])

    monkeypatch.setattr(update, "download_window", fetch)
    with pytest.raises(MajorNewsError, match="All major news rows were rejected"):
        update.update_major_news(
            store, sh(2).isoformat(), sh(2, 0, 30).isoformat(), object
        )
    assert update.checkpoint(store)["through"] == sh(2).isoformat()
    assert not store.target(AFTER.isoformat()).exists()
    assert calls == ["新华网", "凤凰财经", "同花顺"]
    calls.clear()
    failure = False
    result = update.update_major_news(
        store, sh(2).isoformat(), sh(2, 0, 30).isoformat(), object
    )
    assert calls == [
        "同花顺",
        "新浪财经",
        "华尔街见闻",
        "中证网",
        "财新网",
        "第一财经",
        "财联社",
    ]
    assert result["records"][AFTER.isoformat()]["rows"] == 1
    assert rows(store, AFTER.isoformat())[0][2:4] == ("只有标题", None)
    assert update.checkpoint(store)["through"] == sh(2, 0, 30).isoformat()


def test_valid_zero_windows_only_seal_covered_full_day(store, monkeypatch):
    update.initialize_update(store, DAY)
    monkeypatch.setattr(
        update, "download_window", lambda *_args, **_kwargs: news_frame([])
    )
    update.update_major_news(store, sh(2).isoformat(), sh(2, 0, 30).isoformat(), object)
    assert not store.target(AFTER.isoformat()).exists()
    # Representative state after the same day has been continuously queried up to 23:30.
    state = update.checkpoint(store)
    io.save_record(
        store.work("update", "checkpoint.json"),
        {**state, "through": sh(2, 23, 30).isoformat()},
    )
    result = update.update_major_news(
        store, sh(2, 23, 30).isoformat(), sh(3).isoformat(), object
    )
    assert result["records"][AFTER.isoformat()]["rows"] == 0
    assert rows(store, AFTER.isoformat()) == []
    assert not store.target("2026-12-03").exists()


def test_schedule_stopped_and_two_day_job_emits_linked_events(store, monkeypatch):
    update.initialize_update(store, DAY)
    with dg.build_schedule_context(
        scheduled_execution_time=sh(2, 0, 30),
        repository_def=defs(store).get_repository_def(),
        resources={"lake_root": LakeRootResource(root_path=str(store.root))},
    ) as context:
        (request,) = silver_major_news_update_schedule.evaluate_tick(
            context
        ).run_requests
    assert (
        silver_major_news_update_schedule.default_status
        == dg.DefaultScheduleStatus.STOPPED
    )
    assert request.tags[ASSET_PARTITION_RANGE_START_TAG] == DAY.isoformat()
    assert request.tags[ASSET_PARTITION_RANGE_END_TAG] == AFTER.isoformat()
    assert request.run_config["ops"]["silver_major_news"]["config"] == {
        "expected_boundary": sh(2).isoformat(),
        "scheduled_boundary": sh(2, 0, 30).isoformat(),
    }
    job = defs(store).resolve_job_def("silver_major_news_update_job")

    def fetch(body, _):
        return reply(
            [[SOURCE, "2026-12-02 00:03:00", "今日新稿", None, None]]
            if body["params"]["src"] == SOURCE
            else []
        )

    with (
        localhost_source(fetch) as (url, requests),
        dg.DagsterInstance.ephemeral() as instance,
    ):
        env(monkeypatch, url)
        result = job.execute_in_process(
            instance=instance,
            tags=request.tags,
            run_config=request.run_config,
            raise_on_error=False,
        )
        evaluations = [
            event.event_specific_data
            for event in result.all_events
            if event.event_type_value == "ASSET_CHECK_EVALUATION"
        ]
        assert len(requests) == 9
        assert {
            (body["params"]["start_date"], body["params"]["end_date"])
            for _, body, _ in requests
        } == {("2026-12-01 19:30:00", "2026-12-02 00:29:59")}
        assert [
            event.event_specific_data.materialization.partition
            for event in result.get_asset_materialization_events()
        ] == [AFTER.isoformat()]
        assert {item.partition: item.passed for item in evaluations} == {
            DAY.isoformat(): False,
            AFTER.isoformat(): True,
        }
        good = next(item for item in evaluations if item.passed)
        assert good.target_materialization_data is not None
        assert good.target_materialization_data.run_id == result.run_id


def test_independent_check_reads_only_file_existence_and_catalog(store):
    day = DAY.isoformat()
    target = store.target(day)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"existence fixture deliberately not parquet")
    job = defs(store).resolve_job_def("isolated_major_news_check")
    result = job.execute_in_process(tags={PARTITION_NAME_TAG: day})
    assert result.success
    assert get_lake_asset_catalog_entry(
        silver_major_news.key.to_user_string()
    ).blocking_check_names == (MAJOR_NEWS_CHECK,)
    assert fingerprint(target)


def test_delayed_update_resumes_from_last_committed_half_hour(store, monkeypatch):
    update.initialize_update(store, DAY)
    calls = []
    transient = True

    def fetch(downloader, source, start, stop, **_):
        calls.append((source, stop))
        if transient and source == "同花顺" and stop == sh(2, 1):
            raise MajorNewsError("incomplete source response")
        if source != SOURCE:
            return news_frame([])
        output = [(source, sh(2, 0, 3), "第一段", None, None)]
        if stop == sh(2, 1):
            output.append((source, sh(2, 0, 33), "第二段", "正文", None))
        return news_frame(output)

    monkeypatch.setattr(update, "download_window", fetch)
    with pytest.raises(MajorNewsError, match="incomplete source response"):
        update.update_major_news(
            store,
            sh(2).isoformat(),
            sh(2, 1).isoformat(),
            object,
        )
    assert update.checkpoint(store)["through"] == sh(2, 0, 30).isoformat()
    assert [row[2] for row in rows(store, AFTER.isoformat())] == ["第一段"]

    transient = False
    calls.clear()
    update.update_major_news(store, sh(2).isoformat(), sh(2, 1).isoformat(), object)
    assert {stop for _, stop in calls} == {sh(2, 1)}
    assert len(calls) == 7  # Two sources were already sealed for the second window.
    assert update.checkpoint(store)["through"] == sh(2, 1).isoformat()
    assert [row[2] for row in rows(store, AFTER.isoformat())] == ["第一段", "第二段"]


def test_daily_catchup_job_commits_full_days_and_resumes_the_tail(store, monkeypatch):
    days = [f"2026-12-0{day}" for day in range(1, 5)]
    baseline = HistorySource([(SOURCE, sh(1, 19, 30), "交接稿", "正文", None)])
    history = MajorNewsHistory(store, plan_history(store, baseline, DAY, AFTER))
    history.capture(days[0], baseline, slice_minutes=720)
    history.build(days[0])
    history.audit(days[0])
    history.promote(days[0])
    history.handoff()

    windows = [
        ("2026-12-01 19:30:00", "2026-12-02 23:59:59"),
        ("2026-12-03 00:00:00", "2026-12-03 23:59:59"),
        ("2026-12-04 00:00:00", "2026-12-04 00:29:59"),
    ]
    sources = [
        "新华网",
        "凤凰财经",
        "同花顺",
        "新浪财经",
        "华尔街见闻",
        "中证网",
        "财新网",
        "第一财经",
        "财联社",
    ]
    first_article = [SOURCE, "2026-12-02 00:00:00", "零点稿", None, None]
    articles = [
        [SOURCE, "2026-12-01 19:29:59", "回看之前", None, None],
        [SOURCE, "2026-12-01 19:30:00", "交接稿", "正文", None],
        [SOURCE, "2026-12-01 23:59:59", "晚到稿", None, None],
        first_article,
        first_article,
        [SOURCE, "2026-12-02 23:59:59", "整天末秒", None, None],
        [SOURCE, "2026-12-04 00:00:00", "尾段首秒", None, None],
        [SOURCE, "2026-12-04 00:29:59", "尾段末秒", None, None],
        [SOURCE, "2026-12-04 00:30:00", "截止秒", None, None],
    ]
    fail_tail = True

    def fetch(body, _):
        params = body["params"]
        left, right = params["start_date"], params["end_date"]
        if fail_tail and params["src"] == "同花顺" and left == windows[-1][0]:
            return reply([], fields=("src", "pub_time", "title", "url"))
        return reply(
            [
                row
                for row in articles
                if row[0] == params["src"] and left <= row[1] <= right
            ]
        )

    replace = io.atomic_replace
    submissions = []

    def count_replace(candidate, target):
        replace(candidate, target)
        submissions.append(target)

    monkeypatch.setattr(io, "atomic_replace", count_replace)
    job = defs(store).resolve_job_def("silver_major_news_update_job")
    config = {
        "expected_boundary": sh(2).isoformat(),
        "scheduled_boundary": sh(4, 0, 30).isoformat(),
        "batch_by_day": True,
    }
    tags = {
        ASSET_PARTITION_RANGE_START_TAG: days[0],
        ASSET_PARTITION_RANGE_END_TAG: days[-1],
    }
    run_config = {"ops": {"silver_major_news": {"config": config}}}

    with (
        localhost_source(fetch) as (url, requests),
        dg.DagsterInstance.ephemeral() as instance,
    ):
        env(monkeypatch, url)
        failed = job.execute_in_process(
            instance=instance, tags=tags, run_config=run_config, raise_on_error=False
        )
        assert not failed.success
        assert any(
            "missing columns" in str(event.event_specific_data.error)
            for event in failed.all_events
            if event.is_step_failure
        )
        assert failed.get_asset_materialization_events() == []
        assert update.checkpoint(store)["through"] == sh(4).isoformat()
        assert not store.target(days[-1]).exists()
        committed = [store.target(day) for day in days[:-1]]
        committed_files = [
            (path.stat().st_mtime_ns, fingerprint(path)) for path in committed
        ]
        assert update.update_major_news(
            store,
            sh(2).isoformat(),
            sh(4, 0, 30).isoformat(),
            lambda: pytest.fail("half-hour mode cannot resume a daily calculation"),
        )["stale"]

        fail_tail = False
        resumed = job.execute_in_process(
            instance=instance, tags=tags, run_config=run_config
        )
        recorded = instance.get_records_for_run(
            resumed.run_id, of_type=dg.DagsterEventType.ASSET_MATERIALIZATION
        ).records
        materialization_ids = {
            record.partition_key: record.storage_id for record in recorded
        }

    assert resumed.success
    assert update.checkpoint(store)["through"] == sh(4, 0, 30).isoformat()
    assert committed_files == [
        (path.stat().st_mtime_ns, fingerprint(path)) for path in committed
    ]
    assert Counter(submissions) == Counter(store.target(day) for day in days)
    request_params = [body["params"] for _, body, _ in requests]
    assert [
        (params["src"], params["start_date"], params["end_date"])
        for params in request_params
    ] == [(source, *window) for window in windows[:2] for source in sources] + [
        (source, *windows[-1]) for source in sources[:3] + sources[2:]
    ]
    assert [row[2] for row in rows(store, days[0])] == ["交接稿", "晚到稿"]
    assert [row[2] for row in rows(store, days[1])] == ["整天末秒", "零点稿"]
    assert rows(store, days[2]) == []
    assert [row[2] for row in rows(store, days[3])] == ["尾段末秒", "尾段首秒"]

    materializations = resumed.get_asset_materialization_events()
    assert [event.partition for event in materializations] == days
    evaluations = [
        event.event_specific_data
        for event in resumed.all_events
        if event.event_type_value == "ASSET_CHECK_EVALUATION"
    ]
    assert [(item.partition, item.passed) for item in evaluations] == [
        (day, True) for day in days
    ]
    assert all(
        item.check_name == MAJOR_NEWS_CHECK
        and item.target_materialization_data.run_id == resumed.run_id
        and item.target_materialization_data.storage_id
        == materialization_ids[item.partition]
        for item in evaluations
    )


def test_daily_catchup_recovers_replacement_before_checkpoint(store, monkeypatch):
    update.initialize_update(store, DAY)
    day = AFTER.isoformat()
    target = store.target(day)
    calls = []

    def fetch(_downloader, source, start, stop, **_):
        calls.append((source, start, stop))
        frame = (
            [(source, sh(2, 15), "已替换的稿件", "正文", None)]
            if source == SOURCE
            else []
        )
        return news_frame(frame)

    monkeypatch.setattr(update, "download_window", fetch)
    replace = io.atomic_replace

    def interrupt_after_replace(candidate, target):
        replace(candidate, target)
        raise RuntimeError("interrupted before delivery record")

    with monkeypatch.context() as patch:
        patch.setattr(io, "atomic_replace", interrupt_after_replace)
        with pytest.raises(RuntimeError, match="interrupted before delivery record"):
            update.update_major_news(
                store, sh(2).isoformat(), sh(3).isoformat(), object, batch_by_day=True
            )
    assert update.checkpoint(store)["through"] == sh(2).isoformat()
    assert target.is_file()
    before = (target.stat().st_mtime_ns, fingerprint(target))
    assert len(calls) == 9
    calls.clear()

    result = update.update_major_news(
        store, sh(2).isoformat(), sh(3).isoformat(), object, batch_by_day=True
    )
    assert calls == []
    assert result["records"][day]["state"] == "committed"
    assert (target.stat().st_mtime_ns, fingerprint(target)) == before
    assert update.checkpoint(store)["through"] == sh(3).isoformat()


def test_major_news_isolated_paths_cannot_overlap_formal_or_retired_paths(tmp_path):
    for root in (
        tmp_path / "goldenshare-tushare-lake",
        Path(DEFAULT_LAKE_ROOT) / "test_major_news",
        Path(DEFAULT_LAKE_STAGING_ROOT) / "test_major_news",
    ):
        with pytest.raises(MajorNewsError, match="Lake|staging"):
            MajorNewsStore.for_lake(root)
    with pytest.raises(MajorNewsError, match="formal Lake"):
        MajorNewsStore(Path(DEFAULT_LAKE_ROOT), tmp_path)
