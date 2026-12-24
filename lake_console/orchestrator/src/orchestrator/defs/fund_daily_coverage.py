"""Classify the two fund daily coverage sets and validate their Check metadata."""

from datetime import date, datetime, time, timedelta

from orchestrator.defs.confirmed_business_facts import (
    LISTED_FUND,
    SHANGHAI,
    TRADE_FACT_TYPES,
    ConfirmedFactsError,
    FactType,
    fund_trade_fact_id,
    validate_etf_code,
)
from orchestrator.defs.fund_daily_exchange_evidence import registered_trade_status
from orchestrator.defs.fund_daily_minute_evidence import (
    MINUTE_SOURCE,
    closes_at_three,
    valid_minute_receipt,
)
from orchestrator.defs.io.etf_daily_silver_writer import EtfDailyCoverageAudit
from orchestrator.defs.run_contracts.etf_daily import ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT


def _classify_trade_fact(
    day, code, fact, basic_reference_fingerprint, raw_id, silver_id,
) -> tuple[str | None, str]:
    if fact is None:
        return None, "no_trade_evidence"
    midnight = datetime.combine(day, time.min, tzinfo=SHANGHAI)
    if (
        fact.fact_id != fund_trade_fact_id(day, code)
        or fact.subject_key != code
        or fact.subject_type != LISTED_FUND
        or fact.fact_type not in TRADE_FACT_TYPES
        or fact.time_precision != "day"
        or fact.effective_from != midnight
        or fact.effective_until != midnight + timedelta(days=1)
    ):
        return None, "invalid_trade_evidence"
    if fact.action == "revoke":
        return None, "trade_evidence_revoked"
    if fact.fact_type == FactType.FUND_DAILY_MINUTE_ZERO:
        if not valid_minute_receipt(fact.evidence, day, code):
            return None, "invalid_trade_evidence"
        receipt = fact.evidence[0]
        if (
            receipt["basic_reference_fingerprint"] != basic_reference_fingerprint
            or receipt["raw_materialization_id"] != raw_id
            or receipt["silver_materialization_id"] != silver_id
        ):
            return None, "invalid_trade_evidence"
        return "no_trade", ""
    status = registered_trade_status(
        fact.evidence, day, code, basic_reference_fingerprint=basic_reference_fingerprint,
    )
    return status, "invalid_trade_evidence"


def evaluate_fund_daily_coverage(
    coverage: EtfDailyCoverageAudit,
    day: date,
    raw_id: int,
    silver_id: int,
    read_facts,
    *,
    basic_reference_fingerprint: str | None = None,
) -> dict:
    raw, silver = set(coverage.raw_missing_codes), set(coverage.silver_missing_codes)
    candidates = sorted(raw & silver)
    read_status = "not_needed"
    facts = {}
    if candidates:
        try:
            read_status = "read"
            facts = read_facts(day, candidates)
        except ConfirmedFactsError:
            read_status = "unavailable"
    references, pending, traded = [], [], []
    zero_count = 0
    for code in candidates:
        fact = facts.get(code)
        status, reason = _classify_trade_fact(
            day, code, fact, basic_reference_fingerprint, raw_id, silver_id,
        )
        if status is None:
            pending.append(
                (
                    code,
                    "trade_evidence_unavailable"
                    if read_status == "unavailable"
                    else reason,
                )
            )
        else:
            references.append(
                {
                    "ts_code": code,
                    "trade_status": status,
                    "fact_id": fact.fact_id,
                    "revision": fact.revision,
                }
            )
            if fact.fact_type == FactType.FUND_DAILY_MINUTE_ZERO:
                references[-1]["evidence_source"] = MINUTE_SOURCE
            if status == "no_trade":
                zero_count += 1
            else:
                traded.append((code, "confirmed_traded"))

    expected = coverage.expected_code_count - zero_count
    raw_extra = [
        sample
        for sample in coverage.failure_samples
        if sample["reason_code"] == "RAW_EXTRA_CODE"
    ]
    silver_extra = [
        sample
        for sample in coverage.failure_samples
        if sample["reason_code"] == "SILVER_EXTRA_CODE"
    ]

    def layer(single, reason, extra_count, extra_samples) -> dict:
        sample_pairs = sorted((code, reason) for code in single) + traded + pending
        samples = [
            {"ts_code": code, "reason_code": label}
            for code, label in sample_pairs[:ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT]
        ]
        return {
            "expected_count": expected,
            "actual_count": expected - len(single) - len(traded) - len(pending),
            "confirmed_missing_count": len(single) + len(traded),
            "pending_count": len(pending),
            "extra_count": extra_count,
            "samples": (samples + extra_samples)[:ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT],
        }

    return {
        "schema_version": 1,
        "trade_date": day.isoformat(),
        "verification_status": "evaluated",
        "raw_materialization_id": raw_id,
        "silver_materialization_id": silver_id,
        "eligible_before_no_trade_count": coverage.expected_code_count,
        "no_trade_count": zero_count,
        "evidence_read_status": read_status,
        "raw": layer(
            raw - silver, "raw_only_missing", coverage.raw_extra_code_count, raw_extra
        ),
        "silver": layer(
            silver - raw,
            "silver_only_missing",
            coverage.silver_extra_code_count,
            silver_extra,
        ),
        "evidence_refs": references,
    }


