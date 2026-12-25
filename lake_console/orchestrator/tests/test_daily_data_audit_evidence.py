import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import dagster as dg
import duckdb
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.storage.tags import PARTITION_NAME_TAG
from dagster._core.test_utils import freeze_time
from sqlalchemy.dialects import postgresql, sqlite

from orchestrator.defs.catalog.lake_assets import (
    SILVER_STOCK_DAILY_CHECKS,
    list_lake_asset_catalog_entries,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.checks.stk_mins_checks import _silver_codes_exist_in_stock_daily
from orchestrator.defs.daily_data_audit import board_summary, jobs, registry
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.daily_data_audit.board_jobs import (
    daily_data_audit_board_confirm_job,
)
from orchestrator.defs.daily_data_audit.board_summary import BOARD_CHECKS, RAW_MONEYFLOW
from orchestrator.defs.daily_data_audit.dc_index_review import (
    BOARD_RECHECK_JOB,
    BOARD_RECHECK_META,
    REVIEW_VERSION_TAG,
)
from orchestrator.defs.daily_data_audit.evidence import (
    SHANGHAI,
    find_audit_changes,
    get_completeness,
    load_evidence,
    load_partition_evidence,
    read_summary,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import _etf_daily, make_summary
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_ASSET, INDEX_WEIGHT_JOB
from orchestrator.defs.paths import (
    gold_stock_daily_qfq_path,
    silver_stk_mins_path,
    silver_stock_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.sensors.dc_board_sensor import _automatic_board_standard
from orchestrator.defs.sensors.stock_daily_audit_coverage import (
    late_stock_daily_coverage_request,
)


def _summary_repo(*other_jobs, assets=None, sensors=()):
    # Both sensor targets must resolve even when no membership job is dispatched.
    return dg.Definitions(
        jobs=[jobs.daily_data_audit_summary_job, jobs.dc_member_review.silver_dc_member_review_job, *other_jobs],
        assets=assets,
        sensors=[*sensors, jobs.daily_data_audit_summary_refresh_sensor],
        resources={"lake_root": LakeRootResource(root_path="/unused"), "duckdb": DuckDBResource()},
    ).get_repository_def()


DAY = date(2026, 11, 20)
PARTITION = DAY.isoformat()
CALENDAR = {
    date(2026, 10, 1) + timedelta(days=offset): (
        date(2026, 10, 1) + timedelta(days=offset)
    ).weekday()
    < 5
    for offset in range(61)
}
RAW = "raw_tushare_dc_member"
DIGEST = "a" * 64


def _materialize(
    instance,
    *,
    digest=None,
    checks=(),
    key=RAW,
    partition=PARTITION,
    published=None,
    check_metadata=None,
    legacy_checks=False,
    fail_run=False,
    tags=None,
):
    partitions = dg.StaticPartitionsDefinition([partition]) if partition else None

    @dg.asset(name=key, partitions_def=partitions)
    def example():
        metadata = dict(published or {})
        if digest is not None:
            metadata["goldenshare/file_sha256"] = digest
        return dg.MaterializeResult(metadata=metadata, tags=tags)

    definitions = []
    for check_name, passed in checks:

        def check_fn(passed):
            def check():
                return dg.AssetCheckResult(passed=passed, metadata=check_metadata or {})

            return check

        definitions.append(
            dg.asset_check(
                asset=example,
                name=check_name,
                partitions_def=None if legacy_checks else partitions,
                blocking=fail_run,
            )(check_fn(passed))
        )
    return dg.materialize(
        [example, *definitions],
        partition_key=partition,
        instance=instance,
        raise_on_error=not fail_run,
    )


def _targets(day=DAY):
    result = targets_for_day(day, CALENDAR)
    return {target.asset_key: target for target in result}


MAPPING = "silver_dc_concept_classification"
DIRECTORY = "silver_dc_index"
MAPPING_DAY = date(2026, 12, 18)
MAPPING_CALENDAR = {MAPPING_DAY: True}
# Frozen from mapping publications 8663567 and 9101681 and their core checks.
MAPPING_VERSIONS = {
    "v2": (
        567,
        "f613bb578884ef2ea78647adeb2966a6591f289d5e4f96a42a2a62d12424c8d4",
        "50cc8fa83db64e057b6be468a8d3eb6ddf3b9b276a965ca864a40a4ab087aa30",
    ),
    "v3": (
        576,
        "563b323f48e107725b909d018a0c7e7aaae264ff93601df69813aab1f542b8f6",
        "64f480c0f51bc477a0386d5955888209652eaffb7da7d555fbd943376d051863",
    ),
}


def _publish_mapping(instance, version, *, passed=True):
    count, content, digest = MAPPING_VERSIONS[version]
    fields = {
        "goldenshare/baseline_version": f"eastmoney_dc_concept_classification.cn_a.{version}",
        "goldenshare/content_sha256": content,
        "goldenshare/target_file_sha256": digest,
    }
    return _materialize(
        instance, key=MAPPING, partition=None, checks=[(f"{MAPPING}_core_check", passed)],
        published={**fields, "dagster/row_count": count, "dagster/uri": "/isolated/map.parquet"},
        check_metadata={
            **fields, "goldenshare/checked_row_count": count,
            "goldenshare/file_path": "/isolated/map.parquet",
        },
    )


def _publish_directory(instance, concepts):
    # Same shape as dc_board_silver_checks._board_parity and check 2155828.
    boards = [{"category": "地域板块", "code": "BK0145.DC", "name": "上海板块"}]
    boards.extend({"category": "概念板块", "code": code, "name": name} for code, name in concepts)
    version = [1, 2, 3, 4, 5]
    source = {"raw_run_id": "raw-run", "target_version": version}
    return _materialize(
        instance, key=DIRECTORY, partition=MAPPING_DAY.isoformat(),
        checks=[("silver_dc_index_core_check", True)],
        published={"goldenshare/board_classification_input": dg.MetadataValue.json({
            **source, "expected_keys": [[b["category"], b["code"]] for b in boards],
        })},
        check_metadata={
            "goldenshare/board_parity": dg.MetadataValue.json({
                **source, "status": "complete", "missing_codes": [], "extra_codes": [],
            }),
            "goldenshare/audit_board_classification_file_version": dg.MetadataValue.json(version),
            "goldenshare/board_classification_codes": dg.MetadataValue.json(boards),
            "goldenshare/checked_row_count": len(boards),
        },
    )


def _mapping_targets():
    return tuple(
        target for target in targets_for_day(MAPPING_DAY, MAPPING_CALENDAR)
        if target.asset_key in {MAPPING, DIRECTORY}
    )


def test_concept_mapping_uses_the_snapshot_published_before_next_midnight(tmp_path):
    observed = datetime(2026, 12, 18, 21, tzinfo=SHANGHAI)
    midnight = datetime(2026, 12, 19, tzinfo=SHANGHAI)
    later = midnight + timedelta(days=1)
    targets = _mapping_targets()
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(observed - timedelta(hours=1)):
            publication = _publish_mapping(instance, "v2")
            _publish_directory(instance, [
                ("BK0447.DC", "同代码改名"), ("BK1683.DC", "近期解禁"), ("BK1771.DC", "历史新低"),
            ])
        with freeze_time(midnight):
            _publish_mapping(instance, "v3")
        next_targets = tuple(
            t for t in targets_for_day(midnight.date(), {}) if t.asset_key == MAPPING
        )
        next_release = load_evidence(instance, next_targets, midnight.date(), later)[MAPPING]
        assert next_release.materialization.timestamp == midnight.timestamp()
        evidence = load_evidence(instance, targets, MAPPING_DAY, later)
        report = make_summary(MAPPING_DAY, later, targets, evidence)
        rows = {row["scope"]["asset_key"]: row for row in report["rows"]}
        row = rows[MAPPING]
        assert row["scope"]["frequency"] == "快照"
        assert row["update"]["status"] == "not_required"
        assert row["update"]["expected_date"] is None
        assert row["version"]["target_version"] == MAPPING_VERSIONS["v2"][2]
        assert row["version"]["inputs"][0]["asset_key"] == DIRECTORY
        result = row["completeness"]
        assert result["evidence"][0]["run_id"] == publication.run_id
        assert result["status"] == "pending" and result["reason"]["code"] == "manual_review"
        assert (result["expected_count"], result["actual_count"], result["missing_count"]) == (3, 1, 2)
        assert [(s["ts_code"], s["name"]) for s in result["samples"]] == [
            ("BK1683.DC", "近期解禁"), ("BK1771.DC", "历史新低"),
        ]
        assert select_daily_audit_alerts(report, MAPPING_CALENDAR) == {MAPPING: "manual_review"}
        for item in rows.values():
            item["observed_at"] = observed.isoformat()
        assert find_audit_changes(instance, targets, rows, MAPPING_DAY, later) == {}
        context = SimpleNamespace(instance=instance)
        request = jobs._report_refresh_request(context, MAPPING_DAY, later, summary=report)
        assert request is not None
        assert request.run_key == jobs._report_refresh_request(context, MAPPING_DAY, later, summary=report).run_key
        assert request.run_config["ops"]["generate_data_audit_summary"]["config"]["changed_asset_keys"] == [MAPPING]
        updated = board_summary.with_mapping_follow_up(report, later, instance.event_log_storage.index_connection)
        entry = next(r for r in updated["rows"] if r["scope"]["asset_key"] == MAPPING)
        assert "mapping_follow_up" not in row
        assert {k: v for k, v in entry.items() if k != "mapping_follow_up"} == row
        progress = entry["mapping_follow_up"]
        assert progress["status"] == "resolved" and progress["published_at"] == midnight.isoformat()
        assert progress["resolved_codes"] == ["BK1683.DC", "BK1771.DC"] and not progress["remaining_codes"]
        assert progress["version"].endswith(".v3")
        assert progress["publication_id"] == next_release.materialization.storage_id
        assert progress["check_id"] == next_release.checks[f"{MAPPING}_core_check"].id
        assert select_daily_audit_alerts(updated, MAPPING_CALENDAR) == {}
        assert jobs._report_refresh_request(context, MAPPING_DAY, later, summary=updated) is None
        row["observed_at"] = (observed - timedelta(hours=2)).isoformat()
        assert set(find_audit_changes(instance, targets, rows, MAPPING_DAY, later)) == {MAPPING}


def test_concept_mapping_follow_up_uses_only_checked_codes_and_preserves_progress(tmp_path, monkeypatch):
    observed = datetime(2026, 12, 18, 21, tzinfo=SHANGHAI)
    later = observed + timedelta(days=1)
    targets = _mapping_targets()
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(observed):
            _publish_mapping(instance, "v2")
            # Same code with a new name, and a synthetic absent code bearing a known name.
            _publish_directory(instance, [("BK1683.DC", "改名"), ("BK9999.DC", "历史新低")])
        report = make_summary(MAPPING_DAY, observed, targets, load_evidence(instance, targets, MAPPING_DAY, observed))
        row = next(r for r in report["rows"] if r["scope"]["asset_key"] == MAPPING)
        connect = instance.event_log_storage.index_connection
        follow = board_summary.mapping_follow_up
        assert follow(row, later, connect) is row
        with freeze_time(later - timedelta(hours=2)):
            _publish_mapping(instance, "v3", passed=False)
        assert follow(row, later, connect) is row
        with freeze_time(later - timedelta(hours=1)):
            _publish_mapping(instance, "v3")
        assert follow(row, later - timedelta(minutes=90), connect) is row
        with monkeypatch.context() as truncated:
            truncated.setitem(row["completeness"], "samples", [{"ts_code": "BK1683.DC"}])
            assert follow(row, later, connect) is row
        verified = board_summary.latest_mapping_evidence(connect, later)
        name = f"{MAPPING}_core_check"
        with monkeypatch.context() as wrong_run:
            # The file and all values match but the check was run separately.
            wrong_run.setattr(board_summary, "latest_mapping_evidence", lambda *_: verified)
            wrong_run.setitem(verified.checks, name, SimpleNamespace(
                evaluation=verified.checks[name].evaluation, run_id="another-run",
            ))
            assert follow(row, later, connect) is row
        with monkeypatch.context() as wrong_file:
            wrong_file.setattr(board_summary, "latest_mapping_evidence", lambda *_: verified)
            wrong_file.setitem(verified.checks[name].evaluation.metadata, "goldenshare/target_file_sha256",
                               dg.MetadataValue.text("a" * 64))
            assert follow(row, later, connect) is row
        partial = follow(row, later, connect)
        assert partial["mapping_follow_up"]["status"] == "partial"
        assert partial["mapping_follow_up"]["remaining_codes"] == ["BK9999.DC"]
        assert partial["mapping_follow_up"]["resolved_codes"] == ["BK1683.DC"]
        assert select_daily_audit_alerts({**report, "rows": [partial]}, MAPPING_CALENDAR) == {MAPPING: "manual_review"}
        assert follow(partial, later, connect) is partial
        with freeze_time(later):
            _publish_mapping(instance, "v3", passed=False)
        assert follow(partial, later, connect) is partial
        assert follow(row, later, connect) is row
        saved = {**report, "rows": [partial]}
        rebuilt = board_summary.with_mapping_follow_up(report, later, connect, saved)
        assert partial in rebuilt["rows"]
        with monkeypatch.context() as corrected:
            corrected.setitem(row, "completeness", {
                **row["completeness"], "missing_count": 1, "samples": [{"ts_code": "BK9999.DC"}],
            })
            assert board_summary.with_mapping_follow_up(report, later, connect, saved) is report


def test_concept_mapping_rebuild_keeps_first_verified_release_per_code(tmp_path):
    # Synthetic original shortfall, using apply_concept_mapping's row shape.
    # The approved v2 CSV has BK0447 only of this pair. The v3 CSV has both.
    row = {
        "scope": {"asset_key": MAPPING, "business_date": MAPPING_DAY.isoformat()},
        "version": {"target_version": "isolated-original"},
        "completeness": {
            "status": "pending", "reason": {"code": "manual_review"}, "missing_count": 2,
            "samples": [{"ts_code": "BK0447.DC", "name": "互联网服务"}, {"ts_code": "BK1771.DC", "name": "历史新低"}],
        },
    }
    original = {"rows": [row]}
    first = datetime(2026, 12, 19, 9, tzinfo=SHANGHAI)
    second = first + timedelta(days=1)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        connect = instance.event_log_storage.index_connection
        with freeze_time(first):
            early = _publish_mapping(instance, "v2")
        partial = board_summary.with_mapping_follow_up(original, first, connect)
        progress = partial["rows"][0]["mapping_follow_up"]
        assert progress["remaining_codes"] == ["BK1771.DC"]
        with freeze_time(second):
            latest = _publish_mapping(instance, "v3")
        rebuilt = board_summary.with_mapping_follow_up(original, second, connect, partial)
        resolved = rebuilt["rows"][0]["mapping_follow_up"]
        assert resolved["status"] == "resolved" and resolved["remaining_codes"] == []
        assert [(release["run_id"], release["codes"]) for release in resolved["releases"]] == [
            (early.run_id, ["BK0447.DC"]), (latest.run_id, ["BK1771.DC"]),
        ]
        assert resolved["releases"][0] == progress["releases"][0]
        assert "mapping_follow_up" not in row
        assert board_summary.with_mapping_follow_up(
            rebuilt, second, lambda: pytest.fail("fully resolved mapping should not query DG"),
        ) is rebuilt


def test_concept_mapping_requires_both_current_checks_and_the_approved_seed(tmp_path, monkeypatch):
    observed = datetime(2026, 12, 18, 21, tzinfo=SHANGHAI)
    targets = _mapping_targets()

    def verify(reason):
        report = make_summary(MAPPING_DAY, observed, targets, evidence)
        result = next(row["completeness"] for row in report["rows"] if row["scope"]["asset_key"] == MAPPING)
        assert result["status"] == "pending" and result["reason"]["code"] == reason
        assert result["missing_count"] is result["actual_count"] is None
        assert result["samples"] == []
        assert select_daily_audit_alerts(report, MAPPING_CALENDAR) == {}

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(observed - timedelta(hours=2)):
            _publish_directory(instance, [("BK1771.DC", "历史新低")])
        evidence = load_evidence(instance, targets, MAPPING_DAY, observed)
        verify("not_verified")
        with freeze_time(observed - timedelta(hours=1)):
            _publish_mapping(instance, "v2")
        evidence = load_evidence(instance, targets, MAPPING_DAY, observed)
        for key, reason in ((MAPPING, "not_verified"), (DIRECTORY, "upstream_pending")):
            with monkeypatch.context() as invalid:
                invalid.delitem(evidence[key].checks, f"{key}_core_check")
                verify(reason)
        # Deliberately contradict the selected publication or omit the checked directory.
        for key, field, value, reason in (
            (MAPPING, "target_file_sha256", dg.MetadataValue.text("a" * 64), "version_mismatch"),
            (MAPPING, "content_sha256", dg.MetadataValue.text("b" * 64), "version_mismatch"),
            (MAPPING, "checked_row_count", dg.MetadataValue.int(576), "version_mismatch"),
            (MAPPING, "baseline_version", dg.MetadataValue.text("unknown"), "version_mismatch"),
            (DIRECTORY, "board_parity", dg.MetadataValue.json({
                "status": "gap", "target_version": [1, 2, 3, 4, 5],
            }), "upstream_pending"),
            (DIRECTORY, "audit_board_classification_file_version", dg.MetadataValue.json([1, 2, 3, 4, 6]), "upstream_pending"),
            (DIRECTORY, "board_classification_codes", dg.MetadataValue.json([]), "upstream_pending"),
        ):
            with monkeypatch.context() as invalid:
                checked = evidence[key].checks[f"{key}_core_check"].evaluation.metadata
                invalid.setitem(checked, f"goldenshare/{field}", value)
                verify(reason)
        version = "eastmoney_dc_concept_classification.cn_a.v2"
        with monkeypatch.context() as invalid:
            approved = board_summary.APPROVED_VERSIONS[version]
            invalid.setitem(board_summary.APPROVED_VERSIONS, version, replace(approved, csv_path=tmp_path / "absent"))
            verify("not_verified")
        with freeze_time(observed - timedelta(minutes=1)):
            _publish_mapping(instance, "v3", passed=False)
        evidence = load_evidence(instance, targets, MAPPING_DAY, observed)
        verify("not_verified")  # A failed v3 must not fall back to the earlier successful v2.


def test_concept_mapping_job_refreshes_once_after_later_publication(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: _mapping_targets())
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: MAPPING_CALENDAR)
    start = datetime(2026, 12, 18, 17, tzinfo=SHANGHAI)
    later = start + timedelta(days=1)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        context = SimpleNamespace(instance=instance)
        with freeze_time(start):
            _publish_mapping(instance, "v2")
            _publish_directory(instance, [("BK1771.DC", "历史新低")])
        with freeze_time(start + timedelta(minutes=1)):
            assert jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance, run_config=jobs._request(MAPPING_DAY, "initial").run_config,
            ).success
        original = read_summary(instance, MAPPING_DAY)
        with freeze_time(later):
            _publish_mapping(instance, "v3")
        with freeze_time(later + timedelta(minutes=1)):
            request = jobs._report_refresh_request(context, MAPPING_DAY, later, {MAPPING})
            assert jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance, run_config=request.run_config,
            ).success
        latest = read_summary(instance, MAPPING_DAY)
        before, after = [next(r for r in report["rows"] if r["scope"]["asset_key"] == MAPPING)
                         for report in (original, latest)]
        assert "mapping_follow_up" not in before
        assert before["completeness"] == after["completeness"]
        assert before["version"] == after["version"]
        assert latest["summary"] == original["summary"]
        assert after["mapping_follow_up"]["resolved_codes"] == ["BK1771.DC"]
        assert jobs._report_refresh_request(context, MAPPING_DAY, later + timedelta(hours=1), {MAPPING}) is None


