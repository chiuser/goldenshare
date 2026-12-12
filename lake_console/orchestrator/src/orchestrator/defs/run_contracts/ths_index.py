"""Same-day collection and file contracts for 同花顺板块列表."""

from datetime import date, time
from zoneinfo import ZoneInfo

from orchestrator.tushare_download.contracts.ths_index import THS_INDEX_CONTRACT

FIELDS = THS_INDEX_CONTRACT.field_names
RAW_TYPES = ("VARCHAR", "VARCHAR", "INTEGER", "VARCHAR", "VARCHAR", "VARCHAR")
SILVER_TYPES = (*RAW_TYPES[:4], "DATE", "VARCHAR")
RAW_ASSET = "raw_tushare_ths_index"
SILVER_ASSET = "silver_ths_index"
RAW_CHECK = f"{RAW_ASSET}_partition_contract_check"
SILVER_CHECK = f"{SILVER_ASSET}_partition_contract_check"
RAW_CONTRACT = "tushare_ths_index_raw_by_snapshot_date"
SILVER_CONTRACT = "standardized_ths_index_by_snapshot_date"
SHANGHAI = ZoneInfo("Asia/Shanghai")
RELEASE_TIME = time(9, 30)
# 首次应交付日由上线计划指定，不能由首个成功事件推断。
FIRST_DAY: date | None = date(2026, 12, 14)
