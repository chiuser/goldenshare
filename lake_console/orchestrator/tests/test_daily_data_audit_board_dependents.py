"""LLD §27. Isolated native releases, confirmations, late checks and report jobs."""

from datetime import date
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.daily_data_audit import dc_index_review, jobs
from orchestrator.defs.daily_data_audit.evidence import load_evidence, read_summary
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from tests.test_daily_data_audit_evidence import (
    _materialize,
    daily_data_audit_board_confirm_job,
)

DAY = date(2026, 11, 19)
PARTITION = DAY.isoformat()
INDEX = "raw_tushare_dc_index"
DIRECTORY = "silver_dc_index"
RAW = "raw_tushare_dc_daily"
SILVER = "silver_dc_daily"
GOLD = "gold_dc_daily_technical"
FLOW = "raw_tushare_moneyflow_ind_dc"
STANDARDIZED = "silver_moneyflow_ind_dc"
OTHER = "silver_dc_industry_hierarchy"
MAPPING = "silver_dc_concept_classification"
DIRECT = [INDEX, DIRECTORY, FLOW]
QUOTES = {RAW, SILVER, GOLD}
ALL = {*DIRECT, *QUOTES, STANDARDIZED}
DIGEST = "a" * 64
# Contracts of checks 2155824, 2155827, 2155828, 2155830 and 2155832 on 2026-12-18.
BOARDS = [
    {"category": "行业板块", "code": "BK0101.DC", "name": "行业样本"},
    {"category": "地域板块", "code": "BK0201.DC", "name": "地域样本"},
    {"category": "概念板块", "code": "BK0301.DC", "name": "概念样本"},
]
RAW_VERSION = [1, 2, 3, 4, 5]
SILVER_VERSION = [1, 6, 7, 8, 9]
VERSION_FIELD = "goldenshare/audit_board_classification_file_version"


def _late_check(instance, key, passed, fields):
    """Publish only a native check referencing the latest materialization, as in 2156117."""
    partitions = dg.StaticPartitionsDefinition([PARTITION])
    name = jobs.BOARD_CHECKS[key]

    @dg.asset(name=key, partitions_def=partitions)
    def source():
        raise AssertionError("only the check may run")

    @dg.asset_check(asset=source, name=name, partitions_def=partitions)
    def check():
        return dg.AssetCheckResult(passed=passed, metadata=fields if passed else {})

    job = dg.define_asset_job("isolated_board_check", selection=dg.AssetSelection.assets(source))
    definitions = dg.Definitions(assets=[source], asset_checks=[check], jobs=[job])
    selection = definitions.resolve_job_def(job.name).get_subset(
        asset_selection=set(), asset_check_selection={dg.AssetCheckKey(source.key, name)},
    )
    assert selection.execute_in_process(instance=instance, partition_key=PARTITION).success


def _rows(report):
    return {row["scope"]["asset_key"]: row for row in report["rows"]}


def _expect(report, keys, status):
    rows = _rows(report)
    assert {k: rows[k]["completeness"]["status"] for k in keys} == dict.fromkeys(keys, status)
    assert report["summary"]["complete"] == sum(r["completeness"]["status"] == "complete" for r in rows.values())
    assert sum(report["summary"].values()) == len(rows)


@pytest.fixture
def board(tmp_path, monkeypatch):
    calendar = {DAY: True}
    targets = tuple(t for t in targets_for_day(DAY, calendar) if t.asset_key in ALL | {MAPPING, OTHER})
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: calendar)
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: targets)
    for module in (jobs, dc_index_review):
        monkeypatch.setattr(module, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    reads = []

    def capture(instance, selected, *args):
        reads.append({t.asset_key for t in selected})
        return load_evidence(instance, selected, *args)

    monkeypatch.setattr(jobs, "load_evidence", capture)

    def audit(*keys, confirmation=None):
        config = jobs.SummaryConfig(
            business_date=PARTITION, changed_asset_keys=list(keys), board_confirmation_run_id=confirmation,
        )
        reads.clear()
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=dg.RunConfig(ops={"generate_data_audit_summary": config}),
        ).success
        assert len(reads) == 1
        return read_summary(instance, DAY)

    def publish(key, *, version=None, parent=None, fields=None, **kwargs):
        tags = {}
        if parent:
            record = instance.fetch_materializations(dg.AssetKey(parent), limit=1).records[0]
            tags[f"dagster/input_event_pointer/{parent}"] = str(record.storage_id)
        check_fields = dict(fields or {})
        if version:
            check_fields[VERSION_FIELD] = version
        name = jobs.BOARD_CHECKS.get(key, f"{key}_core_check")
        if key == STANDARDIZED:
            name = "silver_moneyflow_ind_dc_standardization_check"
        return _materialize(
            instance, key=key, partition=PARTITION, checks=[(name, True)], tags=tags,
            check_metadata=check_fields, **kwargs,
        )

    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        raw = publish(
            INDEX, version=RAW_VERSION, fields={"goldenshare/board_classification_codes": BOARDS},
            published={"goldenshare/tushare_source_fingerprint": DIGEST},
        )
        source = {"target_version": SILVER_VERSION, "raw_run_id": raw.run_id}
        publish(
            DIRECTORY, version=SILVER_VERSION,
            published={"goldenshare/board_classification_input": {
                **source, "expected_keys": [[b["category"], b["code"]] for b in BOARDS],
            }},
            fields={
                "goldenshare/board_classification_codes": BOARDS,
                "goldenshare/board_parity": {**source, "status": "complete", "missing_codes": [], "extra_codes": []},
            },
        )
        publish(RAW, version=RAW_VERSION, published={"goldenshare/tushare_source_fingerprint": DIGEST})
        publish(SILVER, version=SILVER_VERSION, parent=RAW)
        publish(GOLD, parent=SILVER)
        flow = publish(FLOW, digest=DIGEST)
        publish(STANDARDIZED, digest="b" * 64, published={"goldenshare/raw_sha256": DIGEST})
        first = audit()
        _expect(first, ALL, "pending")
        confirmed = daily_data_audit_board_confirm_job.execute_in_process(instance=instance, run_config={
            "ops": {"save_dc_index_standard": {"config": {
                "business_date": PARTITION, "requested_by": "isolated-test", "use_history": True,
            }}},
        })
        assert confirmed.success
        flow_fields = {"goldenshare/board_coverage": {
            "raw_run_id": flow.run_id, "file_version": DIGEST, "standard_version": confirmed.run_id,
            "status": "complete", "expected_count": 3, "actual_count": 3, "missing_codes": [], "extra_codes": [],
        }}
        yield SimpleNamespace(
            instance=instance,
            audit=audit, publish=publish, reads=reads, first=first, version=confirmed.run_id,
            late_flow=lambda passed: _late_check(instance, FLOW, passed, flow_fields),
            late_index=lambda passed: _late_check(instance, INDEX, passed, {
                "goldenshare/board_classification_codes": BOARDS, VERSION_FIELD: RAW_VERSION,
            }),
        )