def test_concept_mapping_refreshes_on_directory_and_mapping_changes_only(tmp_path, monkeypatch):
    other = "silver_dc_industry_hierarchy"
    raw = "raw_tushare_dc_index"
    targets = tuple(
        target for target in targets_for_day(MAPPING_DAY, MAPPING_CALENDAR)
        if target.asset_key in {MAPPING, DIRECTORY, raw, other}
    )
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: targets)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: MAPPING_CALENDAR)
    reads = []

    def capture(instance, selected, *args):
        reads.append({t.asset_key for t in selected})
        return load_evidence(instance, selected, *args)

    monkeypatch.setattr(jobs, "load_evidence", capture)

    def audit(hour, *keys, confirmation=None):
        observed = datetime(2026, 12, 18, hour, 30, tzinfo=SHANGHAI)

        class AuditClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return observed

        monkeypatch.setattr(jobs, "datetime", AuditClock)
        cfg = jobs.SummaryConfig(
            business_date=MAPPING_DAY.isoformat(), changed_asset_keys=list(keys),
            board_confirmation_run_id=confirmation,
        )
        with freeze_time(observed):
            assert jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance, run_config=dg.RunConfig(ops={"generate_data_audit_summary": cfg}),
            ).success
        report = read_summary(instance, MAPPING_DAY)
        assert report["observed_at"] == observed.isoformat()
        assert sum(report["summary"].values()) == len(targets)
        return {row["scope"]["asset_key"]: row for row in report["rows"]}

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(datetime(2026, 12, 18, 16, tzinfo=SHANGHAI)):
            _publish_mapping(instance, "v2")
            _publish_directory(instance, [("BK0447.DC", "同代码改名")])
        first = audit(16)
        assert first[MAPPING]["completeness"]["status"] == "complete"
        assert first[MAPPING]["completeness"]["extra_count"] == 0
        with freeze_time(datetime(2026, 12, 18, 17, tzinfo=SHANGHAI)):
            _publish_directory(instance, [("BK1771.DC", "历史新低")])
        unchanged = audit(17, other)
        assert reads[-1] == {other} and unchanged[MAPPING] == first[MAPPING]
        changed = audit(18, DIRECTORY)
        assert reads[-1] == {DIRECTORY, raw, MAPPING}
        assert changed[MAPPING]["completeness"]["reason"]["code"] == "manual_review"
        assert changed[other] == unchanged[other]
        with freeze_time(datetime(2026, 12, 18, 19, tzinfo=SHANGHAI)):
            _publish_mapping(instance, "v3")
        covered = audit(19, MAPPING)
        assert reads[-1] == {MAPPING, DIRECTORY}
        assert covered[MAPPING]["completeness"]["status"] == "complete"
        assert covered[DIRECTORY] == changed[DIRECTORY]
        # Only the standard lookup is substituted. The refresh reads a new native directory check.
        monkeypatch.setattr(jobs, "read_dc_index_standard", lambda *_: {
            "version": "standard", "reference_version": None,
        })
        with freeze_time(datetime(2026, 12, 18, 20, tzinfo=SHANGHAI)):
            _publish_directory(instance, [("BK9999.DC", "未分类样本")])
        final = audit(20, DIRECTORY, confirmation="standard")
        assert reads[-1] == {DIRECTORY, raw, MAPPING}
        assert final[MAPPING]["completeness"]["samples"] == [{"ts_code": "BK9999.DC", "name": "未分类样本"}]
        assert final[other] == covered[other]


@pytest.mark.parametrize("different_input", [None, "raw_content_hash", "silver_content_hash"])
@pytest.mark.parametrize("status_case", ["legacy", "legacy_gap", "zero", "minute", "raw_only", "silver_only", "pending", "mixed", "bad_refs", "parity_failed", "other_check_failed"])
def test_etf_daily_audit_accepts_later_coverage_only_for_the_original_files(different_input, status_case):
    from orchestrator.defs.confirmed_business_facts import fund_trade_fact_id
    from orchestrator.defs.run_contracts.etf_daily import (
        RAW_FUND_DAILY_CHECKS,
        SILVER_ETF_DAILY_BLOCKING_CHECKS,
    )

    raw_key, silver_key = "raw_tushare_fund_daily", "silver_etf_daily"
    coverage_key = "silver_etf_daily_basic_coverage_check"
    raw_hash, silver_hash = "a" * 64, "b" * 64
    basic = {
        "basic_silver_content_hash": "c" * 64,
        "basic_reference_fingerprint": "d" * 64,
    }
    facts = [{"ts_code": "530080.SH", "fact_id": "fact-1", "revision": 1}]
    fields = {
        **basic,
        "reason_code": "ready",
        "expected_code_count": 1743,
        "raw_matching_code_count": 1743,
        "missing_expected_code_count": 0,
        "silver_extra_code_count": 0,
        "raw_content_hash": raw_hash,
        "silver_content_hash": silver_hash,
        "confirmed_business_fact_versions": facts,
    }
    audit_day = date(2026, 12, 21) if status_case == "minute" else DAY
    day = audit_day.isoformat()
    expected_rows = ("complete", "complete")
    parity_ok = status_case not in {"raw_only", "silver_only", "parity_failed"}
    if status_case == "legacy_gap":
        fields.update(raw_matching_code_count=1741, missing_expected_code_count=1, reason_code="coverage_warning")
        expected_rows = ("gap", "pending")
    elif status_case != "legacy":
        raw_actual, silver_actual, raw_missing, silver_missing, pending = {
            "raw_only": (1742, 1743, 1, 0, 0),
            "silver_only": (1743, 1742, 0, 1, 0),
            "pending": (1742, 1742, 0, 0, 1),
            "mixed": (1741, 1741, 1, 1, 1),
        }.get(status_case, (1743, 1743, 0, 0, 0))
        zero = int(status_case in {"zero", "bad_refs"}) + 3 * (status_case == "minute")
        traded = status_case == "mixed"
        refs = []
        if zero or traded:
            code = "159999.SZ"
            refs.append({
                "ts_code": code, "fact_id": fund_trade_fact_id(audit_day, code),
                "revision": 1, "trade_status": "traded" if traded else "no_trade",
            })
        if status_case == "minute":
            refs.append({
                "ts_code": "160135.SZ", "fact_id": fund_trade_fact_id(audit_day, "160135.SZ"),
                "revision": 1, "trade_status": "no_trade", "evidence_source": "etf_mins_history",
            })
            refs.append({
                "ts_code": "511670.SH", "fact_id": fund_trade_fact_id(audit_day, "511670.SH"),
                "revision": 1, "trade_status": "no_trade", "evidence_source": "etf_mins_operator_decision",
            })
        if status_case == "bad_refs":
            refs *= 2
        fields.update(
            raw_matching_code_count=raw_actual,
            missing_expected_code_count=silver_missing + pending,
            fund_daily_coverage_verification={
                "schema_version": 1, "trade_date": day, "verification_status": "evaluated",
                "raw_materialization_id": 7, "silver_materialization_id": 8,
                "eligible_before_no_trade_count": 1743 + zero, "no_trade_count": zero,
                "evidence_read_status": "read" if (pending or refs) else "not_needed",
                "evidence_refs": refs,
                **{layer: {
                    "expected_count": 1743, "actual_count": actual,
                    "confirmed_missing_count": missing, "pending_count": pending,
                    "extra_count": 0, "samples": [],
                } for layer, actual, missing in (
                    ("raw", raw_actual, raw_missing), ("silver", silver_actual, silver_missing),
                )},
            },
        )
        expected_rows = {
            "raw_only": ("gap", "pending"), "silver_only": ("complete", "gap"),
            "pending": ("pending", "pending"), "mixed": ("gap", "gap"),
            "bad_refs": ("pending", "pending"), "parity_failed": ("complete", "pending"),
            "other_check_failed": ("complete", "pending"),
        }.get(status_case, expected_rows)
    if different_input:
        fields[different_input] = "e" * 64

    def check(run_id, metadata, passed=True):
        return SimpleNamespace(
            run_id=run_id, id=41, event=SimpleNamespace(timestamp=1),
            evaluation=dg.AssetCheckResult(passed=passed, metadata=metadata),
        )

    evidence = {
        raw_key: SimpleNamespace(
            materialization=SimpleNamespace(storage_id=7),
            checks={name: check("raw-run", {"content_hash": raw_hash}) for name in RAW_FUND_DAILY_CHECKS},
        ),
        silver_key: SimpleNamespace(
            materialization=SimpleNamespace(
                run_id="silver-run",
                storage_id=8,
                asset_materialization=dg.AssetMaterialization(
                    asset_key=silver_key, metadata=basic,
                    tags={f"dagster/input_event_pointer/{raw_key}": "7"},
                ),
            ),
            checks={
                **{name: check("silver-run", {}, passed=(
                    (parity_ok or not name.endswith("source_parity_check"))
                    and not (status_case == "other_check_failed" and name.endswith("bar_domain_check"))
                )) for name in SILVER_ETF_DAILY_BLOCKING_CHECKS},
                coverage_key: check(
                    "coverage-recheck", fields,
                    passed=status_case not in {"legacy_gap", "raw_only", "silver_only", "pending", "mixed"},
                ),
            },
        ),
    }
    rows = {
        key: {
            "completeness": {"status": "pending", "evidence": []},
            "scope": {"asset_key": key, "partition_key": day},
            "version": {"target_version": version, "inputs": []},
        }
        for key, version in ((raw_key, raw_hash), (silver_key, silver_hash))
    }

    # The generic summary row already includes Silver's own check, without an asset_key.
    rows[silver_key]["completeness"]["evidence"].append({
        "type": "check", "record_id": 41, "check_name": coverage_key,
        "run_id": "coverage-recheck", "target_version": silver_hash,
    })
    _etf_daily(silver_key, evidence, rows, set(rows))
    for key in (raw_key, silver_key):
        refs = rows[key]["completeness"]["evidence"]
        assert [(ref["type"], ref["record_id"]) for ref in refs] == [("check", 41)]
    assert rows[raw_key]["completeness"]["evidence"][0]["asset_key"] == silver_key

    for row, expected in zip(rows.values(), expected_rows, strict=True):
        outcome = row["completeness"]
        assert outcome["status"] == ("pending" if different_input else expected)
        if different_input is None and status_case != "bad_refs":
            assert outcome["exceptions"][:1] == facts
            assert row["version"]["inputs"][1]["asset_key"] == "基金全日停牌事实"
            if status_case == "zero":
                assert outcome["exceptions"][1]["trade_status"] == "no_trade"
            if status_case == "minute":
                assert "交易所确认零成交 1 只" in outcome["reason"]["message"]
                assert "依据历史分钟线判定零成交 1 只" in outcome["reason"]["message"]
                assert row["version"]["inputs"][3]["asset_key"] == "基金日线历史分钟线证据"
                assert "按管理员决定作零成交处理 1 只（盘后成交未核实）" in outcome["reason"]["message"]
                assert row["version"]["inputs"][4]["asset_key"] == "基金日线管理员决定（盘后成交未核实）"
            if status_case in {"mixed", "pending"}:
                assert outcome["missing_count"] == (1 if status_case == "mixed" else 0)
                assert "待核实 1 只" in outcome["reason"]["message"]


