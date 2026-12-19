"""Exercise the audit against the real event and Lake readers in isolation."""

import json
from datetime import date, datetime
from functools import partial
from pathlib import Path
from uuid import uuid4

import dagster as dg
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationPlanned,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.events import DagsterEvent, DagsterEventType, StepMaterializationData

from orchestrator.defs.confirmed_business_facts import ConfirmedFactsError
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.fund_daily_exchange_evidence import (
    SSE_DAYK,
    SZSE_REPORT,
    SZSE_SNAPSHOT,
    FundBasicNames,
    ReceivedResponse,
    classify_response,
    exchange_request,
    registered_trade_status,
)
from orchestrator.defs.io.etf_daily_raw_writer import (
    FUND_DAILY_RAW_SPEC,
    audit_etf_daily_raw_relation,
)
from orchestrator.defs.io.etf_daily_silver_writer import (
    audit_etf_daily_basic_coverage,
    write_etf_daily_silver_partition,
)
from orchestrator.defs.resources import DuckDBResource
from orchestrator.maintenance.etf_daily_no_trade_audit import PARTIAL, run_audit
from orchestrator.maintenance.etf_daily_no_trade_exchange import (
    ExchangeRequestError,
)
from orchestrator.maintenance.etf_daily_no_trade_inputs import (
    RAW,
    SILVER,
    AuditDuckDB,
    CoverageInputError,
    coverage_baseline,
)
from orchestrator.maintenance.fund_daily_trade_report import read_fund_trade_report
from tests.etf_daily_test_support import (
    basic_row,
    make_roots,
    write_basic_reference,
    write_raw_fixture,
)

DAY = date(2026, 12, 9)
PARTITION = DAY.isoformat()
CAPTURED = datetime.fromisoformat("2026-12-10T00:08:00+08:00")
BASELINE = {
    "expected_code_count": 3,
    "raw_matching_code_count": 1,
    "missing_expected_code_count": 2,
    "silver_extra_code_count": 0,
}
SSE = "501222.SH"
SZSE = "160322.SZ"


def _raw_row(code):
    return {
        "ts_code": code,
        "trade_date": "20261209",
        "pre_close": 4.0,
        "open": 4.0,
        "high": 4.02,
        "low": 3.99,
        "close": 4.01,
        "change": 0.01,
        "pct_chg": 0.25,
        "vol": 100.0,
        "amount": 400.0,
    }


