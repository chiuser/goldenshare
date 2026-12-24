"""The historical exception is bounded by date, source release and trading session."""

import hashlib
from copy import deepcopy
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from orchestrator.defs.confirmed_business_facts import (
    ConfirmedFactsError,
    FactType,
    connect_confirmed_facts,
    find_effective_facts,
    fund_trade_fact_id,
    read_latest_fund_trade_facts,
    record_fund_trade_fact,
    record_today_fund_trade,
    revoke_fund_trade_fact,
)
from orchestrator.defs.fund_daily_coverage import evaluate_fund_daily_coverage
from orchestrator.defs.fund_daily_minute_evidence import (
    closes_at_three,
    valid_minute_receipt,
)
from orchestrator.defs.io.etf_daily_silver_writer import EtfDailyCoverageAudit
from orchestrator.maintenance import fund_daily_minute_history as history
from tests import test_confirmed_business_facts as fixtures

registry = fixtures.registry
registry_urls = fixtures.registry_urls
DAY = date(2026, 12, 21)
CODE = "160135.SZ"


def receipt():
    # Same field names and per-frequency check contracts as the published 21 Dec files.
    proofs = {}
    for freq, count in [(1, 241), (5, 49), (15, 17), (30, 9), (60, 5)]:
        proof = {"rows": count, "vol": 0, "amount": 0}
        for layer, names in [
            ("raw", ("file_contract", "request_scope", "bar_domain")),
            ("silver", ("file_contract", "raw_equivalence")),
        ]:
            proof[layer] = {
                "sha256": "f" * 64, "materialization_id": 100 + freq,
                "checks": {f"{layer}_etf_mins_{freq}m_{name}_check": i
                           for i, name in enumerate(names, 1)},
            }
        proofs[str(freq)] = proof
    return ({
        "source": "etf_mins_history", "ts_code": CODE, "trade_date": "2026-12-21",
        "trade_status": "no_trade",
        "report_sha256": "7c3083cbb9c90d3ef8067dd51d472d6734c701240856b914d71bc605a0842c75",
        "basic_reference_fingerprint": "d" * 64,
        "raw_materialization_id": 7, "silver_materialization_id": 8,
        "clock_policy": "etf_mins_gap_policy_v1", "frequencies": proofs,
    },)


def test_only_approved_days_and_sessions():
    assert closes_at_three(DAY, CODE) and closes_at_three(DAY, "501001.SH")
    assert closes_at_three(date(2026, 12, 23), "502001.SH")
    for code in ("159895.SZ", "511670.SH", "511920.SH", "511950.SH", "511970.SH",
                 "511830.SH", "511910.SH", "511930.SH", "511960.SH", "511980.SH"):
        assert not closes_at_three(DAY, code)
    assert not closes_at_three(date(2026, 12, 24), CODE)
    with pytest.raises(history.CoverageInputError):
        history.observations(None, date(2026, 12, 18), None)


def test_zero_needs_every_exact_timestamp_and_explicit_zero(tmp_path):
    # Native 60min clock domain per ETF minute policy. Bad rows deliberately
    # include the observed tiny Dec 22 trade size, as well as null and net zero.
    path = tmp_path / "bars.parquet"
    clocks = ("09:30", "10:30", "11:30", "14:00", "15:00")
    clean = [[datetime.fromisoformat(f"2026-12-21T{t}"), "60min", 0, 0.0] for t in clocks]
    cases = {"clean": clean, "missing": clean[:-1], "duplicate": clean[:4] + clean[:1]}
    for key, col, value in [
        ("wrong_day", 0, datetime.fromisoformat("2026-12-22T15:00")), ("wrong_freq", 1, "5min"),
        ("wrong_clock", 0, datetime.fromisoformat("2026-12-21T14:59")), ("freq_null", 1, None),
        ("missing_time", 0, None), ("quantity", 2, 4), ("amount", 3, 8.52),
        ("null_qty", 2, None), ("null_amt", 3, None), ("negative", 2, -1),
    ]:
        cases[key] = deepcopy(clean)
        cases[key][-1][col] = value
    cases["net_zero"] = deepcopy(clean)
    cases["net_zero"][0][2], cases["net_zero"][1][2] = 4, -4
    with history.AuditDuckDB(tmp_path).connect() as db:
        db.execute("CREATE TABLE bars(ts_code VARCHAR,trade_time TIMESTAMP,freq VARCHAR,vol BIGINT,amount DOUBLE)")
        db.executemany("INSERT INTO bars VALUES (?,?,?,?,?)",
                       [[key, *row] for key, rows in cases.items() for row in rows])
        db.execute(f"COPY bars TO '{path}' (FORMAT PARQUET)")
        assert history._zero_codes(db, path, DAY, 60, list(cases)) == {"clean"}


