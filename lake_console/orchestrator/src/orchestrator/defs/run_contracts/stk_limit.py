"""Physical and execution contracts for stock limit prices."""

from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_CONTRACT

FIELDS = STK_LIMIT_CONTRACT.field_names
PRICE = "DECIMAL(18,4)"
RAW_TYPES = ("VARCHAR", "VARCHAR", PRICE, PRICE, PRICE, "VARCHAR", "VARCHAR")
SILVER_TYPES = ("DATE", *RAW_TYPES[1:])
FIRST_DAY = "2024-01-02"
UPDATE_INTERVAL = 600
RAW_ASSET = "raw_tushare_stk_limit"
SILVER_ASSET = "silver_stk_limit"
RAW_CHECK = "raw_tushare_stk_limit_partition_contract_check"
SILVER_CHECK = "silver_stk_limit_partition_contract_check"
RAW_CONTRACT = "tushare_stk_limit_raw_by_trade_date"
SILVER_CONTRACT = "standardized_stk_limit_by_trade_date"


def build_stk_limit_run_config(*, retry: bool, recheck: bool) -> dict:
    return {
        "ops": {
            RAW_ASSET: {"config": {"morning_retry": retry, "require_recheck": recheck}}
        }
    }