def test_audit_scope_pauses_exact_keys_on_the_effective_date(monkeypatch):
    before, start, resume = (date(2026, 12, day) for day in (1, 2, 3))
    paused = {
        "gold_stock_daily_qfq", "gold_stock_daily_qfq_nineturn",
        "gold_stock_daily_trend_channel", "gold_stock_daily_trend_channel_state",
        "raw_tushare_stk_factor_pro", "silver_stock_factor_pro",
        *(f"gold_stk_mins_qfq_{freq}m" for freq in (1, 5, 15, 30, 60, 90, 120)),
        *(f"gold_stk_mins_qfq_nineturn_{freq}m" for freq in (30, 60, 90, 120)),
        *(f"gold_stk_mins_qfq_macd_kdj_{freq}m" for freq in (1, 5, 15, 30, 60, 90, 120)),
        *(f"gold_stk_mins_qfq_macd_kdj_state_{freq}m" for freq in (1, 5, 15, 30, 60, 90, 120)),
    }
    assert len(paused) == 31
    deferred = {"raw_tushare_top10_floatholders", "silver_stock_top10_floatholders"}
    all_keys = {item.asset_key for item in list_lake_asset_catalog_entries()}
    assert set(_targets(before)) == all_keys
    assert set(_targets(start)) == all_keys - paused - deferred

    nine_turn = {"raw_tushare_stk_nineturn", "silver_stock_nineturn_daily"}
    assert set(_targets(date(2026, 12, 4))) == all_keys - paused - deferred
    assert set(_targets(date(2026, 12, 5))) == all_keys - paused - deferred - nine_turn
    assert set(_targets(date(2026, 12, 7))) == all_keys - paused - deferred - nine_turn

    restored = "gold_stock_daily_qfq"
    monkeypatch.setitem(registry.AUDIT_PAUSE_PERIODS, restored, (start, resume))
    assert restored not in _targets(start)
    assert set(_targets(resume)) == all_keys - (paused - {restored}) - deferred


@pytest.mark.parametrize(
    "day, paused",
    [
        (date(2026, 12, 2), ("gold_stock_daily_qfq",)),
        (date(2026, 12, 7), ("raw_tushare_stk_nineturn", "silver_stock_nineturn_daily")),
    ],
    ids=["dec-2", "tushare-stock-nine-turn"],
)
def test_audit_scope_filters_evidence_and_prior_rows_in_incremental_report(
    day, paused, tmp_path, monkeypatch
):
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {day: True})
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))
    reads = []

    def capture(instance, targets, *args):
        reads.append({target.asset_key for target in targets})
        return load_evidence(instance, targets, *args)

    monkeypatch.setattr(jobs, "load_evidence", capture)

    def run_summary(instance, *changed):
        return jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config=dg.RunConfig(ops={
                "generate_data_audit_summary": jobs.SummaryConfig(
                    business_date=day.isoformat(), changed_asset_keys=list(changed),
                )
            }),
        )

    active = set(_targets(day))
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with monkeypatch.context() as original_scope:
            original_scope.setattr(registry, "AUDIT_PAUSE_PERIODS", {})
            assert run_summary(instance).success
            previous = read_summary(instance, day)
        assert set(paused) <= {row["scope"]["asset_key"] for row in previous["rows"]}

        reads.clear()
        assert run_summary(instance, *paused, "raw_tushare_top10_floatholders", "silver_stock_top10_floatholders").success
        assert all(not keys for keys in reads)
        summary = read_summary(instance, day)
        assert summary["rows"] == [row for row in previous["rows"] if row["scope"]["asset_key"] in active]
        assert sum(summary["summary"].values()) == len(active)

        reads.clear()
        assert run_summary(instance, "silver_stock_daily", *paused).success
        assert "silver_stock_daily" in reads[0]
        assert all(keys <= active for keys in reads)

        reads.clear()
        assert run_summary(instance).success
        assert reads[0] == active
        summary = read_summary(instance, day)
        assert {row["scope"]["asset_key"] for row in summary["rows"]} == active


def test_refresh_reuses_native_daily_index_input_and_rejects_another_release(tmp_path, monkeypatch):
    raw, silver = "raw_index_daily", "silver_index_daily"
    targets = _targets()
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: CALENDAR)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))

    @dg.asset(name=silver, deps=[raw], partitions_def=dg.StaticPartitionsDefinition([PARTITION]))
    def silver_output():
        return dg.MaterializeResult(metadata={"dagster/row_count": 1})

    def silver_check(name):
        @dg.asset_check(asset=silver_output, name=name)
        def check():
            return dg.AssetCheckResult(passed=True)
        return check

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}},
    ) as instance:
        def publish_raw():
            return _materialize(
                instance, key=raw, partition=PARTITION,
                checks=[(name, True) for name in targets[raw].check_names],
                published={"goldenshare/expected_code_set_hash": DIGEST, "dagster/row_count": 1},
            )

        def summary(*changed):
            assert jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance,
                run_config={"ops": {"generate_data_audit_summary": {"config": {
                    "business_date": PARTITION, "changed_asset_keys": list(changed),
                }}}},
            ).success
            return {row["scope"]["asset_key"]: row for row in read_summary(instance, DAY)["rows"]}

        assert publish_raw().success
        assert dg.materialize(
            [dg.AssetSpec(raw, partitions_def=silver_output.partitions_def), silver_output,
             *(silver_check(name) for name in targets[silver].check_names)],
            selection=[silver], partition_key=PARTITION, instance=instance,
        ).success
        before = summary()[silver]
        assert before["completeness"]["status"] == "complete"
        assert before["version"]["target_version"] is None
        assert any(item.get("asset_key") == raw for item in before["completeness"]["evidence"])

        assert publish_raw().success
        after = summary(raw)[silver]
        assert after["update"] == before["update"]
        assert after["completeness"]["reason"]["code"] == "version_mismatch"
        assert after["completeness"]["status"] == "pending"


def test_refresh_scope_uses_one_indexable_query_with_mixed_partitions(tmp_path):
    # Daily audit LLD §32. Native events for a fixed snapshot and two adjacent partitions.
    when = datetime(2026, 12, 18, 17, tzinfo=SHANGHAI)
    later = when + timedelta(hours=1)
    previous = "2026-12-17"
    targets = tuple(t for t in targets_for_day(MAPPING_DAY, MAPPING_CALENDAR) if t.asset_key in {MAPPING, RAW})
    rows = {t.asset_key: {"observed_at": when.isoformat(), "scope": {"partition_key": t.partition},
                          "update": {"expected_date": None}} for t in targets}
    watch = {RAW: (previous, "2026-12-18")}
    statements = []
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(when):
            _materialize(instance, key=RAW, partition=previous)
            _materialize(instance, key=RAW, partition="2026-12-18")
        target = next(t for t in targets if t.asset_key == RAW)
        old = load_evidence(instance, (replace(target, partition=previous),), MAPPING_DAY, when)[RAW].materialization
        with freeze_time(later):
            _publish_mapping(instance, "v2")
            # A failed legacy check with no partition is valid only for its exact target.
            instance.report_runless_asset_event(AssetCheckEvaluation(
                asset_key=dg.AssetKey(RAW), partition=None, check_name="raw_tushare_dc_member_core_check",
                passed=False, blocking=True,
                target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                    storage_id=old.storage_id, run_id=old.run_id, timestamp=old.timestamp,
                ),
            ))

        @contextmanager
        def capture():
            with instance.event_log_storage.index_connection() as connection:
                def execute(query):
                    statements.append(query)
                    return connection.execute(query)
                yield SimpleNamespace(dialect=connection.dialect, execute=execute)

        reader = SimpleNamespace(event_log_storage=SimpleNamespace(index_connection=capture))
        changes = find_audit_changes(reader, targets, rows, MAPPING_DAY, later, partitions_by_asset=watch)
        assert changes == {RAW: later.timestamp(), MAPPING: later.timestamp()}
        statement, = statements
        query = str(statement.compile(dialect=sqlite.dialect()))
        assert "AS MATERIALIZED" not in query
        pg_query = str(statement.compile(dialect=postgresql.dialect()))
        assert "audit_refresh_checks(asset_key, check_name) AS MATERIALIZED" in pg_query
        assert "event_logs.partition = audit_refresh_scope.partition" in query
        assert "event_logs.partition IS NULL" in query
        assert "max(asset_check_executions.evaluation_event_timestamp)" in query
        assert "materialization_event_storage_id = audit_refresh_publications.id" in query
        assert not find_audit_changes(reader, targets, rows, MAPPING_DAY, when, partitions_by_asset=watch)
        assert not find_audit_changes(reader, (target,), rows, MAPPING_DAY, later)
        with freeze_time(later + timedelta(minutes=1)):
            _materialize(instance, key=RAW, partition=previous)
        # Even a check arriving after replacement cannot affect a different publication.
        with freeze_time(later + timedelta(minutes=2)):
            instance.report_runless_asset_event(AssetCheckEvaluation(
                asset_key=dg.AssetKey(RAW), partition=previous, check_name="raw_tushare_dc_member_core_check",
                passed=True, blocking=True,
                target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                    storage_id=old.storage_id, run_id=old.run_id, timestamp=old.timestamp,
                ),
            ))
        rows[RAW]["observed_at"] = (later + timedelta(minutes=1)).isoformat()
        assert not find_audit_changes(reader, (target,), rows, MAPPING_DAY, later + timedelta(hours=1),
                                      partitions_by_asset=watch)


def test_change_query_uses_actual_as_of_date_not_shared_week_partition(tmp_path):
    day = date(2026, 11, 19)
    key = "silver_index_weekly"
    target = _targets(day)[key]
    check = target.check_names[0]
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}},
    ) as instance:
        def publish(as_of, passed=True):
            return _materialize(
                instance, key=key, partition=PARTITION, checks=[(check, passed)],
                published={"goldenshare/trade_date": as_of.isoformat()},
            )

        assert publish(day).success
        observed = datetime.now(SHANGHAI)
        rows = {key: make_summary(day, observed, (target,), load_evidence(
            instance, (target,), day, observed,
        ))["rows"][0]}
        assert publish(DAY).success
        assert find_audit_changes(instance, (target,), rows, day, datetime.now(SHANGHAI)) == {}
        assert publish(day, passed=False).success
        changes = find_audit_changes(instance, (target,), rows, day, datetime.now(SHANGHAI))
        assert list(changes) == [key]
        assert changes[key] > observed.timestamp()


def test_due_dates_keep_partition_and_business_date_separate():
    thursday = _targets(date(2026, 11, 19))
    assert set(thursday) == {entry.asset_key for entry in list_lake_asset_catalog_entries()}
    assert not thursday["raw_index_weekly"].requires_update
    assert thursday["silver_index_weekly"].requires_update
    assert thursday["silver_index_weekly"].partition == "2026-11-20"
    assert thursday["silver_index_weekly"].expected_date.isoformat() == "2026-11-19"
    first_day = _targets(date(2026, 11, 2))
    assert first_day["raw_index_monthly"].requires_update
    assert first_day["raw_index_monthly"].partition == "2026-10"
    assert first_day["raw_index_monthly"].expected_date.isoformat() == "2026-10-30"


def test_legacy_index_period_publication_has_update_but_no_coverage(tmp_path):
    key = "silver_index_weekly"
    check = "silver_index_weekly_file_contract_check"
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        result = _materialize(
            instance,
            digest=DIGEST,
            key=key,
            checks=[(check, True)],
            published={"goldenshare/trade_date": PARTITION},
        )
        assert result.success
        targets = (_targets()[key],)
        observed = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, targets, DAY, observed)
        assert evidence[key].checks[check].evaluation.passed
        row = make_summary(DAY, observed, targets, evidence)["rows"][0]

    assert row["update"]["status"] == "updated"
    assert row["completeness"]["status"] == "pending"
    assert row["completeness"]["reason"]["message"] == "缺少该版本的齐备证据"


