"""Bounded same-day source probe for major-index minute Raw automation."""

from dataclasses import dataclass
from datetime import datetime

from orchestrator.defs.resources import TushareResource, TushareResult
from orchestrator.defs.run_contracts.major_index_mins import (
    MAJOR_INDEX_MINS_DAILY_CODES,
    MAJOR_INDEX_MINS_PAGE_LIMIT,
    MAJOR_INDEX_MINS_SOURCE_COLUMNS,
    major_index_mins_exchange_for_code,
    major_index_mins_session_times,
    normalize_major_index_mins_source_freq,
    normalize_major_index_mins_trade_date,
)
from orchestrator.defs.tushare_request_policy import (
    TushareRequestPolicy,
    execute_bounded_code_pages,
)


@dataclass(frozen=True, slots=True)
class MajorIndexMinsSourceProbeResult:
    trade_date: str
    source_freq: str
    ready: bool
    reason_code: str
    expected_code_count: int
    returned_code_count: int
    request_count: int
    retry_count: int
    elapsed_ms: float


def _extract_rows(result: TushareResult):
    if not result.rows and not result.columns:
        return ()
    if tuple(result.columns) != MAJOR_INDEX_MINS_SOURCE_COLUMNS:
        raise ValueError("source_probe_schema_drift")
    return tuple(dict(row) for row in result.rows)


def probe_major_index_mins_source(
    *,
    tushare: TushareResource,
    trade_date: str,
    request_policy: TushareRequestPolicy,
    source_freq: str = "1min",
    full_session: bool = False,
) -> MajorIndexMinsSourceProbeResult:
    """Check one frequency, using the full daily session only during recovery."""

    normalized_date = normalize_major_index_mins_trade_date(trade_date)
    normalized_freq = normalize_major_index_mins_source_freq(source_freq)
    probe_time = f"{normalized_date} 15:00:00"
    result = execute_bounded_code_pages(
        codes=MAJOR_INDEX_MINS_DAILY_CODES,
        request_page=lambda code, offset: tushare.call(
            "idx_mins",
            {
                "ts_code": code,
                "freq": normalized_freq,
                "start_date": f"{normalized_date} 00:00:00" if full_session else probe_time,
                "end_date": f"{normalized_date} 23:59:59" if full_session else probe_time,
                "limit": MAJOR_INDEX_MINS_PAGE_LIMIT,
                "offset": offset,
            },
            MAJOR_INDEX_MINS_SOURCE_COLUMNS,
        ),
        extract_rows=_extract_rows,
        page_size=MAJOR_INDEX_MINS_PAGE_LIMIT,
        policy=request_policy,
        row_key=lambda row: (row.get("ts_code"), row.get("trade_time")),
    )
    returned_codes: set[str] = set()
    contract_failed = False
    for requested_code, rows in result.rows_by_code.items():
        observed = set()
        for row in rows:
            code = str(row.get("ts_code", "")).strip().upper()
            frequency = str(row.get("freq", "")).strip()
            trade_time = str(row.get("trade_time", "")).strip()
            if (
                code != requested_code
                or frequency != normalized_freq
                or not trade_time.startswith(normalized_date)
                or (not full_session and not trade_time.endswith("15:00:00"))
            ):
                contract_failed = True
                break
            if full_session:
                try:
                    observed.add(str(datetime.fromisoformat(trade_time)))
                except ValueError:
                    contract_failed = True
                    break
        else:
            if full_session:
                times = major_index_mins_session_times(
                    exchange=major_index_mins_exchange_for_code(requested_code),
                    source_freq=normalized_freq,
                )
                expected = {f"{normalized_date} {time}" for time in times}
                if observed != expected or len(rows) != len(expected):
                    continue
            returned_codes.add(requested_code)

    expected_codes = set(MAJOR_INDEX_MINS_DAILY_CODES)
    ready = (
        result.ready
        and not contract_failed
        and returned_codes == expected_codes
        and not result.empty_codes
    )
    if not result.ready:
        reason_code = "source_probe_request_failed"
    elif contract_failed:
        reason_code = "source_probe_contract_failed"
    elif returned_codes != expected_codes or result.empty_codes:
        reason_code = "source_probe_incomplete"
    else:
        reason_code = "ready"
    return MajorIndexMinsSourceProbeResult(
        trade_date=normalized_date,
        source_freq=normalized_freq,
        ready=ready,
        reason_code=reason_code,
        expected_code_count=len(expected_codes),
        returned_code_count=len(returned_codes),
        request_count=result.request_count,
        retry_count=result.retry_count,
        elapsed_ms=round(result.elapsed_ms, 3),
    )


__all__ = ["MajorIndexMinsSourceProbeResult", "probe_major_index_mins_source"]
