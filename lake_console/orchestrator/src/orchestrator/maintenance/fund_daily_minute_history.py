"""Reconcile only the three archived December fund reports with ETF minute bars."""

import argparse
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from orchestrator.defs import paths
from orchestrator.defs.bootstrap.daily_basic_event_instance import (
    daily_basic_event_instance,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.confirmed_business_facts import (
    SHANGHAI,
    FactType,
    connect_confirmed_facts,
    read_latest_fund_trade_facts,
)
from orchestrator.defs.confirmed_business_facts_cli import _write_trade_observation
from orchestrator.defs.daily_data_audit.evidence import load_evidence, metadata
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.fund_daily_minute_evidence import (
    CLOCKS,
    POLICY,
    REPORT_SHA256,
    minute_source,
)
from orchestrator.defs.run_contracts.etf_mins import (
    raw_etf_mins_check_names,
    silver_etf_mins_check_names,
)
from orchestrator.maintenance.etf_daily_no_trade_inputs import (
    AuditDuckDB,
    CoverageInputError,
    assert_file_versions,
    read_coverage,
)
from orchestrator.maintenance.fund_daily_trade_report import read_fund_trade_report

ARCHIVE = Path.home() / ".goldenshare/dagster_artifacts/fund_daily_trade/history-20261224"
ROOT = Path(paths.DEFAULT_LAKE_ROOT)


def _archived_candidates(day, inputs):
    report_file = ARCHIVE / day.isoformat() / "report.json"
    body = report_file.read_bytes()
    if hashlib.sha256(body).hexdigest() != REPORT_SHA256[day]:
        raise CoverageInputError("原交易所报告摘要不匹配。")
    if read_fund_trade_report(report_file, day, lake_root=ROOT):
        raise CoverageInputError("已有交易所结论，不能按分钟线登记。")
    report = json.loads(body)
    return _match_candidates(day, inputs, report)


def _match_candidates(day, inputs, report):
    original = report["inputs"].copy()
    # A later coverage-only check changes these two identifiers and no file inputs.
    for field in ("coverage_check_record_id", "coverage_check_run_id"):
        original[field] = inputs.identity[field]
    # read_coverage has verified every referenced suspension against its registry revision.
    suspended = set()
    refs = inputs.identity["confirmed_business_fact_versions"]
    if day == date(2026, 12, 21) and any(r["ts_code"] == "159895.SZ" for r in refs):
        suspended.add("159895.SZ")
        previous = original["confirmed_business_fact_versions"]
        if [r for r in refs if r["ts_code"] not in suspended] != previous or len(refs) != len(previous) + 1:
            raise CoverageInputError("除公告确认的 159895.SZ 外还有停牌变动。")
        original["confirmed_business_fact_versions"] = refs
    if (
        original != inputs.identity
        or not original["source_parity_check"]["passed"]
        or set(report["raw_missing_codes"]) - suspended != set(inputs.coverage.raw_missing_codes)
        or set(report["silver_missing_codes"]) - suspended != set(inputs.coverage.silver_missing_codes)
    ):
        raise CoverageInputError("日线、名单、停牌或共同缺码与原报告不一致。")
    return {
        item["ts_code"] for item in report["candidates"]
        if item["status"] == "unverified" and item["reason_code"] == "target_day_missing"
        and minute_source(day, item["ts_code"])
    }


def _zero_codes(db, path, day, freq, candidates):
    # Compare the ordered multiset, including the opening bar and the lunch break.
    expected = [datetime.fromisoformat(f"{day}T{clock}") for clock in CLOCKS[freq]]
    rows = db.execute(
        """
        SELECT ts_code, list(trade_time ORDER BY trade_time)
        FROM read_parquet(?, hive_partitioning=false)
        WHERE ts_code IN (SELECT unnest(?))
        GROUP BY ts_code
        HAVING count(*) = ? AND count(*) FILTER (
            WHERE (freq = ? AND vol = 0 AND amount = 0) IS NOT TRUE
        ) = 0
        """,
        [str(path), sorted(candidates), len(expected), f"{freq}min"],
    ).fetchall()
    return {code for code, times in rows if times == expected}


def _publication(event, names, path, fingerprint, raw_digest):
    if not event or not event.materialization:
        raise CoverageInputError(f"缺少分钟线发布记录 {path}")
    record = event.materialization
    fields = metadata(record.asset_materialization)
    checks = {}
    for name in names:
        check = event.checks.get(name)
        evaluation = check.evaluation if check else None
        if (
            not evaluation or not evaluation.passed
            or not evaluation.target_materialization_data
            or evaluation.target_materialization_data.storage_id != record.storage_id
        ):
            raise CoverageInputError(f"分钟线同版检查未通过 {name}")
        checks[name] = check.id
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (
        fields.get("basic_reference_fingerprint") != fingerprint
        or fields.get("silver_sha256" if raw_digest else "file_sha256") != digest
        or (raw_digest and fields.get("raw_sha256") != raw_digest)
    ):
        raise CoverageInputError(f"分钟线文件、输入或名单版本不一致 {path}")
    return {"sha256": digest, "materialization_id": record.storage_id, "checks": checks}


def observations(instance, day: date, temp: Path) -> tuple[dict, list[str]]:
    if day not in REPORT_SHA256:
        raise CoverageInputError("交易日不在批准的三日范围内。")
    inputs = read_coverage(instance, day, ROOT, temp)
    eligible = _archived_candidates(day, inputs)
    keys = {f"{layer}_etf_mins_{f}m" for layer in ("raw", "silver") for f in CLOCKS}
    targets = tuple(t for t in targets_for_day(day, {day: True}) if t.asset_key in keys)
    events = load_evidence(instance, targets, day, datetime.now(SHANGHAI))
    fingerprint = inputs.identity["basic_reference"]["reference_fingerprint"]
    frequencies, versions = {}, {}
    with AuditDuckDB(temp).connect() as db:
        for freq, clocks in CLOCKS.items():
            proof = {}
            for layer, get_path, check_names in (
                ("raw", paths.raw_etf_mins_path, raw_etf_mins_check_names),
                ("silver", paths.silver_etf_mins_path, silver_etf_mins_check_names),
            ):
                path = get_path(ROOT, freq, day.isoformat())
                versions[path] = stat_version(path)
                proof[layer] = _publication(
                    events.get(f"{layer}_etf_mins_{freq}m"), check_names(freq),
                    path, fingerprint, proof["raw"]["sha256"] if layer == "silver" else None,
                )
                eligible &= _zero_codes(db, path, day, freq, inputs.candidates)
            frequencies[str(freq)] = {**proof, "rows": len(clocks), "vol": 0, "amount": 0}

    entries = {
        code: ({
            "source": minute_source(day, code), "ts_code": code, "trade_date": day.isoformat(),
            "trade_status": "no_trade", "report_sha256": REPORT_SHA256[day],
            "basic_reference_fingerprint": fingerprint,
            "raw_materialization_id": inputs.identity["raw_materialization_id"],
            "silver_materialization_id": inputs.identity["silver_materialization_id"],
            "clock_policy": POLICY.version, "frequencies": frequencies,
        },)
        for code in sorted(eligible)
    }
    with connect_confirmed_facts() as db:
        existing = read_latest_fund_trade_facts(db, day, inputs.candidates)
    for code, fact in existing.items():
        if (
            fact.fact_type != FactType.FUND_DAILY_MINUTE_ZERO or fact.action != "confirm"
            or fact.evidence != entries.get(code)
        ):
            raise CoverageInputError(f"{code} 已有不同登记或撤销记录，停止本日登记。")
    assert_file_versions(inputs.identity)
    if any(stat_version(path) != version for path, version in versions.items()):
        raise CoverageInputError("核实时分钟线文件发生变化。")
    return entries, sorted(set(inputs.candidates) - eligible)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True, choices=tuple(REPORT_SHA256))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    with daily_basic_event_instance(writable=False) as instance, TemporaryDirectory(
        dir="/private/tmp"
    ) as temp:
        entries, pending = observations(instance, args.date, Path(temp))
    print(json.dumps({"day": str(args.date), "eligible": list(entries), "pending": pending}), flush=True)
    if args.apply:
        for code, evidence in entries.items():
            print(json.dumps(_write_trade_observation(args.date, code, evidence)), flush=True)


if __name__ == "__main__":
    main()