@pytest.fixture
def publication(tmp_path, monkeypatch, request):
    # Producer helpers must use isolated temporary space even when a formal Lake is mounted.
    monkeypatch.setattr(
        DuckDBResource, "connect", lambda self: AuditDuckDB(tmp_path).connect()
    )
    lake, staging = make_roots(tmp_path)
    ref = write_basic_reference(
        lake_root=lake,
        staging_root=staging,
        rows=[
            basic_row(SSE),
            basic_row(SZSE) | {"extname": getattr(request, "param", "港股精选(LOF)")},
            basic_row("510300.SH"),
        ],
        eligibility_as_of=DAY,
    )
    raw_path = write_raw_fixture(
        lake_root=lake,
        spec=FUND_DAILY_RAW_SPEC,
        partition_key=PARTITION,
        rows=[_raw_row("510300.SH")],
    )
    with AuditDuckDB(tmp_path).connect() as db:
        raw = audit_etf_daily_raw_relation(
            db,
            relation_sql=read_parquet(raw_path, hive_partitioning=False),
            spec=FUND_DAILY_RAW_SPEC,
            partition_key=PARTITION,
        )
    silver = write_etf_daily_silver_partition(
        lake_root_path=lake,
        staging_root_path=staging,
        duckdb_resource=DuckDBResource(),
        partition_key=PARTITION,
        operation_id="audit-test",
        basic_reference=ref,
    )
    with dg.DagsterInstance.local_temp(tempdir=str(tmp_path)) as instance:
        def publish(materialization):
            instance.report_dagster_event(
                DagsterEvent(
                    DagsterEventType.ASSET_MATERIALIZATION.value, "coverage-audit-test",
                    event_specific_data=StepMaterializationData(materialization),
                ),
                run_id=str(uuid4()),
            )

        publish(
            dg.AssetMaterialization(
                asset_key=RAW,
                partition=PARTITION,
                metadata={"goldenshare/content_hash": raw.content_hash},
            )
        )
        (raw_record,) = instance.fetch_materializations(
            dg.AssetKey(RAW), limit=1
        ).records
        publish(
            dg.AssetMaterialization(
                asset_key=SILVER,
                partition=PARTITION,
                tags={f"dagster/input_event_pointer/{RAW}": str(raw_record.storage_id)},
                metadata={
                    f"goldenshare/{key}": value
                    for key, value in silver.to_details().items()
                } | {"dagster/row_count": silver.written_row_count},
            )
        )
        (silver_record,) = instance.fetch_materializations(
            dg.AssetKey(SILVER), limit=1
        ).records
        def report_check(
            counts, *, key=SILVER, check_name="silver_etf_daily_basic_coverage_check",
            same_run=False,
        ):
            fields = {
                **counts,
                "raw_content_hash": raw.content_hash,
                "silver_content_hash": silver.content_hash,
                "confirmed_business_fact_versions": [],
                "basic_reference_fingerprint": ref.reference_fingerprint,
                "basic_silver_content_hash": ref.silver_content_hash,
            }
            record = raw_record if key == RAW else silver_record
            run_id = record.run_id if same_run else str(uuid4())
            target = AssetCheckEvaluationTargetMaterializationData(
                storage_id=record.storage_id, run_id=record.run_id, timestamp=record.timestamp,
            )
            partition_subset = dg.StaticPartitionsDefinition(
                [PARTITION]
            ).subset_with_partition_keys([PARTITION])
            events = (
                (
                    DagsterEventType.ASSET_CHECK_EVALUATION_PLANNED,
                    AssetCheckEvaluationPlanned(
                        asset_key=dg.AssetKey(key),
                        check_name=check_name,
                        partitions_subset=partition_subset,
                    ),
                ),
                (
                    DagsterEventType.ASSET_CHECK_EVALUATION,
                    AssetCheckEvaluation(
                        asset_key=dg.AssetKey(key),
                        check_name=check_name,
                        passed=not fields.get("missing_expected_code_count"),
                        partition=PARTITION,
                        target_materialization_data=target,
                        metadata={
                            f"goldenshare/{key}": value for key, value in fields.items()
                        },
                    ),
                ),
            )
            for kind, data in events:
                instance.report_dagster_event(
                    DagsterEvent(
                        kind.value, "coverage-audit-test", event_specific_data=data
                    ),
                    run_id=run_id,
                )

        report_check(BASELINE)
        yield (
            instance,
            lake,
            raw_path,
            report_check,
            raw_record.storage_id,
            silver_record.storage_id,
        )


def _response(
    request,
    *,
    queried_at=CAPTURED,
    market_time="15:00:00",
    volume=0,
    amount=0,
    report_volume="0.00",
    report_amount="0.00",
    snapshot_name="港股精选LOF",
):
    """Match the retained 501222.SH, 160322.SZ and 159919.SZ response shapes."""
    code = request.ts_code[:6]
    if request.source == SSE_DAYK:
        body = {"code": code, "kline": [[20261209, 1.033, volume, amount]]}
    elif request.source == SZSE_REPORT:
        body = [
            {
                "metadata": {
                    "catalogid": "1815_stock_snapshot",
                    "tabkey": "tab2",
                    "pagecount": 1,
                    "recordcount": 1,
                },
                "data": [
                    {
                        "jyrq": PARTITION,
                        "zqdm": code,
                        "zqjc": "港股精选LOF",
                        "cjgs": report_volume,
                        "cjje": report_amount,
                    }
                ],
                "error": None,
            }
        ]
    else:
        body = {
            "code": "0",
            "data": {
                "code": code,
                "name": snapshot_name,
                "amount": amount,
                "volume": volume,
                "now": None,
                "volumeAhT": 0,
                "amountAhT": 0,
                "marketTime": f"{PARTITION} {market_time}",
            },
        }
    return ReceivedResponse(json.dumps(body).encode(), queried_at, queried_at)