def valid_fund_daily_groups(value: dict, fields: dict, day: date) -> bool:
    """Reject ambiguous or partial metadata before the daily audit adopts counts."""
    try:
        before = value["eligible_before_no_trade_count"]
        zero = value["no_trade_count"]
        layers = tuple(value[name] for name in ("raw", "silver"))
        counts = (
            "expected_count",
            "actual_count",
            "confirmed_missing_count",
            "pending_count",
            "extra_count",
        )
        refs = value["evidence_refs"]
        if not isinstance(refs, list) or not all(
            type(number) is int and number >= 0
            for number in (
                before,
                zero,
                *(layer[name] for layer in layers for name in counts),
            )
        ):
            return False
        if any(
            layer["expected_count"] != before - zero
            or layer["expected_count"] != sum(layer[name] for name in counts[1:4])
            or not isinstance(layer["samples"], list)
            or len(layer["samples"]) > ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT
            or any(
                not validate_etf_code(sample["ts_code"])
                or not isinstance(sample["reason_code"], str)
                for sample in layer["samples"]
            )
            for layer in layers
        ):
            return False
        seen = set()
        traded = 0
        for ref in refs:
            code = validate_etf_code(ref["ts_code"])
            if (
                code in seen
                or ref["fact_id"] != fund_trade_fact_id(day, code)
                or type(ref["revision"]) is not int
                or ref["revision"] <= 0
                or ref["trade_status"] not in {"traded", "no_trade"}
                or ("evidence_source" in ref and (
                    ref["evidence_source"] != MINUTE_SOURCE
                    or ref["trade_status"] != "no_trade" or not closes_at_three(day, code)
                ))
            ):
                return False
            seen.add(code)
            traded += ref["trade_status"] == "traded"
        raw, silver = layers
        pending = raw["pending_count"]
        read_status = value["evidence_read_status"]
        return (
            len(refs) - traded == zero
            and pending == silver["pending_count"]
            and all(traded <= layer["confirmed_missing_count"] for layer in layers)
            and read_status in {"not_needed", "read", "unavailable"}
            and (read_status != "not_needed" or not (refs or pending))
            and (read_status != "unavailable" or not refs)
            and raw["expected_count"] == fields["expected_code_count"]
            and raw["actual_count"] == fields["raw_matching_code_count"]
            and silver["confirmed_missing_count"] + pending
            == fields["missing_expected_code_count"]
            and silver["extra_count"] == fields["silver_extra_code_count"]
        )
    except (KeyError, TypeError, ValueError):
        return False