def test_stock_daily_qfq_requires_daily_checks_file_and_successful_producer(
    tmp_path, monkeypatch
):
    daily = "silver_stock_daily"
    gold = "gold_stock_daily_qfq"
    root = tmp_path / "lake"
    file = gold_stock_daily_qfq_path(root, PARTITION)
    file.parent.mkdir(parents=True)
    monkeypatch.setattr(jobs, "read_calendar", lambda root, day: CALENDAR)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", root)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:

        def audit(changed=()):
            result = jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance,
                run_config={
                    "ops": {
                        "generate_data_audit_summary": {
                            "config": {
                                "business_date": PARTITION,
                                "changed_asset_keys": list(changed),
                            }
                        }
                    }
                },
            )
            assert result.success
            return {
                row["scope"]["asset_key"]: row
                for row in read_summary(instance, DAY)["rows"]
            }

        _materialize(
            instance,
            digest=None,
            key=daily,
            checks=[(name, True) for name in SILVER_STOCK_DAILY_CHECKS],
        )
        initial = audit()
        assert initial[gold]["completeness"]["status"] == "pending"
        assert (
            initial[gold]["completeness"]["reason"]["message"]
            == "未确认当日前复权文件存在"
        )

        file.touch()  # A marker suffices for the existence rule. It must not be read as Parquet.
        failed_run = _materialize(
            instance,
            digest=None,
            key=gold,
            checks=[("test_failure_after_delivery", False)],
            fail_run=True,
        )
        assert not failed_run.success
        failed = audit([gold])[gold]
        assert failed["update"]["status"] == "updated"
        assert failed["completeness"]["status"] == "pending"
        assert failed["completeness"]["reason"]["message"] == "未确认当次前复权任务成功"

        _materialize(instance, digest=None, key=gold)
        delivered = audit([gold])
        assert delivered[daily]["observed_at"] == initial[daily]["observed_at"]
        assert delivered[gold]["update"]["status"] == "updated"
        assert delivered[gold]["completeness"]["status"] == "complete"
        assert delivered[gold]["version"]["target_version"] is None
        assert {
            entry["check_name"]
            for entry in delivered[gold]["completeness"]["evidence"]
            if entry.get("asset_key") == daily
        } == set(SILVER_STOCK_DAILY_CHECKS)

        _materialize(
            instance,
            digest=None,
            key=daily,
            checks=[(name, i != 0) for i, name in enumerate(SILVER_STOCK_DAILY_CHECKS)],
        )
        upstream_failed = audit([daily])[gold]
        assert upstream_failed["update"]["status"] == "updated"
        assert upstream_failed["completeness"]["status"] == "pending"
        assert upstream_failed["completeness"]["reason"]["code"] == "upstream_pending"


def test_dc_coverage_after_device_change_requires_original_publication(tmp_path, monkeypatch):
    from orchestrator.defs.checks import moneyflow_daily
    from orchestrator.defs.daily_data_audit import evidence
    from orchestrator.defs.io import stock_silver_publication as publication

    # Use the real publisher and its promoted receipt. Only the volume number,
    # stock check outcomes and upstream business rows are simulated.
    lake, staging = tmp_path / "lake", tmp_path / "staging"
    lake.mkdir()
    staging.mkdir()
    monkeypatch.setattr(publication, "DEFAULT_LAKE_ROOT", str(lake))
    monkeypatch.setattr(publication, "DEFAULT_LAKE_STAGING_ROOT", str(staging))
    source = lake / "input"
    source.write_bytes(b"fixture")
    path = silver_stock_daily_path(lake, PARTITION)

    def build(candidate):
        # SILVER_STOCK_DAILY_SCHEMA, including the day and positive-volume filter.
        with duckdb.connect() as db:
            db.execute(
                "COPY (SELECT ts_code, DATE '2026-11-20' trade_date, 10::DOUBLE open,"
                " 10::DOUBLE high,10::DOUBLE low,10::DOUBLE AS close,10::DOUBLE pre_close,"
                " 0::DOUBLE change_amount,0::DOUBLE pct_chg,vol::DOUBLE vol,vol*10::DOUBLE amount"
                " FROM (VALUES ('600000.SH',1),('000001.SZ',0)) t(ts_code,vol)) TO ? (FORMAT PARQUET)",
                [str(candidate)],
            )
        return {"row_count": 2}

    @dg.asset(name="silver_stock_daily", partitions_def=dg.StaticPartitionsDefinition([PARTITION]))
    def daily(context):
        publication.publish_stock_silver_file(
            lake_root=lake, asset="silver_stock_daily", partition=PARTITION,
            operation_id=context.run.run_id, source_paths=(source,), build=build,
            validate=validate,
        )
        return dg.MaterializeResult(metadata={"goldenshare/audit_file_version": stat_version(path)})

    def validate(candidate):
        with duckdb.connect() as db:
            assert db.execute(
                "SELECT ts_code, trade_date, vol FROM read_parquet(?, hive_partitioning=false) ORDER BY ts_code",
                [str(candidate)],
            ).fetchall() == [("000001.SZ", DAY, 0), ("600000.SH", DAY, 1)]

    def make_check(name):
        @dg.asset_check(asset=daily, name=name, partitions_def=daily.partitions_def, blocking=True)
        def check():
            return dg.AssetCheckResult(passed=True)
        return check

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance, duckdb.connect() as db:
        result = dg.materialize(
            [daily, *(make_check(name) for name in SILVER_STOCK_DAILY_CHECKS)],
            partition_key=PARTITION, instance=instance,
        )
        receipt = publication.stock_silver_directory(staging, "silver_stock_daily", path, result.run_id) / "receipt.json"
        original = json.loads(receipt.read_bytes())
        assert original["status"] == "promoted"
        version = stat_version(path)
        current = [version[0] + 1, *version[1:]]
        monkeypatch.setattr(evidence, "stat_version", lambda _: current)
        monkeypatch.setattr(moneyflow_daily, "stat_version", lambda _: current)

        def coverage():
            return moneyflow_daily.audit_moneyflow_coverage(
                db, instance, lake, PARTITION, "moneyflow_dc", {"600000.SH", "920080.BJ"}
            )

        proof = coverage()
        assert proof and proof["status"] == "complete"
        assert (proof["expected_count"], proof["actual_count"], proof["extra_count"]) == (1, 1, 0)
        assert evidence.verified_stock_daily(instance, lake, PARTITION) == (path, current, version)
        assert proof["inputs"]["silver_stock_daily"] == json.dumps(version, separators=(",", ":"))
        asset = "raw_tushare_moneyflow_dc"
        check = registry.LATE_STOCK_DAILY_COVERAGE_CHECKS[asset]
        _materialize(
            instance, key=asset, checks=[(check, True)],
            published={"goldenshare/audit_file_version": [1, 2, 3, 4, 5]},
        )
        request = late_stock_daily_coverage_request(
            SimpleNamespace(instance=instance), datetime.now(SHANGHAI), lake, PARTITION, asset
        )
        assert request.asset_selection == []
        assert request.asset_check_keys == [dg.AssetCheckKey(dg.AssetKey(asset), check)]
        with monkeypatch.context() as changed:
            versions = iter([current, [*current[:-1], current[-1] + 1]])
            changed.setattr(evidence, "stat_version", lambda _: next(versions))
            assert coverage() is None
        for field in range(1, 5):
            current[field] += 1
            assert coverage() is None
            current[field] -= 1
        for override in ({"sha256": "0" * 64}, {"status": "promoting"}, {"target": "other"},
                         {"candidate_identity": [0] * 5}):
            receipt.write_text(json.dumps({**original, **override}))
            assert coverage() is None
        receipt.unlink()
        assert coverage() is None
        current[0] = version[0]
        assert coverage()["status"] == "complete"
        _materialize(instance, key="silver_stock_daily", checks=[(name, False) for name in SILVER_STOCK_DAILY_CHECKS],
                     published={"goldenshare/audit_file_version": version})
        assert coverage() is None


def test_moneyflow_coverage_uses_the_check_for_the_published_file_version(tmp_path):
    key = "raw_tushare_moneyflow"
    target = _targets()[key]
    file_version = [5, 6, 7, 8, 9]
    proof = {
        "status": "gap",
        "expected_count": 101,
        "actual_count": 100,
        "missing_count": 1,
        "extra_count": 0,
        "samples": [{"ts_code": "920002.BJ", "change": "missing"}],
        "file_version": file_version,
        "inputs": {"silver_stock_lifecycle": "[1,2,3,4,5]"},
        "rule_version": "moneyflow_expected_codes_v1",
    }
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:

        def row_for(version):
            _materialize(
                instance,
                digest=DIGEST,
                key=key,
                checks=[(target.check_names[0], True)],
                check_metadata={
                    "goldenshare/audit_coverage": dg.MetadataValue.json(proof)
                },
                published={
                    "goldenshare/audit_file_version": dg.MetadataValue.json(version)
                },
            )
            now = datetime.now(SHANGHAI)
            evidence = load_evidence(instance, (target,), DAY, now)
            return make_summary(DAY, now, (target,), evidence)["rows"][0]

        row = row_for(file_version)
        assert row["update"]["status"] == "updated"
        assert row["completeness"]["status"] == "gap"
        assert row["completeness"]["samples"] == [
            {"ts_code": "920002.BJ", "change": "missing"}
        ]
        assert row_for([5, 60, 7, 8, 9])["completeness"]["status"] == "pending"


@pytest.mark.parametrize("raw_namechange_state", [
    "ready", "missing", "unchecked", "failed", "different_version", "remounted", "wrong_pointer"
])
def test_namechange_snapshot_reuses_update_only_raw(
    tmp_path, raw_namechange_state,
):
    raw_basic = "raw_tushare_stock_basic"
    basic = "silver_stock_basic"
    lifecycle = "silver_stock_lifecycle"
    raw_names = "raw_tushare_namechange"
    names = "silver_namechange"
    identity = "silver_stock_identity_map"
    targets = _targets()
    assets = (raw_basic, basic, lifecycle, raw_names, names, identity)
    versions = {key: [1, number, 100, 200, 200] for number, key in enumerate(assets, 1)}
    previous_day = date(2026, 11, 19)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        def publish(key, *, day=DAY, checks=None, version=None, inputs=None, tags=None):
            file_version = versions[key] if version is None else version
            coverage = {
                "status": "complete",
                "file_version": file_version,
                "inputs": inputs,
                "expected_count": 3,
                "actual_count": 3,
                "missing_count": 0,
                "extra_count": 0,
                "samples": [],
                "rule_version": "stock_snapshot_projection_v1",
            }
            return _materialize(
                instance,
                key=key,
                partition=None,
                tags=tags,
                checks=[(name, True) for name in targets[key].check_names] if checks is None else checks,
                published={
                    "goldenshare/trade_date": day.isoformat(),
                    "goldenshare/audit_file_version": file_version,
                    "goldenshare/params": {"list_status": "L,D,P,G"},
                    "dagster/row_count": 3,
                },
                check_metadata={"goldenshare/audit_coverage": coverage} if inputs is not None else None,
            )

        publish(raw_basic, day=previous_day)
        publish(raw_basic)
        upstream = {raw_basic: json.dumps(versions[raw_basic], separators=(",", ":"))}
        publish(basic, inputs=upstream)
        publish(lifecycle, inputs=upstream)
        checks = [(name, True) for name in targets[raw_names].check_names]
        if raw_namechange_state == "unchecked":
            checks.pop()
        elif raw_namechange_state == "failed":
            checks[-1] = (checks[-1][0], False)
        if raw_namechange_state != "missing":
            publish(
                raw_names, checks=checks,
                version=[1, 99, 100, 200, 200] if raw_namechange_state == "different_version" else None,
            )
        publish(names, inputs={
            key: json.dumps(versions[key], separators=(",", ":")) for key in (raw_names, basic)
        })
        pointers = {}
        observed_inputs = {key: versions[key] for key in (names, lifecycle)}
        if raw_namechange_state in ("remounted", "wrong_pointer"):
            for key in (names, lifecycle):
                record = instance.fetch_materializations(dg.AssetKey(key), limit=1).records[0]
                pointers[f"dagster/input_event_pointer/{key}"] = str(record.storage_id)
                observed_inputs[key] = [2, *versions[key][1:]]
            if raw_namechange_state == "wrong_pointer":
                pointers[f"dagster/input_event_pointer/{names}"] = pointers[f"dagster/input_event_pointer/{lifecycle}"]
        publish(identity, tags=pointers, inputs={
            **{key: json.dumps(value, separators=(",", ":")) for key, value in observed_inputs.items()},
            "股票身份映射规则": "stock_identity_mappings.cn_a.v1",
        })
        selected = tuple(targets[key] for key in assets)
        observed = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, selected, DAY, observed)
        previous = load_evidence(
            instance, (_targets(previous_day)[raw_basic],), previous_day, observed
        )[raw_basic]
        report = make_summary(
            DAY, observed, selected, evidence,
            previous_stock_basic=previous, stock_basic_runs_succeeded=True,
        )

    rows = {row["scope"]["asset_key"]: row for row in report["rows"]}
    assert rows[raw_names]["completeness"]["status"] == "not_applicable"
    assert rows[basic]["completeness"]["status"] == "complete"
    assert rows[lifecycle]["completeness"]["status"] == "complete"
    expected = "complete" if raw_namechange_state in ("ready", "remounted", "wrong_pointer") else "pending"
    assert rows[names]["completeness"]["status"] == expected
    assert rows[identity]["completeness"]["status"] == ("pending" if raw_namechange_state == "wrong_pointer" else expected)


def test_stock_basic_tolerance_uses_previous_trading_day_not_previous_run(tmp_path, monkeypatch):
    key = "raw_tushare_stock_basic"
    prior_day = date(2026, 11, 19)
    target = _targets()[key]
    monkeypatch.setattr(jobs, "read_calendar", lambda root, day: CALENDAR)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:

        def publish(day, count, scope="L,D,P,G", checks_pass=True):
            return _materialize(
                instance,
                key=key,
                partition=None,
                checks=[(name, checks_pass) for name in target.check_names],
                published={
                    "goldenshare/trade_date": day.isoformat(),
                    "goldenshare/params": {"list_status": scope},
                    "dagster/row_count": count,
                },
                fail_run=not checks_pass,
            )

        prior = publish(prior_day, 6000)
        for count, scope, checks_pass, status in (
            (6020, "L,D,P,G", True, "complete"),
            (6021, "L,D,P,G", True, "pending"),
            (5979, "L,D,P,G", True, "pending"),
            (6000, "L", True, "pending"),
            (6000, "L,D,P,G", False, "pending"),
        ):
            delivery = publish(DAY, count, scope, checks_pass)
            assert delivery.success is checks_pass
            result = jobs.daily_data_audit_summary_job.execute_in_process(
                instance=instance,
                run_config={"ops": {"generate_data_audit_summary": {"config": {"business_date": PARTITION}}}},
            )
            assert result.success
            row = next(row for row in read_summary(instance, DAY)["rows"] if row["scope"]["asset_key"] == key)
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == status
            assert row["version"]["target_version"] is None
            if status == "complete":
                assert any(proof["run_id"] == prior.run_id for proof in row["completeness"]["evidence"])