def _audit(publication, output: Path, **kwargs) -> dict:
    output.mkdir(exist_ok=True)
    instance, lake, *_ = publication
    return run_audit(
        instance, DAY, output, lake_root=lake, timeout=3, lookback=6, **kwargs
    )


def test_old_and_new_coverage_match_same_candidates_and_replay(publication, tmp_path):
    calls = []

    def request(spec, timeout):
        calls.append((spec.ts_code, spec.source, timeout))
        return _response(spec)

    origin = tmp_path / "capture"
    report = _audit(publication, origin, fetch=request)
    assert report["run_status"] == "complete", report.get("reason")
    assert calls == [
        (SZSE, SZSE_REPORT, 3),
        (SZSE, SZSE_SNAPSHOT, 3),
        (SSE, SSE_DAYK, 3),
    ]
    assert report["raw_missing_codes"] == report["silver_missing_codes"] == [SZSE, SSE]
    assert report["counts"]["expected_before_no_trade"] == 3
    assert report["counts"]["expected_after_no_trade"] == 1
    assert report["counts"]["no_trade"] == 2
    assert (
        report["counts"]["raw"]["actual"] == report["counts"]["silver"]["actual"] == 1
    )
    assert report["requests"]["actual_total"]["count"] == 3
    assert not (origin / PARTIAL).exists()
    _, _, _, report_check, raw_id, silver_id = publication
    report_check(
        {
            **BASELINE,
            "expected_code_count": 1,
            "missing_expected_code_count": 0,
            "fund_daily_coverage_verification": {
                "schema_version": 1,
                "verification_status": "evaluated",
                "trade_date": PARTITION,
                "eligible_before_no_trade_count": 3,
                "no_trade_count": 2,
                "raw_materialization_id": raw_id,
                "silver_materialization_id": silver_id,
            },
        }
    )
    replay = _audit(publication, tmp_path / "replayed", replay=origin, fetch=request)
    assert replay["run_status"] == "complete", replay.get("reason")
    assert replay["counts"] == report["counts"]
    assert replay["requests"]["actual_total"]["count"] == 0 and len(calls) == 3


def test_formal_report_replays_original_receipts_and_rejects_changes(publication, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "orchestrator.maintenance.etf_daily_no_trade_audit._now", lambda: CAPTURED.isoformat()
    )
    output = tmp_path / "capture"
    report = _audit(publication, output, fetch=lambda request, timeout: _response(request, snapshot_name="港股精选"))
    assert report["run_status"] == "complete"
    path = output / "report.json"
    facts = read_fund_trade_report(path, DAY, lake_root=publication[1])
    assert {key: len(items) for key, items in facts.items()} == {SSE: 1, SZSE: 2}
    assert all(entry["trade_status"] == "no_trade" for items in facts.values() for entry in items)
    assert facts[SZSE][1]["source_fields"]["name"]["value"] == "港股精选"
    assert facts[SZSE][1]["close_proof"]["fund_basic_names"]["extname"] == "港股精选(LOF)"
    assert facts[SZSE][1]["close_proof"]["snapshot_close_rule"] == "szse_code_range_202603"
    assert "snapshot_close_rule" not in facts[SSE][0]["close_proof"]

    _audit(publication, tmp_path / "replayed", replay=output)
    with pytest.raises(ConfirmedFactsError, match="在线报告"):
        read_fund_trade_report(tmp_path / "replayed" / "report.json", DAY)

    original = path.read_bytes()
    for key, value in (("snapshot_close_rule", "unknown"), ("snapshot_session_ends_at", "15:30:00")):
        modified = json.loads(original)
        modified["candidates"][0]["evidence"][1]["close_proof"][key] = value
        path.write_text(json.dumps(modified))
        with pytest.raises(ConfirmedFactsError, match="收市依据"):
            read_fund_trade_report(path, DAY, lake_root=publication[1])
    # An unversioned archive with a frozen LOF name already qualified at 15:00.
    legacy = json.loads(original)
    del legacy["candidates"][0]["evidence"][1]["close_proof"]["snapshot_close_rule"]
    path.write_text(json.dumps(legacy))
    previous = read_fund_trade_report(path, DAY, lake_root=publication[1])
    assert previous[SZSE][1]["trade_status"] == "no_trade"
    assert "snapshot_close_rule" not in previous[SZSE][1]["close_proof"]
    for field, value in (
        ("queried_at", "2026-12-10T00:00:00+08:00"), ("response_sha256", "0" * 64),
        ("ts_code", "510300.SH"), ("trade_date", "2026-12-08"),
    ):
        modified = json.loads(original)
        modified["candidates"][0]["evidence"][0][field] = value
        path.write_text(json.dumps(modified))
        with pytest.raises(ConfirmedFactsError):
            read_fund_trade_report(path, DAY, lake_root=publication[1])
    modified = json.loads(original)
    modified["counts"]["raw"]["confirmed_missing"] = 1
    path.write_text(json.dumps(modified))
    with pytest.raises(ConfirmedFactsError, match="计数"):
        read_fund_trade_report(path, DAY, lake_root=publication[1])


