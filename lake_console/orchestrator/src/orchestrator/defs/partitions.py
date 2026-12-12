import dagster as dg

from orchestrator.defs.etf_share_size_contract import ETF_SHARE_SIZE_PARTITIONS
from orchestrator.defs.index_daily_basic_contract import INDEX_DAILY_BASIC_PARTITIONS
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_PARTITIONS
from orchestrator.defs.run_contracts.index_period import (
    INDEX_MONTH_PARTITIONS,
    INDEX_WEEK_PARTITIONS,
)

cn_a_index_week_ends = dg.DynamicPartitionsDefinition(name=INDEX_WEEK_PARTITIONS)
cn_a_index_months = dg.DynamicPartitionsDefinition(name=INDEX_MONTH_PARTITIONS)
cn_a_index_daily_basic_trade_days = dg.DynamicPartitionsDefinition(name=INDEX_DAILY_BASIC_PARTITIONS)
index_weight_index_months = dg.DynamicPartitionsDefinition(name=INDEX_WEIGHT_PARTITIONS)
cn_a_etf_share_size_trade_days = dg.DynamicPartitionsDefinition(name=ETF_SHARE_SIZE_PARTITIONS)

from orchestrator.defs.run_contracts.major_index_quantitative_structure import (
    STRUCTURE_PARTITIONS,
)
from orchestrator.defs.run_contracts.stk_factor_pro import STK_FACTOR_PRO_PARTITIONS
from orchestrator.defs.run_contracts.stock_monthly import STOCK_MONTHLY_PARTITIONS

cn_a_stock_factor_pro_trade_days = dg.DynamicPartitionsDefinition(
    name=STK_FACTOR_PRO_PARTITIONS,
)

cn_a_stock_months = dg.DynamicPartitionsDefinition(name=STOCK_MONTHLY_PARTITIONS)

from orchestrator.defs.daily_basic_contract import DAILY_BASIC_PARTITIONS
from orchestrator.defs.daily_info_contract import DAILY_INFO_PARTITIONS
from orchestrator.defs.margin_contract import MARGIN_PARTITIONS
from orchestrator.defs.margin_detail_contract import MARGIN_DETAIL_PARTITIONS
from orchestrator.defs.run_contracts.stock_weekly import STOCK_WEEKLY_PARTITIONS
from orchestrator.defs.sz_daily_info_contract import SZ_DAILY_INFO_PARTITIONS

cn_a_daily_basic_trade_days = dg.DynamicPartitionsDefinition(name=DAILY_BASIC_PARTITIONS)
cn_a_margin_trade_days = dg.DynamicPartitionsDefinition(name=MARGIN_PARTITIONS)
trade_date_partition_raw_daily_info = dg.DynamicPartitionsDefinition(name=DAILY_INFO_PARTITIONS)
trade_date_partition_raw_sz_daily_info = dg.DynamicPartitionsDefinition(
    name=SZ_DAILY_INFO_PARTITIONS
)
cn_a_margin_detail_trade_days = dg.DynamicPartitionsDefinition(name=MARGIN_DETAIL_PARTITIONS)

# Full SSE open-day backup partition set. Production daily assets should use
# their asset-family-specific partition definitions below.
cn_a_trade_days = dg.DynamicPartitionsDefinition(name="cn_a_trade_days")
cn_a_stock_trade_days = dg.DynamicPartitionsDefinition(name="cn_a_stock_trade_days")
cn_a_stock_week_ends = dg.DynamicPartitionsDefinition(name=STOCK_WEEKLY_PARTITIONS)
cn_a_stk_nineturn_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_stk_nineturn_trade_days"
)
cn_a_stock_current_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_stock_current_trade_days"
)
cn_a_stock_daily_trend_channel_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_stock_daily_trend_channel_trade_days"
)
cn_a_stock_mins_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_stock_mins_trade_days"
)
cn_a_stock_mins_silver_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_stock_mins_silver_trade_days"
)
cn_a_index_trade_days = dg.DynamicPartitionsDefinition(name="cn_a_index_trade_days")
cn_a_index_ts_codes = dg.DynamicPartitionsDefinition(name="cn_a_index_ts_codes")
cn_a_index_mins_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_index_mins_trade_days"
)
cn_a_etf_mins_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_etf_mins_trade_days"
)
cn_major_index_mins_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_major_index_mins_trade_days"
)
cn_major_index_factor_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_major_index_factor_trade_days"
)
cn_major_index_quantitative_structure_trade_days = dg.DynamicPartitionsDefinition(
    name=STRUCTURE_PARTITIONS,
)

# Dedicated board-data partition sets.  They intentionally do not reuse the
# broader index partition set: the three source domains have different
# history starts and must be registered independently of source availability.
cn_a_ths_daily_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_ths_daily_trade_days"
)
cn_a_limit_list_ths_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_limit_list_ths_trade_days"
)
cn_a_ths_index_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_ths_index_trade_days"
)
cn_a_ths_member_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_ths_member_trade_days"
)
cn_a_dc_index_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_dc_index_trade_days"
)
cn_a_dc_member_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_dc_member_trade_days"
)
cn_a_dc_daily_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_dc_daily_trade_days"
)

cn_a_moneyflow_mkt_dc_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_mkt_dc_trade_days"
)

# International index data uses natural-day partitions.  It must not reuse an
# SSE trading-day partition set because source publication follows multiple
# overseas markets and may legitimately produce an empty file.
cn_global_index_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_global_index_trade_days"
)

cn_a_moneyflow_ind_ths_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_ind_ths_trade_days"
)

cn_a_moneyflow_cnt_ths_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_cnt_ths_trade_days"
)

cn_a_moneyflow_ind_dc_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_ind_dc_trade_days"
)


cn_a_moneyflow_dc_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_dc_trade_days"
)


cn_a_moneyflow_ths_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_ths_trade_days"
)


cn_a_moneyflow_trade_days = dg.DynamicPartitionsDefinition(
    name="cn_a_moneyflow_trade_days"
)
