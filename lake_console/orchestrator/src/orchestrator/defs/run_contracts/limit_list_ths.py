"""THS stock limit lists and their two physical schemas."""

from datetime import date, time
from zoneinfo import ZoneInfo

from orchestrator.tushare_download.contracts.limit_list_ths import (
    LIMIT_LIST_THS_CONTRACT,
)

FIELDS = LIMIT_LIST_THS_CONTRACT.field_names
RAW_TYPES = (
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "DECIMAL(18,4)",
    "DECIMAL(10,4)",
    "INTEGER",
    *("VARCHAR",) * 8,
    "DECIMAL(20,4)",
    "DECIMAL(20,4)",
    "DECIMAL(12,4)",
    "DECIMAL(20,4)",
    "DECIMAL(20,4)",
    "DECIMAL(10,4)",
    "DECIMAL(20,4)",
    "DECIMAL(10,4)",
    "DECIMAL(20,4)",
    "VARCHAR",
)
TIME_FIELDS = ("first_lu_time", "last_lu_time", "first_ld_time", "last_ld_time")
SILVER_TYPES = ("DATE", *RAW_TYPES[1:10], *("TIMESTAMP",) * 4, *RAW_TYPES[14:])
RAW_ASSET = "raw_tushare_limit_list_ths"
SILVER_ASSET = "silver_limit_list_ths"
RAW_CHECK = f"{RAW_ASSET}_partition_contract_check"
SILVER_CHECK = f"{SILVER_ASSET}_partition_contract_check"
RAW_CONTRACT = "tushare_limit_list_ths_raw_by_trade_date"
SILVER_CONTRACT = "standardized_limit_list_ths_by_trade_date"
SHANGHAI = ZoneInfo("Asia/Shanghai")
HISTORY_START = date(2023, 11, 1)
FIRST_DAY: date | None = date(2026, 12, 14)
RELEASE_TIME = time(19, 30)
