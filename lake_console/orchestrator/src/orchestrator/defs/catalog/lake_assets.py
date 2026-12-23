"""Read-only catalog registry for active Dagster lake assets."""

from dataclasses import dataclass
from enum import Enum

from orchestrator.defs.anns_d_contract import (
    ANNOUNCEMENT_ASSET,
    ANNOUNCEMENT_CHECKS,
    ANNOUNCEMENT_SOURCE_DOC,
)
from orchestrator.defs.catalog.name_mapping import get_dataset_chinese_name
from orchestrator.defs.daily_basic_contract import (
    DAILY_BASIC_ASSET,
    DAILY_BASIC_CHECKS,
)
from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_ASSET,
    DAILY_INFO_CHECKS,
    DAILY_INFO_DATA_CONTRACT,
    DAILY_INFO_SOURCE_DOC,
    RAW_DAILY_INFO_SCHEMA,
)
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    ETF_SHARE_SIZE_DATA_CONTRACT,
)
from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_CHECKS,
    INDEX_DAILY_BASIC_DATA_CONTRACT,
)
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_CHECKS,
    INDEX_WEIGHT_DATA_CONTRACT,
    RAW_INDEX_WEIGHT_SCHEMA,
)
from orchestrator.defs.margin_contract import (
    MARGIN_ASSET,
    MARGIN_CHECKS,
    MARGIN_DATA_CONTRACT,
    MARGIN_SOURCE_DOC,
    RAW_MARGIN_SCHEMA,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_ASSET,
    MARGIN_DETAIL_CHECKS,
    MARGIN_DETAIL_DATA_CONTRACT,
    MARGIN_DETAIL_SOURCE_DOC,
    RAW_MARGIN_DETAIL_SCHEMA,
)
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    PATH_TEMPLATE_SNAPSHOT_ID,
    PATH_TEMPLATE_TS_CODE,
    PATH_TEMPLATE_YEAR,
    gold_dc_board_strength_path,
    gold_dc_daily_technical_path,
    gold_index_mins_path,
    gold_major_index_daily_nineturn_path,
    gold_major_index_mins_nineturn_path,
    gold_major_index_mins_path,
    gold_major_index_mins_technical_path,
    gold_major_index_mins_technical_state_path,
    gold_major_index_quantitative_structure_path,
    gold_market_breadth_daily_path,
    gold_market_major_indices_daily_path,
    gold_stk_mins_qfq_macd_kdj_path,
    gold_stk_mins_qfq_macd_kdj_state_path,
    gold_stk_mins_qfq_nineturn_path,
    gold_stk_mins_qfq_path,
    gold_stock_daily_qfq_nineturn_path,
    gold_stock_daily_qfq_path,
    gold_stock_daily_trend_channel_path,
    gold_stock_daily_trend_channel_state_path,
    gold_stock_limit_streak_path,
    gold_stock_return_distribution_path,
    gold_wealth_market_turnover_path,
    lake_path_template,
    raw_adj_factor_path,
    raw_anns_d_path,
    raw_daily_basic_path,
    raw_daily_info_path,
    raw_dc_daily_path,
    raw_dc_index_path,
    raw_dc_member_path,
    raw_etf_basic_snapshot_path,
    raw_etf_mins_path,
    raw_etf_share_size_path,
    raw_fund_adj_path,
    raw_fund_daily_path,
    raw_idx_factor_pro_path,
    raw_index_basic_path,
    raw_index_daily_basic_path,
    raw_index_daily_path,
    raw_index_global_path,
    raw_index_mins_path,
    raw_index_monthly_path,
    raw_index_weekly_path,
    raw_index_weight_path,
    raw_limit_list_d_path,
    raw_limit_list_ths_path,
    raw_major_index_mins_path,
    raw_margin_detail_path,
    raw_margin_path,
    raw_moneyflow_path,
    raw_namechange_path,
    raw_stk_factor_pro_path,
    raw_stk_limit_path,
    raw_stk_mins_path,
    raw_stk_nineturn_path,
    raw_stk_period_bar_adj_week_path,
    raw_stock_basic_path,
    raw_stock_daily_path,
    raw_suspend_d_path,
    raw_sz_daily_info_path,
    raw_szse_security_category_statistics_path,
    raw_ths_daily_path,
    raw_ths_index_path,
    raw_ths_member_path,
    raw_top10_floatholders_path,
    raw_trade_calendar_path,
    silver_adj_factor_path,
    silver_cctv_news_path,
    silver_dc_concept_classification_path,
    silver_dc_daily_path,
    silver_dc_index_path,
    silver_dc_industry_hierarchy_path,
    silver_dc_member_path,
    silver_etf_adj_factor_path,
    silver_etf_basic_snapshot_path,
    silver_etf_daily_path,
    silver_etf_mins_path,
    silver_index_basic_path,
    silver_index_daily_path,
    silver_index_factor_pro_path,
    silver_index_global_path,
    silver_index_mins_path,
    silver_index_monthly_path,
    silver_index_weekly_path,
    silver_limit_list_d_path,
    silver_limit_list_ths_path,
    silver_major_index_mins_path,
    silver_major_news_path,
    silver_moneyflow_path,
    silver_namechange_path,
    silver_news_path,
    silver_stk_limit_path,
    silver_stk_mins_path,
    silver_stock_basic_path,
    silver_stock_daily_path,
    silver_stock_factor_pro_path,
    silver_stock_identity_map_path,
    silver_stock_lifecycle_path,
    silver_stock_nineturn_daily_path,
    silver_stock_suspend_confirmed_path,
    silver_stock_suspend_daily_path,
    silver_stock_top10_floatholders_path,
    silver_ths_daily_path,
    silver_ths_index_path,
    silver_ths_member_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import (
    limit_list_d,
    limit_list_ths,
    ths_daily,
    ths_index,
    ths_member,
)
from orchestrator.defs.run_contracts.asset_column_schemas import (
    CH_DC_DAILY_TECHNICAL_SERVING_SCHEMA,
    CH_SHARE_FACT_MARKET_BREADTH_DAILY_SCHEMA,
    GOLD_DC_BOARD_STRENGTH_SCHEMA,
    GOLD_DC_DAILY_TECHNICAL_SCHEMA,
    GOLD_INDEX_MINS_SCHEMA,
    GOLD_MAJOR_INDEX_DAILY_NINETURN_SCHEMA,
    GOLD_MAJOR_INDEX_MINS_NINETURN_SCHEMA,
    GOLD_MAJOR_INDEX_MINS_SCHEMA,
    GOLD_MAJOR_INDEX_MINS_TECHNICAL_SCHEMA,
    GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE_SCHEMA,
    GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE_SCHEMA,
    GOLD_MARKET_BREADTH_DAILY_SCHEMA,
    GOLD_MARKET_MAJOR_INDICES_DAILY_SCHEMA,
    GOLD_STK_MINS_QFQ_MACD_KDJ_SCHEMA,
    GOLD_STK_MINS_QFQ_MACD_KDJ_STATE_SCHEMA,
    GOLD_STK_MINS_QFQ_NINETURN_SCHEMA,
    GOLD_STK_MINS_QFQ_SCHEMA,
    GOLD_STOCK_DAILY_QFQ_NINETURN_SCHEMA,
    GOLD_STOCK_DAILY_QFQ_SCHEMA,
    GOLD_STOCK_DAILY_TREND_CHANNEL_SCHEMA,
    GOLD_STOCK_DAILY_TREND_CHANNEL_STATE_SCHEMA,
    GOLD_STOCK_LIMIT_STREAK_SCHEMA,
    GOLD_STOCK_RETURN_DISTRIBUTION_SCHEMA,
    GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
    PROD_CORE_INDEX_DAILY_NINETURN_SCHEMA,
    PROD_CORE_STOCK_DAILY_QFQ_NINETURN_SCHEMA,
    PROD_CORE_WEALTH_SECTOR_HIERARCHY_SCHEMA,
    RAW_ANNS_D_SCHEMA,
    RAW_DAILY_BASIC_SCHEMA,
    RAW_ETF_MINS_SCHEMA,
    RAW_ETF_SHARE_SIZE_SCHEMA,
    RAW_INDEX_DAILY_BASIC_SCHEMA,
    RAW_INDEX_DAILY_SCHEMA,
    RAW_INDEX_GLOBAL_SCHEMA,
    RAW_INDEX_MINS_SCHEMA,
    RAW_INDEX_MONTHLY_SCHEMA,
    RAW_INDEX_WEEKLY_SCHEMA,
    RAW_MAJOR_INDEX_MINS_SCHEMA,
    RAW_STK_MINS_SCHEMA,
    RAW_STK_PERIOD_BAR_ADJ_WEEK_SCHEMA,
    RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA,
    RAW_TOP10_FLOAT_HOLDERS_SCHEMA,
    RAW_TUSHARE_ADJ_FACTOR_SCHEMA,
    RAW_TUSHARE_DC_DAILY_SCHEMA,
    RAW_TUSHARE_DC_INDEX_SCHEMA,
    RAW_TUSHARE_DC_MEMBER_SCHEMA,
    RAW_TUSHARE_ETF_BASIC_SCHEMA,
    RAW_TUSHARE_FUND_ADJ_SCHEMA,
    RAW_TUSHARE_FUND_DAILY_SCHEMA,
    RAW_TUSHARE_IDX_FACTOR_PRO_SCHEMA,
    RAW_TUSHARE_INDEX_BASIC_SCHEMA,
    RAW_TUSHARE_LIMIT_LIST_D_SCHEMA,
    RAW_TUSHARE_LIMIT_LIST_THS_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_CNT_THS_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_DC_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_IND_DC_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_IND_THS_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_MKT_DC_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_SCHEMA,
    RAW_TUSHARE_MONEYFLOW_THS_SCHEMA,
    RAW_TUSHARE_NAMECHANGE_SCHEMA,
    RAW_TUSHARE_STK_FACTOR_PRO_SCHEMA,
    RAW_TUSHARE_STK_LIMIT_SCHEMA,
    RAW_TUSHARE_STK_NINETURN_SCHEMA,
    RAW_TUSHARE_STOCK_BASIC_SCHEMA,
    RAW_TUSHARE_STOCK_DAILY_SCHEMA,
    RAW_TUSHARE_STOCK_SUSPEND_DAILY_SCHEMA,
    RAW_TUSHARE_THS_DAILY_SCHEMA,
    RAW_TUSHARE_THS_INDEX_SCHEMA,
    RAW_TUSHARE_THS_MEMBER_SCHEMA,
    RAW_TUSHARE_TRADE_CALENDAR_SCHEMA,
    SILVER_ADJ_FACTOR_SCHEMA,
    SILVER_CCTV_NEWS_SCHEMA,
    SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA,
    SILVER_DC_DAILY_SCHEMA,
    SILVER_DC_INDEX_SCHEMA,
    SILVER_DC_INDUSTRY_HIERARCHY_SCHEMA,
    SILVER_DC_MEMBER_SCHEMA,
    SILVER_ETF_ADJ_FACTOR_SCHEMA,
    SILVER_ETF_BASIC_SCHEMA,
    SILVER_ETF_DAILY_SCHEMA,
    SILVER_ETF_MINS_SCHEMA,
    SILVER_INDEX_BASIC_SCHEMA,
    SILVER_INDEX_DAILY_SCHEMA,
    SILVER_INDEX_FACTOR_PRO_SCHEMA,
    SILVER_INDEX_GLOBAL_SCHEMA,
    SILVER_INDEX_MINS_SCHEMA,
    SILVER_INDEX_MONTHLY_SCHEMA,
    SILVER_INDEX_WEEKLY_SCHEMA,
    SILVER_LIMIT_LIST_D_SCHEMA,
    SILVER_LIMIT_LIST_THS_SCHEMA,
    SILVER_MAJOR_INDEX_MINS_SCHEMA,
    SILVER_MAJOR_NEWS_SCHEMA,
    SILVER_MONEYFLOW_CNT_THS_SCHEMA,
    SILVER_MONEYFLOW_DC_SCHEMA,
    SILVER_MONEYFLOW_IND_DC_SCHEMA,
    SILVER_MONEYFLOW_IND_THS_SCHEMA,
    SILVER_MONEYFLOW_MKT_DC_SCHEMA,
    SILVER_MONEYFLOW_SCHEMA,
    SILVER_MONEYFLOW_THS_SCHEMA,
    SILVER_NAMECHANGE_SCHEMA,
    SILVER_NEWS_SCHEMA,
    SILVER_STK_LIMIT_SCHEMA,
    SILVER_STK_MINS_SCHEMA,
    SILVER_STOCK_BASIC_SCHEMA,
    SILVER_STOCK_DAILY_SCHEMA,
    SILVER_STOCK_FACTOR_PRO_SCHEMA,
    SILVER_STOCK_IDENTITY_MAP_SCHEMA,
    SILVER_STOCK_LIFECYCLE_SCHEMA,
    SILVER_STOCK_NINETURN_DAILY_SCHEMA,
    SILVER_STOCK_SUSPEND_CONFIRMED_SCHEMA,
    SILVER_STOCK_SUSPEND_DAILY_SCHEMA,
    SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
    SILVER_THS_DAILY_SCHEMA,
    SILVER_THS_INDEX_SCHEMA,
    SILVER_THS_MEMBER_SCHEMA,
    SILVER_TRADE_CALENDAR_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import AssetLayer, DataDomain
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_ASSET,
    CCTV_NEWS_CHECK,
    CCTV_NEWS_CONTRACT_NAME,
)
from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.defs.run_contracts.dc_board import (
    DC_DAILY_REQUEST_POLICY_NAME,
    DC_INDEX_REQUEST_POLICY_NAME,
    DC_MEMBER_REQUEST_POLICY_NAME,
    RAW_DC_DAILY_CHECKS,
    RAW_DC_INDEX_CHECKS,
    RAW_DC_MEMBER_CHECKS,
    SILVER_DC_DAILY_CHECKS,
    SILVER_DC_INDEX_CHECKS,
    SILVER_DC_MEMBER_CHECKS,
)
from orchestrator.defs.run_contracts.dc_daily_technical import (
    DC_DAILY_TECHNICAL_CHECKS,
)
from orchestrator.defs.run_contracts.dc_daily_technical_serving import (
    CH_DC_DAILY_TECHNICAL_CHECKS,
    PROD_CH_DC_DAILY_TECHNICAL_CHECKS,
)
from orchestrator.defs.run_contracts.etf_basic import (
    RAW_ETF_BASIC_CHECKS,
    SILVER_ETF_BASIC_CHECKS,
)
from orchestrator.defs.run_contracts.etf_daily import (
    ETF_ADJ_FACTOR_DATASET_ID,
    ETF_DAILY_DATASET_ID,
    FUND_ADJ_API_NAME,
    FUND_ADJ_DATASET_ID,
    FUND_DAILY_API_NAME,
    FUND_DAILY_DATASET_ID,
    RAW_FUND_ADJ_CHECKS,
    RAW_FUND_DAILY_CHECKS,
    RAW_TUSHARE_FUND_ADJ_ASSET_KEY,
    RAW_TUSHARE_FUND_DAILY_ASSET_KEY,
    SILVER_ETF_ADJ_FACTOR_ASSET_KEY,
    SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS,
    SILVER_ETF_DAILY_ASSET_KEY,
    SILVER_ETF_DAILY_BLOCKING_CHECKS,
)
from orchestrator.defs.run_contracts.etf_mins import (
    ETF_MINS_ASSET_FREQS,
    raw_etf_mins_check_names,
    silver_etf_mins_check_names,
)
from orchestrator.defs.run_contracts.idx_factor_pro import (
    IDX_FACTOR_PRO_RAW_CHECKS,
    IDX_FACTOR_PRO_SILVER_CHECKS,
)
from orchestrator.defs.run_contracts.index_global import (
    INDEX_GLOBAL_RAW_CHECKS,
    INDEX_GLOBAL_SILVER_CHECKS,
)
from orchestrator.defs.run_contracts.index_period import INDEX_MONTHLY, INDEX_WEEKLY
from orchestrator.defs.run_contracts.major_index_mins_technical import (
    MAJOR_INDEX_MINS_TECHNICAL_FREQS,
    major_index_mins_technical_asset_key,
    major_index_mins_technical_checks,
    major_index_mins_technical_state_asset_key,
    major_index_mins_technical_state_checks,
)
from orchestrator.defs.run_contracts.major_index_quantitative_structure import (
    STRUCTURE_ASSET,
    STRUCTURE_CHECKS,
    STRUCTURE_CONTRACT,
    STRUCTURE_DATASET,
)
from orchestrator.defs.run_contracts.major_news import (
    MAJOR_NEWS_ASSET,
    MAJOR_NEWS_CHECK,
    MAJOR_NEWS_CONTRACT_NAME,
)
from orchestrator.defs.run_contracts.metadata import SourceSystem
from orchestrator.defs.run_contracts.moneyflow import (
    MONEYFLOW_CNT_THS_RAW_CHECK,
    MONEYFLOW_CNT_THS_SILVER_CHECK,
    MONEYFLOW_DC_RAW_CHECK,
    MONEYFLOW_DC_SILVER_CHECK,
    MONEYFLOW_IND_DC_RAW_CHECK,
    MONEYFLOW_IND_DC_SILVER_CHECK,
    MONEYFLOW_IND_THS_RAW_CHECK,
    MONEYFLOW_IND_THS_SILVER_CHECK,
    MONEYFLOW_MKT_DC_RAW_CHECK,
    MONEYFLOW_MKT_DC_SILVER_CHECK,
    MONEYFLOW_RAW_CHECK,
    MONEYFLOW_SILVER_CHECK,
    MONEYFLOW_THS_RAW_CHECK,
    MONEYFLOW_THS_SILVER_CHECK,
)
from orchestrator.defs.run_contracts.news import (
    NEWS_ASSET,
    NEWS_CHECK,
    NEWS_CONTRACT_NAME,
)
from orchestrator.defs.run_contracts.stk_factor_pro import (
    STK_FACTOR_PRO_RAW_ASSET_KEY,
    STK_FACTOR_PRO_RAW_CHECK_NAME,
    STK_FACTOR_PRO_SILVER_ASSET_KEY,
    STK_FACTOR_PRO_SILVER_CHECK_NAME,
)
from orchestrator.defs.run_contracts.stk_limit import (
    RAW_ASSET as STK_LIMIT_RAW,
)
from orchestrator.defs.run_contracts.stk_limit import (
    RAW_CHECK as STK_LIMIT_RAW_CHECK,
)
from orchestrator.defs.run_contracts.stk_limit import (
    RAW_CONTRACT as STK_LIMIT_RAW_CONTRACT,
)
from orchestrator.defs.run_contracts.stk_limit import (
    SILVER_ASSET as STK_LIMIT_SILVER,
)
from orchestrator.defs.run_contracts.stk_limit import (
    SILVER_CHECK as STK_LIMIT_SILVER_CHECK,
)
from orchestrator.defs.run_contracts.stk_limit import (
    SILVER_CONTRACT as STK_LIMIT_SILVER_CONTRACT,
)
from orchestrator.defs.run_contracts.stock_weekly import (
    StockWeeklySource,
    weekly_asset_key,
    weekly_check_names,
    weekly_data_contract,
    weekly_dataset_id,
    weekly_source_api,
    weekly_source_doc,
)
from orchestrator.defs.run_contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_ASSET,
    TOP10_FLOAT_HOLDERS_CHECK,
)
from orchestrator.defs.run_contracts.top10_floatholders_silver import (
    SILVER_TOP10_FLOATHOLDERS_ASSET,
    SILVER_TOP10_FLOATHOLDERS_CHECK,
    SILVER_TOP10_FLOATHOLDERS_CONTRACT,
    SILVER_TOP10_FLOATHOLDERS_DATASET,
)
from orchestrator.defs.sz_daily_info_contract import (
    RAW_SZ_DAILY_INFO_SCHEMA,
    SZ_DAILY_INFO_ASSET,
    SZ_DAILY_INFO_CHECKS,
    SZ_DAILY_INFO_DATA_CONTRACT,
    SZ_DAILY_INFO_SOURCE_DOC,
)
from orchestrator.defs.szse_security_category_statistics_contract import (
    SZSE_STATISTICS_ASSET,
    SZSE_STATISTICS_CHECK,
    SZSE_STATISTICS_CONTRACT,
    SZSE_STATISTICS_DATASET,
    SZSE_STATISTICS_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.cctv_news import (
    CCTV_NEWS_DATASET,
    CCTV_NEWS_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.etf_share_size import (
    ETF_SHARE_SIZE_DATASET,
    ETF_SHARE_SIZE_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.index_daily_basic import (
    INDEX_DAILY_BASIC_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.index_weight import INDEX_WEIGHT_SOURCE_DOC
from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_SOURCE_DOC
from orchestrator.tushare_download.contracts.limit_list_ths import (
    LIMIT_LIST_THS_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.major_news import (
    MAJOR_NEWS_DATASET,
    MAJOR_NEWS_SOURCE_DOC,
)
from orchestrator.tushare_download.contracts.news import NEWS_DATASET, NEWS_SOURCE_DOC
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_SOURCE_DOC
from orchestrator.tushare_download.contracts.ths_daily import THS_DAILY_SOURCE_DOC
from orchestrator.tushare_download.contracts.ths_index import THS_INDEX_SOURCE_DOC
from orchestrator.tushare_download.contracts.ths_member import THS_MEMBER_SOURCE_DOC
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_DATASET,
    TOP10_FLOAT_HOLDERS_SOURCE_DOC,
)


class DataContractSource(str, Enum):
    TUSHARE_RAW_CONTRACT = "tushare_raw_contract"
    EXCHANGE_REPORT_CONTRACT = "exchange_report_contract"
    PROD_SERVING_CONTRACT = "prod_serving_contract"
    DERIVED_CONTRACT = "derived_contract"
    SEED_CONTRACT = "seed_contract"
    PLATFORM_CONTRACT = "platform_contract"


class IngestionSource(str, Enum):
    TUSHARE_API = "tushare_api"
    SZSE_OFFICIAL_REPORT = "szse_official_report"
    PROD_DB_READONLY = "prod_db_readonly"
    DERIVED_FROM_ASSETS = "derived_from_assets"
    SEED_FILE = "seed_file"
    INFRASTRUCTURE_CHECK = "infrastructure_check"
    CLICKHOUSE_SYNC = "clickhouse_sync"


class PartitionModelFamily(str, Enum):
    NATURAL_DATE_PARTITION = "natural_date_partition"
    NATURAL_MONTH_PARTITION = "natural_month_partition"
    NATURAL_WEEK_PARTITION = "natural_week_partition"
    FULL_FILE = "full_file"
    TRADE_DATE_PARTITION = "trade_date_partition"
    SERVING_TABLE = "serving_table"
    NON_PARTITIONED = "non_partitioned"


class PartitionPhysicalLayout(str, Enum):
    SINGLE_FILE = "single_file"
    PARTITION_FILE = "partition_file"
    STOCK_YEAR_FILE = "stock_year_file"
    SERVING_TABLE = "serving_table"
    POSTGRES_TABLE = "postgres_table"
    NO_DATA_FILE = "no_data_file"


class PartitionModel(str, Enum):
    WEEK_END_PARTITION_SILVER_INDEX_WEEKLY_FULL_FILE = "week_end_partition_silver_index_weekly_full_file"
    MONTH_PARTITION_SILVER_INDEX_MONTHLY_FULL_FILE = "month_partition_silver_index_monthly_full_file"
    WEEK_END_PARTITION_RAW_INDEX_WEEKLY_FULL_FILE = "week_end_partition_raw_index_weekly_full_file"
    MONTH_PARTITION_RAW_INDEX_MONTHLY_FULL_FILE = "month_partition_raw_index_monthly_full_file"
    INDEX_CODE_MONTH_PARTITION_RAW_INDEX_WEIGHT = "index_code_month_partition_raw_index_weight"
    TRADE_DATE_PARTITION_RAW_INDEX_DAILY_BASIC = "trade_date_partition_raw_index_daily_basic"
    TRADE_DATE_PARTITION_RAW_ETF_SHARE_SIZE = "trade_date_partition_raw_etf_share_size"
    TRADE_DATE_PARTITION_RAW_SZSE_SECURITY_CATEGORY_STATISTICS = "trade_date_partition_raw_szse_security_category_statistics"
    WEEK_END_PARTITION_SILVER_STOCK_WEEKLY = "week_end_partition_silver_stock_weekly"
    MONTH_PARTITION_SILVER_STOCK_MONTHLY = "month_partition_silver_stock_monthly"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW = "trade_date_partition_raw_moneyflow"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW = "trade_date_partition_silver_moneyflow"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_THS = "trade_date_partition_raw_moneyflow_ths"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_THS = "trade_date_partition_silver_moneyflow_ths"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_DC = "trade_date_partition_raw_moneyflow_dc"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_DC = "trade_date_partition_silver_moneyflow_dc"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_DC = "trade_date_partition_raw_moneyflow_ind_dc"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_DC = "trade_date_partition_silver_moneyflow_ind_dc"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_CNT_THS = "trade_date_partition_raw_moneyflow_cnt_ths"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_CNT_THS = "trade_date_partition_silver_moneyflow_cnt_ths"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_THS = "trade_date_partition_raw_moneyflow_ind_ths"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_THS = "trade_date_partition_silver_moneyflow_ind_ths"
    TRADE_DATE_PARTITION_RAW_MONEYFLOW_MKT_DC = "trade_date_partition_raw_moneyflow_mkt_dc"
    TRADE_DATE_PARTITION_SILVER_MONEYFLOW_MKT_DC = "trade_date_partition_silver_moneyflow_mkt_dc"
    MONTH_PARTITION_RAW_STK_PERIOD_BAR_ADJ_MONTH = "month_partition_raw_stk_period_bar_adj_month"
    ANN_DATE_PARTITION_RAW_ANNS_D = "ann_date_partition_raw_anns_d"
    NEWS_DATE_PARTITION_SILVER_CCTV_NEWS = "news_date_partition_silver_cctv_news"
    NEWS_DATE_PARTITION_SILVER_MAJOR_NEWS = "news_date_partition_silver_major_news"
    NEWS_DATE_PARTITION_SILVER_NEWS = "news_date_partition_silver_news"
    NON_PARTITIONED_RAW_TOP10_FLOAT_HOLDERS_BY_REPORT_PERIOD = (
        "non_partitioned_raw_top10_floatholders_by_report_period"
    )
    NON_PARTITIONED_SILVER_STOCK_TOP10_FLOATHOLDERS_BY_REPORT_PERIOD = (
        "non_partitioned_silver_stock_top10_floatholders_by_report_period"
    )
    WEEK_END_PARTITION_RAW_STK_PERIOD_BAR_ADJ_WEEK = "week_end_partition_raw_stk_period_bar_adj_week"
    FULL_FILE_SILVER_STOCK_SUSPEND_CONFIRMED = "full_file_silver_stock_suspend_confirmed"
    FULL_FILE_RAW_TRADE_CALENDAR = "full_file_raw_trade_calendar"
    FULL_FILE_SILVER_TRADE_CALENDAR = "full_file_silver_trade_calendar"
    FULL_FILE_RAW_STOCK_BASIC = "full_file_raw_stock_basic"
    FULL_FILE_SILVER_STOCK_BASIC = "full_file_silver_stock_basic"
    FULL_FILE_SILVER_STOCK_LIFECYCLE = "full_file_silver_stock_lifecycle"
    FULL_FILE_RAW_NAMECHANGE = "full_file_raw_namechange"
    FULL_FILE_SILVER_NAMECHANGE = "full_file_silver_namechange"
    FULL_FILE_SILVER_STOCK_IDENTITY_MAP = "full_file_silver_stock_identity_map"
    FULL_FILE_SILVER_DC_INDUSTRY_HIERARCHY = "full_file_silver_dc_industry_hierarchy"
    FULL_FILE_SILVER_DC_CONCEPT_CLASSIFICATION = "full_file_silver_dc_concept_classification"
    FULL_FILE_RAW_INDEX_BASIC = "full_file_raw_index_basic"
    FULL_FILE_SILVER_INDEX_BASIC = "full_file_silver_index_basic"
    FULL_FILE_RAW_ETF_BASIC_VERSIONED = "full_file_raw_etf_basic_versioned"
    FULL_FILE_SILVER_ETF_BASIC_VERSIONED = "full_file_silver_etf_basic_versioned"

    TRADE_DATE_PARTITION_RAW_STOCK_DAILY = "trade_date_partition_raw_stock_daily"
    TRADE_DATE_PARTITION_RAW_DAILY_BASIC = "trade_date_partition_raw_daily_basic"
    TRADE_DATE_PARTITION_RAW_MARGIN = "trade_date_partition_raw_margin"
    TRADE_DATE_PARTITION_RAW_DAILY_INFO = "trade_date_partition_raw_daily_info"
    TRADE_DATE_PARTITION_RAW_SZ_DAILY_INFO = "trade_date_partition_raw_sz_daily_info"
    TRADE_DATE_PARTITION_RAW_MARGIN_DETAIL = "trade_date_partition_raw_margin_detail"
    TRADE_DATE_PARTITION_SILVER_STOCK_DAILY = "trade_date_partition_silver_stock_daily"
    TRADE_DATE_PARTITION_RAW_STK_NINETURN = "trade_date_partition_raw_stk_nineturn"
    TRADE_DATE_PARTITION_SILVER_STOCK_NINETURN_DAILY = (
        "trade_date_partition_silver_stock_nineturn_daily"
    )
    TRADE_DATE_PARTITION_RAW_STK_LIMIT = "trade_date_partition_raw_stk_limit"
    TRADE_DATE_PARTITION_SILVER_STK_LIMIT = "trade_date_partition_silver_stk_limit"
    TRADE_DATE_PARTITION_RAW_THS_DAILY = "trade_date_partition_raw_ths_daily"
    TRADE_DATE_PARTITION_RAW_THS_INDEX = "trade_date_partition_raw_ths_index"
    TRADE_DATE_PARTITION_RAW_THS_MEMBER = "trade_date_partition_raw_ths_member"
    TRADE_DATE_PARTITION_SILVER_THS_DAILY = "trade_date_partition_silver_ths_daily"
    TRADE_DATE_PARTITION_SILVER_THS_INDEX = "trade_date_partition_silver_ths_index"
    TRADE_DATE_PARTITION_SILVER_THS_MEMBER = "trade_date_partition_silver_ths_member"
    TRADE_DATE_PARTITION_RAW_LIMIT_LIST_D = "trade_date_partition_raw_limit_list_d"
    TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_D = "trade_date_partition_silver_limit_list_d"
    TRADE_DATE_PARTITION_RAW_LIMIT_LIST_THS = "trade_date_partition_raw_limit_list_ths"
    TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_THS = "trade_date_partition_silver_limit_list_ths"
    TRADE_DATE_PARTITION_RAW_ADJ_FACTOR = "trade_date_partition_raw_adj_factor"
    TRADE_DATE_PARTITION_SILVER_ADJ_FACTOR = "trade_date_partition_silver_adj_factor"
    TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ = (
        "trade_date_partition_gold_stock_daily_qfq"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL = (
        "trade_date_partition_gold_stock_daily_trend_channel"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL_STATE = (
        "trade_date_partition_gold_stock_daily_trend_channel_state"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ_NINETURN = (
        "trade_date_partition_gold_stock_daily_qfq_nineturn"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_NINETURN = (
        "trade_date_partition_gold_stock_mins_qfq_nineturn"
    )
    TRADE_DATE_PARTITION_GOLD_DC_DAILY_TECHNICAL = (
        "trade_date_partition_gold_dc_daily_technical"
    )
    TRADE_DATE_PARTITION_RAW_SUSPEND_D = "trade_date_partition_raw_suspend_d"
    TRADE_DATE_PARTITION_SILVER_STOCK_SUSPEND_DAILY = (
        "trade_date_partition_silver_stock_suspend_daily"
    )
    TRADE_DATE_PARTITION_RAW_INDEX_DAILY = "trade_date_partition_raw_index_daily"
    TRADE_DATE_PARTITION_SILVER_INDEX_DAILY = "trade_date_partition_silver_index_daily"
    TRADE_DATE_PARTITION_RAW_INDEX_GLOBAL = "trade_date_partition_raw_index_global"
    TRADE_DATE_PARTITION_SILVER_INDEX_GLOBAL = (
        "trade_date_partition_silver_index_global"
    )
    TRADE_DATE_PARTITION_RAW_INDEX_MINS = "trade_date_partition_raw_index_mins"
    TRADE_DATE_PARTITION_SILVER_INDEX_MINS = "trade_date_partition_silver_index_mins"
    TRADE_DATE_PARTITION_RAW_FUND_DAILY = (
        "trade_date_partition_raw_fund_daily"
    )
    TRADE_DATE_PARTITION_SILVER_ETF_DAILY = (
        "trade_date_partition_silver_etf_daily"
    )
    TRADE_DATE_PARTITION_RAW_FUND_ADJ = "trade_date_partition_raw_fund_adj"
    TRADE_DATE_PARTITION_SILVER_ETF_ADJ_FACTOR = (
        "trade_date_partition_silver_etf_adj_factor"
    )
    TRADE_DATE_PARTITION_RAW_ETF_MINS = "trade_date_partition_raw_etf_mins"
    TRADE_DATE_PARTITION_SILVER_ETF_MINS = "trade_date_partition_silver_etf_mins"
    TRADE_DATE_PARTITION_GOLD_INDEX_MINS = "trade_date_partition_gold_index_mins"
    TRADE_DATE_PARTITION_RAW_MAJOR_INDEX_MINS = (
        "trade_date_partition_raw_major_index_mins"
    )
    TRADE_DATE_PARTITION_SILVER_MAJOR_INDEX_MINS = (
        "trade_date_partition_silver_major_index_mins"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS = (
        "trade_date_partition_gold_major_index_mins"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_DAILY_NINETURN = (
        "trade_date_partition_gold_major_index_daily_nineturn"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE = (
        "trade_date_partition_gold_major_index_quantitative_structure"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_NINETURN = (
        "trade_date_partition_gold_major_index_mins_nineturn"
    )
    TRADE_DATE_PARTITION_RAW_IDX_FACTOR_PRO = (
        "trade_date_partition_raw_idx_factor_pro"
    )
    TRADE_DATE_PARTITION_RAW_STK_FACTOR_PRO = "trade_date_partition_raw_stk_factor_pro"
    TRADE_DATE_PARTITION_SILVER_STOCK_FACTOR_PRO = "trade_date_partition_silver_stock_factor_pro"
    TRADE_DATE_PARTITION_SILVER_INDEX_FACTOR_PRO = (
        "trade_date_partition_silver_index_factor_pro"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL = (
        "trade_date_partition_gold_major_index_mins_technical"
    )
    TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE = (
        "trade_date_partition_gold_major_index_mins_technical_state"
    )
    TRADE_DATE_PARTITION_RAW_DC_INDEX = "trade_date_partition_raw_dc_index"
    TRADE_DATE_PARTITION_RAW_DC_MEMBER = "trade_date_partition_raw_dc_member"
    TRADE_DATE_PARTITION_RAW_DC_DAILY = "trade_date_partition_raw_dc_daily"
    TRADE_DATE_PARTITION_SILVER_DC_INDEX = "trade_date_partition_silver_dc_index"
    TRADE_DATE_PARTITION_SILVER_DC_MEMBER = "trade_date_partition_silver_dc_member"
    TRADE_DATE_PARTITION_SILVER_DC_DAILY = "trade_date_partition_silver_dc_daily"
    TRADE_DATE_PARTITION_RAW_STOCK_MINS = "trade_date_partition_raw_stock_mins"
    TRADE_DATE_PARTITION_SILVER_STOCK_MINS = "trade_date_partition_silver_stock_mins"
    TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_STOCK_YEAR_FILE = (
        "trade_date_partition_gold_stock_mins_qfq_stock_year_file"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STOCK_YEAR_FILE = (
        "trade_date_partition_gold_stock_mins_qfq_macd_kdj_stock_year_file"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STATE = (
        "trade_date_partition_gold_stock_mins_qfq_macd_kdj_state"
    )
    TRADE_DATE_PARTITION_GOLD_MARKET_MAJOR_INDICES_DAILY = (
        "trade_date_partition_gold_market_major_indices_daily"
    )
    TRADE_DATE_PARTITION_GOLD_MARKET_BREADTH = (
        "trade_date_partition_gold_market_breadth"
    )
    TRADE_DATE_PARTITION_GOLD_STOCK_LIMIT_STREAK = "trade_date_partition_gold_stock_limit_streak"
    TRADE_DATE_PARTITION_GOLD_DC_BOARD_STRENGTH = "trade_date_partition_gold_dc_board_strength"
    TRADE_DATE_PARTITION_GOLD_STOCK_RETURN_DISTRIBUTION = (
        "trade_date_partition_gold_stock_return_distribution"
    )
    TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER = (
        "trade_date_partition_gold_wealth_market_turnover"
    )
    SERVING_TABLE_PROD_WEALTH_MARKET_TURNOVER = (
        "serving_table_prod_wealth_market_turnover"
    )
    SERVING_TABLE_PROD_WEALTH_SECTOR_HIERARCHY = (
        "serving_table_prod_wealth_sector_hierarchy"
    )
    SERVING_TABLE_PROD_STOCK_DAILY_QFQ_NINETURN = (
        "serving_table_prod_stock_daily_qfq_nineturn"
    )
    SERVING_TABLE_PROD_INDEX_DAILY_NINETURN = "serving_table_prod_index_daily_nineturn"

    SERVING_TABLE_SERVING_MARKET_BREADTH = "serving_table_serving_market_breadth"
    SERVING_TABLE_SERVING_DC_DAILY_TECHNICAL = (
        "serving_table_serving_dc_daily_technical"
    )
    NON_PARTITIONED_PLATFORM_LAKE_ROOT_HEALTH = (
        "non_partitioned_platform_lake_root_health"
    )


@dataclass(frozen=True, slots=True)
class PartitionModelDefinition:
    model: PartitionModel
    family: PartitionModelFamily
    layer: AssetLayer
    asset_family: str
    dagster_partition_dimension: str | None
    physical_layout: PartitionPhysicalLayout
    notes: str = ""


class WritePolicy(str, Enum):
    SINGLE_FILE_ATOMIC_REPLACE = "single_file_atomic_replace"
    PARTITION_FILE_ATOMIC_REPLACE = "partition_file_atomic_replace"
    STOCK_YEAR_ATOMIC_REPLACE = "stock_year_atomic_replace"
    NO_DATA_FILE = "no_data_file"
    CLICKHOUSE_TABLE_SYNC = "clickhouse_table_sync"
    POSTGRES_TABLE_SYNC = "postgres_table_sync"


class EventPolicy(str, Enum):
    DAGSTER_RUN_ONLY = "dagster_run_only"
    SUPPORTS_RUNLESS_EVENT_BACKFILL = "supports_runless_event_backfill"
    HEALTH_MATERIALIZATION_ONLY = "health_materialization_only"


class ComputeEngine(str, Enum):
    DUCKDB_SQL = "duckdb_sql"
    TUSHARE_RESOURCE = "tushare_resource"
    FILESYSTEM_CHECK = "filesystem_check"
    CLICKHOUSE_CLIENT = "clickhouse_client"
    POSTGRES_SQL = "postgres_sql"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True, slots=True)
class LakeAssetPerformanceContract:
    batch_grain: str
    compute_engine: ComputeEngine
    python_row_loop_allowed: bool
    source_request_policy: str
    notes: str


@dataclass(frozen=True, slots=True)
class LakeAssetCatalogEntry:
    asset_key: str
    dataset_id: str
    dataset_name: str
    layer: AssetLayer
    data_domain: DataDomain
    group_name: str
    source_system: SourceSystem
    data_contract: str
    data_contract_source: DataContractSource
    column_schema: tuple[ColumnContract, ...] | None
    path_template: str | None
    partition_model: PartitionModel
    source_api: str | None
    source_doc: str | None
    ingestion_sources: tuple[IngestionSource, ...]
    default_daily_ingestion_source: IngestionSource | None
    bootstrap_sources: tuple[IngestionSource, ...]
    blocking_check_names: tuple[str, ...]
    write_policy: WritePolicy
    event_policy: EventPolicy
    performance_contract: LakeAssetPerformanceContract
    notes: str = ""


RAW_TRADE_CALENDAR_CHECKS = ("raw_trade_calendar_contract_check",)
SILVER_TRADE_CALENDAR_CHECKS = (
    "silver_trade_calendar_required_columns_non_null",
    "silver_trade_calendar_unique_exchange_trade_date",
)
RAW_STOCK_BASIC_CHECKS = (
    "raw_stock_basic_contract_check",
    "raw_stock_basic_key_integrity_check",
)
SILVER_STOCK_BASIC_CHECKS = (
    "silver_stock_basic_contract_check",
    "silver_stock_basic_key_integrity_check",
    "silver_stock_basic_current_listed_domain_check",
)
SILVER_STOCK_LIFECYCLE_CHECKS = (
    "silver_stock_lifecycle_contract_check",
    "silver_stock_lifecycle_key_integrity_check",
    "silver_stock_lifecycle_domain_check",
)
RAW_NAMECHANGE_CHECKS = (
    "raw_namechange_contract_check",
    "raw_namechange_key_integrity_check",
    "raw_namechange_date_domain_check",
)
SILVER_NAMECHANGE_CHECKS = (
    "silver_namechange_contract_check",
    "silver_namechange_key_integrity_check",
    "silver_namechange_interval_domain_check",
)
SILVER_STOCK_IDENTITY_MAP_CHECKS = (
    "silver_stock_identity_map_contract_check",
    "silver_stock_identity_map_key_integrity_check",
    "silver_stock_identity_map_reference_domain_check",
)
SILVER_DC_INDUSTRY_HIERARCHY_CHECKS = ("silver_dc_industry_hierarchy_core_check",)
SILVER_DC_CONCEPT_CLASSIFICATION_CHECKS = ("silver_dc_concept_classification_core_check",)
RAW_SUSPEND_D_CHECKS = (
    "raw_suspend_d_contract_check",
    "raw_suspend_d_partition_allowed_check",
)
SILVER_STOCK_SUSPEND_DAILY_CHECKS = (
    "silver_suspend_d_key_integrity_check",
    "silver_suspend_d_suspend_type_domain_check",
    "silver_suspend_d_partition_allowed_check",
)
RAW_STOCK_DAILY_CHECKS = (
    "raw_stock_daily_contract_check",
    "raw_stock_daily_key_integrity_check",
    "raw_stock_daily_tradable_universe_check",
    "raw_stock_daily_partition_allowed_check",
)
RAW_STK_NINETURN_CHECKS = (
    "raw_tushare_stk_nineturn_contract_check",
    "raw_tushare_stk_nineturn_content_integrity_check",
)
SILVER_STOCK_NINETURN_DAILY_CHECKS = (
    "silver_stock_nineturn_daily_contract_check",
    "silver_stock_nineturn_daily_canonical_integrity_check",
)
SILVER_STOCK_DAILY_CHECKS = (
    "silver_stock_daily_contract_check",
    "silver_stock_daily_key_integrity_check",
    "silver_stock_daily_value_domain_check",
    "silver_stock_daily_lifecycle_coverage_check",
    "silver_stock_daily_tradable_universe_check",
    "silver_stock_daily_partition_allowed_check",
)
RAW_ADJ_FACTOR_CHECKS = (
    "raw_adj_factor_contract_check",
    "raw_adj_factor_key_value_integrity_check",
    "raw_adj_factor_partition_allowed_check",
)
SILVER_ADJ_FACTOR_CHECKS = (
    "silver_adj_factor_contract_check",
    "silver_adj_factor_key_value_integrity_check",
    "silver_adj_factor_lifecycle_coverage_check",
    "silver_adj_factor_partition_allowed_check",
)
GOLD_STOCK_DAILY_QFQ_CHECKS = ("gold_stock_daily_qfq_contract_check",)
GOLD_STOCK_DAILY_TREND_CHANNEL_CHECKS = (
    "gold_stock_daily_trend_channel_contract_check",
    "gold_stock_daily_trend_channel_input_coverage_check",
)
GOLD_STOCK_DAILY_TREND_CHANNEL_STATE_CHECKS = (
    "gold_stock_daily_trend_channel_state_contract_check",
)
GOLD_STOCK_DAILY_QFQ_NINETURN_CHECKS = (
    "gold_stock_daily_qfq_nineturn_integrity_check",
)
RAW_STK_MINS_CHECKS = (
    "raw_stk_mins_contract_check",
    "raw_stk_mins_key_integrity_check",
    "raw_stk_mins_value_domain_check",
)
SILVER_STK_MINS_CHECKS = (
    "silver_stk_mins_contract_check",
    "silver_stk_mins_key_integrity_check",
    "silver_stk_mins_reference_coverage_check",
    "silver_stk_mins_value_domain_check",
)
GOLD_STK_MINS_QFQ_BASE_CHECKS = (
    "gold_stk_mins_qfq_contract_check",
    "gold_stk_mins_qfq_key_integrity_check",
    "gold_stk_mins_qfq_value_domain_check",
)
GOLD_STK_MINS_QFQ_NATIVE_CHECKS = (
    *GOLD_STK_MINS_QFQ_BASE_CHECKS,
    "gold_stk_mins_qfq_source_coverage_check",
)
GOLD_STK_MINS_QFQ_DERIVED_CHECKS = (
    "gold_stk_mins_qfq_derived_source_coverage_check",
    *GOLD_STK_MINS_QFQ_BASE_CHECKS,
)
GOLD_STK_MINS_QFQ_NINETURN_CHECKS_BY_FREQ = {
    freq: (f"gold_stk_mins_qfq_nineturn_{freq}m_integrity_check",)
    for freq in (30, 60, 90, 120)
}
GOLD_MAJOR_INDEX_DAILY_NINETURN_CHECKS = (
    "gold_major_index_daily_nineturn_integrity_check",
)
GOLD_MAJOR_INDEX_MINS_NINETURN_CHECKS_BY_FREQ = {
    freq: (f"gold_major_index_mins_nineturn_{freq}m_integrity_check",)
    for freq in (5, 15, 30, 60, 90, 120)
}
GOLD_STK_MINS_QFQ_MACD_KDJ_CHECKS = (
    "gold_stk_mins_qfq_macd_kdj_contract_check",
    "gold_stk_mins_qfq_macd_kdj_source_coverage_check",
)
GOLD_STK_MINS_QFQ_MACD_KDJ_STATE_CHECKS = (
    "gold_stk_mins_qfq_macd_kdj_state_file_exists_and_schema_check",
    "gold_stk_mins_qfq_macd_kdj_state_latest_coverage_check",
)
RAW_INDEX_BASIC_CHECKS = (
    "raw_index_basic_contract_check",
    "raw_index_basic_key_integrity_check",
    "raw_index_basic_date_domain_check",
)
SILVER_INDEX_BASIC_CHECKS = (
    "silver_index_basic_contract_check",
    "silver_index_basic_key_integrity_check",
    "silver_index_basic_lifecycle_domain_check",
)
RAW_INDEX_DAILY_BY_DATE_CHECKS = (
    "raw_index_daily_code_coverage_check",
    "raw_index_daily_file_contract_check",
)
SILVER_INDEX_DAILY_CHECKS = (
    "silver_index_daily_contract_check",
    "silver_index_daily_key_integrity_check",
    "silver_index_daily_value_domain_check",
    "silver_index_daily_registered_code_coverage_check",
)
GOLD_MARKET_MAJOR_INDICES_DAILY_CHECKS = (
    "gold_market_major_indices_daily_contract_check",
    "gold_market_major_indices_daily_value_domain_check",
    "gold_market_major_indices_daily_seed_coverage_check",
    "gold_market_major_indices_daily_ranking_consistency_check",
)
GOLD_MARKET_BREADTH_CHECKS = (
    "gold_market_breadth_contract_check",
    "gold_market_breadth_value_domain_check",
    "gold_market_breadth_silver_reconciliation_check",
    "gold_market_breadth_partition_allowed_check",
)
GOLD_STOCK_RETURN_DISTRIBUTION_CHECKS = (
    "gold_stock_return_distribution_contract_check",
    "gold_stock_return_distribution_value_domain_check",
    "gold_stock_return_distribution_silver_reconciliation_check",
    "gold_stock_return_distribution_partition_allowed_check",
)
GOLD_WEALTH_MARKET_TURNOVER_CHECKS = (
    "gold_wealth_market_turnover_integrity_check",
)
CH_SHARE_FACT_MARKET_BREADTH_DAILY_CHECKS = (
    "ch_share_fact_market_breadth_contract_check",
    "ch_share_fact_market_breadth_gold_reconciliation_check",
)
PROD_CH_SHARE_FACT_MARKET_BREADTH_DAILY_CHECKS = (
    "prod_ch_share_fact_market_breadth_date_matches_partition",
    "prod_ch_share_fact_market_breadth_row_count_is_one",
    "prod_ch_share_fact_market_breadth_row_matches_local",
    "prod_ch_share_fact_market_breadth_updated_at_not_older_than_local",
)
LAKE_ROOT_HEALTH_CHECKS = ("lake_root_health_ready",)


def _perf(
    *,
    batch_grain: str,
    compute_engine: ComputeEngine,
    source_request_policy: str,
    python_row_loop_allowed: bool = False,
    notes: str = "",
) -> LakeAssetPerformanceContract:
    return LakeAssetPerformanceContract(
        batch_grain=batch_grain,
        compute_engine=compute_engine,
        python_row_loop_allowed=python_row_loop_allowed,
        source_request_policy=source_request_policy,
        notes=notes,
    )


def _model(
    model: PartitionModel,
    family: PartitionModelFamily,
    layer: AssetLayer,
    asset_family: str,
    dagster_partition_dimension: str | None,
    physical_layout: PartitionPhysicalLayout,
    notes: str = "",
) -> PartitionModelDefinition:
    return PartitionModelDefinition(
        model=model,
        family=family,
        layer=layer,
        asset_family=asset_family,
        dagster_partition_dimension=dagster_partition_dimension,
        physical_layout=physical_layout,
        notes=notes,
    )


PARTITION_MODEL_DEFINITIONS = (
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_SZSE_SECURITY_CATEGORY_STATISTICS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        SZSE_STATISTICS_DATASET,
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_ETF_SHARE_SIZE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        ETF_SHARE_SIZE_DATASET,
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_DAILY_BASIC,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "index_daily_basic",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.INDEX_CODE_MONTH_PARTITION_RAW_INDEX_WEIGHT,
        PartitionModelFamily.NATURAL_MONTH_PARTITION,
        AssetLayer.RAW,
        "index_weight",
        "index_code__month",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(PartitionModel.WEEK_END_PARTITION_SILVER_INDEX_WEEKLY_FULL_FILE,
        PartitionModelFamily.NATURAL_WEEK_PARTITION,AssetLayer.SILVER,"index_weekly","week_end_date",PartitionPhysicalLayout.SINGLE_FILE),
    _model(PartitionModel.MONTH_PARTITION_SILVER_INDEX_MONTHLY_FULL_FILE,
        PartitionModelFamily.NATURAL_MONTH_PARTITION,AssetLayer.SILVER,"index_monthly","month",PartitionPhysicalLayout.SINGLE_FILE),
    _model(
        PartitionModel.WEEK_END_PARTITION_RAW_INDEX_WEEKLY_FULL_FILE,
        PartitionModelFamily.NATURAL_WEEK_PARTITION, AssetLayer.RAW, "index_weekly",
        "week_end_date", PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.MONTH_PARTITION_RAW_INDEX_MONTHLY_FULL_FILE,
        PartitionModelFamily.NATURAL_MONTH_PARTITION, AssetLayer.RAW, "index_monthly",
        "month", PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_ind_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_ind_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_CNT_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_cnt_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_CNT_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_cnt_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_ind_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_ind_ths",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_MKT_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW, "moneyflow_mkt_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_MKT_DC,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER, "moneyflow_mkt_dc",
        "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(PartitionModel.ANN_DATE_PARTITION_RAW_ANNS_D, PartitionModelFamily.NATURAL_DATE_PARTITION, AssetLayer.RAW, "anns_d", "ann_date", PartitionPhysicalLayout.PARTITION_FILE, notes="自然日；空日合法；不依赖交易日或股票池"),
    _model(
        PartitionModel.NEWS_DATE_PARTITION_SILVER_CCTV_NEWS,
        PartitionModelFamily.NATURAL_DATE_PARTITION, AssetLayer.SILVER,
        CCTV_NEWS_DATASET, "news_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.NEWS_DATE_PARTITION_SILVER_MAJOR_NEWS,
        PartitionModelFamily.NATURAL_DATE_PARTITION, AssetLayer.SILVER,
        MAJOR_NEWS_DATASET, "news_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.NEWS_DATE_PARTITION_SILVER_NEWS,
        PartitionModelFamily.NATURAL_DATE_PARTITION, AssetLayer.SILVER,
        NEWS_DATASET, "news_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.NON_PARTITIONED_RAW_TOP10_FLOAT_HOLDERS_BY_REPORT_PERIOD,
        PartitionModelFamily.NON_PARTITIONED, AssetLayer.RAW, TOP10_FLOAT_HOLDERS_DATASET,
        None, PartitionPhysicalLayout.PARTITION_FILE,
        notes="无 Dagster 分区；按源 end_date 写 report_period 目录。",
    ),
    _model(
        PartitionModel.NON_PARTITIONED_SILVER_STOCK_TOP10_FLOATHOLDERS_BY_REPORT_PERIOD,
        PartitionModelFamily.NON_PARTITIONED, AssetLayer.SILVER, SILVER_TOP10_FLOATHOLDERS_DATASET,
        None, PartitionPhysicalLayout.PARTITION_FILE,
        notes="无 Dagster 分区；逐自然季末发布有效股东名单。",
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_STOCK_SUSPEND_CONFIRMED,
        PartitionModelFamily.FULL_FILE, AssetLayer.SILVER, "stock_suspend_confirmed",
        None, PartitionPhysicalLayout.SINGLE_FILE,
        notes="固定历史事实；人工单文件发布，无每日freshness。",
    ),
    _model(
        PartitionModel.FULL_FILE_RAW_TRADE_CALENDAR,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.RAW,
        "trade_calendar",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_TRADE_CALENDAR,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "trade_calendar",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_RAW_STOCK_BASIC,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.RAW,
        "stock_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_STOCK_BASIC,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "stock_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_STOCK_LIFECYCLE,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "stock_lifecycle",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_RAW_NAMECHANGE,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.RAW,
        "namechange",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_NAMECHANGE,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "namechange",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_STOCK_IDENTITY_MAP,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "stock_identity_map",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_DC_INDUSTRY_HIERARCHY,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "dc_industry_hierarchy",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_DC_CONCEPT_CLASSIFICATION,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "dc_concept_classification",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_RAW_INDEX_BASIC,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.RAW,
        "index_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_INDEX_BASIC,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "index_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
    ),
    _model(
        PartitionModel.FULL_FILE_RAW_ETF_BASIC_VERSIONED,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.RAW,
        "etf_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
        notes="每次 materialization 指向一个 content-addressed 不可变单文件版本。",
    ),
    _model(
        PartitionModel.FULL_FILE_SILVER_ETF_BASIC_VERSIONED,
        PartitionModelFamily.FULL_FILE,
        AssetLayer.SILVER,
        "etf_basic",
        None,
        PartitionPhysicalLayout.SINGLE_FILE,
        notes="每次 materialization 指向与 Raw snapshot_id 对齐的不可变单文件版本。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_DAILY_INFO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "daily_info",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_SZ_DAILY_INFO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "sz_daily_info",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MARGIN_DETAIL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "margin_detail",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MARGIN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "margin",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_DAILY_BASIC,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "daily_basic",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_STOCK_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "stock_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "stock_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_STK_NINETURN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "stk_nineturn",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_NINETURN_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "stock_nineturn_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_STK_LIMIT,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "stk_limit", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_THS_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "ths_daily", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "ths_daily", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_THS_INDEX,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "ths_index", "snapshot_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_INDEX,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "ths_index", "snapshot_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_THS_MEMBER,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "ths_member", "snapshot_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_MEMBER,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "ths_member", "snapshot_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_LIMIT_LIST_D,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "limit_list_d", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_D,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "limit_list_d", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_LIMIT_LIST_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.RAW,
        "limit_list_ths", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_THS,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "limit_list_ths", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STK_LIMIT,
        PartitionModelFamily.TRADE_DATE_PARTITION, AssetLayer.SILVER,
        "stk_limit", "trade_date", PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_ADJ_FACTOR,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "adj_factor",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_ADJ_FACTOR,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "adj_factor",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_daily_qfq",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_daily_trend_channel",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL_STATE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_daily_trend_channel",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ_NINETURN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_daily_qfq_nineturn",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_NINETURN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stk_mins_qfq_nineturn",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_DC_DAILY_TECHNICAL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "dc_daily_technical",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_SUSPEND_D,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "suspend_d",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_SUSPEND_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "stock_suspend_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "index_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "index_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_GLOBAL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "index_global",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="自然日分区；允许海外市场尚未发布时生成固定 schema 空文件。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_GLOBAL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "index_global",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="自然日分区；Silver 与 Raw 同日对齐，允许空分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="指数分钟线五个源频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="指数分钟线 Silver 原生及派生频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_FUND_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "fund_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="基金日线 Raw 复用 ETF 行情共享交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "etf_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="ETF 日线 Silver 与 Raw 复用 ETF 行情共享交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_FUND_ADJ,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "fund_adj",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="基金复权因子 Raw 复用 ETF 行情共享交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_ADJ_FACTOR,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "etf_adj_factor",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="ETF 复权因子 Silver 与 Raw 复用 ETF 行情共享交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_ETF_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "etf_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="ETF 分钟 Raw 五个源频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "etf_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="ETF 分钟 Silver 五个源频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="指数分钟线 Gold 七频业务 K 线共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_MAJOR_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "major_index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数分钟线五个源频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_MAJOR_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "major_index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数分钟线 Silver 原生及派生频率共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "major_index_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数分钟线 Gold 七频业务 K 线共用专属交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_DAILY_NINETURN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "major_index_daily_nineturn",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数日线九转使用 11-code 物理 seed 和不复权 close。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        STRUCTURE_DATASET,
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数量化结构专用 SSE 交易日分区，一天一份文件。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_NINETURN,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "major_index_mins_nineturn",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="主要指数六频分钟九转共用主要指数分钟交易日分区；不含 1 分钟。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_IDX_FACTOR_PRO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "idx_factor_pro",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="日级指数技术因子使用独立主要指数技术因子交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_STK_FACTOR_PRO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "stk_factor_pro",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_FACTOR_PRO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "stock_factor_pro",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_FACTOR_PRO,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "index_factor_pro",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="Silver 与 Raw 共用主要指数技术因子交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "major_index_mins_technical",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="七个分钟频率共用主要指数分钟线交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "major_index_mins_technical_state",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="技术指标 state 与同频 technical 共用主要指数分钟线交易日分区。",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_DC_INDEX,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "dc_index",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_DC_MEMBER,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "dc_member",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_DC_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "dc_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_INDEX,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "dc_index",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_MEMBER,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "dc_member",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "dc_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_RAW_STOCK_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.RAW,
        "stock_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_MINS,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.SILVER,
        "stock_mins",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_STOCK_YEAR_FILE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_mins_qfq",
        "trade_date",
        PartitionPhysicalLayout.STOCK_YEAR_FILE,
        notes="Dagster partition is trade_date; physical files are freq/ts_code/year.",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STOCK_YEAR_FILE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_mins_qfq_macd_kdj",
        "trade_date",
        PartitionPhysicalLayout.STOCK_YEAR_FILE,
        notes="Dagster partition is trade_date; physical files are freq/ts_code/year.",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STATE,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_mins_qfq_macd_kdj_state",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
        notes="State files are freq/trade_date partition files.",
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MARKET_MAJOR_INDICES_DAILY,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "market_major_indices_daily",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_MARKET_BREADTH,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "market_breadth",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_DC_BOARD_STRENGTH,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "dc_board_strength",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_LIMIT_STREAK,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_limit_streak",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_RETURN_DISTRIBUTION,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "stock_return_distribution",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER,
        PartitionModelFamily.TRADE_DATE_PARTITION,
        AssetLayer.GOLD,
        "wealth_market_turnover",
        "trade_date",
        PartitionPhysicalLayout.PARTITION_FILE,
    ),
    _model(
        PartitionModel.SERVING_TABLE_PROD_WEALTH_MARKET_TURNOVER,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "wealth_market_turnover",
        "trade_date",
        PartitionPhysicalLayout.POSTGRES_TABLE,
        notes="Prod PostgreSQL serving table sync partitioned by trade_date.",
    ),
    _model(
        PartitionModel.SERVING_TABLE_PROD_WEALTH_SECTOR_HIERARCHY,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "wealth_sector_hierarchy",
        None,
        PartitionPhysicalLayout.POSTGRES_TABLE,
        notes="Prod PostgreSQL full-snapshot hierarchy serving table sync.",
    ),
    _model(
        PartitionModel.SERVING_TABLE_PROD_STOCK_DAILY_QFQ_NINETURN,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "stock_daily_qfq_nineturn",
        "trade_date",
        PartitionPhysicalLayout.POSTGRES_TABLE,
        notes="Prod PostgreSQL QFQ nine-turn serving sync partitioned by trade_date.",
    ),
    _model(
        PartitionModel.SERVING_TABLE_PROD_INDEX_DAILY_NINETURN,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "major_index_daily_nineturn",
        "trade_date",
        PartitionPhysicalLayout.POSTGRES_TABLE,
        notes="Prod PostgreSQL index nine-turn serving sync partitioned by trade_date.",
    ),
    _model(
        PartitionModel.SERVING_TABLE_SERVING_MARKET_BREADTH,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "market_breadth",
        "trade_date",
        PartitionPhysicalLayout.SERVING_TABLE,
    ),
    _model(
        PartitionModel.SERVING_TABLE_SERVING_DC_DAILY_TECHNICAL,
        PartitionModelFamily.SERVING_TABLE,
        AssetLayer.SERVING,
        "board_fact_technical",
        "trade_date",
        PartitionPhysicalLayout.SERVING_TABLE,
    ),
    _model(
        PartitionModel.NON_PARTITIONED_PLATFORM_LAKE_ROOT_HEALTH,
        PartitionModelFamily.NON_PARTITIONED,
        AssetLayer.PLATFORM,
        "lake_root_health",
        None,
        PartitionPhysicalLayout.NO_DATA_FILE,
    ),
)


def _entry(
    *,
    asset_key: str,
    dataset_id: str,
    layer: AssetLayer,
    data_domain: DataDomain,
    group_name: str,
    source_system: SourceSystem,
    data_contract: str,
    data_contract_source: DataContractSource,
    column_schema: tuple[ColumnContract, ...] | None,
    path_template: str | None,
    partition_model: PartitionModel,
    source_api: str | None,
    source_doc: str | None,
    ingestion_sources: tuple[IngestionSource, ...],
    default_daily_ingestion_source: IngestionSource | None,
    bootstrap_sources: tuple[IngestionSource, ...],
    blocking_check_names: tuple[str, ...],
    write_policy: WritePolicy,
    event_policy: EventPolicy,
    performance_contract: LakeAssetPerformanceContract,
    notes: str = "",
) -> LakeAssetCatalogEntry:
    return LakeAssetCatalogEntry(
        asset_key=asset_key,
        dataset_id=dataset_id,
        dataset_name=get_dataset_chinese_name(dataset_id),
        layer=layer,
        data_domain=data_domain,
        group_name=group_name,
        source_system=source_system,
        data_contract=data_contract,
        data_contract_source=data_contract_source,
        column_schema=column_schema,
        path_template=path_template,
        partition_model=partition_model,
        source_api=source_api,
        source_doc=source_doc,
        ingestion_sources=ingestion_sources,
        default_daily_ingestion_source=default_daily_ingestion_source,
        bootstrap_sources=bootstrap_sources,
        blocking_check_names=blocking_check_names,
        write_policy=write_policy,
        event_policy=event_policy,
        performance_contract=performance_contract,
        notes=notes,
    )


def _tushare_raw_entry(
    *,
    asset_key: str,
    dataset_id: str,
    group_name: str,
    data_domain: DataDomain,
    data_contract: str,
    column_schema: tuple[ColumnContract, ...],
    path_template: str,
    partition_model: PartitionModel,
    source_api: str,
    source_doc: str,
    blocking_check_names: tuple[str, ...],
    batch_grain: str,
    bootstrap_sources: tuple[IngestionSource, ...] = (),
    source_request_policy: str = "tushare_request_per_asset_unit",
    performance_notes: str = "",
) -> LakeAssetCatalogEntry:
    return _entry(
        asset_key=asset_key,
        dataset_id=dataset_id,
        layer=AssetLayer.RAW,
        data_domain=data_domain,
        group_name=group_name,
        source_system=SourceSystem.TUSHARE,
        data_contract=data_contract,
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=column_schema,
        path_template=path_template,
        partition_model=partition_model,
        source_api=source_api,
        source_doc=source_doc,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=bootstrap_sources,
        blocking_check_names=blocking_check_names,
        write_policy=(
            WritePolicy.SINGLE_FILE_ATOMIC_REPLACE
            if batch_grain == "single_file"
            else WritePolicy.PARTITION_FILE_ATOMIC_REPLACE
        ),
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain=batch_grain,
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy=source_request_policy,
            notes=performance_notes,
        ),
    )


def _derived_entry(
    *,
    asset_key: str,
    dataset_id: str,
    layer: AssetLayer,
    data_domain: DataDomain,
    group_name: str,
    data_contract: str,
    column_schema: tuple[ColumnContract, ...],
    path_template: str | None,
    partition_model: PartitionModel,
    blocking_check_names: tuple[str, ...],
    batch_grain: str,
    write_policy: WritePolicy,
    event_policy: EventPolicy = EventPolicy.DAGSTER_RUN_ONLY,
    compute_engine: ComputeEngine = ComputeEngine.DUCKDB_SQL,
    bootstrap_sources: tuple[IngestionSource, ...] = (),
    notes: str = "",
) -> LakeAssetCatalogEntry:
    return _entry(
        asset_key=asset_key,
        dataset_id=dataset_id,
        layer=layer,
        data_domain=data_domain,
        group_name=group_name,
        source_system=SourceSystem.DERIVED,
        data_contract=data_contract,
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=column_schema,
        path_template=path_template,
        partition_model=partition_model,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=bootstrap_sources,
        blocking_check_names=blocking_check_names,
        write_policy=write_policy,
        event_policy=event_policy,
        performance_contract=_perf(
            batch_grain=batch_grain,
            compute_engine=compute_engine,
            source_request_policy="read_upstream_assets_only",
            notes=notes,
        ),
        notes=notes,
    )


LAKE_ASSET_CATALOG = (
    *(
        _derived_entry(asset_key=period.silver_asset,dataset_id=period.dataset_id,
            layer=AssetLayer.SILVER,data_domain=DataDomain.INDEX_TOPIC,group_name="index",
            data_contract=period.silver_contract,column_schema=schema,
            path_template=lake_path_template(path_function(PATH_TEMPLATE_LAKE_ROOT)),partition_model=model,
            blocking_check_names=(period.silver_check,),batch_grain=period.frequency,
            write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,event_policy=EventPolicy.DAGSTER_RUN_ONLY,
            bootstrap_sources=(IngestionSource.PROD_DB_READONLY,IngestionSource.DERIVED_FROM_ASSETS),
            notes="日更只读DG指数日线Silver；正式Raw优先，按键合并完整文件；无日线源请求。")
        for period,schema,path_function,model in (
            (INDEX_WEEKLY,SILVER_INDEX_WEEKLY_SCHEMA,silver_index_weekly_path,PartitionModel.WEEK_END_PARTITION_SILVER_INDEX_WEEKLY_FULL_FILE),
            (INDEX_MONTHLY,SILVER_INDEX_MONTHLY_SCHEMA,silver_index_monthly_path,PartitionModel.MONTH_PARTITION_SILVER_INDEX_MONTHLY_FULL_FILE),
        )
    ),
    *(
        _entry(
            asset_key=period.raw_asset, dataset_id=period.dataset_id,
            layer=AssetLayer.RAW, data_domain=DataDomain.INDEX_TOPIC, group_name="index",
            source_system=SourceSystem.TUSHARE, data_contract=period.raw_contract,
            data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
            column_schema=schema, path_template=lake_path_template(path_function(PATH_TEMPLATE_LAKE_ROOT)),
            partition_model=model, source_api=period.dataset_id, source_doc=period.source_doc,
            ingestion_sources=(IngestionSource.TUSHARE_API,),
            default_daily_ingestion_source=IngestionSource.TUSHARE_API,
            bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
            blocking_check_names=(period.raw_check,),
            write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.DAGSTER_RUN_ONLY,
            performance_contract=_perf(
                batch_grain=period.frequency, compute_engine=ComputeEngine.DUCKDB_SQL,
                python_row_loop_allowed=False,
                source_request_policy="11个对象期末点查unit，复用通用Tushare下载组件",
                notes="单期最多11行；DuckDB合并完整文件，单资产writer pool串行，失败人工原范围重跑。",
            ),
        )
        for period, schema, path_function, model in (
            (INDEX_WEEKLY, RAW_INDEX_WEEKLY_SCHEMA, raw_index_weekly_path,
             PartitionModel.WEEK_END_PARTITION_RAW_INDEX_WEEKLY_FULL_FILE),
            (INDEX_MONTHLY, RAW_INDEX_MONTHLY_SCHEMA, raw_index_monthly_path,
             PartitionModel.MONTH_PARTITION_RAW_INDEX_MONTHLY_FULL_FILE),
        )
    ),
    _entry(
        asset_key="raw_tushare_moneyflow", dataset_id="moneyflow",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW,
        source_api="moneyflow",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0170_个股资金流向.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One complete traditional stock date without market/pool filters; date+ts_code key; volumes in hands and amounts in ten-thousand yuan; all 20 source fields preserved, including source net_mf_vol and net_mf_amount without recomputation; <=20000 rows per round; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow", dataset_id="moneyflow",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_by_trade_date",
        column_schema=SILVER_MONEYFLOW_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW,
        blocking_check_names=(MONEYFLOW_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_ths", dataset_id="moneyflow_ths",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_ths_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_THS_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_THS,
        source_api="moneyflow_ths",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0348_个股资金流向（THS）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_THS_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One target THS stock date, all 13 source fields; SH/SZ expected codes from lifecycle minus final full-day suspensions; source missing <25 before merging. New non-NULL values replace old values; source NULLs and absent rows preserve prior values. Final Raw metadata stores missing-record and NULL-code JSON lists (name and ten numeric fields). Source receipt counts/digests remain independent of final Raw. <=20000 source/final rows; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer and atomic publication."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_ths", dataset_id="moneyflow_ths",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_ths_by_trade_date",
        column_schema=SILVER_MONEYFLOW_THS_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_THS,
        blocking_check_names=(MONEYFLOW_THS_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Raw job SUCCESS triggers the original Silver job for its target date and final Raw digest; native same-content run-key deduplication. Independent THS Silver reads the actual same-date Raw without event readiness rechecks, records its actual digest, normalizes trade_date to DATE and preserves all other values; existing file checks and atomic publication; no source requests or Silver retry polling.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_dc", dataset_id="moneyflow_dc",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_dc_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_DC_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_DC,
        source_api="moneyflow_dc",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0349_个股资金流向（DC）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_DC_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One complete DC stock date without market/pool filters; date+ts_code key, nullable name, source amounts in ten-thousand yuan; all 15 source fields preserved; <=20000 rows per round; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_dc", dataset_id="moneyflow_dc",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_dc_by_trade_date",
        column_schema=SILVER_MONEYFLOW_DC_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_DC,
        blocking_check_names=(MONEYFLOW_DC_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_ind_dc", dataset_id="moneyflow_ind_dc",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_ind_dc_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_IND_DC_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ind_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_DC,
        source_api="moneyflow_ind_dc",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0344_东财概念及行业板块资金流向（DC）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_IND_DC_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One complete DC board date across industry/concept/region; date+content_type+name key, nullable ts_code, yuan source amounts; <=20000 rows per round; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_ind_dc", dataset_id="moneyflow_ind_dc",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_ind_dc_by_trade_date",
        column_schema=SILVER_MONEYFLOW_IND_DC_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ind_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_DC,
        blocking_check_names=(MONEYFLOW_IND_DC_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_cnt_ths", dataset_id="moneyflow_cnt_ths",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_cnt_ths_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_CNT_THS_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_cnt_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_CNT_THS,
        source_api="moneyflow_cnt_ths",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0371_同花顺概念板块资金流向（THS）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_CNT_THS_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One complete concept date, <=20000 rows per round; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_cnt_ths", dataset_id="moneyflow_cnt_ths",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_cnt_ths_by_trade_date",
        column_schema=SILVER_MONEYFLOW_CNT_THS_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_cnt_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_CNT_THS,
        blocking_check_names=(MONEYFLOW_CNT_THS_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_ind_ths", dataset_id="moneyflow_ind_ths",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_ind_ths_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_IND_THS_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ind_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_IND_THS,
        source_api="moneyflow_ind_ths",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0343_同花顺行业资金流向（THS）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_IND_THS_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One complete industry date, <=20000 rows per round; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_ind_ths", dataset_id="moneyflow_ind_ths",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_ind_ths_by_trade_date",
        column_schema=SILVER_MONEYFLOW_IND_THS_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_ind_ths", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_IND_THS,
        blocking_check_names=(MONEYFLOW_IND_THS_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key="raw_tushare_moneyflow_mkt_dc", dataset_id="moneyflow_mkt_dc",
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_moneyflow_mkt_dc_raw_by_trade_date",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_MONEYFLOW_MKT_DC_SCHEMA,
        path_template=lake_path_template(raw_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_mkt_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MONEYFLOW_MKT_DC,
        source_api="moneyflow_mkt_dc",
        source_doc="docs/sources/tushare/股票数据/资金流向数据/0345_大盘资金流向（DC）.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MONEYFLOW_MKT_DC_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="trade_date", compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                                   source_request_policy="moneyflow_two_round_bounded_pages",
                                   notes="One row per date; two stable rounds, 60-second gap; 64 requests/300 seconds; original namespace writer."),
    ),
    _derived_entry(
        asset_key="silver_moneyflow_mkt_dc", dataset_id="moneyflow_mkt_dc",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="moneyflow",
        data_contract="standardized_moneyflow_mkt_dc_by_trade_date",
        column_schema=SILVER_MONEYFLOW_MKT_DC_SCHEMA,
        path_template=lake_path_template(silver_moneyflow_path(PATH_TEMPLATE_LAKE_ROOT, "moneyflow_mkt_dc", PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MONEYFLOW_MKT_DC,
        blocking_check_names=(MONEYFLOW_MKT_DC_SILVER_CHECK,),
        batch_grain="trade_date", write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Same-day green Raw with matching physical hash; only normalize trade_date to DATE; no source requests.",
    ),
    _entry(
        asset_key=CCTV_NEWS_ASSET, dataset_id=CCTV_NEWS_DATASET,
        layer=AssetLayer.SILVER, data_domain=DataDomain.NEWS, group_name="news",
        source_system=SourceSystem.TUSHARE, data_contract=CCTV_NEWS_CONTRACT_NAME,
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=SILVER_CCTV_NEWS_SCHEMA,
        path_template=lake_path_template(silver_cctv_news_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.NEWS_DATE_PARTITION_SILVER_CCTV_NEWS,
        source_api=CCTV_NEWS_DATASET, source_doc=CCTV_NEWS_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY, IngestionSource.TUSHARE_API),
        blocking_check_names=(CCTV_NEWS_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="one broadcast day; historical capture up to 30 days",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="TushareDownloader date unit, limit/offset 100",
            notes="北京时间每日22:35取当天稿件；候选按日原子提升；零行缺口保留。",
        ),
    ),
    _entry(
        asset_key=MAJOR_NEWS_ASSET, dataset_id=MAJOR_NEWS_DATASET,
        layer=AssetLayer.SILVER, data_domain=DataDomain.NEWS, group_name="news",
        source_system=SourceSystem.TUSHARE, data_contract=MAJOR_NEWS_CONTRACT_NAME,
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=SILVER_MAJOR_NEWS_SCHEMA,
        path_template=lake_path_template(silver_major_news_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.NEWS_DATE_PARTITION_SILVER_MAJOR_NEWS,
        source_api=MAJOR_NEWS_DATASET, source_doc=MAJOR_NEWS_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(MAJOR_NEWS_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="one Shanghai publication day or one half-hour advance",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="TushareDownloader source window, split at 400 rows",
            notes="30 分钟同步及 270 分钟回看，历史单日 128 行游标，逐日原子交付。",
        ),
    ),
    _entry(
        asset_key=NEWS_ASSET, dataset_id=NEWS_DATASET,
        layer=AssetLayer.SILVER, data_domain=DataDomain.NEWS, group_name="news",
        source_system=SourceSystem.TUSHARE, data_contract=NEWS_CONTRACT_NAME,
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=SILVER_NEWS_SCHEMA,
        path_template=lake_path_template(silver_news_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.NEWS_DATE_PARTITION_SILVER_NEWS,
        source_api=NEWS_DATASET, source_doc=NEWS_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY, IngestionSource.TUSHARE_API),
        blocking_check_names=(NEWS_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="Shanghai publication day for history and catch-up; 30 minutes in routine updates",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="TushareDownloader per source, limit/offset 1500",
            notes="历史明细按日捕获，每次游标取 512 行。按日原子交付，日更回看 30 分钟。",
        ),
    ),
    _entry(
        asset_key=ANNOUNCEMENT_ASSET, dataset_id="anns_d", layer=AssetLayer.RAW,
        data_domain=DataDomain.BASIC_DATA, group_name="basic", source_system=SourceSystem.TUSHARE,
        data_contract="tushare_anns_d_six_field_mirror", data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_ANNS_D_SCHEMA,
        path_template=lake_path_template(raw_anns_d_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.ANN_DATE_PARTITION_RAW_ANNS_D,
        source_api="anns_d", source_doc=ANNOUNCEMENT_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,), default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,), blocking_check_names=ANNOUNCEMENT_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE, event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="one scheduled run: D-7..D+1; source/commit ann_date; bootstrap capture month", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="2000 rows/page; 5s interval; 100/day; 350/window; no window time limit",
            notes="单job九日；六字段版本合并；逐页持久化；2GB/2threads/20GB spill；自然日原子提升；事件不回滚文件"),
    ),
    _entry(
        asset_key=TOP10_FLOAT_HOLDERS_ASSET, dataset_id=TOP10_FLOAT_HOLDERS_DATASET,
        layer=AssetLayer.RAW, data_domain=DataDomain.BASIC_DATA, group_name="basic",
        source_system=SourceSystem.TUSHARE, data_contract=TOP10_FLOAT_HOLDERS_DATASET,
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TOP10_FLOAT_HOLDERS_SCHEMA,
        path_template=lake_path_template(raw_top10_floatholders_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.NON_PARTITIONED_RAW_TOP10_FLOAT_HOLDERS_BY_REPORT_PERIOD,
        source_api=TOP10_FLOAT_HOLDERS_DATASET, source_doc=TOP10_FLOAT_HOLDERS_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,), default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.TUSHARE_API,), blocking_check_names=(TOP10_FLOAT_HOLDERS_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE, event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="approved stock batch, commit by report_period", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="up to 1000 rows/page; per-run approved rate, request and time limits",
            notes="自然日披露窗口；按股票与报告期补缺；双期合并；逐页暂存和逐期原子提升。",
        ),
    ),
    _derived_entry(
        asset_key=SILVER_TOP10_FLOATHOLDERS_ASSET,
        dataset_id=SILVER_TOP10_FLOATHOLDERS_DATASET,
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="basic",
        data_contract=SILVER_TOP10_FLOATHOLDERS_CONTRACT,
        column_schema=SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
        path_template=lake_path_template(silver_stock_top10_floatholders_path(
            PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY,
        )),
        partition_model=(
            PartitionModel.NON_PARTITIONED_SILVER_STOCK_TOP10_FLOATHOLDERS_BY_REPORT_PERIOD
        ),
        blocking_check_names=(SILVER_TOP10_FLOATHOLDERS_CHECK,),
        batch_grain="one report_period per run",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="只读 Raw 季末文件；按股票核验变化；写单期有效名单。",
    ),
    _tushare_raw_entry(
        asset_key=ETF_SHARE_SIZE_ASSET,
        dataset_id=ETF_SHARE_SIZE_DATASET,
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=ETF_SHARE_SIZE_DATA_CONTRACT,
        column_schema=RAW_ETF_SHARE_SIZE_SCHEMA,
        path_template=lake_path_template(
            raw_etf_share_size_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_ETF_SHARE_SIZE,
        source_api=ETF_SHARE_SIZE_DATASET,
        source_doc=ETF_SHARE_SIZE_SOURCE_DOC,
        blocking_check_names=ETF_SHARE_SIZE_CHECKS,
        batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="one trade date or 2–5 open days per window, 5,000 rows/page",
        performance_notes="按日写一份已对账候选，发布历史候选时不重复请求源。",
    ),
    _tushare_raw_entry(
        asset_key=INDEX_DAILY_BASIC_ASSET,
        dataset_id="index_daily_basic",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=INDEX_DAILY_BASIC_DATA_CONTRACT,
        column_schema=RAW_INDEX_DAILY_BASIC_SCHEMA,
        path_template=lake_path_template(
            raw_index_daily_basic_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_DAILY_BASIC,
        source_api="index_dailybasic",
        source_doc=INDEX_DAILY_BASIC_SOURCE_DOC,
        blocking_check_names=INDEX_DAILY_BASIC_CHECKS,
        batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="single SSE trade date or one index per calendar year, 3,000 rows/page",
        performance_notes="历史逐代码取齐并保存区间，按日准备候选，发布时不重复请求。",
    ),
    _tushare_raw_entry(
        asset_key=INDEX_WEIGHT_ASSET,
        dataset_id="index_weight",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=INDEX_WEIGHT_DATA_CONTRACT,
        column_schema=RAW_INDEX_WEIGHT_SCHEMA,
        path_template=lake_path_template(
            raw_index_weight_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.INDEX_CODE_MONTH_PARTITION_RAW_INDEX_WEIGHT,
        source_api="index_weight",
        source_doc=INDEX_WEIGHT_SOURCE_DOC,
        blocking_check_names=INDEX_WEIGHT_CHECKS,
        batch_grain="one index and calendar month per publication",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="one index and up to twelve months, 7,000 rows/page",
        performance_notes="历史与单月使用同一下载契约。历史区间取齐后分月准备候选，发布时复用。",
    ),
    _tushare_raw_entry(
        asset_key=DAILY_INFO_ASSET,
        dataset_id="daily_info",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=DAILY_INFO_DATA_CONTRACT,
        column_schema=RAW_DAILY_INFO_SCHEMA,
        path_template=lake_path_template(raw_daily_info_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_DAILY_INFO,
        source_api="daily_info",
        source_doc=DAILY_INFO_SOURCE_DOC,
        blocking_check_names=DAILY_INFO_CHECKS,
        batch_grain="trade_date",
        source_request_policy="shared downloader, 4,000 rows/page for daily; one response per history quarter",
        performance_notes="季度完整校验后按日发原生物化及检查，事件按窗口批量读回。",
    ),
    _tushare_raw_entry(
        asset_key=SZ_DAILY_INFO_ASSET,
        dataset_id="sz_daily_info",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=SZ_DAILY_INFO_DATA_CONTRACT,
        column_schema=RAW_SZ_DAILY_INFO_SCHEMA,
        path_template=lake_path_template(raw_sz_daily_info_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_SZ_DAILY_INFO,
        source_api="sz_daily_info",
        source_doc=SZ_DAILY_INFO_SOURCE_DOC,
        blocking_check_names=SZ_DAILY_INFO_CHECKS,
        batch_grain="trade_date",
        source_request_policy="shared downloader, 2,000 rows/page for daily; one response per history quarter",
        performance_notes="季度完整校验后按日发原生物化及检查，事件按窗口批量读回。",
    ),
    _entry(
        asset_key=SZSE_STATISTICS_ASSET,
        dataset_id=SZSE_STATISTICS_DATASET,
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.SZSE,
        data_contract=SZSE_STATISTICS_CONTRACT,
        data_contract_source=DataContractSource.EXCHANGE_REPORT_CONTRACT,
        column_schema=RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA,
        path_template=lake_path_template(
            raw_szse_security_category_statistics_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_SZSE_SECURITY_CATEGORY_STATISTICS,
        source_api="1803_sczm",
        source_doc=SZSE_STATISTICS_SOURCE_DOC,
        ingestion_sources=(IngestionSource.SZSE_OFFICIAL_REPORT,),
        default_daily_ingestion_source=None,
        bootstrap_sources=(),
        blocking_check_names=(SZSE_STATISTICS_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="One official XLSX per approved date, supplied to the manual DG job.",
        ),
    ),
    _tushare_raw_entry(
        asset_key=MARGIN_DETAIL_ASSET,
        dataset_id="margin_detail",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=MARGIN_DETAIL_DATA_CONTRACT,
        column_schema=RAW_MARGIN_DETAIL_SCHEMA,
        path_template=lake_path_template(raw_margin_detail_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MARGIN_DETAIL,
        source_api="margin_detail",
        source_doc=MARGIN_DETAIL_SOURCE_DOC,
        blocking_check_names=MARGIN_DETAIL_CHECKS,
        batch_grain="trade_date",
        source_request_policy="shared downloader, 1,000 rows/page, one complete unit per trade date",
        performance_notes="全日分页后用 DuckDB 对账，外置候选同设备提升并保留逐文件 checkpoint。",
    ),
    _tushare_raw_entry(
        asset_key=MARGIN_ASSET,
        dataset_id="margin",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract=MARGIN_DATA_CONTRACT,
        column_schema=RAW_MARGIN_SCHEMA,
        path_template=lake_path_template(raw_margin_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MARGIN,
        source_api="margin",
        source_doc=MARGIN_SOURCE_DOC,
        blocking_check_names=MARGIN_CHECKS,
        batch_grain="trade_date",
        source_request_policy="shared downloader, one request scope and one accepted page per trade date",
        performance_notes="按日期核对适用交易所各一行，候选逐值对账、同设备原子提升、逐文件 checkpoint。",
    ),
    _tushare_raw_entry(
        asset_key=DAILY_BASIC_ASSET,
        dataset_id="daily_basic",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="tushare_daily_basic_by_date",
        column_schema=RAW_DAILY_BASIC_SCHEMA,
        path_template=lake_path_template(raw_daily_basic_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_DAILY_BASIC,
        source_api="daily_basic",
        source_doc="docs/sources/tushare/股票数据/行情数据/0032_每日指标.md",
        blocking_check_names=DAILY_BASIC_CHECKS,
        batch_grain="trade_date",
        source_request_policy="6000 rows/page; 1s interval; 12 requests; 60s acceptance deadline",
        performance_notes="DuckDB逐页转换；外置候选；同日期非阻塞锁；write_new默认，显式replace；readiness最多10日。",
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_trade_calendar",
        dataset_id="trade_cal",
        group_name="calendar",
        data_domain=DataDomain.BASIC_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_TRADE_CALENDAR_SCHEMA,
        path_template=lake_path_template(
            raw_trade_calendar_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_RAW_TRADE_CALENDAR,
        source_api="trade_cal",
        source_doc="docs/sources/tushare/股票数据/基础数据/0026_交易日历.md",
        blocking_check_names=RAW_TRADE_CALENDAR_CHECKS,
        batch_grain="single_file",
        source_request_policy="SSE; no date filters; 6000 rows/page; stop on short page",
        performance_notes="每次写一个 staging 候选。校验实际日期范围后原子发布，并记录发布摘要。",
    ),
    _derived_entry(
        asset_key="silver_trade_calendar",
        dataset_id="trade_cal",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="calendar",
        data_contract="standardized_trade_calendar",
        column_schema=SILVER_TRADE_CALENDAR_SCHEMA,
        path_template=lake_path_template(
            silver_trade_calendar_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_TRADE_CALENDAR,
        blocking_check_names=SILVER_TRADE_CALENDAR_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        notes="读取已校验 Raw，按日期对账后原子发布单文件，失败可从 Silver 续跑。",
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_stock_basic",
        dataset_id="stock_basic",
        group_name="basic",
        data_domain=DataDomain.BASIC_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_STOCK_BASIC_SCHEMA,
        path_template=lake_path_template(raw_stock_basic_path(PATH_TEMPLATE_LAKE_ROOT)),
        partition_model=PartitionModel.FULL_FILE_RAW_STOCK_BASIC,
        source_api="stock_basic",
        source_doc="docs/sources/tushare/股票数据/基础数据/0025_股票基础信息.md",
        blocking_check_names=RAW_STOCK_BASIC_CHECKS,
        batch_grain="single_file",
    ),
    _derived_entry(
        asset_key="silver_stock_basic",
        dataset_id="stock_basic",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="basic",
        data_contract="current_listed_cny_stock_basic_lifecycle",
        column_schema=SILVER_STOCK_BASIC_SCHEMA,
        path_template=lake_path_template(
            silver_stock_basic_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_STOCK_BASIC,
        blocking_check_names=SILVER_STOCK_BASIC_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="silver_stock_lifecycle",
        dataset_id="stock_lifecycle",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="basic",
        data_contract="historical_cny_stock_lifecycle",
        column_schema=SILVER_STOCK_LIFECYCLE_SCHEMA,
        path_template=lake_path_template(
            silver_stock_lifecycle_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_STOCK_LIFECYCLE,
        blocking_check_names=SILVER_STOCK_LIFECYCLE_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        notes="Historical CNY stock lifecycle facts, including delisted stocks.",
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_namechange",
        dataset_id="namechange",
        group_name="basic",
        data_domain=DataDomain.BASIC_DATA,
        data_contract="source_mirror_deduplicated_full_snapshot",
        column_schema=RAW_TUSHARE_NAMECHANGE_SCHEMA,
        path_template=lake_path_template(raw_namechange_path(PATH_TEMPLATE_LAKE_ROOT)),
        partition_model=PartitionModel.FULL_FILE_RAW_NAMECHANGE,
        source_api="namechange",
        source_doc="docs/sources/tushare/股票数据/基础数据/0100_股票曾用名.md",
        blocking_check_names=RAW_NAMECHANGE_CHECKS,
        batch_grain="single_file",
    ),
    _derived_entry(
        asset_key="silver_namechange",
        dataset_id="namechange",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="basic",
        data_contract="standardized_namechange_event_timeline_full_snapshot",
        column_schema=SILVER_NAMECHANGE_SCHEMA,
        path_template=lake_path_template(
            silver_namechange_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_NAMECHANGE,
        blocking_check_names=SILVER_NAMECHANGE_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="silver_stock_identity_map",
        dataset_id="stock_identity_map",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="basic",
        data_contract="historical_stock_identity_full_snapshot",
        column_schema=SILVER_STOCK_IDENTITY_MAP_SCHEMA,
        path_template=lake_path_template(
            silver_stock_identity_map_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_STOCK_IDENTITY_MAP,
        blocking_check_names=SILVER_STOCK_IDENTITY_MAP_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
    ),
    _entry(
        asset_key="silver_dc_industry_hierarchy",
        dataset_id="dc_industry_hierarchy",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="board",
        source_system=SourceSystem.SEED,
        data_contract="eastmoney_dc_industry_hierarchy_with_board_codes_full_snapshot",
        data_contract_source=DataContractSource.SEED_CONTRACT,
        column_schema=SILVER_DC_INDUSTRY_HIERARCHY_SCHEMA,
        path_template=lake_path_template(
            silver_dc_industry_hierarchy_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_DC_INDUSTRY_HIERARCHY,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.SEED_FILE,),
        default_daily_ingestion_source=None,
        bootstrap_sources=(),
        blocking_check_names=SILVER_DC_INDUSTRY_HIERARCHY_CHECKS,
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="full_snapshot",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="manual_seed_and_single_reference_file",
            notes=(
                "Manual snapshot reads one versioned seed CSV and one explicitly selected "
                "silver_dc_index reference partition."
            ),
        ),
        notes="分类事实来自版本化东财行业层级 seed；silver_dc_index 仅补齐当前 BK 代码。",
    ),
    _entry(
        asset_key="silver_dc_concept_classification",
        dataset_id="dc_concept_classification",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="board",
        source_system=SourceSystem.SEED,
        data_contract="eastmoney_dc_concept_classification_full_snapshot",
        data_contract_source=DataContractSource.SEED_CONTRACT,
        column_schema=SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA,
        path_template=lake_path_template(
            silver_dc_concept_classification_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_DC_CONCEPT_CLASSIFICATION,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.SEED_FILE,),
        default_daily_ingestion_source=None,
        bootstrap_sources=(),
        blocking_check_names=SILVER_DC_CONCEPT_CLASSIFICATION_CHECKS,
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="full_snapshot",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="manual_seed_and_single_reference_file",
            notes=(
                "One approved classification CSV, two concept industry-tag CSVs for tagged versions, "
                "one fixed silver_dc_index reference file and a verified predecessor on upgrade. "
                "No source request."
            ),
        ),
        notes=(
            "版本化东财板块映射 CSV 决定三类归属，指定参考日的 silver_dc_index 校验 BK 代码及名称。"
            "从 v2 起，由各版本批准的两份 CSV 补充概念二级、三级行业标签。"
        ),
    ),
    _entry(
        asset_key="silver_stock_suspend_confirmed", dataset_id="stock_suspend_confirmed",
        layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        source_system=SourceSystem.SEED,
        data_contract="confirmed_stock_full_day_suspend_v1",
        data_contract_source=DataContractSource.SEED_CONTRACT,
        column_schema=SILVER_STOCK_SUSPEND_CONFIRMED_SCHEMA,
        path_template=lake_path_template(silver_stock_suspend_confirmed_path(PATH_TEMPLATE_LAKE_ROOT)),
        partition_model=PartitionModel.FULL_FILE_SILVER_STOCK_SUSPEND_CONFIRMED,
        source_api=None, source_doc=None, ingestion_sources=(IngestionSource.SEED_FILE,),
        default_daily_ingestion_source=None, bootstrap_sources=(IngestionSource.SEED_FILE,),
        blocking_check_names=(
            "silver_stock_suspend_confirmed_schema_check",
            "silver_stock_suspend_confirmed_approved_content_check",
        ),
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="one_confirmed_file", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="none", notes="4,022行固定事实；每次完整校验，无源请求。",
        ),
        notes="人工单writer；只允许缺失发布、等价复用、不等停止。仅最终停牌Silver业务消费。",
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_suspend_d",
        dataset_id="suspend_d",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_STOCK_SUSPEND_DAILY_SCHEMA,
        path_template=lake_path_template(
            raw_suspend_d_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_SUSPEND_D,
        source_api="suspend_d",
        source_doc="docs/sources/tushare/股票数据/行情数据/0214_每日停复牌信息.md",
        blocking_check_names=RAW_SUSPEND_D_CHECKS,
        batch_grain="trade_date",
    ),
    _derived_entry(
        asset_key="silver_stock_suspend_daily",
        dataset_id="suspend_d",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="standardized_stock_suspend_daily",
        column_schema=SILVER_STOCK_SUSPEND_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_stock_suspend_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_SUSPEND_DAILY,
        blocking_check_names=SILVER_STOCK_SUSPEND_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_stock_daily",
        dataset_id="daily",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_STOCK_DAILY_SCHEMA,
        path_template=lake_path_template(
            raw_stock_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_STOCK_DAILY,
        source_api="daily",
        source_doc="docs/sources/tushare/股票数据/行情数据/0027_A股日线行情.md",
        blocking_check_names=RAW_STOCK_DAILY_CHECKS,
        batch_grain="trade_date",
    ),
    _entry(
        asset_key="raw_tushare_stk_nineturn",
        dataset_id="stk_nineturn",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="source_mirror",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_STK_NINETURN_SCHEMA,
        path_template=lake_path_template(
            raw_stk_nineturn_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_STK_NINETURN,
        source_api="stk_nineturn",
        source_doc="docs/sources/tushare/股票数据/特色数据/0364_神奇九转指标.md",
        ingestion_sources=(
            IngestionSource.TUSHARE_API,
            IngestionSource.PROD_DB_READONLY,
        ),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=RAW_STK_NINETURN_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy=(
                "daily_tushare_limit_offset; historical_prod_db_readonly"
            ),
            notes="Daily source is Tushare; prod DB is bootstrap-only.",
        ),
        notes=(
            "Raw preserves source stock codes. Historical bootstrap accepts only "
            "the approved prod DB export manifest."
        ),
    ),
    _derived_entry(
        asset_key="silver_stock_nineturn_daily",
        dataset_id="stock_nineturn_daily",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="canonical_stock_nineturn_daily",
        column_schema=SILVER_STOCK_NINETURN_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_stock_nineturn_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_NINETURN_DAILY
        ),
        blocking_check_names=SILVER_STOCK_NINETURN_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Derived from raw_tushare_stk_nineturn and "
            "silver_stock_identity_map; emits latest_ts_code only."
        ),
    ),
    _derived_entry(
        asset_key="silver_stock_daily",
        dataset_id="daily",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="standardized_stock_daily_quote",
        column_schema=SILVER_STOCK_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_stock_daily_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_DAILY,
        blocking_check_names=SILVER_STOCK_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _tushare_raw_entry(
        asset_key=ths_daily.RAW_ASSET, dataset_id="ths_daily",
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_daily.RAW_CONTRACT, column_schema=RAW_TUSHARE_THS_DAILY_SCHEMA,
        path_template=lake_path_template(raw_ths_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_THS_DAILY,
        source_api="ths_daily", source_doc=THS_DAILY_SOURCE_DOC,
        blocking_check_names=(ths_daily.RAW_CHECK,), batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="BY_POINT trade_date across all markets, limit 3000",
        performance_notes="按上交所开市日请求全部市场，只翻满页。",
    ),
    _derived_entry(
        asset_key=ths_daily.SILVER_ASSET, dataset_id="ths_daily", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_daily.SILVER_CONTRACT, column_schema=SILVER_THS_DAILY_SCHEMA,
        path_template=lake_path_template(silver_ths_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_DAILY,
        blocking_check_names=(ths_daily.SILVER_CHECK,), batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="只读同日 Raw，转换交易日期并逐列核对。",
    ),
    _tushare_raw_entry(
        asset_key=limit_list_ths.RAW_ASSET, dataset_id="limit_list_ths",
        data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        data_contract=limit_list_ths.RAW_CONTRACT, column_schema=RAW_TUSHARE_LIMIT_LIST_THS_SCHEMA,
        path_template=lake_path_template(raw_limit_list_ths_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_LIMIT_LIST_THS,
        source_api="limit_list_ths", source_doc=LIMIT_LIST_THS_SOURCE_DOC,
        blocking_check_names=(limit_list_ths.RAW_CHECK,), batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="BY_POINT trade_date, five limit_type units, limit 4000",
        performance_notes="按开市日分五类取数，每类独立翻满页。",
    ),
    _derived_entry(
        asset_key=limit_list_ths.SILVER_ASSET, dataset_id="limit_list_ths", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        data_contract=limit_list_ths.SILVER_CONTRACT, column_schema=SILVER_LIMIT_LIST_THS_SCHEMA,
        path_template=lake_path_template(silver_limit_list_ths_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_THS,
        blocking_check_names=(limit_list_ths.SILVER_CHECK,), batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="只读同日 Raw，转换交易日和四个涨跌停时刻，保留同股多榜。",
    ),
    _tushare_raw_entry(
        asset_key=ths_index.RAW_ASSET, dataset_id="ths_index",
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_index.RAW_CONTRACT, column_schema=RAW_TUSHARE_THS_INDEX_SCHEMA,
        path_template=lake_path_template(raw_ths_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_THS_INDEX,
        source_api="ths_index", source_doc=THS_INDEX_SOURCE_DOC,
        blocking_check_names=(ths_index.RAW_CHECK,), batch_grain="snapshot_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="Single current snapshot across all markets",
        performance_notes="只采集当日全市场板块列表，不按板块循环，不回填。",
    ),
    _derived_entry(
        asset_key=ths_index.SILVER_ASSET, dataset_id="ths_index", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_index.SILVER_CONTRACT, column_schema=SILVER_THS_INDEX_SCHEMA,
        path_template=lake_path_template(silver_ths_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_INDEX,
        blocking_check_names=(ths_index.SILVER_CHECK,), batch_grain="snapshot_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="只读同日 Raw，转换上市日期并逐列核对。",
    ),
    _tushare_raw_entry(
        asset_key=ths_member.RAW_ASSET, dataset_id="ths_member",
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_member.RAW_CONTRACT, column_schema=RAW_TUSHARE_THS_MEMBER_SCHEMA,
        path_template=lake_path_template(raw_ths_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_THS_MEMBER,
        source_api="ths_member", source_doc=THS_MEMBER_SOURCE_DOC,
        blocking_check_names=(ths_member.RAW_CHECK,), batch_grain="snapshot_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="Trade-date market pages of 6000 rows with absent-board checks or a complete per-board download",
        performance_notes="按交易日分页，单查无行板块。市场分页异常时按同日 A 股板块列表逐板块采集。",
    ),
    _derived_entry(
        asset_key=ths_member.SILVER_ASSET, dataset_id="ths_member", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="board",
        data_contract=ths_member.SILVER_CONTRACT, column_schema=SILVER_THS_MEMBER_SCHEMA,
        path_template=lake_path_template(silver_ths_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_THS_MEMBER,
        blocking_check_names=(ths_member.SILVER_CHECK,), batch_grain="snapshot_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="从同日 Raw 转换源交易日并按板块和证券组合键核对全部五列。",
    ),
    _entry(
        asset_key=limit_list_d.RAW_ASSET, dataset_id="limit_list_d", layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA, group_name="quote", source_system=SourceSystem.TUSHARE,
        data_contract=limit_list_d.RAW_CONTRACT, data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_LIMIT_LIST_D_SCHEMA,
        path_template=lake_path_template(raw_limit_list_d_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_LIMIT_LIST_D,
        source_api="limit_list_d", source_doc=LIMIT_LIST_D_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY, IngestionSource.TUSHARE_API),
        blocking_check_names=(limit_list_d.RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="Single trade date; 2500-row full-category offset pagination",
            notes="源端 19 列，整日零行待发布，历史按月只读封存、按日交付。",
        ),
    ),
    _derived_entry(
        asset_key=limit_list_d.SILVER_ASSET, dataset_id="limit_list_d", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        data_contract=limit_list_d.SILVER_CONTRACT, column_schema=SILVER_LIMIT_LIST_D_SCHEMA,
        path_template=lake_path_template(silver_limit_list_d_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_LIMIT_LIST_D,
        blocking_check_names=(limit_list_d.SILVER_CHECK,), batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _entry(
        asset_key=STK_LIMIT_RAW, dataset_id="stk_limit", layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA, group_name="quote", source_system=SourceSystem.TUSHARE,
        data_contract=STK_LIMIT_RAW_CONTRACT, data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_STK_LIMIT_SCHEMA,
        path_template=lake_path_template(raw_stk_limit_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_STK_LIMIT,
        source_api="stk_limit", source_doc=STK_LIMIT_SOURCE_DOC,
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY, IngestionSource.TUSHARE_API),
        blocking_check_names=(STK_LIMIT_RAW_CHECK,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="One-row morning probe; TushareDownloader offset pagination",
            notes="09:00 起面向早盘分区探测。完整股票七列校验后逐日原子发布。",
        ),
    ),
    _derived_entry(
        asset_key=STK_LIMIT_SILVER, dataset_id="stk_limit", layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        data_contract=STK_LIMIT_SILVER_CONTRACT, column_schema=SILVER_STK_LIMIT_SCHEMA,
        path_template=lake_path_template(silver_stk_limit_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_STK_LIMIT,
        blocking_check_names=(STK_LIMIT_SILVER_CHECK,), batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_adj_factor",
        dataset_id="adj_factor",
        group_name="quote",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_ADJ_FACTOR_SCHEMA,
        path_template=lake_path_template(
            raw_adj_factor_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_ADJ_FACTOR,
        source_api="adj_factor",
        source_doc="docs/sources/tushare/股票数据/行情数据/0028_复权因子.md",
        blocking_check_names=RAW_ADJ_FACTOR_CHECKS,
        batch_grain="trade_date",
    ),
    _derived_entry(
        asset_key="silver_adj_factor",
        dataset_id="adj_factor",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="standardized_adj_factor",
        column_schema=SILVER_ADJ_FACTOR_SCHEMA,
        path_template=lake_path_template(
            silver_adj_factor_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_ADJ_FACTOR,
        blocking_check_names=SILVER_ADJ_FACTOR_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _derived_entry(
        asset_key="gold_stock_daily_qfq",
        dataset_id="stock_daily_qfq",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="gold_stock_daily_forward_adjusted_quote",
        column_schema=GOLD_STOCK_DAILY_QFQ_SCHEMA,
        path_template=lake_path_template(
            gold_stock_daily_qfq_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ,
        blocking_check_names=GOLD_STOCK_DAILY_QFQ_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Daily qfq reads silver_stock_daily and silver_adj_factor. Historical "
            "bootstrap may use runless full-history materialization events and "
            "recent-window ordinary check events."
        ),
    ),
    _derived_entry(
        asset_key="gold_stock_daily_trend_channel",
        dataset_id="stock_daily_trend_channel",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="gold_stock_daily_qfq_trend_channel",
        column_schema=GOLD_STOCK_DAILY_TREND_CHANNEL_SCHEMA,
        path_template=lake_path_template(
            gold_stock_daily_trend_channel_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL
        ),
        blocking_check_names=GOLD_STOCK_DAILY_TREND_CHANNEL_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Daily precomputed trend-channel observations derived from stock daily "
            "QFQ bars with DuckDB set-based recursion; Python row loops are forbidden."
        ),
    ),
    _derived_entry(
        asset_key="gold_stock_daily_trend_channel_state",
        dataset_id="stock_daily_trend_channel_state",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="gold_stock_daily_qfq_trend_channel_state",
        column_schema=GOLD_STOCK_DAILY_TREND_CHANNEL_STATE_SCHEMA,
        path_template=lake_path_template(
            gold_stock_daily_trend_channel_state_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_TREND_CHANNEL_STATE
        ),
        blocking_check_names=GOLD_STOCK_DAILY_TREND_CHANNEL_STATE_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Daily exact recursive state paired with the trend-channel result; "
            "initialized lifecycle-valid stocks may carry state across suspended days."
        ),
    ),
    _derived_entry(
        asset_key="gold_stock_daily_qfq_nineturn",
        dataset_id="stock_daily_qfq_nineturn",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_daily_nineturn",
        column_schema=GOLD_STOCK_DAILY_QFQ_NINETURN_SCHEMA,
        path_template=lake_path_template(
            gold_stock_daily_qfq_nineturn_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_DAILY_QFQ_NINETURN
        ),
        blocking_check_names=GOLD_STOCK_DAILY_QFQ_NINETURN_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Fixed-formula non-repainting nine-turn output derived from daily QFQ bars.",
    ),
    _derived_entry(
        asset_key="gold_dc_daily_technical",
        dataset_id="dc_daily_technical",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="board",
        data_contract="gold_dc_daily_technical",
        column_schema=GOLD_DC_DAILY_TECHNICAL_SCHEMA,
        path_template=lake_path_template(
            gold_dc_daily_technical_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_DC_DAILY_TECHNICAL,
        blocking_check_names=DC_DAILY_TECHNICAL_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Single Gold technical-indicator asset over silver_dc_daily. "
            "MA/BOLL warmup remains NULL; formula checks stay in fixtures and "
            "the single core contract check, not separate high-cardinality checks."
        ),
    ),
)


LAKE_ASSET_CATALOG += tuple(
    _entry(
        asset_key=f"raw_stk_mins_{freq}m",
        dataset_id="stk_mins",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="source_mirror",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_STK_MINS_SCHEMA,
        path_template=lake_path_template(
            raw_stk_mins_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_STOCK_MINS,
        source_api="stk_mins",
        source_doc="docs/sources/tushare/股票数据/行情数据/0370_股票历史分钟行情.md",
        ingestion_sources=(
            IngestionSource.TUSHARE_API,
            IngestionSource.PROD_DB_READONLY,
        ),
        default_daily_ingestion_source=IngestionSource.PROD_DB_READONLY,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=RAW_STK_MINS_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="freq/trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="prod_db_batch_query_per_freq_or_tushare_fallback",
            notes="Raw source freqs remain limited to 1/5/15/30/60.",
        ),
    )
    for freq in (1, 5, 15, 30, 60)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"silver_stk_mins_{freq}m",
        dataset_id="stk_mins",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="standardized_stock_minute_bars",
        column_schema=SILVER_STK_MINS_SCHEMA,
        path_template=lake_path_template(
            silver_stk_mins_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_MINS,
        blocking_check_names=SILVER_STK_MINS_CHECKS,
        batch_grain="freq/trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=("Silver source freqs remain limited to 1/5/15/30/60. "
               "Approved frozen identities retain existing Silver history under "
               "stk_mins_silver_policy; new Raw rows do not extend that history."),
    )
    for freq in (1, 5, 15, 30, 60)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"gold_stk_mins_qfq_{freq}m",
        dataset_id="stk_mins_qfq",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_minute_bars",
        column_schema=GOLD_STK_MINS_QFQ_SCHEMA,
        path_template=lake_path_template(
            gold_stk_mins_qfq_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_TS_CODE,
                PATH_TEMPLATE_YEAR,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_STOCK_YEAR_FILE,
        blocking_check_names=GOLD_STK_MINS_QFQ_NATIVE_CHECKS,
        batch_grain="freq/year",
        write_policy=WritePolicy.STOCK_YEAR_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(
            IngestionSource.DERIVED_FROM_ASSETS,
        ),
        notes="Native qfq freqs are generated from silver stk_mins and adj_factor.",
    )
    for freq in (1, 5, 15, 30, 60)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"gold_stk_mins_qfq_{freq}m",
        dataset_id="stk_mins_qfq",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_minute_bars",
        column_schema=GOLD_STK_MINS_QFQ_SCHEMA,
        path_template=lake_path_template(
            gold_stk_mins_qfq_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_TS_CODE,
                PATH_TEMPLATE_YEAR,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_STOCK_YEAR_FILE,
        blocking_check_names=GOLD_STK_MINS_QFQ_DERIVED_CHECKS,
        batch_grain="freq/year",
        write_policy=WritePolicy.STOCK_YEAR_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Derived qfq freqs are generated directly from silver stk_mins and "
            "adj_factor: 90m from silver 30m, 120m from silver 60m."
        ),
    )
    for freq in (90, 120)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"gold_stk_mins_qfq_nineturn_{freq}m",
        dataset_id="stk_mins_qfq_nineturn",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_minute_nineturn",
        column_schema=GOLD_STK_MINS_QFQ_NINETURN_SCHEMA,
        path_template=lake_path_template(
            gold_stk_mins_qfq_nineturn_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_NINETURN
        ),
        blocking_check_names=GOLD_STK_MINS_QFQ_NINETURN_CHECKS_BY_FREQ[freq],
        batch_grain="freq/trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Fixed-formula non-repainting nine-turn output derived from same-frequency QFQ bars.",
    )
    for freq in (30, 60, 90, 120)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"gold_stk_mins_qfq_macd_kdj_{freq}m",
        dataset_id="stk_mins_qfq_macd_kdj",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_minute_macd_kdj_indicators",
        column_schema=GOLD_STK_MINS_QFQ_MACD_KDJ_SCHEMA,
        path_template=lake_path_template(
            gold_stk_mins_qfq_macd_kdj_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_TS_CODE,
                PATH_TEMPLATE_YEAR,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STOCK_YEAR_FILE,
        blocking_check_names=GOLD_STK_MINS_QFQ_MACD_KDJ_CHECKS,
        batch_grain="freq/year",
        write_policy=WritePolicy.STOCK_YEAR_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="MACD/KDJ indicator rows are derived only from seven-frequency gold qfq minute bars.",
    )
    for freq in (1, 5, 15, 30, 60, 90, 120)
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"gold_stk_mins_qfq_macd_kdj_state_{freq}m",
        dataset_id="stk_mins_qfq_macd_kdj_state",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="qfq_stock_minute_macd_kdj_indicator_state",
        column_schema=GOLD_STK_MINS_QFQ_MACD_KDJ_STATE_SCHEMA,
        path_template=lake_path_template(
            gold_stk_mins_qfq_macd_kdj_state_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_MINS_QFQ_MACD_KDJ_STATE,
        blocking_check_names=GOLD_STK_MINS_QFQ_MACD_KDJ_STATE_CHECKS,
        batch_grain="freq/trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="State rows persist the last recursive MACD/KDJ state per ts_code/freq/trade_date for future incremental computation.",
    )
    for freq in (1, 5, 15, 30, 60, 90, 120)
)

LAKE_ASSET_CATALOG += (
    _tushare_raw_entry(
        asset_key="raw_tushare_index_basic",
        dataset_id="index_basic",
        group_name="index",
        data_domain=DataDomain.INDEX_TOPIC,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_INDEX_BASIC_SCHEMA,
        path_template=lake_path_template(raw_index_basic_path(PATH_TEMPLATE_LAKE_ROOT)),
        partition_model=PartitionModel.FULL_FILE_RAW_INDEX_BASIC,
        source_api="index_basic",
        source_doc="docs/sources/tushare/指数专题/0094_指数基本信息.md",
        blocking_check_names=RAW_INDEX_BASIC_CHECKS,
        batch_grain="single_file",
    ),
    _derived_entry(
        asset_key="silver_index_basic",
        dataset_id="index_basic",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        data_contract="effective_index_basic",
        column_schema=SILVER_INDEX_BASIC_SCHEMA,
        path_template=lake_path_template(
            silver_index_basic_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_INDEX_BASIC,
        blocking_check_names=SILVER_INDEX_BASIC_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
    ),
    _entry(
        asset_key="raw_index_daily",
        dataset_id="index_daily",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        source_system=SourceSystem.PROD_CORE_DB,
        data_contract="prod_core_index_daily_by_date",
        data_contract_source=DataContractSource.PROD_SERVING_CONTRACT,
        column_schema=RAW_INDEX_DAILY_SCHEMA,
        path_template=lake_path_template(
            raw_index_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_DAILY,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.PROD_DB_READONLY,),
        default_daily_ingestion_source=IngestionSource.PROD_DB_READONLY,
        bootstrap_sources=(),
        blocking_check_names=RAW_INDEX_DAILY_BY_DATE_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="prod_core_db_one_readonly_query_per_trade_date",
            notes=(
                "Daily raw partition reads the runtime DG cn_a_index_ts_codes set, "
                "requires full prod serving coverage, and writes one by-date parquet file."
            ),
        ),
    ),
    _derived_entry(
        asset_key="silver_index_daily",
        dataset_id="index_daily",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        data_contract="active_index_daily",
        column_schema=SILVER_INDEX_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_index_daily_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_DAILY,
        blocking_check_names=SILVER_INDEX_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _tushare_raw_entry(
        asset_key="raw_index_global",
        dataset_id="index_global",
        group_name="index",
        data_domain=DataDomain.INDEX_TOPIC,
        data_contract="tushare_index_global_raw_by_trade_date",
        column_schema=RAW_INDEX_GLOBAL_SCHEMA,
        path_template=lake_path_template(
            raw_index_global_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_GLOBAL,
        source_api="index_global",
        source_doc="docs/sources/tushare/指数专题/0211_国际指数.md",
        blocking_check_names=INDEX_GLOBAL_RAW_CHECKS,
        batch_grain="one_date_one_step",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy="index_global_bounded_step_pagination",
        performance_notes=(
            "One natural date and one probe step per run; five steps are "
            "serialized and each step uses bounded pagination. Empty source "
            "observations are valid and do not imply full managed-code coverage."
        ),
    ),
    _derived_entry(
        asset_key="silver_index_global",
        dataset_id="index_global",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        data_contract="silver_index_global_by_trade_date",
        column_schema=SILVER_INDEX_GLOBAL_SCHEMA,
        path_template=lake_path_template(
            silver_index_global_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_GLOBAL,
        blocking_check_names=INDEX_GLOBAL_SILVER_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Reads only same-date Raw; empty natural-day Raw/Silver partitions "
            "are valid when the source published no rows."
        ),
    ),
    *tuple(
        _entry(
            asset_key=f"raw_index_mins_{freq}m",
            dataset_id="index_mins",
            layer=AssetLayer.RAW,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            source_system=SourceSystem.PROD_CORE_DB,
            data_contract="prod_core_index_mins_by_frequency_trade_date",
            data_contract_source=DataContractSource.PROD_SERVING_CONTRACT,
            column_schema=RAW_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                raw_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    f"{freq}min",
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_INDEX_MINS,
            source_api=None,
            source_doc="docs/sources/tushare/指数专题/0419_股票历史分钟行情.md",
            ingestion_sources=(IngestionSource.PROD_DB_READONLY,),
            default_daily_ingestion_source=IngestionSource.PROD_DB_READONLY,
            bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
            blocking_check_names=(f"raw_index_mins_{freq}m_core_check",),
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            performance_contract=_perf(
                batch_grain="freq/trade_date",
                compute_engine=ComputeEngine.DUCKDB_SQL,
                source_request_policy="prod_db_one_readonly_range_query_per_frequency",
                notes=(
                    "One read-only Prod range query per frequency; active pool "
                    "exact-code validation occurs before staging promotion."
                ),
            ),
        )
        for freq in (1, 5, 15, 30, 60)
    ),
    *tuple(
        _derived_entry(
            asset_key=f"silver_index_mins_{freq}m",
            dataset_id="index_mins",
            layer=AssetLayer.SILVER,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            data_contract="standardized_index_minute_bars",
            column_schema=SILVER_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                silver_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    f"{freq}min",
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_MINS,
            blocking_check_names=(f"silver_index_mins_{freq}m_core_check",),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes=(
                "Native frequencies preserve source vwap; derived 90m/120m "
                "use fixed complete windows and write vwap as NULL."
            ),
        )
        for freq in (1, 5, 15, 30, 60, 90, 120)
    ),
    *tuple(
        _derived_entry(
            asset_key=f"gold_index_mins_{freq}m",
            dataset_id="index_mins",
            layer=AssetLayer.GOLD,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            data_contract="canonical_cn_a_index_minute_business_bars",
            column_schema=GOLD_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                gold_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    freq,
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_INDEX_MINS,
            blocking_check_names=(f"gold_index_mins_{freq}m_core_check",),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes="Canonical business bars; non-1m has no standalone 09:30 row.",
        )
        for freq in (1, 5, 15, 30, 60, 90, 120)
    ),
    *tuple(
        _entry(
            asset_key=f"raw_major_index_mins_{freq}m",
            dataset_id="major_index_mins",
            layer=AssetLayer.RAW,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            source_system=SourceSystem.TUSHARE,
            data_contract="tushare_major_index_mins_exact_session",
            data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
            column_schema=RAW_MAJOR_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                raw_major_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    f"{freq}min",
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_MAJOR_INDEX_MINS,
            source_api="idx_mins",
            source_doc="docs/sources/tushare/指数专题/0419_股票历史分钟行情.md",
            ingestion_sources=(IngestionSource.TUSHARE_API,),
            default_daily_ingestion_source=IngestionSource.TUSHARE_API,
            bootstrap_sources=(IngestionSource.TUSHARE_API,),
            blocking_check_names=(f"raw_major_index_mins_{freq}m_core_check",),
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            performance_contract=_perf(
                batch_grain="freq/trade_date",
                compute_engine=ComputeEngine.TUSHARE_RESOURCE,
                source_request_policy="bounded_code_pages_11_codes_per_frequency",
                notes=(
                    "Explicit fields and bounded pagination; exact code/session "
                    "validation occurs before staging promotion."
                ),
            ),
        )
        for freq in (1, 5, 15, 30, 60)
    ),
    *tuple(
        _derived_entry(
            asset_key=f"silver_major_index_mins_{freq}m",
            dataset_id="major_index_mins",
            layer=AssetLayer.SILVER,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            data_contract="standardized_major_index_minute_bars",
            column_schema=SILVER_MAJOR_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                silver_major_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    f"{freq}min",
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_MAJOR_INDEX_MINS,
            blocking_check_names=(f"silver_major_index_mins_{freq}m_core_check",),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes=(
                "Native frequencies preserve source vwap and aggregate vol from the previous "
                "same-frequency Silver partition; 90m/120m use exchange-aware complete windows "
                "and NULL vwap."
            ),
        )
        for freq in (1, 5, 15, 30, 60, 90, 120)
    ),
    *tuple(
        _derived_entry(
            asset_key=f"gold_major_index_mins_{freq}m",
            dataset_id="major_index_mins",
            layer=AssetLayer.GOLD,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="index",
            data_contract="canonical_cn_a_major_index_minute_business_bars",
            column_schema=GOLD_MAJOR_INDEX_MINS_SCHEMA,
            path_template=lake_path_template(
                gold_major_index_mins_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    freq,
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=(
                PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS
            ),
            blocking_check_names=(f"gold_major_index_mins_{freq}m_core_check",),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes="Canonical business bars; non-1m has no standalone 09:30 row.",
        )
        for freq in (1, 5, 15, 30, 60, 90, 120)
    ),
    _entry(
        asset_key=STRUCTURE_ASSET,
        dataset_id=STRUCTURE_DATASET,
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        source_system=SourceSystem.DERIVED,
        data_contract=STRUCTURE_CONTRACT,
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE_SCHEMA,
        path_template=lake_path_template(
            gold_major_index_quantitative_structure_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        blocking_check_names=STRUCTURE_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            python_row_loop_allowed=True,
            source_request_policy="read_upstream_assets_only",
            notes="DuckDB 按月读写，已批准用 r4.1 内核逐根识别。",
        ),
    ),
    _derived_entry(
        asset_key="gold_major_index_daily_nineturn",
        dataset_id="major_index_daily_nineturn",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        data_contract="major_index_daily_nineturn",
        column_schema=GOLD_MAJOR_INDEX_DAILY_NINETURN_SCHEMA,
        path_template=lake_path_template(
            gold_major_index_daily_nineturn_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_DAILY_NINETURN
        ),
        blocking_check_names=GOLD_MAJOR_INDEX_DAILY_NINETURN_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Fixed-formula non-repainting nine-turn over 11-code major-index daily Gold.",
    ),
    *tuple(
        _derived_entry(
            asset_key=f"gold_major_index_mins_nineturn_{freq}m",
            dataset_id="major_index_mins_nineturn",
            layer=AssetLayer.GOLD,
            data_domain=DataDomain.INDEX_TOPIC,
            group_name="index",
            data_contract="major_index_minute_nineturn",
            column_schema=GOLD_MAJOR_INDEX_MINS_NINETURN_SCHEMA,
            path_template=lake_path_template(
                gold_major_index_mins_nineturn_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    freq,
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=(
                PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_NINETURN
            ),
            blocking_check_names=GOLD_MAJOR_INDEX_MINS_NINETURN_CHECKS_BY_FREQ[freq],
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes="Fixed-formula non-repainting nine-turn over same-frequency major-index Gold bars.",
        )
        for freq in (5, 15, 30, 60, 90, 120)
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_dc_index",
        dataset_id="dc_index",
        group_name="board",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_DC_INDEX_SCHEMA,
        path_template=lake_path_template(
            raw_dc_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_DC_INDEX,
        source_api="dc_index",
        source_doc="docs/sources/tushare/股票数据/打板专题数据/0362_东方财富概念板块.md",
        blocking_check_names=RAW_DC_INDEX_CHECKS,
        batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy=DC_INDEX_REQUEST_POLICY_NAME,
        performance_notes="Three idx_type requests per trade_date with bounded pagination.",
    ),
    _entry(
        asset_key="raw_tushare_dc_member",
        dataset_id="dc_member",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="board",
        source_system=SourceSystem.TUSHARE,
        data_contract="source_mirror_prod_bootstrap_tushare_daily",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_DC_MEMBER_SCHEMA,
        path_template=lake_path_template(
            raw_dc_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_DC_MEMBER,
        source_api="dc_member",
        source_doc="docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md",
        ingestion_sources=(
            IngestionSource.TUSHARE_API,
            IngestionSource.PROD_DB_READONLY,
        ),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=RAW_DC_MEMBER_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy=DC_MEMBER_REQUEST_POLICY_NAME,
            notes=(
                "Daily writer must explicitly use the approved bounded request "
                "policy; historical bootstrap is read-only prod DB export."
            ),
        ),
        notes=(
            "The asset key names the Tushare contract family. Bootstrap partitions "
            "must record prod_db_readonly_export in materialization metadata."
        ),
    ),
    _tushare_raw_entry(
        asset_key="raw_tushare_dc_daily",
        dataset_id="dc_daily",
        group_name="board",
        data_domain=DataDomain.QUOTE_DATA,
        data_contract="source_mirror",
        column_schema=RAW_TUSHARE_DC_DAILY_SCHEMA,
        path_template=lake_path_template(
            raw_dc_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_DC_DAILY,
        source_api="dc_daily",
        source_doc="docs/sources/tushare/股票数据/打板专题数据/0382_东财概念板块行情.md",
        blocking_check_names=RAW_DC_DAILY_CHECKS,
        batch_grain="trade_date",
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        source_request_policy=DC_DAILY_REQUEST_POLICY_NAME,
        performance_notes="One trade_date request with bounded pagination.",
    ),
    _derived_entry(
        asset_key="silver_dc_index",
        dataset_id="dc_index",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="board",
        data_contract="standardized_dc_index",
        column_schema=SILVER_DC_INDEX_SCHEMA,
        path_template=lake_path_template(
            silver_dc_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_INDEX,
        blocking_check_names=SILVER_DC_INDEX_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _derived_entry(
        asset_key="silver_dc_member",
        dataset_id="dc_member",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="board",
        data_contract="standardized_dc_member",
        column_schema=SILVER_DC_MEMBER_SCHEMA,
        path_template=lake_path_template(
            silver_dc_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_MEMBER,
        blocking_check_names=SILVER_DC_MEMBER_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _derived_entry(
        asset_key="silver_dc_daily",
        dataset_id="dc_daily",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="board",
        data_contract="standardized_dc_daily",
        column_schema=SILVER_DC_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_dc_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_DC_DAILY,
        blocking_check_names=SILVER_DC_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    ),
    _derived_entry(
        asset_key="gold_market_major_indices_daily",
        dataset_id="market_major_indices_daily",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="market",
        data_contract="market_major_indices_daily",
        column_schema=GOLD_MARKET_MAJOR_INDICES_DAILY_SCHEMA,
        path_template=lake_path_template(
            gold_market_major_indices_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_MARKET_MAJOR_INDICES_DAILY,
        blocking_check_names=GOLD_MARKET_MAJOR_INDICES_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="gold_market_breadth_daily",
        dataset_id="market_breadth",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="breadth",
        data_contract="market_breadth_daily",
        column_schema=GOLD_MARKET_BREADTH_DAILY_SCHEMA,
        path_template=lake_path_template(
            gold_market_breadth_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_MARKET_BREADTH,
        blocking_check_names=GOLD_MARKET_BREADTH_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="gold_dc_board_strength",
        dataset_id="dc_board_strength",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="board",
        data_contract="dc_board_strength",
        column_schema=GOLD_DC_BOARD_STRENGTH_SCHEMA,
        path_template=lake_path_template(
            gold_dc_board_strength_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_DC_BOARD_STRENGTH,
        blocking_check_names=("gold_dc_board_strength_partition_contract_check",),
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="gold_stock_limit_streak",
        dataset_id="stock_limit_streak",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="breadth",
        data_contract="stock_limit_streak",
        column_schema=GOLD_STOCK_LIMIT_STREAK_SCHEMA,
        path_template=lake_path_template(
            gold_stock_limit_streak_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_LIMIT_STREAK,
        blocking_check_names=("gold_stock_limit_streak_partition_contract_check",),
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _derived_entry(
        asset_key="gold_stock_return_distribution",
        dataset_id="stock_return_distribution",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="breadth",
        data_contract="stock_return_distribution",
        column_schema=GOLD_STOCK_RETURN_DISTRIBUTION_SCHEMA,
        path_template=lake_path_template(
            gold_stock_return_distribution_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_STOCK_RETURN_DISTRIBUTION,
        blocking_check_names=GOLD_STOCK_RETURN_DISTRIBUTION_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    ),
    _entry(
        asset_key="gold_wealth_market_turnover",
        dataset_id="wealth_market_turnover",
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="wealth",
        source_system=SourceSystem.DERIVED,
        data_contract="wealth_market_turnover_snapshot",
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
        path_template=lake_path_template(
            gold_wealth_market_turnover_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER,
        source_api=None,
        source_doc="wealth/docs/pages/market-overview/turnover-minute-snapshot-plan-v1.html",
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=(),
        blocking_check_names=GOLD_WEALTH_MARKET_TURNOVER_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="one trade_date partition, five stk_mins frequencies",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="read local silver stk_mins parquet files only",
        ),
    ),
    _entry(
        asset_key="prod_core_wealth_market_turnover",
        dataset_id="wealth_market_turnover",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="wealth",
        source_system=SourceSystem.DERIVED,
        data_contract="core_serving.wealth_market_turnover_snapshot",
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
        path_template=(
            "postgresql://prod/core_serving.wealth_market_turnover_snapshot"
            "?trade_date={partition_key}"
        ),
        partition_model=PartitionModel.SERVING_TABLE_PROD_WEALTH_MARKET_TURNOVER,
        source_api=None,
        source_doc="wealth/docs/pages/market-overview/turnover-minute-snapshot-plan-v1.html",
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=(),
        blocking_check_names=(),
        write_policy=WritePolicy.POSTGRES_TABLE_SYNC,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="one trade_date partition, five serving rows",
            compute_engine=ComputeEngine.POSTGRES_SQL,
            source_request_policy=(
                "read one local gold parquet file; write one prod PostgreSQL "
                "core_serving partition"
            ),
        ),
        notes=(
            "Prod PostgreSQL serving sync writes "
            "core_serving.wealth_market_turnover_snapshot from gold lake output."
        ),
    ),
    _entry(
        asset_key="prod_core_wealth_sector_hierarchy",
        dataset_id="dc_industry_hierarchy",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.BASIC_DATA,
        group_name="wealth",
        source_system=SourceSystem.SEED,
        data_contract="core_serving.wealth_sector_hierarchy",
        data_contract_source=DataContractSource.SEED_CONTRACT,
        column_schema=PROD_CORE_WEALTH_SECTOR_HIERARCHY_SCHEMA,
        path_template=(
            "postgresql://prod/core_serving.wealth_sector_hierarchy"
        ),
        partition_model=PartitionModel.SERVING_TABLE_PROD_WEALTH_SECTOR_HIERARCHY,
        source_api=None,
        source_doc=(
            "wealth/docs/pages/market-overview/"
            "sector-overview-low-level-design-v2.md"
        ),
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=None,
        bootstrap_sources=(),
        blocking_check_names=(),
        write_policy=WritePolicy.POSTGRES_TABLE_SYNC,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="one full snapshot, exactly 496 serving rows",
            compute_engine=ComputeEngine.POSTGRES_SQL,
            source_request_policy=(
                "read one fixed Silver hierarchy parquet file; write only "
                "core_serving.wealth_sector_hierarchy"
            ),
        ),
        notes=(
            "Explicit manual publisher for the approved Silver Eastmoney hierarchy; "
            "no Heat dependency or automation."
        ),
    ),
    _entry(
        asset_key="prod_core_stock_daily_qfq_nineturn",
        dataset_id="stock_daily_qfq_nineturn",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.DERIVED,
        data_contract="core_serving.equity_qfq_nineturn_daily",
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=PROD_CORE_STOCK_DAILY_QFQ_NINETURN_SCHEMA,
        path_template=(
            "postgresql://prod/core_serving.equity_qfq_nineturn_daily"
            "?trade_date={partition_key}"
        ),
        partition_model=(
            PartitionModel.SERVING_TABLE_PROD_STOCK_DAILY_QFQ_NINETURN
        ),
        source_api=None,
        source_doc=(
            "wealth/docs/system/"
            "detail-page-nine-turn-integration-low-level-design-v1.md"
        ),
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=(),
        blocking_check_names=(
            "prod_core_stock_daily_qfq_nineturn_partition_check",
        ),
        write_policy=WritePolicy.POSTGRES_TABLE_SYNC,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="one trade_date partition, full stock universe",
            compute_engine=ComputeEngine.POSTGRES_SQL,
            source_request_policy=(
                "read one local Gold QFQ nine-turn partition; write one prod "
                "PostgreSQL core_serving partition"
            ),
        ),
        notes=(
            "Publishes autonomous QFQ nine-turn facts only; never consumes or "
            "falls back to the Tushare nine-turn dataset."
        ),
    ),
    _entry(
        asset_key="prod_core_index_daily_nineturn",
        dataset_id="major_index_daily_nineturn",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        source_system=SourceSystem.DERIVED,
        data_contract="core_serving.index_nineturn_daily",
        data_contract_source=DataContractSource.DERIVED_CONTRACT,
        column_schema=PROD_CORE_INDEX_DAILY_NINETURN_SCHEMA,
        path_template=(
            "postgresql://prod/core_serving.index_nineturn_daily"
            "?trade_date={partition_key}"
        ),
        partition_model=PartitionModel.SERVING_TABLE_PROD_INDEX_DAILY_NINETURN,
        source_api=None,
        source_doc=(
            "wealth/docs/system/"
            "detail-page-nine-turn-integration-low-level-design-v1.md"
        ),
        ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
        bootstrap_sources=(),
        blocking_check_names=("prod_core_index_daily_nineturn_partition_check",),
        write_policy=WritePolicy.POSTGRES_TABLE_SYNC,
        event_policy=EventPolicy.DAGSTER_RUN_ONLY,
        performance_contract=_perf(
            batch_grain="one trade_date partition, physical major-index universe",
            compute_engine=ComputeEngine.POSTGRES_SQL,
            source_request_policy=(
                "read one local Gold index nine-turn partition; write one prod "
                "PostgreSQL core_serving partition"
            ),
        ),
        notes=(
            "Publishes autonomous unadjusted index nine-turn facts; the Web API "
            "still applies the independent Wealth ten-index allowlist."
        ),
    ),
    _derived_entry(
        asset_key="ch_share_fact_market_breadth_daily",
        dataset_id="ch_share_fact_market_breadth_daily",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="serving",
        data_contract="share_fact_market_breadth_daily",
        column_schema=CH_SHARE_FACT_MARKET_BREADTH_DAILY_SCHEMA,
        path_template=None,
        partition_model=PartitionModel.SERVING_TABLE_SERVING_MARKET_BREADTH,
        blocking_check_names=CH_SHARE_FACT_MARKET_BREADTH_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.CLICKHOUSE_TABLE_SYNC,
        compute_engine=ComputeEngine.CLICKHOUSE_CLIENT,
    ),
    _derived_entry(
        asset_key="prod_ch_share_fact_market_breadth_daily",
        dataset_id="prod_ch_share_fact_market_breadth_daily",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="serving",
        data_contract="share_fact_market_breadth_daily_prod_sync",
        column_schema=CH_SHARE_FACT_MARKET_BREADTH_DAILY_SCHEMA,
        path_template=None,
        partition_model=PartitionModel.SERVING_TABLE_SERVING_MARKET_BREADTH,
        blocking_check_names=PROD_CH_SHARE_FACT_MARKET_BREADTH_DAILY_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.CLICKHOUSE_TABLE_SYNC,
        compute_engine=ComputeEngine.CLICKHOUSE_CLIENT,
        notes="Prod ClickHouse serving sync uses the same table schema contract as the local serving asset.",
    ),
    _derived_entry(
        asset_key="ch_dc_daily_technical",
        dataset_id="ch_dc_daily_technical",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="serving",
        data_contract="gold_dc_daily_technical_clickhouse_serving",
        column_schema=CH_DC_DAILY_TECHNICAL_SERVING_SCHEMA,
        path_template=None,
        partition_model=PartitionModel.SERVING_TABLE_SERVING_DC_DAILY_TECHNICAL,
        blocking_check_names=CH_DC_DAILY_TECHNICAL_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.CLICKHOUSE_TABLE_SYNC,
        compute_engine=ComputeEngine.CLICKHOUSE_CLIENT,
    ),
    _derived_entry(
        asset_key="prod_ch_dc_daily_technical",
        dataset_id="prod_ch_dc_daily_technical",
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
        group_name="serving",
        data_contract="gold_dc_daily_technical_prod_clickhouse_sync",
        column_schema=CH_DC_DAILY_TECHNICAL_SERVING_SCHEMA,
        path_template=None,
        partition_model=PartitionModel.SERVING_TABLE_SERVING_DC_DAILY_TECHNICAL,
        blocking_check_names=PROD_CH_DC_DAILY_TECHNICAL_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.CLICKHOUSE_TABLE_SYNC,
        compute_engine=ComputeEngine.CLICKHOUSE_CLIENT,
        notes="Prod ClickHouse serving copy uses the local ClickHouse serving rows as its source.",
    ),
    _entry(
        asset_key="lake_root_health",
        dataset_id="lake_root_health",
        layer=AssetLayer.PLATFORM,
        data_domain=DataDomain.PLATFORM_OBSERVABILITY,
        group_name="platform_observability",
        source_system=SourceSystem.DERIVED,
        data_contract="lake_root_health_v1",
        data_contract_source=DataContractSource.PLATFORM_CONTRACT,
        column_schema=None,
        path_template=None,
        partition_model=PartitionModel.NON_PARTITIONED_PLATFORM_LAKE_ROOT_HEALTH,
        source_api=None,
        source_doc=None,
        ingestion_sources=(IngestionSource.INFRASTRUCTURE_CHECK,),
        default_daily_ingestion_source=None,
        bootstrap_sources=(),
        blocking_check_names=LAKE_ROOT_HEALTH_CHECKS,
        write_policy=WritePolicy.NO_DATA_FILE,
        event_policy=EventPolicy.HEALTH_MATERIALIZATION_ONLY,
        performance_contract=_perf(
            batch_grain="non_partitioned",
            compute_engine=ComputeEngine.FILESYSTEM_CHECK,
            source_request_policy="no_source_requests",
            notes="Infrastructure health materialization does not write parquet.",
        ),
    ),
)

LAKE_ASSET_CATALOG += (
    _entry(
        asset_key=STK_FACTOR_PRO_RAW_ASSET_KEY,
        dataset_id="stk_factor_pro",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_stk_factor_pro_v1",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_STK_FACTOR_PRO_SCHEMA,
        path_template=lake_path_template(
            raw_stk_factor_pro_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_STK_FACTOR_PRO,
        source_api="stk_factor_pro",
        source_doc="docs/sources/tushare/股票数据/特色数据/0328_股票技术面因子(专业版).md",
        ingestion_sources=(IngestionSource.TUSHARE_API, IngestionSource.PROD_DB_READONLY),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=(STK_FACTOR_PRO_RAW_CHECK_NAME,),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="one_day_or_complete_stock_history_ranges",
            notes="单日内存交付。必要历史按完整股票范围下载，按20日批次发布。",
        ),
    ),
    _derived_entry(
        asset_key=STK_FACTOR_PRO_SILVER_ASSET_KEY,
        dataset_id="stock_factor_pro",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="standardized_stock_factor_pro",
        column_schema=SILVER_STOCK_FACTOR_PRO_SCHEMA,
        path_template=lake_path_template(
            silver_stock_factor_pro_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_STOCK_FACTOR_PRO,
        blocking_check_names=(STK_FACTOR_PRO_SILVER_CHECK_NAME,),
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="从已核Raw派生，保持完整业务字段，仅将交易日期标准化为DATE。",
    ),
    _entry(
        asset_key="raw_tushare_idx_factor_pro",
        dataset_id="idx_factor_pro",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_idx_factor_pro_approved_daily_major_indices",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_IDX_FACTOR_PRO_SCHEMA,
        path_template=lake_path_template(
            raw_idx_factor_pro_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_IDX_FACTOR_PRO,
        source_api="idx_factor_pro",
        source_doc="docs/sources/tushare/指数专题/0358_指数技术因子(专业版).md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        blocking_check_names=IDX_FACTOR_PRO_RAW_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy="one_trade_date_bounded_pages_filter_11_daily_seed_codes",
            notes=(
                "Daily requests use trade_date plus 8000-row pagination; selection "
                "is limited to the date-effective 11-code daily major-index seed."
            ),
        ),
    ),
    _derived_entry(
        asset_key="silver_index_factor_pro",
        dataset_id="index_factor_pro",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.INDEX_TOPIC,
        group_name="index",
        data_contract="standardized_index_factor_pro",
        column_schema=SILVER_INDEX_FACTOR_PRO_SCHEMA,
        path_template=lake_path_template(
            silver_index_factor_pro_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_INDEX_FACTOR_PRO,
        blocking_check_names=IDX_FACTOR_PRO_SILVER_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes="Pure date cast from the same Raw partition; fields and keys remain identical.",
    ),
    *tuple(
        _derived_entry(
            asset_key=major_index_mins_technical_asset_key(freq),
            dataset_id="major_index_mins_technical",
            layer=AssetLayer.GOLD,
            data_domain=DataDomain.DERIVED_METRIC,
            group_name="index",
            data_contract="major_index_minute_technical_indicators_v1",
            column_schema=GOLD_MAJOR_INDEX_MINS_TECHNICAL_SCHEMA,
            path_template=lake_path_template(
                gold_major_index_mins_technical_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    freq,
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=(
                PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL
            ),
            blocking_check_names=major_index_mins_technical_checks(freq),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes=(
                "Derived from the same-frequency Silver date-effective code pool; "
                "the daily major-index seed is not a technical-asset input."
            ),
        )
        for freq in MAJOR_INDEX_MINS_TECHNICAL_FREQS
    ),
    *tuple(
        _derived_entry(
            asset_key=major_index_mins_technical_state_asset_key(freq),
            dataset_id="major_index_mins_technical_state",
            layer=AssetLayer.GOLD,
            data_domain=DataDomain.DERIVED_METRIC,
            group_name="index",
            data_contract="major_index_minute_technical_state_v1",
            column_schema=GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE_SCHEMA,
            path_template=lake_path_template(
                gold_major_index_mins_technical_state_path(
                    PATH_TEMPLATE_LAKE_ROOT,
                    freq,
                    PATH_TEMPLATE_PARTITION_KEY,
                )
            ),
            partition_model=(
                PartitionModel.TRADE_DATE_PARTITION_GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE
            ),
            blocking_check_names=major_index_mins_technical_state_checks(freq),
            batch_grain="freq/trade_date",
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
            notes=(
                "Persists recursive state for exactly the same date-effective "
                "Silver code pool and frequency as the paired technical asset."
            ),
        )
        for freq in MAJOR_INDEX_MINS_TECHNICAL_FREQS
    ),
)


LAKE_ASSET_CATALOG += (
    _tushare_raw_entry(
        asset_key="raw_tushare_etf_basic",
        dataset_id="etf_basic",
        group_name="etf_basic",
        data_domain=DataDomain.BASIC_DATA,
        data_contract="source_mirror_versioned",
        column_schema=RAW_TUSHARE_ETF_BASIC_SCHEMA,
        path_template=lake_path_template(
            raw_etf_basic_snapshot_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_SNAPSHOT_ID,
            )
        ),
        partition_model=PartitionModel.FULL_FILE_RAW_ETF_BASIC_VERSIONED,
        source_api="etf_basic",
        source_doc="docs/sources/tushare/ETF专题/0385_ETF基础信息.md",
        blocking_check_names=RAW_ETF_BASIC_CHECKS,
        batch_grain="single_file",
        source_request_policy="tushare_full_snapshot_limit_offset_until_short_page",
        performance_notes=(
            "One no-filter full snapshot; a new content hash creates a new immutable "
            "file, while an existing equal hash is reused and a conflict stops."
        ),
    ),
    _derived_entry(
        asset_key="silver_etf_basic",
        dataset_id="etf_basic",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.BASIC_DATA,
        group_name="etf_basic",
        data_contract="sh_sz_full_status_etf_basic",
        column_schema=SILVER_ETF_BASIC_SCHEMA,
        path_template=lake_path_template(
            silver_etf_basic_snapshot_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_SNAPSHOT_ID,
            )
        ),
        partition_model=PartitionModel.FULL_FILE_SILVER_ETF_BASIC_VERSIONED,
        blocking_check_names=SILVER_ETF_BASIC_CHECKS,
        batch_grain="single_file",
        write_policy=WritePolicy.SINGLE_FILE_ATOMIC_REPLACE,
        notes=(
            "Reads exactly one frozen Raw snapshot; an existing equal version is "
            "reused and a content conflict stops without overwriting."
        ),
    ),
)

LAKE_ASSET_CATALOG += tuple(
    _entry(
        asset_key=f"raw_etf_mins_{freq}m",
        dataset_id="etf_mins",
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="source_mirror",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_ETF_MINS_SCHEMA,
        path_template=lake_path_template(
            raw_etf_mins_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_ETF_MINS,
        source_api="etf_mins",
        source_doc="docs/sources/tushare/ETF专题/0387_ETF历史分钟行情.md",
        ingestion_sources=(IngestionSource.PROD_DB_READONLY,),
        default_daily_ingestion_source=IngestionSource.PROD_DB_READONLY,
        bootstrap_sources=(IngestionSource.PROD_DB_READONLY,),
        blocking_check_names=raw_etf_mins_check_names(freq),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="freq/trade_date",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="prod_raw_db_batch_query_per_freq_trade_date",
            notes=(
                "Reads prod-raw-db.raw_tushare.etf_minute_bar without Basic SQL "
                "filtering; targets are add/reuse/conflict-stop only. Three blocking "
                "checks jointly define Raw readiness."
            ),
        ),
        notes=(
            "Physical transport reads prod-raw-db.raw_tushare.etf_minute_bar; "
            "existing targets are reused only when equivalent and conflicts never "
            "auto-overwrite."
        ),
    )
    for freq in ETF_MINS_ASSET_FREQS
)

LAKE_ASSET_CATALOG += tuple(
    _derived_entry(
        asset_key=f"silver_etf_mins_{freq}m",
        dataset_id="etf_mins",
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="audited_exact_copy",
        column_schema=SILVER_ETF_MINS_SCHEMA,
        path_template=lake_path_template(
            silver_etf_mins_path(
                PATH_TEMPLATE_LAKE_ROOT,
                freq,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_MINS,
        blocking_check_names=silver_etf_mins_check_names(freq),
        batch_grain="freq/trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Copies only N3-approved Raw partitions without row repair or deletion; "
            "existing targets are add/reuse/conflict-stop only."
        ),
    )
    for freq in ETF_MINS_ASSET_FREQS
)

LAKE_ASSET_CATALOG += (
    _entry(
        asset_key=RAW_TUSHARE_FUND_DAILY_ASSET_KEY,
        dataset_id=FUND_DAILY_DATASET_ID,
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_fund_daily_full_source_mirror",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_FUND_DAILY_SCHEMA,
        path_template=lake_path_template(
            raw_fund_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_FUND_DAILY,
        source_api=FUND_DAILY_API_NAME,
        source_doc="docs/sources/tushare/ETF专题/0127_ETF日线行情.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        blocking_check_names=RAW_FUND_DAILY_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy=(
                "trade_date_limit_5000_max_requests_2_max_elapsed_30s"
            ),
            notes=(
                "Consumes pages into one DuckDB accumulator without Basic or suffix "
                "filtering; targets are add, equivalent reuse, or conflict-stop."
            ),
        ),
        notes="Raw preserves every source row returned for the requested trade date.",
    ),
    _entry(
        asset_key=RAW_TUSHARE_FUND_ADJ_ASSET_KEY,
        dataset_id=FUND_ADJ_DATASET_ID,
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract="tushare_fund_adj_full_source_mirror",
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=RAW_TUSHARE_FUND_ADJ_SCHEMA,
        path_template=lake_path_template(
            raw_fund_adj_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_RAW_FUND_ADJ,
        source_api=FUND_ADJ_API_NAME,
        source_doc="docs/sources/tushare/ETF专题/0199_基金复权因子.md",
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        blocking_check_names=RAW_FUND_ADJ_CHECKS,
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="trade_date",
            compute_engine=ComputeEngine.TUSHARE_RESOURCE,
            source_request_policy=(
                "trade_date_limit_2000_max_requests_4_max_elapsed_30s"
            ),
            notes=(
                "Explicitly requests discount_rate and streams bounded pages into "
                "DuckDB; targets are add, equivalent reuse, or conflict-stop."
            ),
        ),
        notes="Raw preserves nullable and extreme finite discount_rate source facts.",
    ),
    _derived_entry(
        asset_key=SILVER_ETF_DAILY_ASSET_KEY,
        dataset_id=ETF_DAILY_DATASET_ID,
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="latest_basic_filtered_etf_daily",
        column_schema=SILVER_ETF_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_etf_daily_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_DAILY,
        blocking_check_names=SILVER_ETF_DAILY_BLOCKING_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Reads one Raw partition and one frozen latest-ready ETF Basic snapshot "
            "with DuckDB; only trade_date is cast and existing targets are add, "
            "equivalent reuse, or conflict-stop."
        ),
    ),
    _derived_entry(
        asset_key=SILVER_ETF_ADJ_FACTOR_ASSET_KEY,
        dataset_id=ETF_ADJ_FACTOR_DATASET_ID,
        layer=AssetLayer.SILVER,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        data_contract="latest_basic_filtered_etf_adj_factor",
        column_schema=SILVER_ETF_ADJ_FACTOR_SCHEMA,
        path_template=lake_path_template(
            silver_etf_adj_factor_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
        partition_model=(
            PartitionModel.TRADE_DATE_PARTITION_SILVER_ETF_ADJ_FACTOR
        ),
        blocking_check_names=SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS,
        batch_grain="trade_date",
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        bootstrap_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
        notes=(
            "Reads one Raw partition and one frozen latest-ready ETF Basic snapshot "
            "with DuckDB; preserves adj_factor and discount_rate exactly and uses "
            "add, equivalent reuse, or conflict-stop promotion."
        ),
    ),
)


_WEEKLY_CATALOG_SPECS = ((
    StockWeeklySource.PRIMARY_ADJUSTED,
    PartitionModel.WEEK_END_PARTITION_RAW_STK_PERIOD_BAR_ADJ_WEEK,
    RAW_STK_PERIOD_BAR_ADJ_WEEK_SCHEMA,
    raw_stk_period_bar_adj_week_path,
),)
PARTITION_MODEL_DEFINITIONS += tuple(
    _model(
        model,
        PartitionModelFamily.NATURAL_WEEK_PARTITION,
        AssetLayer.RAW,
        weekly_dataset_id(source),
        "week_end",
        PartitionPhysicalLayout.PARTITION_FILE,
    )
    for source, model, _, _ in _WEEKLY_CATALOG_SPECS
)
LAKE_ASSET_CATALOG += tuple(
    _entry(
        asset_key=weekly_asset_key(source),
        dataset_id=weekly_dataset_id(source),
        layer=AssetLayer.RAW,
        data_domain=DataDomain.QUOTE_DATA,
        group_name="quote",
        source_system=SourceSystem.TUSHARE,
        data_contract=weekly_data_contract(source),
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT,
        column_schema=schema,
        path_template=lake_path_template(
            path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        partition_model=model,
        source_api=weekly_source_api(source),
        source_doc=weekly_source_doc(source),
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API,
        bootstrap_sources=(IngestionSource.TUSHARE_API,),
        blocking_check_names=weekly_check_names(source),
        write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(
            batch_grain="stock/frequency; period",
            compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="period_point_3_fields_probe_then_21_fields_download",
            notes="20:00起按当日在市及最终停复牌事实做三列源预检；自然周五单点下载21列，只更新当期一文件。新股随全市场日更，复权因子变化通过独立job按单股两频完整历史回刷；日更和回刷失败整批重取。Raw保留已取得历史，不因退市删行；同频Silver日更成功后由独立job直接清理Silver确认退市历史，结果每频累计。真实运行UUID、写前/完成范围、物化及原检查共同证明交付，日常不读私有JSON；独立首次建库保留runless能力。",
        ),
    )
    for source, model, schema, path in _WEEKLY_CATALOG_SPECS
)


from orchestrator.defs.paths import raw_stock_monthly_path
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_STK_PERIOD_BAR_ADJ_MONTH_SCHEMA,
)
from orchestrator.defs.run_contracts.stock_monthly import (
    StockMonthlySource,
    monthly_asset_key,
    monthly_check_names,
    monthly_data_contract,
    monthly_dataset_id,
    monthly_source_api,
    monthly_source_doc,
)

_MONTHLY_CATALOG_SPECS = (
    (StockMonthlySource.PRIMARY_ADJUSTED, PartitionModel.MONTH_PARTITION_RAW_STK_PERIOD_BAR_ADJ_MONTH, RAW_STK_PERIOD_BAR_ADJ_MONTH_SCHEMA),
)
PARTITION_MODEL_DEFINITIONS += tuple(
    _model(model, PartitionModelFamily.NATURAL_MONTH_PARTITION, AssetLayer.RAW, monthly_dataset_id(source), "month", PartitionPhysicalLayout.PARTITION_FILE)
    for source, model, _ in _MONTHLY_CATALOG_SPECS
)
LAKE_ASSET_CATALOG += tuple(
    _entry(
        asset_key=monthly_asset_key(source), dataset_id=monthly_dataset_id(source),
        layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA, group_name="quote",
        source_system=SourceSystem.TUSHARE, data_contract=monthly_data_contract(source),
        data_contract_source=DataContractSource.TUSHARE_RAW_CONTRACT, column_schema=schema,
        path_template=lake_path_template(raw_stock_monthly_path(PATH_TEMPLATE_LAKE_ROOT, source, PATH_TEMPLATE_PARTITION_KEY)),
        partition_model=model, source_api=monthly_source_api(source), source_doc=monthly_source_doc(source),
        ingestion_sources=(IngestionSource.TUSHARE_API,),
        default_daily_ingestion_source=IngestionSource.TUSHARE_API, bootstrap_sources=(IngestionSource.TUSHARE_API,),
        blocking_check_names=monthly_check_names(source), write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
        event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
        performance_contract=_perf(batch_grain="stock/frequency; period", compute_engine=ComputeEngine.DUCKDB_SQL,
            source_request_policy="period_point_3_fields_probe_then_21_fields_download",
            notes="20:00起按当日在市及最终停复牌事实做三列源预检；自然月末单点下载21列，只更新当期一文件。全日停牌有效返回可合并、缺席保留旧记录；不改既有历史标签；复权因子变化由独立job回刷两频完整历史。Raw保留已取得历史，不因退市删行；同频Silver日更成功后由独立job直接清理Silver确认退市历史，结果每频累计。真实运行UUID、写前/完成范围、物化及原检查共同证明交付，日常不读私有JSON；独立首次建库保留runless能力。"),
    ) for source, model, schema in _MONTHLY_CATALOG_SPECS
)

from orchestrator.defs.paths import silver_stock_monthly_path, silver_stock_weekly_path
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_STOCK_MONTHLY_SCHEMA,
    SILVER_STOCK_WEEKLY_SCHEMA,
)
from orchestrator.defs.run_contracts.stock_period_silver import (
    check_names as silver_period_check_names,
)

for _freq, _label, _family, _dimension, _schema, _path, _model_id in (
    (
        "week",
        "weekly",
        PartitionModelFamily.NATURAL_WEEK_PARTITION,
        "week_end",
        SILVER_STOCK_WEEKLY_SCHEMA,
        silver_stock_weekly_path,
        PartitionModel.WEEK_END_PARTITION_SILVER_STOCK_WEEKLY,
    ),
    (
        "month",
        "monthly",
        PartitionModelFamily.NATURAL_MONTH_PARTITION,
        "month",
        SILVER_STOCK_MONTHLY_SCHEMA,
        silver_stock_monthly_path,
        PartitionModel.MONTH_PARTITION_SILVER_STOCK_MONTHLY,
    ),
):
    PARTITION_MODEL_DEFINITIONS += (
        _model(
            _model_id,
            _family,
            AssetLayer.SILVER,
            f"stock_{_label}",
            _dimension,
            PartitionPhysicalLayout.PARTITION_FILE,
        ),
    )
    LAKE_ASSET_CATALOG += (
        _derived_entry(
            asset_key=f"silver_stock_{_label}",
            dataset_id=f"stock_{_label}",
            layer=AssetLayer.SILVER,
            data_domain=DataDomain.QUOTE_DATA,
            group_name="quote",
            data_contract=f"stock_{_label}@1",
            column_schema=_schema,
            path_template=lake_path_template(
                _path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
            ),
            partition_model=_model_id,
            blocking_check_names=silver_period_check_names(_freq),
            batch_grain=_dimension,
            write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
            event_policy=EventPolicy.SUPPORTS_RUNLESS_EVENT_BACKFILL,
            notes="独立首次建库、完整成功Raw交付更新或同频Silver日更成功后的独立退市清理；Raw保留，Silver只删除确认退市股票。前次同频清理未补齐则新清理启动即失败，原任务完整重跑成功后继续。2014起源整行投影，21列不变。按原生范围逐文件重建，每期一次COPY及完整校验，三项原检查绑定真实物化；失败从头重做，不复用日更候选或文件进度。sensor按运行及周期集合读取原生证据，不读旧回执和行情；无源请求。",
        ),
    )

def _index_by_asset_key() -> dict[str, LakeAssetCatalogEntry]:
    index: dict[str, LakeAssetCatalogEntry] = {}
    for entry in LAKE_ASSET_CATALOG:
        if entry.asset_key in index:
            raise ValueError(f"Duplicate lake asset catalog key: {entry.asset_key}")
        index[entry.asset_key] = entry
    return index


def _index_partition_models() -> dict[PartitionModel, PartitionModelDefinition]:
    index: dict[PartitionModel, PartitionModelDefinition] = {}
    for definition in PARTITION_MODEL_DEFINITIONS:
        if definition.model in index:
            raise ValueError(f"Duplicate partition model: {definition.model.value}")
        index[definition.model] = definition
    return index


_CATALOG_BY_ASSET_KEY = _index_by_asset_key()
_PARTITION_MODELS_BY_MODEL = _index_partition_models()


def get_partition_model_definition(
    model: PartitionModel,
) -> PartitionModelDefinition:
    try:
        return _PARTITION_MODELS_BY_MODEL[model]
    except KeyError as error:
        raise KeyError(f"Unknown partition model: {model!r}") from error


def list_lake_asset_catalog_entries() -> tuple[LakeAssetCatalogEntry, ...]:
    return LAKE_ASSET_CATALOG


def get_lake_asset_catalog_entry(asset_key: str) -> LakeAssetCatalogEntry:
    try:
        return _CATALOG_BY_ASSET_KEY[asset_key]
    except KeyError as error:
        raise KeyError(f"Unknown lake asset catalog key: {asset_key!r}") from error


def list_lake_asset_keys() -> tuple[str, ...]:
    return tuple(entry.asset_key for entry in LAKE_ASSET_CATALOG)


def list_lake_asset_entries_by_dataset_id(
    dataset_id: str,
) -> tuple[LakeAssetCatalogEntry, ...]:
    return tuple(
        entry for entry in LAKE_ASSET_CATALOG if entry.dataset_id == dataset_id
    )


def _validate_catalog() -> None:
    missing_partition_models = [
        entry.partition_model
        for entry in LAKE_ASSET_CATALOG
        if entry.partition_model not in _PARTITION_MODELS_BY_MODEL
    ]
    if missing_partition_models:
        names = ", ".join(model.value for model in missing_partition_models)
        raise ValueError(f"Catalog entries reference unknown partition models: {names}")


_validate_catalog()
