"""DG identities, fields and date rules for market trading statistics."""

from datetime import date, time
from os import getenv

from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.tushare_download.contracts.daily_info import DAILY_INFO_CONTRACT
from orchestrator.tushare_download.source_contract import SourceKind

DAILY_INFO_ASSET = "raw_tushare_daily_info"
DAILY_INFO_JOB = "raw_tushare_daily_info_update_job"
DAILY_INFO_HISTORY_JOB = "raw_tushare_daily_info_history_backfill_job"
DAILY_INFO_PARTITIONS = "cn_a_daily_info_trade_days"
DAILY_INFO_DATA_CONTRACT = "tushare_daily_info_by_date"
DAILY_INFO_SOURCE_DOC = "docs/sources/tushare/指数专题/0215_市场交易统计.md"
DAILY_INFO_CHECKS = (
    "raw_tushare_daily_info_source_contract_check",
    "raw_tushare_daily_info_partition_coverage_check",
)
DAILY_INFO_MARKET_PROBES = (("SH", "SH_MARKET"), ("SZ", "SZ_MARKET"))
DAILY_INFO_PROBE_START = time(8, 30)
DAILY_INFO_INTERVAL_SECONDS = 300
DAILY_INFO_DAILY_START_ENV = "DG_DAILY_INFO_DAILY_START"

_COLUMN_TYPES = {
    SourceKind.STRING: "VARCHAR",
    SourceKind.INTEGER: "BIGINT",
    SourceKind.NUMBER: "DOUBLE",
}
RAW_DAILY_INFO_SCHEMA = tuple(
    ColumnContract(field.name, _COLUMN_TYPES[field.source_kind], field.description)
    for field in DAILY_INFO_CONTRACT.fields
)
DAILY_INFO_FIELDS = tuple(column.name for column in RAW_DAILY_INFO_SCHEMA)

# First dates from the source category table. Other source categories are kept as returned.
_CATEGORY_STARTS = {
    ("SH", "SH_A"): "1991-01-02",
    ("SH", "SH_MARKET"): "2019-01-02",
    ("SH", "SH_STAR"): "2019-07-22",
    ("SZ", "SZ_MARKET"): "2004-12-31",
    ("SZ", "SZ_MAIN"): "2008-12-31",
    ("SZ", "SZ_GEM"): "2009-10-30",
}


def daily_info_source_day(day: str) -> str:
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day:
        raise ValueError("沪深市场每日交易统计日期必须为 YYYY-MM-DD")
    return parsed.strftime("%Y%m%d")


def daily_info_daily_start() -> str | None:
    day = getenv(DAILY_INFO_DAILY_START_ENV)
    if day:
        daily_info_source_day(day)
    return day or None


def daily_info_categories_cover_day(day: str, categories: set[tuple[str, str]]) -> bool:
    markets = {exchange for exchange, _ in categories}
    return markets == {"SH", "SZ"} and all(
        category in categories
        for category, first in _CATEGORY_STARTS.items()
        if day >= first
    )
