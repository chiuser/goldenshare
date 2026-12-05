"""Field and partition contracts for the daily limit event list."""

from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_CONTRACT

FIELDS = LIMIT_LIST_D_CONTRACT.field_names
RAW_TYPES = (
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "DECIMAL(18,4)",
    "DECIMAL(10,4)",
    "DECIMAL(20,4)",
    "DECIMAL(20,4)",
    "DECIMAL(20,4)",
    "DECIMAL(20,4)",
    "DECIMAL(12,4)",
    "DECIMAL(20,4)",
    "VARCHAR",
    "VARCHAR",
    "INTEGER",
    "VARCHAR",
    "INTEGER",
    "VARCHAR",
    "DECIMAL(12,4)",
)
SILVER_TYPES = ("DATE", *RAW_TYPES[1:])
EVENT_TYPES = ("U", "D", "Z")
FIRST_DAY = "2024-01-02"
RAW_ASSET = "raw_tushare_limit_list_d"
SILVER_ASSET = "silver_limit_list_d"
RAW_CHECK = f"{RAW_ASSET}_partition_contract_check"
SILVER_CHECK = f"{SILVER_ASSET}_partition_contract_check"
RAW_CONTRACT = "tushare_limit_list_d_raw_by_trade_date"
SILVER_CONTRACT = "standardized_limit_list_d_by_trade_date"
LAYERS = (("raw", RAW_ASSET, RAW_CHECK), ("silver", SILVER_ASSET, SILVER_CHECK))