@pytest.mark.parametrize(
    ("key", "partition", "metadata", "expected_update"),
    [
        ("gold_major_index_quantitative_structure", PARTITION, {"goldenshare/event_count": 0}, "updated"),
        ("silver_dc_member", PARTITION, {}, "updated"),
        ("silver_dc_industry_hierarchy", None, {"goldenshare/code_reference_trade_date": "2026-07-31"}, "not_required"),
        ("gold_major_index_mins_5m", PARTITION, {"goldenshare/expected_code_count": 10}, "updated"),
        ("gold_major_index_mins_technical_state_5m", PARTITION, {}, "updated"),
        ("raw_index_daily", PARTITION, {"goldenshare/expected_code_set_hash": "a" * 32}, "updated"),
    ],
)
def test_daily_summary_reuses_checks_on_the_exact_publication(
    tmp_path, key, partition, metadata, expected_update,
):
    audit_day = DAY if partition is not None else datetime.now(SHANGHAI).date()
    target = _targets(audit_day)[key]
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        original = _materialize(
            instance, key=key, partition=partition, published=metadata,
            checks=[(name, True) for name in target.check_names],
        )

        def latest_row():
            now = datetime.now(SHANGHAI)
            evidence = load_evidence(instance, (target,), audit_day, now)
            return make_summary(audit_day, now, (target,), evidence)["rows"][0]

        row = latest_row()
        assert row["update"]["status"] == expected_update
        assert row["completeness"]["status"] == "complete"
        assert row["version"]["target_version"] is None
        assert {proof["run_id"] for proof in row["completeness"]["evidence"]} == {original.run_id}

        _materialize(instance, key=key, partition=partition, published=metadata)
        assert latest_row()["completeness"]["status"] == "pending"


def test_daily_summary_keeps_raw_index_coverage_with_missing_scope_or_failed_check_pending(tmp_path):
    key = "raw_index_daily"
    target = _targets()[key]
    coverage = "raw_index_daily_code_coverage_check"
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        for metadata, checks in (
            ({}, [(name, True) for name in target.check_names]),
            ({"goldenshare/expected_code_set_hash": "a" * 32}, [(name, name != coverage) for name in target.check_names]),
        ):
            _materialize(instance, key=key, published=metadata, checks=checks)
            now = datetime.now(SHANGHAI)
            evidence = load_evidence(instance, (target,), DAY, now)
            row = make_summary(DAY, now, (target,), evidence)["rows"][0]
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "pending"


@pytest.mark.parametrize("remounted", [False, True])
def test_minute_qfq_follows_actual_silver_input_without_reading_annual_files(tmp_path, remounted):
    targets = _targets()
    daily = "silver_stock_daily"
    raw_one, raw_five = "raw_stk_mins_1m", "raw_stk_mins_5m"
    silver, gold = "silver_stk_mins_5m", "gold_stk_mins_qfq_15m"
    versions = {
        key: [1, 2, index, 4, 5]
        for index, key in enumerate((daily, raw_one, raw_five, silver), 1)
    }
    selected = tuple(targets[key] for key in (*versions, gold))
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        _materialize(
            instance,
            digest=None,
            key=daily,
            published={"goldenshare/audit_file_version": versions[daily]},
            checks=[(name, True) for name in SILVER_STOCK_DAILY_CHECKS],
        )
        daily_record = instance.fetch_materializations(dg.AssetKey(daily), limit=1).records[0]
        pointer = {f"dagster/input_event_pointer/{daily}": str(daily_record.storage_id)}
        observed_daily = "[2,2,1,4,5]" if remounted else "[1,2,1,4,5]"
        for key, roots in ((raw_one, 482), (raw_five, 98), (silver, 98)):
            comparison = {
                "status": "complete",
                "file_version": versions[key],
                "expected_count": roots,
                "actual_count": roots,
                "missing_count": 0,
                "extra_count": 0,
                "samples": [],
                "inputs": {daily: observed_daily}
                if key == silver
                else {"本次股票分钟线取数名单": DIGEST},
                "rule_version": "stock_minute_regular_coverage_v1",
            }
            published = {"goldenshare/audit_file_version": versions[key]}
            if key == silver:
                published["goldenshare/audit_input_versions"] = {
                    daily: observed_daily,
                    raw_one: "[1,2,2,4,5]",
                    raw_five: "[1,2,3,4,5]",
                }
            _materialize(
                instance,
                digest=None,
                key=key,
                published=published,
                tags=pointer if key == silver else None,
                checks=[(name, True) for name in targets[key].check_names],
                check_metadata={"goldenshare/audit_coverage": comparison},
            )
        _materialize(
            instance,
            digest=None,
            key=gold,
            published={
                "goldenshare/output_file_count": 2,
                "goldenshare/replacement_row_count": 34,
                "goldenshare/audit_source_file_version": versions[silver],
                "goldenshare/audit_delivery_version": DIGEST,
            },
        )

        def audit():
            observed = datetime.now(SHANGHAI)
            delivery = load_evidence(instance, selected, DAY, observed)
            rows = make_summary(
                DAY,
                observed,
                selected,
                delivery,
                qfq_successful_deliveries={gold},
            )["rows"]
            return {row["scope"]["asset_key"]: row for row in rows}

        complete = audit()
        assert complete[silver]["completeness"]["status"] == "complete"
        assert complete[gold]["completeness"]["status"] == "complete"
        assert complete[gold]["completeness"]["actual_count"] == 34
        assert complete[gold]["version"]["inputs"][0]["asset_key"] == silver
        _materialize(instance, digest=None, key=raw_one)
        changed = audit()
        assert changed[silver]["completeness"]["status"] == "pending"
        assert changed[gold]["completeness"]["status"] == "pending"
        assert changed[gold]["update"]["status"] == "updated"


def test_silver_minutes_reports_missing_bars_without_blocking_original_reference_check(
    tmp_path,
):
    daily = silver_stock_daily_path(tmp_path, PARTITION)
    minute = silver_stk_mins_path(tmp_path, 60, PARTITION)
    daily.parent.mkdir(parents=True)
    minute.parent.mkdir(parents=True)
    with duckdb.connect() as db:
        db.execute(
            "COPY (SELECT '600000.SH' AS ts_code, DATE '2026-11-20' AS trade_date) TO ?",
            [str(daily)],
        )
        db.execute(
            "COPY (SELECT '600000.SH' AS ts_code, TIMESTAMP '2026-11-20 09:30:00' "
            "+ offset_hours * INTERVAL '1 HOUR' AS trade_time FROM range(4) t(offset_hours)) TO ?",
            [str(minute)],
        )
    result = _silver_codes_exist_in_stock_daily(
        context=SimpleNamespace(partition_key=PARTITION),
        lake_root=LakeRootResource(root_path=str(tmp_path)),
        duckdb=DuckDBResource(),
        freq=60,
        include_coverage=True,
    )
    assert result.passed
    proof = result.metadata["goldenshare/audit_coverage"].value
    assert proof["status"] == "gap"
    assert (proof["expected_count"], proof["actual_count"]) == (5, 4)


def test_late_daily_input_refreshes_only_the_existing_nineturn_check(tmp_path):
    asset = "raw_tushare_stk_nineturn"
    check_name = "raw_tushare_stk_nineturn_content_integrity_check"
    daily = "silver_stock_daily"
    root = tmp_path / "lake"
    path = silver_stock_daily_path(root, PARTITION)
    path.parent.mkdir(parents=True)
    path.touch()
    target_version = [2, 3, 4, 5, 6]
    with (
        dg.DagsterInstance.local_temp(
            str(tmp_path), overrides={"telemetry": {"enabled": False}}
        ) as instance,
        dg.build_sensor_context(instance=instance) as context,
    ):
        producer = _materialize(
            instance,
            digest=None,
            key=asset,
            published={"goldenshare/audit_file_version": target_version},
            checks=[(check_name, True)],
        )
        assert (
            late_stock_daily_coverage_request(
                context,
                datetime.now(SHANGHAI),
                root,
                PARTITION,
                asset,
            )
            is None
        )
        daily_version = stat_version(path)
        _materialize(
            instance,
            digest=None,
            key=daily,
            published={"goldenshare/audit_file_version": daily_version},
            checks=[(name, True) for name in SILVER_STOCK_DAILY_CHECKS],
        )
        request = late_stock_daily_coverage_request(
            context,
            datetime.now(SHANGHAI),
            root,
            PARTITION,
            asset,
        )
        assert request.partition_key == PARTITION
        assert request.asset_selection == []
        assert request.asset_check_keys == [
            dg.AssetCheckKey(dg.AssetKey(asset), check_name)
        ]
        assert request.tags["audit/target_file_version"] == "[2,3,4,5,6]"

        partitions = dg.StaticPartitionsDefinition([PARTITION])
        asset_spec = dg.AssetSpec(asset, partitions_def=partitions)

        @dg.asset_check(
            asset=asset_spec.key, name=check_name, partitions_def=partitions
        )
        def check_only():
            return dg.AssetCheckResult(
                passed=True,
                metadata={
                    "goldenshare/audit_coverage": {
                        "inputs": {
                            daily: "[" + ",".join(map(str, daily_version)) + "]"
                        },
                        "file_version": target_version,
                    }
                },
            )

        @dg.asset(name=asset, partitions_def=partitions)
        def raw():
            raise AssertionError(
                "the producer must not be selected for a coverage refresh"
            )

        job = dg.define_asset_job("raw_update", selection=dg.AssetSelection.assets(raw))
        full_job = dg.Definitions(
            assets=[raw], asset_checks=[check_only], jobs=[job]
        ).resolve_job_def("raw_update")
        request = request.with_resolved_tags_and_config(
            target_definition=full_job,
            dynamic_partitions_store=instance,
            dynamic_partitions_requests=[],
        )
        run = full_job.get_subset(
            asset_selection=set(request.asset_selection),
            asset_check_selection=set(request.asset_check_keys),
        ).execute_in_process(instance=instance, tags=request.tags)
        assert run.success
        assert run.get_asset_materialization_events() == []
        evidence = load_evidence(
            instance, (_targets()[asset],), DAY, datetime.now(SHANGHAI)
        )[asset]
        assert evidence.materialization.run_id == producer.run_id
        assert evidence.checks[check_name].run_id == run.run_id
        assert (
            late_stock_daily_coverage_request(
                context,
                datetime.now(SHANGHAI),
                root,
                PARTITION,
                asset,
            )
            is None
        )


def test_native_summary_and_exact_version_consumption(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "read_calendar", lambda root, day: CALENDAR)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        check = "raw_tushare_dc_member_core_check"
        delivery = _materialize(instance, digest=DIGEST, checks=[(check, True)])
        _materialize(instance, key="silver_dc_member", checks=[("silver_dc_member_core_check", True)])
        config = {
            "ops": {
                "generate_data_audit_summary": {"config": {"business_date": PARTITION}}
            }
        }
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=config
        )
        assert result.success
        summary = read_summary(instance, DAY)
        assert len(summary["rows"]) == sum(summary["summary"].values()) == len(_targets())
        row = next(row for row in summary["rows"] if row["scope"]["asset_key"] == RAW)
        assert row["update"]["status"] == "updated"
        assert row["completeness"]["status"] == "complete"
        assert row["completeness"]["evidence"][-1]["run_id"] == delivery.run_id
        assert (
            get_completeness(instance, row["scope"], row["version"])
            == row["completeness"]
        )
        silver = next(row for row in summary["rows"] if row["scope"]["asset_key"] == "silver_dc_member")
        assert silver["completeness"]["status"] == "complete"
        assert silver["version"]["target_version"] is None
        assert get_completeness(instance, silver["scope"], silver["version"]) is None
        assert (
            get_completeness(
                instance, row["scope"], {**row["version"], "target_version": "b" * 64}
            )
            is None
        )
        assert (
            get_completeness(
                instance, {**row["scope"], "frequency": "月线"}, row["version"]
            )
            is None
        )
        assert (
            get_completeness(
                instance,
                row["scope"],
                {**row["version"], "inputs": [{"target_version": "b" * 64}]},
            )
            is None
        )
        assert (
            get_completeness(
                instance, row["scope"], {**row["version"], "rule_version": "other"}
            )
            is None
        )

        _materialize(instance, digest="b" * 64)
        refresh = dg.RunConfig(
            ops={
                "generate_data_audit_summary": jobs.SummaryConfig(
                    business_date=PARTITION, changed_asset_keys=[RAW]
                )
            }
        )
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=refresh
        )
        assert result.success
        new = read_summary(instance, DAY)
        previous = {row["scope"]["asset_key"]: row for row in summary["rows"]}
        current = {row["scope"]["asset_key"]: row for row in new["rows"]}
        assert current[RAW]["completeness"]["status"] == "pending"
        assert current[RAW]["version"]["target_version"] == "b" * 64
        assert current[RAW]["update"]["status"] == "updated"
        assert current["silver_dc_member"] == previous["silver_dc_member"]
        assert get_completeness(instance, row["scope"], row["version"]) is None


def test_native_evidence_retains_failed_check_and_does_not_infer_gap(tmp_path):
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        _materialize(
            instance,
            digest=DIGEST,
            checks=[("raw_tushare_dc_member_core_check", False)],
        )
        now = datetime.now(SHANGHAI)
        target = (_targets()[RAW],)
        evidence = load_evidence(instance, target, DAY, now)
        row = make_summary(DAY, now, target, evidence)["rows"][0]
        assert row["update"]["status"] == "updated"
        assert row["completeness"]["status"] == "pending"
        assert row["completeness"]["evidence"][-1]["passed"] is False


def test_midnight_schedule_only_submits_a_trading_day(tmp_path, monkeypatch):
    path = silver_trade_calendar_path(tmp_path)
    path.parent.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute(
            """COPY (
                SELECT * FROM (VALUES
                    ('SSE', DATE '2026-10-01', false),
                    ('SSE', DATE '2026-12-04', true),
                    ('SSE', DATE '2026-12-05', false),
                    ('SSE', DATE '2026-12-06', false),
                    ('SSE', DATE '2026-12-07', true)
                ) AS calendar(exchange, trade_date, is_open)
            ) TO ? (FORMAT PARQUET)""",
            [str(path)],
        )
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))
    monkeypatch.setattr(registry, "connect_configured_duckdb", duckdb.connect)
    assert jobs.daily_data_audit_summary_schedule.cron_schedule == "0 0 * * *"
    assert jobs.daily_data_audit_summary_schedule.execution_timezone == "Asia/Shanghai"

    def evaluate(year, month, day):
        return jobs.daily_data_audit_summary_schedule.evaluate_tick(
            dg.build_schedule_context(
                scheduled_execution_time=datetime(year, month, day, tzinfo=SHANGHAI),
            )
        )

    for tick_day, business_date in [(5, "2026-12-04"), (8, "2026-12-07")]:
        [request] = evaluate(2026, 12, tick_day).run_requests
        assert request.tags["audit/business_date"] == business_date
    for month, tick_day, business_date in [
        (10, 2, "2026-10-01"),
        (12, 6, "2026-12-05"),
        (12, 7, "2026-12-06"),
    ]:
        evaluation = evaluate(2026, month, tick_day)
        assert not evaluation.run_requests
        assert evaluation.skip_message == f"{business_date} 休市，无需生成日报"
    evaluation = evaluate(2026, 12, 9)
    assert not evaluation.run_requests
    assert "没有 2026-12-08" in evaluation.skip_message
    path.unlink()
    evaluation = evaluate(2026, 12, 5)
    assert not evaluation.run_requests
    assert "交易日历暂不可读取" in evaluation.skip_message
    assert (
        jobs.daily_data_audit_summary_schedule.default_status
        == dg.DefaultScheduleStatus.STOPPED
    )


