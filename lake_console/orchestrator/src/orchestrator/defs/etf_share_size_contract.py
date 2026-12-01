"""DG publication identities and dates for ETF share and size."""

from datetime import date

from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_ETF_SHARE_SIZE_SCHEMA,
)

ETF_SHARE_SIZE_ASSET = "raw_tushare_etf_share_size"
ETF_SHARE_SIZE_JOB = "raw_tushare_etf_share_size_update_job"
ETF_SHARE_SIZE_PARTITIONS = "cn_a_etf_share_size_trade_days"
ETF_SHARE_SIZE_CHECKS = (
    "raw_tushare_etf_share_size_source_contract_check",
    "raw_tushare_etf_share_size_partition_coverage_check",
)
ETF_SHARE_SIZE_DATA_CONTRACT = "tushare_etf_share_size_by_trade_date"
ETF_SHARE_SIZE_HISTORY_START = "2020-01-02"
ETF_SHARE_SIZE_HISTORY_END = "2026-11-30"
ETF_SHARE_SIZE_COLUMN_TYPES = {
    column.name: column.type for column in RAW_ETF_SHARE_SIZE_SCHEMA
}
ETF_SHARE_SIZE_FIELDS = tuple(ETF_SHARE_SIZE_COLUMN_TYPES)


class EtfShareSizeError(ValueError):
    """Invalid ETF share and size source data or delivery evidence."""


def etf_share_size_iso_day(value: str) -> str:
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise EtfShareSizeError(f"ETF 份额规模日期必须使用 YYYY-MM-DD：{value!r}")