def test_publication_requires_matching_file_and_passed_target(tmp_path):
    path = tmp_path / "raw"
    path.write_bytes(b"raw")
    fields = {"basic_reference_fingerprint": "d" * 64, "file_sha256": hashlib.sha256(b"raw").hexdigest()}
    asset = SimpleNamespace(metadata={k: SimpleNamespace(value=v) for k, v in fields.items()})
    target = SimpleNamespace(storage_id=42)
    result = SimpleNamespace(passed=True, target_materialization_data=target)
    event = SimpleNamespace(
        materialization=SimpleNamespace(asset_materialization=asset, storage_id=42),
        checks={"check": SimpleNamespace(id=43, evaluation=result)},
    )

    def read():
        return history._publication(event, ("check",), path, "d" * 64, None)

    assert read()["checks"] == {"check": 43}
    target.storage_id = 41
    with pytest.raises(history.CoverageInputError):
        read()
    target.storage_id = 42
    result.passed = False
    with pytest.raises(history.CoverageInputError):
        read()
    result.passed = True
    path.write_bytes(b"other")
    with pytest.raises(history.CoverageInputError):
        read()


def test_tampered_receipt_and_auto_registration_rejected():
    assert valid_minute_receipt(receipt(), DAY, CODE)
    with pytest.raises(ConfirmedFactsError, match="只接受交易所"):
        record_today_fund_trade(day=DAY, code=CODE, evidence=receipt())
    bad = receipt()
    del bad[0]["frequencies"]["5"]
    assert not valid_minute_receipt(bad, DAY, CODE)
    for field, value in (("amount", None), ("vol", 4), ("rows", 240), ("raw", {})):
        bad = receipt()
        bad[0]["frequencies"]["1"][field] = value
        assert not valid_minute_receipt(bad, DAY, CODE)
    assert not valid_minute_receipt(receipt(), DAY, "160143.SZ")


def test_registration_resume_coverage_and_exchange_correction(registry):
    evidence = receipt()
    write = history._write_trade_observation
    assert write(DAY, CODE, evidence)["status"] == "confirm"
    assert write(DAY, CODE, evidence)["status"] == "reused"
    different = receipt()
    different[0]["frequencies"]["1"]["raw"]["sha256"] = "0" * 64
    with pytest.raises(ConfirmedFactsError):
        write(DAY, CODE, different)

    def evaluate(raw_id=7, basic="d" * 64, silver=(CODE,)):
        coverage = EtfDailyCoverageAudit(2, 1, 1, len(silver), 0, 0, (), (CODE,), silver)
        with connect_confirmed_facts() as db:
            return evaluate_fund_daily_coverage(
                coverage, DAY, raw_id, 8,
                lambda day, codes: read_latest_fund_trade_facts(db, day, codes),
                basic_reference_fingerprint=basic,
            )

    outcome = evaluate()
    assert outcome["raw"]["expected_count"] == outcome["silver"]["actual_count"] == 1
    assert outcome["evidence_refs"][0]["evidence_source"] == "etf_mins_history"
    assert evaluate(raw_id=9)["raw"]["pending_count"] == 1
    assert evaluate(basic="a" * 64)["silver"]["pending_count"] == 1
    assert evaluate(silver=())["raw"]["confirmed_missing_count"] == 1
    fact_id = fund_trade_fact_id(DAY, CODE)
    with connect_confirmed_facts(writable=True) as db:
        revoke_fund_trade_fact(db, fact_id=fact_id, expected_revision=1, reason="撤销测试")
    assert evaluate()["silver"]["pending_count"] == 1
    with pytest.raises(ConfirmedFactsError):
        write(DAY, CODE, evidence)
    # Storage-layer transition only. The exchange report parser has separate contract tests.
    with connect_confirmed_facts(writable=True) as db:
        fact, status = record_fund_trade_fact(
            db, day=DAY, code=CODE, expected_revision=2,
            evidence=({"source": "szse_snapshot", "trade_status": "traded"},),
        )
        assert (status, fact.revision, fact.fact_type) == ("correct", 3, FactType.FUND_DAILY_EXCHANGE_TRADE)
        assert not find_effective_facts(
            db, subject_type="listed_fund", fact_types=(FactType.FUND_DAILY_MINUTE_ZERO,),
            window_start=DAY, window_end_exclusive=date(2026, 12, 22),
        )
