"""News delivery metadata and the daily audit. Real producer paths live in test_*news."""

from datetime import date, datetime
from types import SimpleNamespace

import dagster as dg
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.storage.tags import (
    ASSET_PARTITION_RANGE_END_TAG,
    ASSET_PARTITION_RANGE_START_TAG,
)

from orchestrator.defs.daily_data_audit import jobs
from orchestrator.defs.daily_data_audit.evidence import (
    DeliveryEvidence,
    find_audit_changes,
    load_evidence,
    occupied_runless_checks,
    read_summary,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.io.news_update import initialize_update
from tests import test_cctv_news as cctv
from tests import test_major_news as major
from tests import test_news as flash
from tests.test_daily_data_audit_evidence import _materialize
from tests.tushare_download.test_tushare_download_http_integration import (
    localhost_source,
)

DAY = date(2026, 12, 18)
AT = datetime.fromisoformat("2026-12-20T07:03:59+08:00")
CCTV = "silver_cctv_news"
MAJOR = "silver_major_news"
FLASH = "silver_news"
# Original materializations 9098070, 9099121, 9098468 and source docs 0154, 0195, 0143.
FIELDS = {
    CCTV: "cctv_file_sha256",
    MAJOR: "major_news_file_sha256",
    FLASH: "news_file_sha256",
}
SOURCES = {
    MAJOR: [
        "新华网",
        "凤凰财经",
        "同花顺",
        "新浪财经",
        "华尔街见闻",
        "中证网",
        "财新网",
        "第一财经",
        "财联社",
    ],
    FLASH: [
        "sina",
        "wallstreetcn",
        "10jqka",
        "eastmoney",
        "yuncaijing",
        "fenghuang",
        "jinrongjie",
        "cls",
        "yicai",
    ],
}
DIGEST = "a" * 64
TARGETS = {
    t.asset_key: t for t in targets_for_day(DAY, {DAY: True}) if t.asset_key in FIELDS
}


def _bundle(key, *, fields=None, window=None, passed=True, bound=True):
    # Model the result of load_evidence, which omits unbound checks.
    values = {FIELDS[key]: DIGEST}
    if key == CCTV:
        values.update(source_rows=16, rejected_rows=0, delivery_status="committed")
    values.update(fields or {})
    count = values.pop("rows", {CCTV: 16, MAJOR: 1814, FLASH: 5827}[key])
    published = dg.AssetMaterialization(
        asset_key=key,
        partition=DAY.isoformat(),
        metadata={
            "dagster/row_count": count,
            **{f"goldenshare/{k}": v for k, v in values.items()},
        },
    )
    record = SimpleNamespace(
        asset_materialization=published,
        timestamp=AT.timestamp(),
        run_id="producer",
        storage_id=11,
    )
    check = SimpleNamespace(
        id=12,
        event=SimpleNamespace(timestamp=AT.timestamp()),
        run_id="producer",
        evaluation=SimpleNamespace(
            description=None,
            passed=passed,
            metadata={"goldenshare/news_window": dg.MetadataValue.json(window)}
            if window is not None
            else {},
        ),
    )
    return DeliveryEvidence(
        record, {f"{key}_file_exists_check": check} if bound else {}
    )


def _row(key, **kwargs):
    report = make_summary(DAY, AT, (TARGETS[key],), {key: _bundle(key, **kwargs)})
    return report["rows"][0]


def _window(key, end, **changes):
    return {
        "origin": "2026-12-04T00:00:00+08:00",
        "through": f"2026-12-19T{end}:00+08:00",
        "sources": SOURCES[key],
        "file_sha256": DIGEST,
        **changes,
    }


@pytest.mark.parametrize("key", [CCTV, MAJOR, FLASH])
def test_old_event_recognizes_version_without_claiming_completeness(key):
    row = _row(key, bound=key != CCTV)
    assert row["version"]["target_version"] == DIGEST
    assert row["update"]["status"] == "updated"
    assert row["completeness"]["status"] == "pending"
    assert row["completeness"]["reason"]["code"] == "not_verified"


@pytest.mark.parametrize(("key", "time"), [(MAJOR, "04:30"), (FLASH, "00:30")])
def test_completed_window_including_empty_sources(key, time):
    window = _window(key, time)
    row = _row(key, window=window)
    assert row["completeness"]["status"] == "complete"
    assert row["completeness"]["expected_count"] is None
    assert row["version"]["target_version"] == DIGEST
    empty = _row(key, window=window, fields={"rows": 0})
    assert empty["completeness"]["status"] == "complete"
    assert empty["completeness"]["actual_count"] == 0


@pytest.mark.parametrize(("key", "time"), [(MAJOR, "04:00"), (FLASH, "00:00")])
def test_unfinished_lookback_preserves_update(key, time):
    row = _row(key, window=_window(key, time))
    assert row["update"]["status"] == "updated"
    assert row["completeness"]["status"] == "pending"
    assert "回看" in row["completeness"]["reason"]["message"]


@pytest.mark.parametrize(
    "changes",
    [
        {"origin": "2026-12-18T00:30:00+08:00"},
        {"through": "2026-12-18T18:00:00+08:00"},
        {"through": "2026-12-19T04:30:00"},
        {"through": "invalid"},
        {"sources": SOURCES[MAJOR][1:]},
        {"sources": [*SOURCES[MAJOR][1:], "凤凰财经"]},
        {"file_sha256": "b" * 64},
    ],
)
def test_incomplete_or_unrelated_progress_is_pending(changes):
    row = _row(MAJOR, window=_window(MAJOR, "04:30", **changes))
    assert row["completeness"]["status"] == "pending"


@pytest.mark.parametrize("key", [CCTV, MAJOR, FLASH])
def test_missing_or_failed_check_or_wrong_hash_field_cannot_pass(key):
    window = None if key == CCTV else _window(key, "04:30")
    assert _row(key, window=window, passed=False)["completeness"]["status"] == "pending"
    assert _row(key, window=window, bound=False)["completeness"]["status"] == "pending"
    row = _row(key, window=window, fields={FIELDS[key]: "", "file_sha256": DIGEST})
    assert row["version"]["target_version"] is None
    assert row["completeness"]["status"] == "pending"
    invalid = _row(key, window=window, fields={FIELDS[key]: "z" * 64})
    assert invalid["version"]["target_version"] is None
    assert invalid["completeness"]["status"] == "pending"


@pytest.mark.parametrize(
    ("fields", "status"),
    [
        ({"rows": 14}, "complete"),  # duplicate source records
        ({"rows": 17}, "complete"),  # previously stored story retained
        ({"delivery_status": "existing", "source_rows": 0}, "pending"),
        ({"delivery_status": "prepared"}, "pending"),
        ({"rejected_rows": 16}, "pending"),
        ({"rows": 0}, "pending"),
    ],
)
def test_cctv_requires_effective_delivery_without_row_equality(fields, status):
    assert _row(CCTV, fields=fields)["completeness"]["status"] == status


def test_refresh_reuses_other_rows_and_takes_latest_evidence():
    targets = tuple(TARGETS.values())
    previous = make_summary(
        DAY, AT, targets, {key: _bundle(key, bound=False) for key in TARGETS}
    )
    refreshed = make_summary(
        DAY,
        AT,
        targets,
        {MAJOR: _bundle(MAJOR, window=_window(MAJOR, "05:00"))},
        previous,
        [MAJOR],
    )
    rows = {item["scope"]["asset_key"]: item for item in refreshed["rows"]}
    assert rows[MAJOR]["completeness"]["status"] == "complete"
    for item in previous["rows"]:
        key = item["scope"]["asset_key"]
        if key != MAJOR:
            assert rows[key] == item


def _instance(tmp_path):
    # Use the same event IDs for run logs and asset lookups, as in PostgreSQL.
    overrides = {
        "telemetry": {"enabled": False},
        "event_log_storage": {
            "module": "dagster._core.storage.event_log",
            "class": "ConsolidatedSqliteEventLogStorage",
            "config": {"base_dir": str(tmp_path / "event_log")},
        },
    }
    return dg.DagsterInstance.local_temp(tempdir=str(tmp_path), overrides=overrides)


def test_late_news_checks_only_close_their_original_publications(tmp_path):
    targets = tuple(TARGETS.values())
    slots = {(key, DAY.isoformat(), t.check_names[0]) for key, t in TARGETS.items()}
    with _instance(tmp_path) as instance:
        for key, partition, name in sorted(slots):
            # The historical CCTV check had no target, so no bound check is available.
            _materialize(
                instance,
                key=key,
                partition=partition,
                published=_bundle(key).materialization.asset_materialization.metadata,
                checks=[] if key == CCTV else [(name, True)],
                check_metadata={"goldenshare/check_scope": "file_exists"},
            )
        at = datetime.now(AT.tzinfo)
        before = load_evidence(instance, targets, DAY, at)
        report = make_summary(DAY, at, targets, before)
        assert report["summary"]["pending"] == 3
        assert not occupied_runless_checks(instance, slots)
        for key, partition, name in sorted(slots):
            original = before[key].materialization
            fields = {"goldenshare/check_scope": "file_exists"}
            if key != CCTV:
                fields["goldenshare/news_window"] = dg.MetadataValue.json(
                    _window(key, "04:30" if key == MAJOR else "00:30")
                )
            instance.report_runless_asset_event(
                AssetCheckEvaluation(
                    asset_key=dg.AssetKey(key),
                    partition=partition,
                    check_name=name,
                    metadata=fields,
                    passed=True,
                    blocking=True,
                    target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                        storage_id=original.storage_id,
                        run_id=original.run_id,
                        timestamp=original.timestamp,
                    ),
                )
            )
        now = datetime.now(AT.tzinfo)
        rows = {r["scope"]["asset_key"]: r for r in report["rows"]}
        changed = find_audit_changes(instance, targets, rows, DAY, now)
        assert set(changed) == set(FIELDS)
        assert occupied_runless_checks(instance, slots) == slots
        after = load_evidence(instance, targets, DAY, now)
        assert all(
            after[k].materialization.storage_id == before[k].materialization.storage_id
            for k in FIELDS
        )
        refreshed = make_summary(DAY, now, targets, after, report, changed)
        assert refreshed["summary"]["complete"] == 3
        # Even identical bytes in a later publication need their own check.
        _materialize(
            instance,
            key=FLASH,
            partition=DAY.isoformat(),
            published=before[FLASH].materialization.asset_materialization.metadata,
        )
        later = datetime.now(AT.tzinfo)
        fresh = load_evidence(instance, (TARGETS[FLASH],), DAY, later)
        assert not fresh[FLASH].checks
        assert (
            make_summary(DAY, later, targets, fresh, refreshed, [FLASH])["summary"][
                "pending"
            ]
            == 1
        )