@pytest.mark.parametrize(("publication", "had_names"), [
    ("港股精选(LOF)", False), (None, True),
], indirect=["publication"])
def test_recheck_one_retained_online_candidate(publication, had_names, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "orchestrator.maintenance.etf_daily_no_trade_audit._now", lambda: CAPTURED.isoformat()
    )
    with monkeypatch.context() as old_capture:
        # Reproduce both pre-code-table archives, before and after names were retained.
        old_capture.setattr(
            "orchestrator.maintenance.etf_daily_no_trade_audit.classify_response",
            partial(classify_response, snapshot_close_rule=None),
        )
        if not had_names:
            old_capture.setattr(
                "orchestrator.maintenance.etf_daily_no_trade_inputs.read_fund_basic_names",
                lambda *args: {},
            )
        report = _audit(publication, tmp_path / "archive", fetch=lambda request, _: _response(
            request, snapshot_name="港股精选"
        ))
    original = tmp_path / "archive" / "report.json"
    original_bytes = original.read_bytes()
    root = publication[1]
    assert report["counts"]["unverified"] == 1
    archived = report["candidates"][0]
    assert archived["reason_code"] == "snapshot_before_close"
    proof = archived["evidence"][1]["close_proof"]
    assert ("fund_basic_names" in proof) == had_names
    assert "snapshot_close_rule" not in proof
    assert proof["snapshot_session_ends_at"] == "15:30:00"
    assert set(read_fund_trade_report(original, DAY, lake_root=root)) == {SSE}

    selected = read_fund_trade_report(original, DAY, lake_root=root, recheck_code=SZSE)
    reference = report["inputs"]["basic_reference"]["reference_fingerprint"]
    assert set(selected) == {SZSE}
    assert registered_trade_status(selected[SZSE], DAY, SZSE, basic_reference_fingerprint=reference) == "no_trade"
    assert registered_trade_status(selected[SZSE], DAY, SZSE, basic_reference_fingerprint="0" * 64) is None
    assert selected[SZSE][-1]["source_fields"]["name"]["value"] == "港股精选"
    primary, snapshot = selected[SZSE]
    proof = snapshot["close_proof"]
    assert proof["snapshot_close_rule"] == "szse_code_range_202603"
    assert proof["snapshot_session_ends_at"] == "15:00:00"
    for invalid in (
        proof | {"snapshot_close_rule": "unknown"},
        proof | {"snapshot_close_rule": None},
        proof | {"snapshot_session_ends_at": "15:30:00"},
        {key: value for key, value in proof.items() if key != "fund_basic_names"},
    ):
        assert registered_trade_status(
            (primary, snapshot | {"close_proof": invalid}), DAY, SZSE,
            basic_reference_fingerprint=reference,
        ) is None
    assert original.read_bytes() == original_bytes
    with pytest.raises(ConfirmedFactsError, match="共同缺少"):
        read_fund_trade_report(original, DAY, lake_root=root, recheck_code="159915.SZ")
    publication[2].touch()
    with pytest.raises(ConfirmedFactsError, match="版本发生变化"):
        read_fund_trade_report(original, DAY, lake_root=root, recheck_code=SZSE)