def test_confirmation_refreshes_quotes_then_late_flow_updates_only_both_flow_rows(board):
    confirmed = board.audit(*DIRECT, confirmation=board.version)
    _expect(confirmed, QUOTES | {INDEX, DIRECTORY}, "complete")
    _expect(confirmed, {FLOW, STANDARDIZED}, "pending")
    assert board.reads == [ALL | {MAPPING}]
    for key, row in _rows(confirmed).items():
        assert row["update"] == _rows(board.first)[key]["update"]
        assert row["observed_at"] == _rows(board.first)[key]["observed_at"]
    for passed in (True, False, True):
        board.late_flow(passed)
        updated = board.audit(FLOW, confirmation=board.version)
        assert board.reads == [{INDEX, FLOW, STANDARDIZED}]
        _expect(updated, {FLOW, STANDARDIZED}, "complete" if passed else "pending")
        for key, row in _rows(updated).items():
            if key not in {FLOW, STANDARDIZED}:
                assert row == _rows(confirmed)[key]
    for passed in (False, True):
        board.late_index(passed)
        updated = board.audit(*DIRECT, confirmation=board.version)
        _expect(updated, ALL, "complete" if passed else "pending")
        assert updated["board_standard_version"] == (board.version if passed else None)


def test_ordinary_refresh_preserves_the_standard_and_invalidates_it_on_replacement(board):
    original = board.audit(*DIRECT, confirmation=board.version)
    unrelated = board.audit(OTHER)
    assert unrelated["board_standard_version"] == board.version
    assert board.reads == [{OTHER}]
    for key in ALL:
        assert _rows(original)[key] == _rows(unrelated)[key]
    board.publish(INDEX, version=[2, 3, 4, 5, 6], fields={"goldenshare/board_classification_codes": BOARDS},
                  published={"goldenshare/tushare_source_fingerprint": "d" * 64})
    replaced = board.audit(INDEX)
    assert replaced["board_standard_version"] is None
    _expect(replaced, ALL, "pending")


def test_ordinary_index_refresh_can_observe_recovery_before_the_board_sensor(board):
    board.late_flow(True)
    _expect(board.audit(), ALL, "complete")
    for passed in (False, True):
        board.late_index(passed)
        updated = board.audit(INDEX)
        assert updated["board_standard_version"] == (board.version if passed else None)
        _expect(updated, ALL, "complete" if passed else "pending")
        assert board.reads == [ALL | {MAPPING}]


def test_full_and_incremental_reports_use_final_raw_coverage_and_exact_versions(board):
    board.late_flow(True)
    full = board.audit()
    _expect(full, ALL, "complete")
    _expect(board.audit(STANDARDIZED), {FLOW, STANDARDIZED}, "complete")
    assert board.reads == [{STANDARDIZED}]
    _expect(board.audit(FLOW), {FLOW, STANDARDIZED}, "complete")
    board.publish(STANDARDIZED, digest="c" * 64, published={"goldenshare/raw_sha256": "d" * 64})
    wrong_source = board.audit(FLOW)
    _expect(wrong_source, {FLOW}, "complete")
    _expect(wrong_source, {STANDARDIZED}, "pending")
    board.publish(GOLD)
    no_pointer = board.audit(DIRECTORY, confirmation=board.version)
    _expect(no_pointer, {SILVER}, "complete")
    _expect(no_pointer, {GOLD}, "pending")
    assert board.reads == [{INDEX, DIRECTORY, MAPPING, RAW, SILVER, GOLD}]
    board.publish(RAW, version=[9, 8, 7, 6, 5])
    wrong_version = board.audit(*DIRECT, confirmation=board.version)
    _expect(wrong_version, QUOTES, "pending")
    _expect(wrong_version, {INDEX, DIRECTORY}, "complete")
