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
REPORT_SHA256 = {
    date(2026, 12, 21): "7c3083cbb9c90d3ef8067dd51d472d6734c701240856b914d71bc605a0842c75",
    date(2026, 12, 22): "aa70243bc7992c690271c38ae0006d20c50c2899cd31c329cff865fc6980ca54",
    date(2026, 12, 23): "e789490e167ac276484904985234a5d055386b368cd34bfc84b9eb85c3a0a65b",
}
POLICY = get_etf_mins_raw_decision_policy(ETF_MINS_RAW_APPROVED_POLICY_VERSION)
CLOCKS = {f: POLICY.expected_clock_times(f"{f}min") for f in ETF_MINS_ASSET_FREQS}


def closes_at_three(day: date, code: str) -> bool:
    return day in REPORT_SHA256 and bool(re.fullmatch(r"(16[0-9]{4}\.SZ|50[12][0-9]{3}\.SH)", code))


def _positive_id(value) -> bool:
    return type(value) is int and value > 0


def _digest(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def valid_minute_receipt(entries: tuple, day: date, code: str) -> bool:
    """Validate the stored observation without consulting live quotes on every check."""
    if not closes_at_three(day, code) or len(entries) != 1 or not isinstance(entries[0], dict):
        return False
    entry = entries[0]
    try:
        if (
            entry["source"] != MINUTE_SOURCE or entry["trade_status"] != "no_trade"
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