def test_manual_summary_does_not_publish_for_a_closed_day(tmp_path, monkeypatch):
    day = date(2026, 12, 5)
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {day: False})

    def no_evidence(*_):
        pytest.fail("休市日不应读取交付证据")

    monkeypatch.setattr(jobs, "load_evidence", no_evidence)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config=dg.RunConfig(
                ops={"generate_data_audit_summary": jobs.SummaryConfig(business_date=day.isoformat())}
            ),
            raise_on_error=False,
        )
        assert not result.success
        assert read_summary(instance, day) is None


def test_summary_refresh_sensor_uses_a_ten_minute_minimum_interval():
    assert jobs.daily_data_audit_summary_refresh_sensor.minimum_interval_seconds == 600
    assert (
        jobs.daily_data_audit_summary_refresh_sensor.default_status
        == dg.DefaultSensorStatus.STOPPED
    )


def test_historical_shared_partition_does_not_reuse_next_days_release(tmp_path):
    key = "silver_index_monthly"
    target = (_targets()[key],)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        old = _materialize(
            instance,
            digest=DIGEST,
            key=key,
            partition="2026-11",
            published={
                "goldenshare/trade_date": PARTITION,
            },
        )
        _materialize(
            instance,
            digest="b" * 64,
            key=key,
            partition="2026-11",
            published={
                "goldenshare/trade_date": "2026-11-23",
                "goldenshare/period_end": PARTITION,
            },
        )
        now = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, target, DAY, now)
        row = make_summary(DAY, now, target, evidence)["rows"][0]
        assert row["update"]["status"] == "updated"
        assert row["scope"]["as_of_date"] == PARTITION
        assert row["completeness"]["evidence"][0]["run_id"] == old.run_id


def test_index_period_missing_daily_publication_uses_midnight_deadline(tmp_path):
    target = (_targets()["silver_index_monthly"],)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        for hour, minute, status in ((23, 59, "not_due"), (0, 0, "overdue")):
            day = 20 if hour else 21
            observed = datetime(2026, 11, day, hour, minute, tzinfo=SHANGHAI)
            evidence = load_evidence(instance, target, DAY, observed)
            row = make_summary(DAY, observed, target, evidence)["rows"][0]
            assert row["update"]["status"] == status
            assert row["completeness"]["status"] == "pending"

        unavailable = make_summary(DAY, observed, target, {})["rows"][0]
        assert unavailable["update"]["status"] == "unknown"
        assert row["completeness"]["status"] == "pending"


def test_cutoff_and_no_evidence_do_not_share_update_status():
    target = (_targets()[RAW],)
    from orchestrator.defs.daily_data_audit.evidence import DeliveryEvidence

    before = datetime(2026, 11, 20, 23, 59, tzinfo=SHANGHAI)
    after = datetime(2026, 11, 21, 0, 0, tzinfo=SHANGHAI)
    no_delivery = {RAW: DeliveryEvidence()}
    assert (
        make_summary(DAY, before, target, no_delivery)["rows"][0]["update"]["status"]
        == "not_due"
    )
    assert (
        make_summary(DAY, after, target, no_delivery)["rows"][0]["update"]["status"]
        == "overdue"
    )
    assert (
        make_summary(DAY, after, target, {})["rows"][0]["update"]["status"] == "unknown"
    )


def test_new_daily_assets_reuse_only_same_partition_and_publication_checks(tmp_path):
    day = date(2026, 12, 1)
    partition = day.isoformat()
    targets = tuple(
        target for target in targets_for_day(day, {day: True})
        if target.asset_key in registry.NEW_DAILY_STARTS
    )
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        publications = {}
        for target in targets:
            assert target.partition == partition
            assert len(target.check_names) == 2
            publications[target.asset_key] = _materialize(
                instance, key=target.asset_key, partition=partition, digest=DIGEST,
                checks=[(name, True) for name in target.check_names],
            ).run_id

        def rows():
            now = datetime.now(SHANGHAI)
            evidence = load_evidence(instance, targets, day, now)
            return {
                row["scope"]["asset_key"]: row
                for row in make_summary(day, now, targets, evidence)["rows"]
            }

        accepted = rows()
        for key, row in accepted.items():
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "complete"
            assert [ref["run_id"] for ref in row["completeness"]["evidence"]] == [publications[key]] * 3

        shenzhen = "raw_tushare_sz_daily_info"
        schema, coverage = next(target.check_names for target in targets if target.asset_key == shenzhen)
        latest = _materialize(
            instance, key=shenzhen, partition=partition, digest="b" * 64, checks=[(schema, True)],
        )
        _materialize(
            instance, key=shenzhen, partition="2026-11-30", digest="b" * 64,
            checks=[(schema, True), (coverage, True)],
        )
        index_key = "raw_tushare_index_daily_basic"
        index_checks = next(target.check_names for target in targets if target.asset_key == index_key)
        _materialize(
            instance, key=index_key, partition=partition, digest="c" * 64,
            checks=[(name, True) for name in index_checks],
            check_metadata={"goldenshare/confirmed_missing_codes": ["000688.SH"]},
        )
        updated = rows()
        assert updated[shenzhen]["update"]["status"] == "updated"
        proof = updated[shenzhen]["completeness"]
        assert proof["status"] == "pending"
        assert [ref["run_id"] for ref in proof["evidence"]] == [latest.run_id] * 2
        assert updated[index_key]["completeness"]["status"] == "gap"
        assert updated[index_key]["completeness"]["missing_count"] == 1
        assert updated[index_key]["completeness"]["samples"] == ["000688.SH"]


def test_shenzhen_retains_approved_historical_gap_until_delivery(tmp_path):
    day = date(2024, 7, 18)
    key = "raw_tushare_sz_daily_info"
    targets = tuple(target for target in targets_for_day(day, {day: True}) if target.asset_key == key)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        def row():
            now = datetime.now(SHANGHAI)
            evidence = load_evidence(instance, targets, day, now)
            return make_summary(day, now, targets, evidence)["rows"][0]

        assert row()["completeness"]["status"] == "gap"
        _materialize(
            instance, key=key, partition=day.isoformat(), digest=DIGEST,
            checks=[(name, True) for name in targets[0].check_names],
        )
        repaired = row()
        assert repaired["update"]["status"] == "updated"
        assert repaired["completeness"]["status"] == "complete"


def test_shenzhen_market_daily_audit_starts_on_december_2(tmp_path):
    # The dataset LLD records 2026-12-02 as the approved first automated business day.
    key = "raw_tushare_sz_daily_info"
    start = date(2026, 12, 2)
    prior = date(2026, 12, 1)
    deadline = datetime(2026, 12, 3, tzinfo=SHANGHAI)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        def report_row(day, observed_at, *, evidence_read=True):
            target = tuple(t for t in targets_for_day(day, {prior: True, start: True}) if t.asset_key == key)
            evidence = load_evidence(instance, target, day, observed_at) if evidence_read else {}
            return make_summary(day, observed_at, target, evidence)["rows"][0]

        assert report_row(prior, deadline)["update"]["status"] == "not_required"
        assert report_row(start, deadline - timedelta(seconds=1))["update"]["status"] == "not_due"
        overdue = report_row(start, deadline)["update"]
        assert overdue["status"] == "overdue"
        assert overdue["deadline_at"] == "2026-12-03T00:00:00+08:00"
        assert report_row(start, deadline, evidence_read=False)["update"]["status"] == "unknown"

        checks = _targets(start)[key].check_names
        _materialize(
            instance, key=key, partition=start.isoformat(), digest=DIGEST,
            checks=[(name, True) for name in checks],
        )
        delivered = report_row(start, datetime.now(SHANGHAI))
        assert delivered["update"]["status"] == "updated"
        assert delivered["completeness"]["status"] == "complete"


def test_szse_manual_statistics_are_not_due_in_daily_audit(tmp_path):
    # This asset has a manual repair date set and no daily job. 12/11 was falsely overdue.
    key = "raw_szse_security_category_statistics"
    day = date(2026, 12, 11)
    observed_at = datetime(2026, 12, 12, 12, 17, tzinfo=SHANGHAI)
    targets = tuple(t for t in targets_for_day(day, {day: True}) if t.asset_key == key)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        evidence = load_evidence(instance, targets, day, observed_at)
        row, = make_summary(day, observed_at, targets, evidence)["rows"]
    assert row["scope"]["partition_key"] == "2026-12-11"
    assert row["scope"]["frequency"] == "按需补录"
    assert row["update"]["status"] == "not_required"
    assert row["update"]["deadline_at"] is None
    assert row["completeness"]["status"] == "not_applicable"
    assert row["completeness"]["reason"]["message"] == "仅按需补录"


def test_etf_share_and_margin_refresh_the_original_day_without_new_events(tmp_path, monkeypatch):
    day = date(2026, 12, 4)
    calendar = {day + timedelta(days=i): i in (0, 3) for i in range(4)}
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: calendar)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))
    targets = tuple(
        target for target in targets_for_day(day, calendar)
        if target.asset_key in jobs.MORNING_AUDIT_ASSETS
    )

    class AuditClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock

    monkeypatch.setattr(jobs, "datetime", AuditClock)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        def report_at(now):
            return make_summary(day, now, targets, load_evidence(instance, targets, day, now))

        clock = datetime(2026, 12, 5, 23, 59, tzinfo=SHANGHAI)
        report = report_at(clock)
        queried = []

        def read_report(_instance, requested_day):
            queried.append(requested_day)
            return report if requested_day == day else None

        monkeypatch.setattr(jobs, "read_summary", read_report)
        repo = _summary_repo()
        context = dg.build_sensor_context(instance=instance, repository_def=repo)

        def tick(now):
            nonlocal clock
            clock = now
            queried.clear()
            return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context).run_requests

        def states(result):
            return {row["scope"]["asset_key"]: row["update"]["status"] for row in result["rows"]}

        def keys(request):
            config = request.run_config["ops"]["generate_data_audit_summary"]["config"]
            assert config["business_date"] == day.isoformat()
            return config["changed_asset_keys"]

        etf = registry.ETF_SHARE_SIZE
        margins = sorted(registry.MARGIN_DAILY_ASSETS)
        sunday_cutoff = datetime(2026, 12, 6, 0, 0, tzinfo=SHANGHAI)
        margin_cutoff = datetime(2026, 12, 7, 9, 30, tzinfo=SHANGHAI)
        assert set(states(report).values()) == {"not_due"}
        assert not tick(clock)
        [etf_refresh] = tick(sunday_cutoff)
        assert keys(etf_refresh) == [etf]
        assert queried == [day]
        assert tick(sunday_cutoff + timedelta(minutes=10))[0].run_key == etf_refresh.run_key
        report = report_at(sunday_cutoff)
        assert states(report) == {etf: "overdue", **dict.fromkeys(margins, "not_due")}
        assert not tick(sunday_cutoff + timedelta(minutes=10))
        late_delivery = sunday_cutoff + timedelta(minutes=12)
        etf_target = next(target for target in targets if target.asset_key == etf)
        with freeze_time(late_delivery):
            delivered = _materialize(
                instance, key=etf, partition=day.isoformat(), digest=DIGEST,
                checks=[(name, True) for name in etf_target.check_names],
            )
        [late_refresh] = tick(late_delivery + timedelta(minutes=8))
        assert keys(late_refresh) == [etf]
        assert late_refresh.run_key != etf_refresh.run_key
        assert tick(late_delivery + timedelta(minutes=18))[0].run_key == late_refresh.run_key
        report = report_at(clock)
        etf_row = next(row for row in report["rows"] if row["scope"]["asset_key"] == etf)
        assert etf_row["update"]["published_at"] == late_delivery.isoformat()
        assert etf_row["completeness"]["status"] == "complete"
        assert etf_row["completeness"]["evidence"][0]["run_id"] == delivered.run_id
        assert states(report) == {etf: "updated", **dict.fromkeys(margins, "not_due")}
        assert not tick(margin_cutoff - timedelta(minutes=1))
        [margin_refresh] = tick(margin_cutoff)
        assert keys(margin_refresh) == margins
        assert queried == [day]
        assert states(report_at(margin_cutoff)) == {etf: "updated", **dict.fromkeys(margins, "overdue")}


@pytest.mark.parametrize("days_after_trade", [1, 2], ids=["next-day", "after-closed-day"])
def test_refresh_sensor_picks_up_new_evidence_for_an_existing_day(
    tmp_path, monkeypatch, days_after_trade
):
    now = datetime.now(SHANGHAI)
    day = now.date() - timedelta(days=days_after_trade)
    formatted = day.isoformat()
    calendar = {now.date() - timedelta(days=i): i == days_after_trade for i in range(1, days_after_trade + 1)}
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: calendar)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        config = dg.RunConfig(
            ops={
                "generate_data_audit_summary": jobs.SummaryConfig(
                    business_date=formatted
                )
            }
        )
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=config
        ).success
        _materialize(instance, digest=DIGEST, partition=formatted)

        @dg.asset(name=RAW)
        def member():
            pass

        @dg.asset(name="silver_dc_member", deps=[member])
        def silver():
            pass

        repository = _summary_repo(assets=[member, silver])
        context = dg.build_sensor_context(instance=instance, repository_def=repository)
        evaluation = jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context)
        request = evaluation.run_requests[0]
        assert request.tags["audit/business_date"] == formatted
        selected = request.run_config["ops"]["generate_data_audit_summary"]["config"][
            "changed_asset_keys"
        ]
        assert selected == [RAW, "silver_dc_member"]
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=request.run_config
        ).success
        assert not jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(
            context
        ).run_requests


