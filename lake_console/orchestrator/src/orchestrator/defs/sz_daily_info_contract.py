"""DG identities, fields and date rules for market trading statistics."""

from datetime import date, time
from os import getenv

from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.tushare_download.contracts.sz_daily_info import SZ_DAILY_INFO_CONTRACT
from orchestrator.tushare_download.source_contract import SourceKind

SZ_DAILY_INFO_ASSET = "raw_tushare_sz_daily_info"
SZ_DAILY_INFO_JOB = "raw_tushare_sz_daily_info_update_job"
SZ_DAILY_INFO_HISTORY_JOB = "raw_tushare_sz_daily_info_history_backfill_job"
SZ_DAILY_INFO_PARTITIONS = "cn_a_sz_daily_info_trade_days"
SZ_DAILY_INFO_DATA_CONTRACT = "tushare_sz_daily_info_by_date"
SZ_DAILY_INFO_SOURCE_DOC = "docs/sources/tushare/指数专题/0268_深圳市场每日交易概况.md"
SZ_DAILY_INFO_CHECKS = (
    "raw_tushare_sz_daily_info_source_contract_check",
    "raw_tushare_sz_daily_info_partition_coverage_check",
)
SZ_DAILY_INFO_PROBE_START = time(19, 0)
SZ_DAILY_INFO_INTERVAL_SECONDS = 300
SZ_DAILY_INFO_DAILY_START_ENV = "DG_SZ_DAILY_INFO_DAILY_START"
SZ_DAILY_INFO_HISTORY_START = "2013-01-04"

_COLUMN_TYPES = {
    SourceKind.STRING: "VARCHAR",
    SourceKind.INTEGER: "BIGINT",
    SourceKind.NUMBER: "DOUBLE",
}
RAW_SZ_DAILY_INFO_SCHEMA = tuple(
    ColumnContract(field.name, _COLUMN_TYPES[field.source_kind], field.description)
    for field in SZ_DAILY_INFO_CONTRACT.fields
)
SZ_DAILY_INFO_FIELDS = tuple(column.name for column in RAW_SZ_DAILY_INFO_SCHEMA)

_REQUIRED_CATEGORIES = frozenset({"股票", "主板A股"})
# The checked early and recent source samples use different names for ChiNext.
_CHINEXT_CATEGORIES = frozenset({"创业板", "创业板A股"})


def sz_daily_info_source_day(day: str) -> str:
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day:
        raise ValueError("深圳市场每日交易概况日期必须为 YYYY-MM-DD")
    return parsed.strftime("%Y%m%d")


def sz_daily_info_daily_start() -> str | None:
    day = getenv(SZ_DAILY_INFO_DAILY_START_ENV)
    if day:
        sz_daily_info_source_day(day)
    return day or None


def sz_daily_info_categories_cover_day(categories: set[str]) -> bool:
    return _REQUIRED_CATEGORIES <= categories and not _CHINEXT_CATEGORIES.isdisjoint(
        categories
    )