@pytest.mark.parametrize("split_at_midnight", [False, True])
def test_news_producers_through_daily_job(tmp_path, monkeypatch, split_at_midnight):
    # Use the three actual writers and event storage. Only HTTP, the calendar and audit scope
    # are isolated. Cover catch-up and the next independent run reusing the file.
    lake = tmp_path / "lake"
    lake.mkdir()
    (tmp_path / "data_lake_staging").mkdir()
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(lake))
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {DAY: True})
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: tuple(TARGETS.values()))
    monkeypatch.setattr(jobs.dc_member_refresh, "enabled", lambda _: False)
    monkeypatch.setenv("TUSHARE_TOKEN", "isolated-news")

    def fetch(body, _):
        params = body["params"]
        if body["api_name"] == "cctv_news":
            return cctv._http([["20261218", "标题", "正文"]] * 2)
        long_form = body["api_name"] == "major_news"
        reply = major.reply if long_form else flash.response
        if params["src"] != ("新浪财经" if long_form else "sina"):
            return reply([])
        # Flash has a legally empty full day. Only the adjacent days receive stories.
        timestamps = ["2026-12-17 23:59:59", "2026-12-19 00:01:00"]
        if long_form:
            timestamps.append("2026-12-18 12:00:00")
        return reply(
            [
                [params["src"], stamp, "通讯", None, None]
                if long_form
                else [stamp, "快讯", None, None, None]
                for stamp in timestamps
                if params["start_date"] <= stamp <= params["end_date"]
            ]
        )

    def summary(instance, changed):
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config={
                "ops": {
                    "generate_data_audit_summary": {
                        "config": {
                            "business_date": DAY.isoformat(),
                            "changed_asset_keys": changed,
                        }
                    }
                }
            },
        )
        assert result.success
        return {r["scope"]["asset_key"]: r for r in read_summary(instance, DAY)["rows"]}

    with (
        localhost_source(fetch) as (url, requests),
        _instance(tmp_path) as instance,
    ):
        monkeypatch.setenv("TUSHARE_BASE_URL", url)
        store = cctv.CctvNewsStore.for_lake(lake)
        cctv._defs(store).resolve_job_def(
            "silver_cctv_news_update_job"
        ).execute_in_process(
            instance=instance,
            partition_key=DAY.isoformat(),
        )

        def publish(key, job, start, end, first_day, last_day):
            config = {"expected_boundary": start, "scheduled_boundary": end}
            if key == MAJOR:
                config["batch_by_day"] = True
            job.execute_in_process(
                instance=instance,
                run_config={"ops": {key: {"config": config}}},
                tags={
                    ASSET_PARTITION_RANGE_START_TAG: first_day,
                    ASSET_PARTITION_RANGE_END_TAG: last_day,
                },
            )

        start = "2026-12-18T00:00:00+08:00"
        midnight = "2026-12-19T00:00:00+08:00"
        tail = {}
        for key, store, repo, init, end in (
            (
                MAJOR,
                major.MajorNewsStore.for_lake(lake),
                major.defs,
                major.update.initialize_update,
                "04:30",
            ),
            (
                FLASH,
                flash.io.NewsStore.for_lake(lake),
                flash.planned_defs,
                initialize_update,
                "00:30",
            ),
        ):
            init(store, date(2026, 12, 17))
            job = repo(store).resolve_job_def(f"{key}_update_job")
            stop = f"2026-12-19T{end}:00+08:00"
            if split_at_midnight:
                publish(key, job, start, midnight, "2026-12-17", "2026-12-18")
                tail[key] = (job, stop)
            else:
                publish(key, job, start, stop, "2026-12-17", "2026-12-19")
        if split_at_midnight:
            interim = summary(instance, [])
            assert interim[CCTV]["completeness"]["status"] == "complete"
            for key, (job, stop) in tail.items():
                assert interim[key]["update"]["status"] == "updated"
                assert interim[key]["completeness"]["status"] == "pending"
                assert "回看" in interim[key]["completeness"]["reason"]["message"]
                publish(key, job, midnight, stop, "2026-12-18", "2026-12-19")
        assert len(requests) == 1 + 2 * 9 * 2
        evidence = load_evidence(
            instance, tuple(TARGETS.values()), DAY, datetime.now(AT.tzinfo)
        )
        for key, bundle in evidence.items():
            assert bundle.materialization is not None
            check = bundle.checks[f"{key}_file_exists_check"].evaluation
            assert (
                check.target_materialization_data.storage_id
                == bundle.materialization.storage_id
            )
            assert (
                check.target_materialization_data.run_id
                == bundle.materialization.run_id
            )
        first = summary(instance, list(tail))
        assert {
            key: v["completeness"]["status"] for key, v in first.items()
        } == dict.fromkeys(FIELDS, "complete")
        assert first[CCTV]["completeness"]["actual_count"] == 1
        if split_at_midnight:
            # The lookback received no additional stories for the previous day.
            for key in tail:
                assert first[key]["version"] == interim[key]["version"]
                assert first[key]["completeness"]["actual_count"] is None
            assert first[CCTV] == interim[CCTV]
        else:
            assert first[MAJOR]["completeness"]["actual_count"] == 1
            assert first[FLASH]["completeness"]["actual_count"] == 0
        second = summary(instance, [MAJOR])
        assert second[MAJOR]["completeness"] == first[MAJOR]["completeness"]
        assert second[FLASH] == first[FLASH] and second[CCTV] == first[CCTV]
        assert len(requests) == 37