@pytest.mark.parametrize(("names", "market_time", "status"), [
    (("定开债券型证券投资基金(LOF)-A", None, None), "15:00:00", "no_trade"),
    (("双债增利基金", None, "双债增利债券(LOF)-A"), "15:00:00", "no_trade"),
    (("沪深300交易型开放式指数证券投资基金", "测试XYLOF", None), "15:00:00", "unverified"),
    ((None, None, None), "15:30:00", "no_trade"),
    (("定开债券型证券投资基金(LOF)-A", None, None), "14:59:00", "unverified"),
])
def test_unversioned_snapshot_close_uses_frozen_basic_names(names, market_time, status):
    request = exchange_request(SZSE_SNAPSHOT, SZSE, DAY, 0)
    actual = classify_response(request, _response(request, market_time=market_time), {},
                               basic_names=FundBasicNames("1" * 64, *names), snapshot_close_rule=None)
    assert actual.status == status


# Frozen names and zero-amount snapshot shape from the 2026-12-18 exchange capture.
@pytest.mark.parametrize(("code", "cname", "short_name", "exchange_name"), [
    ("160143.SZ", "南方创业板2年定期开放混合型证券投资基金", "南方创业板2年定开混合", "创业板定开南方"),
    ("160926.SZ", "大成创业板两年定期开放混合型证券投资基金-A", "大成创业板两年定开混合-A", "创业板定开"),
    ("166027.SZ", "中欧创业板两年定期开放混合型证券投资基金-A", "中欧创业板两年定开混合-A", "中欧创业定开"),
])
def test_szse_regular_close_without_lof_in_names(code, cname, short_name, exchange_name):
    request = exchange_request(SZSE_SNAPSHOT, code, DAY, 0)
    evidence = {}
    result = classify_response(
        request, _response(request, snapshot_name=exchange_name, volume=None), evidence,
        basic_names=FundBasicNames("1" * 64, cname, short_name, short_name),
    )
    assert (result.status, result.reason) == ("no_trade", "zero_exact_szse_snapshot")
    assert evidence["close_proof"]["snapshot_session_ends_at"] == "15:00:00"
    assert evidence["close_proof"]["session_ends_at"] == "2026-12-09T15:30:00+08:00"


@pytest.mark.parametrize(("code", "name", "market_time", "close", "status"), [
    ("160515.SZ", "安丰18定开", "14:59:59", "15:00:00", "unverified"),
    ("160515.SZ", "安丰18定开", "15:00:00", "15:00:00", "no_trade"),
    ("162412.SZ", "ETF联接", "15:00:00", "15:00:00", "no_trade"),
    ("159895.SZ", "物联网ETF", "15:29:59", "15:30:00", "unverified"),
    ("159895.SZ", "物联网ETF", "15:30:00", "15:30:00", "no_trade"),
    # Deliberately misleading names must not shorten the session.
    ("158001.SZ", "测试(LOF)", "15:00:00", "15:30:00", "unverified"),
    ("159919.SZ", "测试(LOF)", "15:00:00", "15:30:00", "unverified"),
    ("170001.SZ", "测试(LOF)", "15:00:00", "15:30:00", "unverified"),
])
def test_szse_close_by_code_range(code, name, market_time, close, status):
    request = exchange_request(SZSE_SNAPSHOT, code, DAY, 0)
    evidence = {}
    result = classify_response(
        request, _response(request, snapshot_name=name, market_time=market_time), evidence,
        basic_names=FundBasicNames("1" * 64, name, name, name),
    )
    assert result.status == status
    assert evidence["close_proof"]["snapshot_session_ends_at"] == close


