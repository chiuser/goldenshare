"""Run same-day exchange capture and first confirmations outside sensor evaluation."""

import fcntl
import json
import os
from datetime import date, datetime
from pathlib import Path

from orchestrator.defs.asset_guards.fund_daily_trade import pending_version
from orchestrator.defs.confirmed_business_facts import (
    SHANGHAI,
    connect_confirmed_facts,
    read_latest_fund_trade_facts,
    record_today_fund_trade,
)
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.defs.run_contracts.etf_daily import ETF_DAILY_SENSOR_WINDOW_START
from orchestrator.maintenance.etf_daily_no_trade_audit import PARTIAL, REPORT, run_audit
from orchestrator.maintenance.etf_daily_no_trade_inputs import read_coverage
from orchestrator.maintenance.fund_daily_trade_report import read_fund_trade_report


def evidence_directory(instance, day: date, version: str) -> Path:
    now = datetime.now(SHANGHAI)
    if day != now.date() or now.time() < ETF_DAILY_SENSOR_WINDOW_START:
        raise ValueError("只允许在上海时间当日 19:00 后自动取证及首次登记。")
    if pending_version(instance, day) != version:
        raise ValueError("基金日线发布内容已变更，请依据当前发布重新取证。")
    home = Path(os.environ["DAGSTER_HOME"])
    return home.parent / "dagster_artifacts" / "fund_daily_trade" / day.isoformat() / version


def capture_today(instance, day: date, version: str, final_attempt: bool) -> dict:
    output = evidence_directory(instance, day, version)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(output, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = output / REPORT
        if report.exists():
            result = json.loads(report.read_bytes())
        else:
            result = run_audit(
                instance, day, output, lake_root=Path(DEFAULT_LAKE_ROOT),
                timeout=10, lookback=5, resume=(output / PARTIAL).exists(),
                defer_failed_requests=not final_attempt,
            )
        if result["run_status"] != "complete":
            raise ValueError(result.get("reason", "部分交易所请求失败，已保留成功回执。"))
        return result["counts"]
    finally:
        os.close(fd)


def register_today(instance, day: date, version: str) -> dict:
    output = evidence_directory(instance, day, version)
    path = output / REPORT
    report = json.loads(path.read_bytes())
    current = read_coverage(instance, day, Path(DEFAULT_LAKE_ROOT), output)
    if (
        current.identity != report["inputs"]
        or list(current.coverage.raw_missing_codes) != report["raw_missing_codes"]
        or list(current.coverage.silver_missing_codes) != report["silver_missing_codes"]
    ):
        raise ValueError("日线、冻结名单、覆盖检查或缺码范围已变化，停止自动登记。")
    observations = read_fund_trade_report(path, day, lake_root=Path(DEFAULT_LAKE_ROOT))
    if not observations:
        return {"verified": 0, "pending": len(current.candidates)}
    confirmed = {}
    for code, entries in observations.items():
        fact = record_today_fund_trade(day=day, code=code, evidence=entries)
        confirmed[code] = (fact.fact_id, fact.revision)
    with connect_confirmed_facts() as db:
        saved = read_latest_fund_trade_facts(db, day, tuple(confirmed))
    if confirmed != {code: (fact.fact_id, fact.revision) for code, fact in saved.items()}:
        raise ValueError("登记后的成交事实版本核对失败。")
    return {"verified": len(confirmed), "pending": len(current.candidates) - len(confirmed)}
