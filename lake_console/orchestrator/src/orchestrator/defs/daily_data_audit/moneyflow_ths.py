"""Read the frozen THS stock scope and field counts without reopening lake files."""

import re

from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.run_contracts.moneyflow_automation import (
    STOCK_THS_MONEYFLOW_AUTOMATION as THS,
)
from orchestrator.defs.run_contracts.moneyflow_daily import (
    THS_FLOW_FIELDS,
    THS_SOURCE_NOTICE_FIELDS,
)

THS_ASSETS = (THS.raw_asset, THS.silver_asset)


def _column_counts(counts, labels):
    return (
        isinstance(counts, dict)
        and counts.keys() == labels.keys()
        and all(type(n) is int and n >= 0 for n in counts.values())
    )


def _nonempty_counts(counts, labels):
    return "、".join(
        f"{label} {counts[key]} 条" for key, label in labels.items() if counts[key]
    )


def ths_stock_coverage(day, version, fields, check):
    """A historical check may supply the same proof only when the publication omitted it."""
    if not version or not check or not check.evaluation.passed:
        return None
    key = "moneyflow_ths_coverage"
    proof = fields[key] if key in fields else metadata(check.evaluation).get(key)
    if not isinstance(proof, dict) or proof.get("trade_date") != day.isoformat():
        return None
    expected = proof.get("expected_count")
    suspended = proof.get("suspended_count")
    affected = proof.get("flow_null_stock_count")
    flow = proof.get("flow_null_counts")
    notices = proof.get("source_null_counts")
    rows = fields.get("dagster/row_count")
    missing = fields.get("missing_record_codes")
    if (
        proof.get("file_sha256") != version
        or not isinstance(proof.get("expected_sha256"), str)
        or not re.fullmatch("[0-9a-f]{64}", proof["expected_sha256"])
        or not isinstance(missing, list)
        or not all(
            type(n) is int and n >= 0 for n in (expected, rows, suspended, affected)
        )
        or not expected
        or rows - suspended != expected - len(missing)
        or not _column_counts(flow, THS_FLOW_FIELDS)
        or not _column_counts(notices, THS_SOURCE_NOTICE_FIELDS)
        or not max(flow.values())
        <= affected
        <= min(sum(flow.values()), rows - suspended)
    ):
        return None

    actual = rows - suspended
    message = f"沪深应有 {expected} 只股票，实到 {actual} 只"
    if suspended:
        message += f"，另保留全天停牌股票 {suspended} 只"
    if missing:
        message += f"，缺 {len(missing)} 只"
    if affected:
        message += f"。{affected} 只股票的资金流向字段为空（{_nonempty_counts(flow, THS_FLOW_FIELDS)}）"
    else:
        message += "。已覆盖股票的八个资金流向字段均有值"
    if notice := _nonempty_counts(notices, THS_SOURCE_NOTICE_FIELDS):
        message += f"。源端空值提示（{notice}），不影响齐备判断"
    return {
        "status": "gap" if missing or affected else "complete",
        "reason": {
            "code": "missing_or_extra_keys"
            if missing
            else "missing_values"
            if affected
            else "check_passed",
            "message": message,
        },
        "expected_count": expected,
        "actual_count": actual,
        "missing_count": len(missing),
        "extra_count": 0,
        "samples": [{"ts_code": code, "change": "missing"} for code in missing[:10]],
    }