@pytest.mark.parametrize(("changes", "reason"), [
    ({"code": "159895"}, "wrong_security"),
    ({"marketTime": "2026-12-08 15:00:00"}, "target_day_missing"),
    ({"amountAhT": 1}, "positive_exact_snapshot"),
    ({"volumeAhT": 1}, "positive_exact_snapshot"),
    ({"amountAhT": None}, "invalid_exchange_response"),
])
def test_regular_close_still_checks_exact_snapshot(changes, reason):
    request = exchange_request(SZSE_SNAPSHOT, "160143.SZ", DAY, 0)
    response = _response(request, snapshot_name="创业板定开南方", volume=None)
    body = json.loads(response.body)
    body["data"].update(changes)
    changed = ReceivedResponse(json.dumps(body).encode(), CAPTURED, CAPTURED)
    result = classify_response(request, changed, {})
    assert result.reason == reason and result.status != "no_trade"


def test_etf_after_hours_trade_and_missing_field_cannot_count_as_zero():
    request = exchange_request(SZSE_SNAPSHOT, "159895.SZ", DAY, 0)
    response = _response(request, snapshot_name="物联网ETF", market_time="15:30:00")
    body = json.loads(response.body)
    body["data"]["volumeAhT"] = 1
    traded = ReceivedResponse(json.dumps(body).encode(), CAPTURED, CAPTURED)
    assert classify_response(request, traded, {}).status == "traded"
    del body["data"]["volumeAhT"]
    missing = ReceivedResponse(json.dumps(body).encode(), CAPTURED, CAPTURED)
    assert classify_response(request, missing, {}).reason == "invalid_exchange_response"


def test_resume_reuses_saved_receipts_and_only_requests_the_interrupted_source(
    publication, tmp_path
):
    output = tmp_path / "run"
    calls = []

    def interrupted(spec, timeout):
        calls.append(spec.source)
        if spec.source == SSE_DAYK:
            raise KeyboardInterrupt
        return _response(spec)

    with pytest.raises(KeyboardInterrupt):
        _audit(publication, output, fetch=interrupted)
    assert calls == [SZSE_REPORT, SZSE_SNAPSHOT, SSE_DAYK]
    assert (output / PARTIAL).is_file()

    def finished(spec, timeout):
        calls.append(spec.source)
        return _response(spec)

    report = _audit(publication, output, fetch=finished, resume=True)
    assert calls == [SZSE_REPORT, SZSE_SNAPSHOT, SSE_DAYK, SSE_DAYK]
    assert report["counts"]["no_trade"] == 2
    assert report["requests"]["actual_this_run"]["count"] == 1
    assert report["requests"]["actual_total"]["count"] == 4


def test_mismatched_baseline_stops_before_http(publication, tmp_path):
    publication[3]({**BASELINE, "expected_code_count": 4})
    report = _audit(publication, tmp_path / "run", fetch=lambda *_: pytest.fail("HTTP"))
    assert report["run_status"] == "input_unverified"
    assert report["counts"] is None
    assert report["requests"]["actual_total"]["count"] == 0


def test_file_change_during_http_invalidates_counts(publication, tmp_path):
    raw = publication[2]

    def changed(spec, timeout):
        raw.touch()
        return _response(spec)

    report = _audit(publication, tmp_path / "run", fetch=changed)
    assert report["run_status"] == "input_unverified"
    assert report["counts"] is None
    assert len(report["candidates"]) == 2


