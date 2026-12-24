"""Receipts for the approved December fund audit, distinct from exchange quotes."""

import re
from datetime import date

from orchestrator.defs.run_contracts.etf_mins import (
    ETF_MINS_ASSET_FREQS,
    ETF_MINS_RAW_APPROVED_POLICY_VERSION,
    get_etf_mins_raw_decision_policy,
    raw_etf_mins_check_names,
    silver_etf_mins_check_names,
)

MINUTE_SOURCE = "etf_mins_history"
OPERATOR_SOURCE = "etf_mins_operator_decision"
MINUTE_SOURCES = (MINUTE_SOURCE, OPERATOR_SOURCE)
OPERATOR_REASON = "按管理员决定作零成交处理，盘后成交未核实"
# Only the ten missing fund-days approved on 24 December, never an exchange-wide rule.
OPERATOR_CODES = {
    date(2026, 12, 21): {"511670.SH"},
    date(2026, 12, 22): {"511670.SH", "511920.SH", "511950.SH", "511970.SH"},
    date(2026, 12, 23): {"511830.SH", "511910.SH", "511930.SH", "511960.SH", "511980.SH"},
}
REPORT_SHA256 = {
    date(2026, 12, 21): "7c3083cbb9c90d3ef8067dd51d472d6734c701240856b914d71bc605a0842c75",
    date(2026, 12, 22): "aa70243bc7992c690271c38ae0006d20c50c2899cd31c329cff865fc6980ca54",
    date(2026, 12, 23): "e789490e167ac276484904985234a5d055386b368cd34bfc84b9eb85c3a0a65b",
}
POLICY = get_etf_mins_raw_decision_policy(ETF_MINS_RAW_APPROVED_POLICY_VERSION)
CLOCKS = {f: POLICY.expected_clock_times(f"{f}min") for f in ETF_MINS_ASSET_FREQS}


def closes_at_three(day: date, code: str) -> bool:
    return day in REPORT_SHA256 and bool(re.fullmatch(r"(16[0-9]{4}\.SZ|50[12][0-9]{3}\.SH)", code))


def minute_source(day: date, code: str) -> str | None:
    if closes_at_three(day, code):
        return MINUTE_SOURCE
    if code in OPERATOR_CODES.get(day, ()):
        return OPERATOR_SOURCE
    return None


def _positive_id(value) -> bool:
    return type(value) is int and value > 0


def _digest(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def valid_minute_receipt(entries: tuple, day: date, code: str) -> bool:
    """Validate the stored observation without consulting live quotes on every check."""
    source = minute_source(day, code)
    if not source or len(entries) != 1 or not isinstance(entries[0], dict):
        return False
    entry = entries[0]
    try:
        if (
            entry["source"] != source or entry["trade_status"] != "no_trade"
            or entry["ts_code"] != code or entry["trade_date"] != day.isoformat()
            or entry["report_sha256"] != REPORT_SHA256[day]
            or not _digest(entry["basic_reference_fingerprint"])
            or not _positive_id(entry["raw_materialization_id"])
            or not _positive_id(entry["silver_materialization_id"])
            or entry["clock_policy"] != POLICY.version
            or set(entry["frequencies"]) != {str(f) for f in CLOCKS}
        ):
            return False
        for freq, clocks in CLOCKS.items():
            proof = entry["frequencies"][str(freq)]
            if (
                proof["rows"] != len(clocks)
                or type(proof["vol"]) is not int or proof["vol"] != 0
                or type(proof["amount"]) is not int or proof["amount"] != 0
            ):
                return False
            for layer, names in (
                ("raw", raw_etf_mins_check_names(freq)),
                ("silver", silver_etf_mins_check_names(freq)),
            ):
                data = proof[layer]
                checks = data["checks"]
                if (
                    not _positive_id(data["materialization_id"])
                    or not _digest(data["sha256"])
                    or set(checks) != set(names)
                    or not all(_positive_id(checks[name]) for name in names)
                ):
                    return False
    except (KeyError, TypeError):
        return False
    return True
