"""DG definition and Raw column contract for the margin dataset."""

from datetime import date, time

from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.tushare_download.contracts.margin import MARGIN_CONTRACT
from orchestrator.tushare_download.source_contract import SourceKind

MARGIN_ASSET = "raw_tushare_margin"
MARGIN_JOB = "raw_tushare_margin_update_job"
MARGIN_HISTORY_JOB = "raw_tushare_margin_history_backfill_job"
MARGIN_PARTITIONS = "cn_a_margin_trade_days"
MARGIN_DATA_CONTRACT = "tushare_margin_by_date"
MARGIN_SOURCE_DOC = (
    "docs/sources/tushare/股票数据/两融及转融通/0058_融资融券交易汇总.md"
)
MARGIN_CHECKS = (
    "raw_tushare_margin_source_contract_check",
    "raw_tushare_margin_partition_coverage_check",
)
MARGIN_BSE_FIRST_TRADE_DAY = "2023-02-13"
MARGIN_HISTORY_START = "2013-01-04"
MARGIN_DAILY_START = "2026-11-27"
MARGIN_PROBE_START = time(8, 30)
MARGIN_PROBE_END = time(9, 30)
MARGIN_INTERVAL_SECONDS = 300

RAW_MARGIN_SCHEMA = tuple(
    ColumnContract(
        field.name,
        "VARCHAR" if field.source_kind == SourceKind.STRING else "DOUBLE",
        field.description,
    )
    for field in MARGIN_CONTRACT.fields
)
MARGIN_COLUMN_TYPES = {column.name: column.type for column in RAW_MARGIN_SCHEMA}
MARGIN_FIELDS = tuple(MARGIN_COLUMN_TYPES)


def margin_exchanges_for_day(partition_key: str) -> tuple[str, ...]:
    if partition_key < MARGIN_BSE_FIRST_TRADE_DAY:
        return ("SSE", "SZSE")
    return ("BSE", "SSE", "SZSE")


def margin_source_day(partition_key: str) -> str:
    day = date.fromisoformat(partition_key)
    if day.isoformat() != partition_key:
        raise ValueError("margin partition must use YYYY-MM-DD")
    return day.strftime("%Y%m%d")