def test_index_audit_starts_on_the_approved_business_date_and_month():
    daily = "raw_tushare_index_daily_basic"
    previous, first = date(2026, 12, 1), date(2026, 12, 2)
    calendar = {previous: True, first: True}
    previous_targets = {target.asset_key: target for target in targets_for_day(previous, calendar)}
    first_targets = {target.asset_key: target for target in targets_for_day(first, calendar)}
    assert previous_targets[daily].requires_update is False
    assert first_targets[daily].requires_update is True
    assert first_targets[daily].deadline_at == datetime(2026, 12, 3, tzinfo=SHANGHAI)

    month_ends = (date(2026, 11, 30), date(2026, 12, 31))
    previous_month, first_month = (
        next(target for target in targets_for_day(day, {}) if target.asset_key == INDEX_WEIGHT_ASSET)
        for day in month_ends
    )
    assert previous_month.requires_update is False
    assert first_month.requires_update is True
    assert first_month.deadline_at == datetime(2027, 1, 7, tzinfo=SHANGHAI)


def test_index_weight_requires_each_month_partition_and_its_own_checks(tmp_path, monkeypatch):
    day = date(2026, 11, 30)
    codes = {"000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH",
             "000852.SH", "000016.SH", "000688.SH", "899050.BJ", "000510.SH"}
    partitions = sorted(f"{code}__2026-11" for code in codes)
    assert set(registry.index_weight_audit_partitions(day)) == set(partitions)
    [target] = [target for target in targets_for_day(day, {}) if target.asset_key == INDEX_WEIGHT_ASSET]
    assert target.requires_update is False
    checks = [(name, True) for name in target.check_names]
    now = datetime(2026, 12, 2, 12, tzinfo=SHANGHAI)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        def deliver(partition, evaluations=checks, digest=DIGEST):
            with freeze_time(now - timedelta(minutes=1)):
                return _materialize(instance, key=INDEX_WEIGHT_ASSET, partition=partition, digest=digest, checks=evaluations)

        def read(at=now):
            [target] = [item for item in targets_for_day(day, {}) if item.asset_key == INDEX_WEIGHT_ASSET]
            targets = tuple(replace(target, partition=partition) for partition in partitions)
            evidence = load_partition_evidence(instance, targets, day, at)
            return make_summary(day, at, (target,), {}, index_weight_evidence=evidence)["rows"][0]

        checked = {part: deliver(part).run_id for part in partitions[:-1]}
        adjacent = deliver(partitions[-1].replace("2026-11", "2026-12"))
        replaced = deliver(partitions[0], (), "b" * 64)
        limited = read()
        assert limited["update"]["status"] == "not_required"
        assert limited["completeness"]["actual_count"] == 9
        assert limited["completeness"]["missing_count"] == 1
        parts = {part["name"]: part for part in limited["completeness"]["components"]}
        assert parts[partitions[-1]]["reason"]["message"] == "尚未交付"
        assert parts[partitions[0]]["reason"]["message"] == "已交付，缺两项同版通过的 Check"
        refs = {ref["run_id"] for ref in limited["completeness"]["evidence"]}
        assert replaced.run_id in refs and checked[partitions[0]] not in refs and adjacent.run_id not in refs

        monkeypatch.setattr(registry, "INDEX_WEIGHT_AUDIT_START_MONTH", "2026-11")
        before = read(datetime(2026, 12, 6, 23, 59, tzinfo=SHANGHAI))
        cutoff = read(datetime(2026, 12, 7, 0, 0, tzinfo=SHANGHAI))
        assert (before["update"]["status"], before["completeness"]["status"]) == ("not_due", "pending")
        assert (cutoff["update"]["status"], cutoff["completeness"]["status"]) == ("overdue", "gap")
        deliver(partitions[-1])
        unchecked = read()
        assert (unchecked["update"]["status"], unchecked["completeness"]["status"]) == ("updated", "pending")
        deliver(partitions[0])
        complete = read()
        assert complete["completeness"]["status"] == "complete"
        assert len(complete["completeness"]["evidence"]) == 30
        assert complete["version"]["target_version"] is None
        assert sum(ref["type"] == "check" for ref in complete["completeness"]["evidence"]) == 20

    [ordinary] = [item for item in targets_for_day(date(2026, 11, 27), {}) if item.asset_key == INDEX_WEIGHT_ASSET]
    row = make_summary(date(2026, 11, 27), now, (ordinary,), {})["rows"][0]
    assert (row["update"]["status"], row["completeness"]["status"]) == ("not_required", "not_applicable")


def test_index_weight_refresh_closes_after_in_flight_run_finishes(tmp_path, monkeypatch):
    day = date(2026, 11, 30)
    effective = date(2026, 12, 7)
    calendar = {day: True, date(2026, 12, 4): True, date(2026, 12, 6): False}
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: calendar)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))
    monkeypatch.setattr(registry, "INDEX_WEIGHT_AUDIT_START_MONTH", "2026-11")
    clock = datetime(2026, 12, 1, 0, 10, tzinfo=SHANGHAI)

    class AuditClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock

    monkeypatch.setattr(jobs, "datetime", AuditClock)

    @dg.job(name=INDEX_WEIGHT_JOB)
    def isolated_weight_job():
        pass

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        repo = _summary_repo()

        def evaluate(cursor=None):
            context = dg.build_sensor_context(instance=instance, repository_def=repo, cursor=cursor)
            return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context)

        def run_summary(config):
            assert jobs.daily_data_audit_summary_job.execute_in_process(instance=instance, run_config=config).success
            return read_summary(instance, day)

        def monthly_row(report):
            return next(row for row in report["rows"] if row["scope"]["asset_key"] == INDEX_WEIGHT_ASSET)

        initial = run_summary({"ops": {"generate_data_audit_summary": {"config": {"business_date": day.isoformat()}}}})
        assert monthly_row(initial)["update"]["status"] == "not_due"
        assert not evaluate().run_requests
        partitions = registry.index_weight_audit_partitions(day)
        failed_run = instance.create_run_for_job(
            isolated_weight_job, status=dg.DagsterRunStatus.STARTED,
            tags={PARTITION_NAME_TAG: partitions[0]},
        )
        running = instance.create_run_for_job(
            isolated_weight_job, status=dg.DagsterRunStatus.STARTED,
            tags={PARTITION_NAME_TAG: partitions[1]},
        )
        clock = datetime.combine(effective, datetime.min.time(), SHANGHAI)
        cutoff = evaluate()
        [request] = cutoff.run_requests
        assert request.tags["audit/business_date"] == day.isoformat()
        assert request.run_config["ops"]["generate_data_audit_summary"]["config"]["changed_asset_keys"] == [INDEX_WEIGHT_ASSET]
        cutoff_row = monthly_row(run_summary(request.run_config))
        assert cutoff_row["update"]["status"] == "overdue"
        assert jobs._weight_waiting_partitions(cutoff_row) == set(partitions[:2])

        clock += timedelta(minutes=10)
        assert not evaluate(cutoff.cursor).run_requests
        instance.report_run_failed(failed_run)
        settled = evaluate(cutoff.cursor)
        [request] = settled.run_requests
        settled_row = monthly_row(run_summary(request.run_config))
        assert jobs._weight_waiting_partitions(settled_row) == {partitions[1]}

        clock += timedelta(minutes=10)
        instance.report_run_failed(running)
        late_delivery = clock
        with freeze_time(late_delivery):
            target = next(item for item in targets_for_day(day, {}) if item.asset_key == INDEX_WEIGHT_ASSET)
            run = _materialize(instance, key=INDEX_WEIGHT_ASSET, partition=partitions[1], digest=DIGEST,
                               checks=[(name, True) for name in target.check_names])
        clock += timedelta(minutes=10)
        late = evaluate(settled.cursor)
        [request] = late.run_requests
        changed_row = monthly_row(run_summary(request.run_config))
        assert changed_row["completeness"]["actual_count"] == 1
        assert changed_row["completeness"]["evidence"][0]["run_id"] == run.run_id
        assert not jobs._weight_waiting_partitions(changed_row)
        closed = evaluate(late.cursor)
        assert not closed.run_requests

        def read_non_month_end(_instance, requested_day):
            assert requested_day != day

        monkeypatch.setattr(jobs, "read_summary", read_non_month_end)
        assert not evaluate(closed.cursor).run_requests


def test_board_confirmation_and_late_check_refresh_only_the_selected_day(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    day = date(2026, 11, 19)
    partition = day.isoformat()
    raw = "raw_tushare_dc_index"
    silver = "silver_dc_index"
    boards = [
        {"category": "行业板块", "code": "BK0101.DC", "name": "行业样本"},
        {"category": "地域板块", "code": "BK0201.DC", "name": "地域样本"},
        {"category": "概念板块", "code": "BK0301.DC", "name": "概念样本"},
    ]
    target_version = [2, 3, 4, 5, 6]
    monkeypatch.setattr(jobs, "read_calendar", lambda _root, _day: CALENDAR)
    repo = _summary_repo(daily_data_audit_board_confirm_job)

    def audit(instance, config):
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=config,
        ).success
        return read_summary(instance, day)

    def evaluate(instance, cursor=None):
        context = dg.build_sensor_context(instance=instance, repository_def=repo, cursor=cursor)
        return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context)

    def rows(report):
        return {row["scope"]["asset_key"]: row for row in report["rows"]}

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        run = _materialize(
            instance, digest=DIGEST, key=raw, partition=partition,
            checks=[(BOARD_CHECKS[raw], True)],
            published={"goldenshare/tushare_source_fingerprint": DIGEST},
            check_metadata={"goldenshare/board_classification_codes": boards},
        )
        _materialize(
            instance, digest=DIGEST, key=silver, partition=partition,
            checks=[(BOARD_CHECKS[silver], True)],
            published={"goldenshare/board_classification_input": {"target_version": target_version}},
            check_metadata={
                "goldenshare/board_classification_codes": boards,
                "goldenshare/board_parity": {
                    "raw_run_id": run.run_id, "status": "complete", "target_version": target_version,
                },
            },
        )
        flow = _materialize(
            instance, digest=DIGEST, key=RAW_MONEYFLOW, partition=partition,
            checks=[(BOARD_CHECKS[RAW_MONEYFLOW], True)],
        )
        before = audit(instance, {"ops": {"generate_data_audit_summary": {
            "config": {"business_date": partition}
        }}})
        idle = evaluate(instance)
        assert not idle.run_requests
        confirm = daily_data_audit_board_confirm_job.execute_in_process(
            instance=instance, run_config={"ops": {"save_dc_index_standard": {"config": {
                "business_date": partition, "requested_by": "isolated-test", "use_history": True,
            }}}},
        )
        assert confirm.success
        after_confirmation = evaluate(instance, idle.cursor)
        [request] = after_confirmation.run_requests
        assert request.run_key == (
            f"daily_data_audit_summary_job:board-confirm:{partition}:{confirm.run_id}"
        )
        assert request.tags["audit/business_date"] == partition

        load_evidence_original = jobs.load_evidence

        def audit_board_only(request):
            config = request.run_config["ops"]["generate_data_audit_summary"]["config"]
            expected = set(config["changed_asset_keys"]) | {raw}
            if silver in expected:
                expected.add(MAPPING)

            def board_evidence_only(instance, targets, day, observed_at):
                assert {target.asset_key for target in targets} == expected
                return load_evidence_original(instance, targets, day, observed_at)

            with monkeypatch.context() as patch:
                patch.setattr(jobs, "load_evidence", board_evidence_only)
                return audit(instance, request.run_config)

        updated = audit_board_only(request)
        assert updated["board_standard_version"] == confirm.run_id
        assert rows(updated)[raw]["completeness"]["status"] == "complete"
        assert rows(updated)[silver]["completeness"]["status"] == "complete"
        assert rows(updated)[RAW_MONEYFLOW]["completeness"]["status"] == "pending"
        assert all(
            row["update"] == rows(before)[key]["update"]
            and row["observed_at"] == rows(before)[key]["observed_at"]
            for key, row in rows(updated).items()
        )
        assert all(row == rows(before)[key] for key, row in rows(updated).items() if key not in BOARD_CHECKS)
        next_day = date(2026, 11, 20).isoformat()
        _materialize(
            instance, digest=DIGEST, key=raw, partition=next_day, checks=[(BOARD_CHECKS[raw], True)],
            published={"goldenshare/tushare_source_fingerprint": DIGEST},
            check_metadata={"goldenshare/board_classification_codes": boards},
        )
        request_next = _automatic_board_standard(
            instance, (partition, next_day),
            SimpleNamespace(status_for_trade_date=lambda _: SimpleNamespace(ready=True)),
        )
        assert request_next.job_name == "daily_data_audit_board_confirm_job"
        assert request_next.partition_key is None
        config_next = request_next.run_config["ops"]["save_dc_index_standard"]["config"]
        assert config_next["business_date"] == next_day
        assert request_next.run_key == (
            f"daily_data_audit_board_confirm_job:{next_day}:{config_next['review_version']}"
        )

        partitions = dg.StaticPartitionsDefinition([partition])

        @dg.asset(name=RAW_MONEYFLOW, partitions_def=partitions)
        def flow_asset():
            raise AssertionError("the production asset is outside the Check-only selection")

        @dg.asset_check(asset=flow_asset, name=BOARD_CHECKS[RAW_MONEYFLOW], partitions_def=partitions)
        def late_check():
            if fail_check:
                return dg.AssetCheckResult(passed=False)
            return dg.AssetCheckResult(passed=True, metadata={"goldenshare/board_coverage": {
                "raw_run_id": flow.run_id, "file_version": DIGEST, "standard_version": confirm.run_id,
                "status": "complete", "expected_count": 3, "actual_count": 3,
                "missing_codes": [], "extra_codes": [],
            }})

        job = dg.define_asset_job("isolated_flow", selection=dg.AssetSelection.assets(flow_asset))
        full_job = dg.Definitions(
            assets=[flow_asset], asset_checks=[late_check], jobs=[job],
        ).resolve_job_def("isolated_flow")
        only_check = full_job.get_subset(
            asset_selection=set(), asset_check_selection={
                dg.AssetCheckKey(flow_asset.key, BOARD_CHECKS[RAW_MONEYFLOW])
            },
        )
        fail_check = False
        checked = only_check.execute_in_process(instance=instance, partition_key=partition)
        assert checked.success and not checked.get_asset_materialization_events()

        # Each tick consumes at most one Check record; other business dates cannot update this report.
        current = after_confirmation
        for _ in range(4):
            current = evaluate(instance, current.cursor)
            if current.run_requests:
                break
        [refresh] = current.run_requests
        assert refresh.run_key == (
            f"daily_data_audit_summary_job:board-check:{partition}:{confirm.run_id}:"
            f"{checked.run_id}:{BOARD_CHECKS[RAW_MONEYFLOW]}"
        )
        assert refresh.run_config["ops"]["generate_data_audit_summary"]["config"]["changed_asset_keys"] == [
            RAW_MONEYFLOW
        ]
        result = audit_board_only(refresh)
        assert rows(result)[RAW_MONEYFLOW]["completeness"]["status"] == "complete"
        assert result["summary"]["complete"] == updated["summary"]["complete"] + 1
        assert all(row == rows(updated)[key] for key, row in rows(result).items() if key != RAW_MONEYFLOW)

        @dg.asset(name=raw, partitions_def=partitions)
        def classification():
            raise AssertionError("the production asset is outside the Check-only selection")

        @dg.asset_check(asset=classification, name=BOARD_CHECKS[raw], partitions_def=partitions)
        def classification_check():
            return dg.AssetCheckResult(passed=raw_ok, metadata={
                "goldenshare/board_classification_codes": boards,
            } if raw_ok else {})

        raw_check_job = dg.define_asset_job("isolated_raw", selection=dg.AssetSelection.assets(classification))
        raw_check_only = dg.Definitions(
            assets=[classification], asset_checks=[classification_check], jobs=[raw_check_job],
        ).resolve_job_def("isolated_raw").get_subset(
            asset_selection=set(), asset_check_selection={dg.AssetCheckKey(classification.key, BOARD_CHECKS[raw])},
        )

        original = result
        for raw_ok, expected in ((False, "pending"), (True, "complete")):
            checked_raw = raw_check_only.execute_in_process(instance=instance, partition_key=partition)
            current = evaluate(instance, current.cursor)
            [refresh] = current.run_requests
            assert checked_raw.run_id in refresh.run_key
            assert refresh.run_config["ops"]["generate_data_audit_summary"]["config"]["changed_asset_keys"] == list(BOARD_CHECKS)
            result = audit_board_only(refresh)
            assert result["board_standard_version"] == (confirm.run_id if raw_ok else None)
            assert all(rows(result)[key]["completeness"]["status"] == expected for key in BOARD_CHECKS)
            assert all(row["update"] == rows(original)[key]["update"] for key, row in rows(result).items())
            assert all(row == rows(original)[key] for key, row in rows(result).items() if key not in BOARD_CHECKS)

        idle = evaluate(instance, current.cursor)
        assert not idle.run_requests
        fail_check = True
        failed = only_check.execute_in_process(instance=instance, partition_key=partition)
        failure = evaluate(instance, idle.cursor)
        [refresh] = failure.run_requests
        assert failed.run_id in refresh.run_key
        updated_failure = audit_board_only(refresh)
        rejected = rows(updated_failure)[RAW_MONEYFLOW]
        assert rejected["update"] == rows(result)[RAW_MONEYFLOW]["update"]
        assert rejected["completeness"]["status"] == "pending"
        assert rejected["completeness"]["evidence"][0]["passed"] is False
        assert all(
            row == rows(result)[key] for key, row in rows(updated_failure).items() if key != RAW_MONEYFLOW
        )


