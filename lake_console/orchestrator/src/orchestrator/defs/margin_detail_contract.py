"""DG Raw definition and storage contract for financing and lending details."""

from datetime import date, time

from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.tushare_download.contracts.margin_detail import MARGIN_DETAIL_CONTRACT
from orchestrator.tushare_download.source_contract import SourceKind

MARGIN_DETAIL_ASSET = "raw_tushare_margin_detail"
MARGIN_DETAIL_JOB = "raw_tushare_margin_detail_update_job"
MARGIN_DETAIL_HISTORY_JOB = "raw_tushare_margin_detail_history_backfill_job"
MARGIN_DETAIL_PARTITIONS = "cn_a_margin_detail_trade_days"
MARGIN_DETAIL_DATA_CONTRACT = "tushare_margin_detail_by_date"
MARGIN_DETAIL_SOURCE_DOC = (
    "docs/sources/tushare/股票数据/两融及转融通/0059_融资融券交易明细.md"
)
MARGIN_DETAIL_CHECKS = (
    "raw_tushare_margin_detail_source_contract_check",
    "raw_tushare_margin_detail_partition_coverage_check",
)
MARGIN_DETAIL_MARKETS = frozenset({"SH", "SZ", "BJ"})
MARGIN_DETAIL_BSE_FIRST_DAY = "2023-02-13"
MARGIN_DETAIL_HISTORY_START = "2013-01-04"
MARGIN_DETAIL_DAILY_START = "2026-11-27"
MARGIN_DETAIL_PROBE_START = time(8, 30)
MARGIN_DETAIL_PROBE_END = time(9, 30)
MARGIN_DETAIL_INTERVAL_SECONDS = 300

RAW_MARGIN_DETAIL_SCHEMA = tuple(
    ColumnContract(
        field.name,
        "VARCHAR" if field.source_kind == SourceKind.STRING else "DOUBLE",
        field.description,
    )
    for field in MARGIN_DETAIL_CONTRACT.fields
)
MARGIN_DETAIL_COLUMN_TYPES = {
    column.name: column.type for column in RAW_MARGIN_DETAIL_SCHEMA
}
MARGIN_DETAIL_FIELDS = tuple(MARGIN_DETAIL_COLUMN_TYPES)


def margin_detail_markets_for_day(day: str) -> frozenset[str]:
    return MARGIN_DETAIL_MARKETS if day >= MARGIN_DETAIL_BSE_FIRST_DAY else frozenset({"SH", "SZ"})


def margin_detail_source_day(partition_key: str) -> str:
    day = date.fromisoformat(partition_key)
    if day.isoformat() != partition_key:
        raise ValueError("margin_detail partition must use YYYY-MM-DD")
    return day.strftime("%Y%m%d")