def test_partial_source_failure_keeps_confirmed_zero_and_unverified_counts(
    publication, tmp_path
):
    def request(spec, timeout):
        if spec.source == SZSE_SNAPSHOT:
            raise ExchangeRequestError("request_timeout")
        return _response(spec)

    report = _audit(publication, tmp_path / "run", fetch=request)
    assert report["run_status"] == "complete"
    assert report["counts"]["no_trade"] == report["counts"]["unverified"] == 1
    assert report["counts"]["expected_after_no_trade"] == 2
    assert report["candidates"][0]["reason_code"] == "request_timeout"
    assert report["requests"]["actual_this_run"]["count"] == 3


def test_shared_coverage_retains_single_layer_missing_codes(tmp_path):
    with AuditDuckDB(tmp_path).connect() as db:
        db.execute("""
            CREATE TEMP TABLE basic AS SELECT * FROM (VALUES
                ('501022.SH', 'SH', 'L', DATE '2020-01-01'),
                ('501028.SH', 'SH', 'L', DATE '2020-01-01'),
                ('501067.SH', 'SH', 'L', DATE '2020-01-01'),
                ('501222.SH', 'SH', 'L', DATE '2020-01-01')
            ) AS t(ts_code, exchange, list_status, list_date)
        """)
        db.execute("CREATE TEMP TABLE raw AS SELECT '501022.SH' AS ts_code")
        db.execute("CREATE TEMP TABLE silver AS SELECT '501028.SH' AS ts_code")
        coverage = audit_etf_daily_basic_coverage(
            db,
            raw_relation_sql="raw",
            silver_relation_sql="silver",
            basic_relation_sql="basic",
            partition_key=PARTITION,
            full_day_suspended_codes=("501067.SH",),
            include_missing_codes=True,
        )
    assert coverage.expected_code_count == 3
    assert coverage.raw_missing_codes == ("501028.SH", "501222.SH")
    assert coverage.silver_missing_codes == ("501022.SH", "501222.SH")
    assert set(coverage.raw_missing_codes) & set(coverage.silver_missing_codes) == {
        "501222.SH"
    }


def test_stage_three_baseline_requires_correct_before_count():
    with pytest.raises(CoverageInputError):
        coverage_baseline(
            {
                **BASELINE,
                "fund_daily_coverage_verification": {
                    "schema_version": 1,
                    "verification_status": "evaluated",
                    "trade_date": PARTITION,
                    "eligible_before_no_trade_count": 65,
                    "no_trade_count": 2,
                },
            },
            DAY,
        )


@pytest.mark.parametrize(
    ("source", "response_options", "status", "reason"),
    [
        (
            SSE_DAYK,
            {"queried_at": datetime.fromisoformat("2026-12-09T14:23:00+08:00")},
            "unverified",
            "request_before_close",
        ),
        (SSE_DAYK, {"volume": None}, "unverified", "invalid_exchange_response"),
        (
            SSE_DAYK,
            {"volume": 10, "amount": 10},
            "traded",
            "positive_daily_volume_or_amount",
        ),
        (SZSE_REPORT, {}, "unverified", "needs_exact_szse_snapshot"),
        (
            SZSE_SNAPSHOT,
            {"queried_at": datetime.fromisoformat("2026-12-09T15:30:00+08:00")},
            "unverified",
            "request_before_close",
        ),
        (
            SZSE_REPORT,
            {"report_volume": "10,748.92", "report_amount": "45,644.25"},
            "traded",
            "positive_daily_volume_or_amount",
        ),
        (
            SZSE_SNAPSHOT,
            {"volume": 2, "amount": 1.25},
            "traded",
            "positive_exact_snapshot",
        ),
        (
            SZSE_SNAPSHOT,
            {"volume": 120, "amount": 101},
            "unverified",
            "conflicting_exchange_evidence",
        ),
        (
            SZSE_SNAPSHOT,
            {"market_time": "14:59:00"},
            "unverified",
            "snapshot_before_close",
        ),
    ],
)
def test_source_evidence_contract(source, response_options, status, reason):
    request = exchange_request(source, SSE if source == SSE_DAYK else SZSE, DAY, 6)
    result = classify_response(request, _response(request, **response_options), {})
    assert (result.status, result.reason) == (status, reason)
