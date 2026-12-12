"""Daily market-wide THS quotes. The regular start is set only at handover."""

from datetime import date, time
from zoneinfo import ZoneInfo

from orchestrator.tushare_download.contracts.ths_daily import THS_DAILY_CONTRACT

FIELDS = THS_DAILY_CONTRACT.field_names
RAW_TYPES = (
    "VARCHAR",
    "VARCHAR",
    *("DECIMAL(24,6)",) * 7,
    "DECIMAL(18,6)",
    "DECIMAL(30,4)",
    "DECIMAL(18,6)",
    "DECIMAL(30,4)",
    "DECIMAL(30,4)",
    "DECIMAL(18,6)",
    "DECIMAL(18,6)",
)
SILVER_TYPES = (RAW_TYPES[0], "DATE", *RAW_TYPES[2:])
RAW_ASSET = "raw_tushare_ths_daily"
SILVER_ASSET = "silver_ths_daily"
RAW_CHECK = f"{RAW_ASSET}_partition_contract_check"
SILVER_CHECK = f"{SILVER_ASSET}_partition_contract_check"
RAW_CONTRACT = "tushare_ths_daily_raw_by_trade_date"
SILVER_CONTRACT = "standardized_ths_daily_by_trade_date"
SHANGHAI = ZoneInfo("Asia/Shanghai")
HISTORY_START = date(2020, 1, 2)
FIRST_DAY: date | None = None
RELEASE_TIME = time(21)