def test_board_baseline_reports_manual_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    raw = "raw_tushare_dc_index"
    baseline = date(2026, 11, 19)
    monkeypatch.setattr(jobs, "read_calendar", lambda _root, _day: CALENDAR)
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        assert _materialize(
            instance, digest=DIGEST, key=raw, partition=baseline.isoformat(),
            checks=[(BOARD_CHECKS[raw], True)],
            published={"goldenshare/tushare_source_fingerprint": DIGEST},
            check_metadata={"goldenshare/board_classification_codes": [
                {"category": "概念板块", "code": "BK0301.DC", "name": "概念样本"},
            ]},
        ).success
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config={"ops": {"generate_data_audit_summary": {"config": {
                "business_date": baseline.isoformat(), "use_board_history": True,
            }}}},
        ).success
        rows = read_summary(instance, baseline)["rows"]
        result = next(row for row in rows if row["scope"]["asset_key"] == raw)
        assert result["completeness"]["status"] == "pending"
        assert any(
            component["reason"]["code"] == "manual_review"
            for component in result["completeness"]["components"]
        )


def test_board_source_gap_and_repaired_historical_publication_refresh(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    raw = "raw_tushare_dc_index"
    baseline = "2026-11-19"
    boards = [
        {"category": "行业板块", "code": "BK0101.DC", "name": "行业样本"},
        {"category": "概念板块", "code": "BK0301.DC", "name": "概念样本"},
    ]
    monkeypatch.setattr(jobs, "read_calendar", lambda _root, _day: CALENDAR)

    @dg.op(out=dg.Out(dg.Nothing))
    def confirm_source_gap(context):
        context.add_output_metadata({BOARD_RECHECK_META: dg.MetadataValue.json({
            "business_date": PARTITION, "review_version": review_version,
            "run_id": context.run_id, "results": [], "has_confirmed_gap": True,
        })})

    @dg.job(name=BOARD_RECHECK_JOB)
    def isolated_recheck():
        confirm_source_gap()

    repo = _summary_repo(daily_data_audit_board_confirm_job, isolated_recheck)

    def evaluate(instance, cursor=None):
        context = dg.build_sensor_context(instance=instance, repository_def=repo, cursor=cursor)
        return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(context)

    def publish(instance, partition, current):
        return _materialize(
            instance, digest=DIGEST, key=raw, partition=partition, checks=[(BOARD_CHECKS[raw], True)],
            published={"goldenshare/tushare_source_fingerprint": DIGEST},
            check_metadata={"goldenshare/board_classification_codes": current},
        )

    def audit(instance, config):
        assert jobs.daily_data_audit_summary_job.execute_in_process(instance=instance, run_config=config).success
        return {row["scope"]["asset_key"]: row for row in read_summary(instance, DAY)["rows"]}

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        publish(instance, baseline, boards)
        assert daily_data_audit_board_confirm_job.execute_in_process(
            instance=instance, run_config={"ops": {"save_dc_index_standard": {"config": {
                "business_date": baseline, "requested_by": "isolated-test", "use_history": True,
            }}}},
        ).success
        old = publish(instance, PARTITION, boards[:1])
        rows = audit(instance, {"ops": {"generate_data_audit_summary": {"config": {"business_date": PARTITION}}}})
        assert rows[raw]["completeness"]["status"] == "pending"
        review_version = rows[raw]["board_review"]["review_version"]
        idle = evaluate(instance)
        assert not idle.run_requests
        checked = isolated_recheck.execute_in_process(instance=instance, tags={
            "audit/business_date": PARTITION, REVIEW_VERSION_TAG: review_version,
        })
        observed = evaluate(instance, idle.cursor)
        [refresh] = observed.run_requests
        assert refresh.run_key == f"daily_data_audit_summary_job:board-recheck:{PARTITION}:{review_version}:{checked.run_id}"
        gap = audit(instance, refresh.run_config)
        assert gap[raw]["completeness"]["status"] == "gap"
        assert gap[raw]["update"] == rows[raw]["update"]
        assert all(gap[key] == rows[key] for key in rows if key != raw)

        repaired = publish(instance, PARTITION, boards)
        latest = observed
        for _ in range(3):
            latest = evaluate(instance, latest.cursor)
            if latest.run_requests:
                break
        [refresh] = latest.run_requests
        assert refresh.run_key == f"daily_data_audit_summary_job:board-raw:{PARTITION}:{repaired.run_id}:{repaired.run_id}"
        corrected = audit(instance, refresh.run_config)
        assert corrected[raw]["completeness"]["status"] == "pending"
        assert corrected[raw]["board_review"]["raw_run_id"] != old.run_id
        assert corrected[raw]["board_review"]["raw_run_id"] == repaired.run_id
        assert corrected[raw]["board_review"]["removed"] == []
        assert corrected[raw]["board_review"]["recheck"] is None


def test_legacy_check_uses_its_exact_materialization_when_partition_is_omitted(
    tmp_path,
):
    target = (_targets()[RAW],)
    name = "raw_tushare_dc_member_core_check"
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        release = _materialize(
            instance, digest=DIGEST, checks=[(name, True)], legacy_checks=True
        )
        now = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, target, DAY, now)
        assert evidence[RAW].checks[name].partition is None
        row = make_summary(DAY, now, target, evidence)["rows"][0]
        assert row["completeness"]["evidence"][-1]["run_id"] == release.run_id
        assert row["completeness"]["status"] == "complete"

        _materialize(instance, digest="b" * 64)
        now = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, target, DAY, now)
        assert not evidence[RAW].checks
        assert (
            make_summary(DAY, now, target, evidence)["rows"][0]["completeness"][
                "status"
            ]
            == "pending"
        )


def test_etf_basic_uses_only_the_raw_snapshot_bound_by_silver(tmp_path):
    raw_key, silver_key = "raw_tushare_etf_basic", "silver_etf_basic"
    targets = tuple(
        t for t in _targets().values() if t.asset_key in {raw_key, silver_key}
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        _materialize(
            instance,
            key=raw_key,
            digest=None,
            partition=None,
            published={
                "goldenshare/trade_date": PARTITION,
                "goldenshare/raw_snapshot_hash": DIGEST,
            },
            checks=[(name, True) for name in _targets()[raw_key].check_names],
        )
        _materialize(
            instance,
            key=silver_key,
            digest=None,
            partition=None,
            published={
                "goldenshare/trade_date": PARTITION,
                "goldenshare/raw_snapshot_hash": DIGEST,
                "goldenshare/silver_content_hash": "b" * 64,
            },
            checks=[(name, True) for name in _targets()[silver_key].check_names],
        )
        now = datetime.now(SHANGHAI)
        rows = {
            r["scope"]["asset_key"]: r
            for r in make_summary(
                DAY, now, targets, load_evidence(instance, targets, DAY, now)
            )["rows"]
        }
        assert rows[silver_key]["completeness"]["status"] == "complete"
        assert rows[silver_key]["version"]["inputs"][0]["target_version"] == DIGEST

        _materialize(
            instance,
            key=raw_key,
            digest=None,
            partition=None,
            published={
                "goldenshare/trade_date": PARTITION,
                "goldenshare/raw_snapshot_hash": "c" * 64,
            },
            checks=[(name, True) for name in _targets()[raw_key].check_names],
        )
        now = datetime.now(SHANGHAI)
        rows = {
            r["scope"]["asset_key"]: r
            for r in make_summary(
                DAY, now, targets, load_evidence(instance, targets, DAY, now)
            )["rows"]
        }
        assert rows[raw_key]["completeness"]["status"] == "complete"
        assert rows[silver_key]["completeness"]["status"] == "pending"


def test_major_index_raw_requires_the_produced_source_revision_and_matching_scope(
    tmp_path,
):
    key = "raw_major_index_mins_1m"
    target = (_targets()[key],)
    uri = "major-index/2026-11-20/part-000.parquet"
    published = {
        "dagster/uri": uri,
        "goldenshare/write_mode": "staged_atomic_replace",
        "goldenshare/scope_hash": "scope-2026-11-20",
        "goldenshare/source_revision": DIGEST,
        "goldenshare/source_row_count": 2410,
        "goldenshare/output_row_count": 2410,
    }
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        for scope, status in (
            ("scope-2026-11-19", "pending"),
            ("scope-2026-11-20", "complete"),
        ):
            _materialize(
                instance,
                key=key,
                digest=None,
                published=published,
                checks=[(f"{key}_core_check", True)],
                check_metadata={
                    "goldenshare/scope_hash": scope,
                    "goldenshare/file_path": uri,
                    "goldenshare/checked_row_count": 2410,
                },
            )
            now = datetime.now(SHANGHAI)
            row = make_summary(
                DAY, now, target, load_evidence(instance, target, DAY, now)
            )["rows"][0]
            assert row["completeness"]["status"] == status


def test_local_clickhouse_delivery_uses_the_trading_day_partition():
    targets = _targets()
    for key in ("ch_share_fact_market_breadth_daily", "ch_dc_daily_technical"):
        assert targets[key].partition == PARTITION
        assert not targets[key].exact_as_of


def test_moneyflow_conversion_claim_requires_the_same_raw_version(tmp_path):
    raw_key, silver_key = "raw_tushare_moneyflow", "silver_moneyflow"
    targets = tuple(
        t for t in _targets().values() if t.asset_key in {raw_key, silver_key}
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        _materialize(instance, key=raw_key, digest=DIGEST)
        for raw_version, reason in (
            ("c" * 64, "not_verified"),
            (DIGEST, "upstream_parity_only"),
        ):
            _materialize(
                instance,
                key=silver_key,
                digest="b" * 64,
                published={"goldenshare/raw_sha256": raw_version},
                checks=[("silver_moneyflow_standardization_check", True)],
            )
            now = datetime.now(SHANGHAI)
            result = make_summary(
                DAY, now, targets, load_evidence(instance, targets, DAY, now)
            )
            silver = next(
                row for row in result["rows"] if row["scope"]["asset_key"] == silver_key
            )
            assert silver["completeness"]["status"] == "pending"
            assert silver["completeness"]["reason"]["code"] == reason
            assert bool(silver["version"]["inputs"]) == (raw_version == DIGEST)


def test_stock_basic_audit_selects_only_close_even_after_manual_publish(tmp_path):
    # New producer metadata. An identical row count cannot identify the closing run.
    key = "raw_tushare_stock_basic"
    target = _targets()[key]
    with (
        dg.DagsterInstance.local_temp(
            str(tmp_path), overrides={"telemetry": {"enabled": False}}
        ) as instance,
        freeze_time(
            datetime.combine(DAY, datetime.min.time(), SHANGHAI) + timedelta(hours=18)
        ),
    ):
        for stage in ("morning", "morning_recheck", "afternoon", "manual"):
            delivery = _materialize(
                instance,
                key=key,
                partition=None,
                checks=[(name, True) for name in target.check_names],
                published={
                    "goldenshare/stock_basic_stage": stage,
                    "goldenshare/stock_basic_date": DAY.isoformat(),
                    "dagster/row_count": 5929,
                },
            )
            bundle = load_evidence(
                instance,
                (target,),
                DAY,
                datetime.combine(DAY, datetime.min.time(), SHANGHAI)
                + timedelta(hours=19),
            )[key]
            if stage.startswith("morning"):
                assert bundle.materialization is None
            else:
                if stage == "afternoon":
                    closing_run = delivery.run_id
                assert bundle.materialization.run_id == closing_run
                assert {check.run_id for check in bundle.checks.values()} == {
                    closing_run
                }
