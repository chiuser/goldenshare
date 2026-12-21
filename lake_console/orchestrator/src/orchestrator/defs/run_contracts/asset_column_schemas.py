"""Stable column schema contracts for Dagster asset definitions."""

from orchestrator.defs.daily_basic_contract import DAILY_BASIC_COLUMN_SPECS
from orchestrator.defs.run_contracts import (
    limit_list_ths,
    ths_daily,
    ths_index,
    ths_member,
)
from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.defs.run_contracts.etf_daily import (
    FUND_ADJ_RAW_COLUMN_TYPES,
    FUND_ADJ_SILVER_COLUMN_TYPES,
    FUND_ADJ_SOURCE_COLUMNS,
    FUND_DAILY_RAW_COLUMN_TYPES,
    FUND_DAILY_SILVER_COLUMN_TYPES,
    FUND_DAILY_SOURCE_COLUMNS,
)
from orchestrator.defs.run_contracts.idx_factor_pro import (
    IDX_FACTOR_PRO_RAW_COLUMN_TYPES,
    IDX_FACTOR_PRO_SILVER_COLUMN_TYPES,
    IDX_FACTOR_PRO_SOURCE_COLUMNS,
)
from orchestrator.defs.run_contracts.limit_list_d import (
    RAW_TYPES as LIMIT_LIST_D_RAW_TYPES,
)
from orchestrator.defs.run_contracts.limit_list_d import (
    SILVER_TYPES as LIMIT_LIST_D_SILVER_TYPES,
)
from orchestrator.defs.run_contracts.major_index_mins_technical import (
    GOLD_MAJOR_INDEX_MINS_TECHNICAL_COLUMN_SPECS,
    GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE_COLUMN_SPECS,
)
from orchestrator.defs.run_contracts.stk_factor_pro import (
    STK_FACTOR_PRO_RAW_COLUMN_TYPES,
    STK_FACTOR_PRO_SILVER_COLUMN_TYPES,
)
from orchestrator.defs.run_contracts.stk_limit import RAW_TYPES as STK_LIMIT_RAW_TYPES
from orchestrator.defs.run_contracts.stk_limit import (
    SILVER_TYPES as STK_LIMIT_SILVER_TYPES,
)
from orchestrator.defs.run_contracts.stock_weekly import (
    StockWeeklySource,
    weekly_column_specs,
)
from orchestrator.tushare_download.contracts.etf_share_size import (
    ETF_SHARE_SIZE_CONTRACT,
)
from orchestrator.tushare_download.contracts.index_daily_basic import (
    INDEX_DAILY_BASIC_CONTRACT,
)
from orchestrator.tushare_download.contracts.index_weekly import (
    SOURCE_FIELDS as INDEX_PERIOD_SOURCE_FIELDS,
)
from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_CONTRACT
from orchestrator.tushare_download.contracts.stk_factor_pro import (
    STK_FACTOR_PRO_CONTRACT,
)
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_CONTRACT
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
)

RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "官网报表日期，YYYY-MM-DD"),
    ColumnContract("security_category", "VARCHAR", "证券类别"),
    ColumnContract("security_count", "BIGINT", "证券数量，单位为只"),
    ColumnContract("amount_yuan", "DECIMAL(24,2)", "成交金额，元"),
    ColumnContract("total_market_cap_yuan", "DECIMAL(24,2)", "总市值，元"),
    ColumnContract("float_market_cap_yuan", "DECIMAL(24,2)", "流通市值，元"),
)

RAW_TOP10_FLOAT_HOLDERS_SCHEMA = tuple(
    ColumnContract(field.name, "VARCHAR", field.description)
    for field in TOP10_FLOAT_HOLDERS_CONTRACT.fields
)

SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "源股票代码"),
    ColumnContract("end_date", "DATE", "自然季度末报告期"),
    ColumnContract("ann_date", "DATE", "源公告日期，可为空"),
    ColumnContract("holder_name", "VARCHAR", "入选记录的源股东名称"),
    ColumnContract("holder_name_key", "VARCHAR", "仅统一全角连字符的完整股东名称"),
    ColumnContract("hold_amount", "BIGINT", "流通股持股股数"),
    ColumnContract("hold_ratio", "DECIMAL(10,4)", "占总股本比例（%），可为空"),
    ColumnContract("hold_float_ratio", "DECIMAL(10,4)", "占流通股本比例（%），可为空"),
    ColumnContract("hold_change", "BIGINT", "源持股变动值，可为空"),
    ColumnContract("holder_type", "VARCHAR", "源股东类型，可为空"),
)

RAW_INDEX_WEEKLY_SCHEMA = tuple(
    ColumnContract(
        field.name,
        ("VARCHAR" if field.name in ("ts_code", "trade_date") else
         "DECIMAL(10,4)" if field.name == "pct_chg" else
         "DECIMAL(20,4)" if field.name in ("vol", "amount") else "DECIMAL(18,4)"),
        field.description,
    )
    for field in INDEX_PERIOD_SOURCE_FIELDS
)
RAW_INDEX_MONTHLY_SCHEMA = RAW_INDEX_WEEKLY_SCHEMA

SILVER_INDEX_WEEKLY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("period_start_date", "DATE", "自然周期首个开市日"),
    ColumnContract("trade_date", "DATE", "本根行情实际截至日"),
    *(ColumnContract(name, "DECIMAL(18,4)", description) for name, description in (
        ("open", "开盘点位"), ("high", "最高点位"), ("low", "最低点位"),
        ("close", "收盘点位"), ("pre_close", "窗口首日前收盘"), ("change_amount", "涨跌点位"),
    )),
    ColumnContract("pct_chg", "DECIMAL(12,4)", "涨跌幅百分数，1%为1.0000"),
    ColumnContract("vol", "DECIMAL(20,6)", "成交量，手"),
    ColumnContract("amount", "DECIMAL(20,7)", "成交额，千元"),
)
SILVER_INDEX_MONTHLY_SCHEMA = SILVER_INDEX_WEEKLY_SCHEMA

RAW_TUSHARE_STK_FACTOR_PRO_SCHEMA = tuple(
    ColumnContract(field.name, STK_FACTOR_PRO_RAW_COLUMN_TYPES[field.name], field.description)
    for field in STK_FACTOR_PRO_CONTRACT.fields
)
SILVER_STOCK_FACTOR_PRO_SCHEMA = tuple(
    ColumnContract(
        field.name,
        STK_FACTOR_PRO_SILVER_COLUMN_TYPES[field.name],
        "标准化交易日，DATE" if field.name == "trade_date" else field.description,
    )
    for field in STK_FACTOR_PRO_CONTRACT.fields
)

RAW_DAILY_BASIC_SCHEMA = tuple(ColumnContract(*spec) for spec in DAILY_BASIC_COLUMN_SPECS)

RAW_ETF_SHARE_SIZE_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(
        ETF_SHARE_SIZE_CONTRACT.fields,
        ("VARCHAR", "VARCHAR", "VARCHAR", "DECIMAL(24,6)", "DECIMAL(24,6)",
         "DECIMAL(18,8)", "DECIMAL(18,8)", "VARCHAR"),
        strict=True,
    )
)

RAW_INDEX_DAILY_BASIC_SCHEMA = tuple(
    ColumnContract(
        field.name,
        kind,
        field.description,
    )
    for field, kind in zip(
        INDEX_DAILY_BASIC_CONTRACT.fields,
        ("VARCHAR", "VARCHAR", *("DECIMAL(20,4)",) * 5,
         "DECIMAL(12,4)", "DECIMAL(12,4)", *("DECIMAL(18,4)",) * 3),
        strict=True,
    )
)

RAW_STK_PERIOD_BAR_ADJ_WEEK_SCHEMA = tuple(
    ColumnContract(*spec)
    for spec in weekly_column_specs(StockWeeklySource.PRIMARY_ADJUSTED)
)

RAW_TUSHARE_IDX_FACTOR_PRO_SCHEMA = tuple(
    ColumnContract(
        column,
        IDX_FACTOR_PRO_RAW_COLUMN_TYPES[column],
        (
            "Tushare 原始指数代码，不得为空"
            if column == "ts_code"
            else "Tushare 原始交易日，YYYYMMDD 字符串，不得为空"
            if column == "trade_date"
            else "Tushare idx_factor_pro 原始数值字段，源端允许为空"
        ),
    )
    for column in IDX_FACTOR_PRO_SOURCE_COLUMNS
)

SILVER_INDEX_FACTOR_PRO_SCHEMA = tuple(
    ColumnContract(
        column,
        IDX_FACTOR_PRO_SILVER_COLUMN_TYPES[column],
        (
            "标准化指数代码，不得为空"
            if column == "ts_code"
            else "标准化交易日，不得为空"
            if column == "trade_date"
            else "原样保留的 idx_factor_pro 数值字段，源端允许为空"
        ),
    )
    for column in IDX_FACTOR_PRO_SOURCE_COLUMNS
)

GOLD_MAJOR_INDEX_MINS_TECHNICAL_SCHEMA = tuple(
    ColumnContract(name, type_name, description)
    for name, type_name, description in GOLD_MAJOR_INDEX_MINS_TECHNICAL_COLUMN_SPECS
)

GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE_SCHEMA = tuple(
    ColumnContract(name, type_name, description)
    for name, type_name, description in GOLD_MAJOR_INDEX_MINS_TECHNICAL_STATE_COLUMN_SPECS
)


RAW_TUSHARE_TRADE_CALENDAR_SCHEMA = (
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("cal_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("is_open", "INTEGER", "Tushare 原始开市标识，1 表示开市，0 表示休市"),
    ColumnContract("pretrade_date", "VARCHAR", "上一交易日，YYYYMMDD 字符串"),
)

RAW_TUSHARE_STOCK_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("symbol", "VARCHAR", "股票简称代码"),
    ColumnContract("name", "VARCHAR", "股票名称"),
    ColumnContract("area", "VARCHAR", "地域"),
    ColumnContract("industry", "VARCHAR", "所属行业"),
    ColumnContract("fullname", "VARCHAR", "股票全称"),
    ColumnContract("enname", "VARCHAR", "英文全称"),
    ColumnContract("cnspell", "VARCHAR", "拼音缩写"),
    ColumnContract("market", "VARCHAR", "市场类型"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("curr_type", "VARCHAR", "交易货币"),
    ColumnContract("list_status", "VARCHAR", "上市状态，沿用 Tushare 原始值"),
    ColumnContract("list_date", "VARCHAR", "上市日期，YYYYMMDD 字符串"),
    ColumnContract("delist_date", "VARCHAR", "退市日期，YYYYMMDD 字符串或空"),
    ColumnContract("is_hs", "VARCHAR", "沪深港通标识"),
    ColumnContract("act_name", "VARCHAR", "实控人名称"),
    ColumnContract("act_ent_type", "VARCHAR", "实控人企业性质"),
)

RAW_TUSHARE_NAMECHANGE_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("name", "VARCHAR", "证券名称"),
    ColumnContract("start_date", "VARCHAR", "名称生效开始日期，Tushare 原始 YYYYMMDD 字符串"),
    ColumnContract("end_date", "VARCHAR", "名称生效结束日期，Tushare 原始 YYYYMMDD 字符串或空"),
    ColumnContract("ann_date", "VARCHAR", "公告日期，Tushare 原始 YYYYMMDD 字符串或空"),
    ColumnContract("change_reason", "VARCHAR", "变更原因"),
)

RAW_TUSHARE_STOCK_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("open", "DOUBLE", "当日开盘价"),
    ColumnContract("high", "DOUBLE", "当日最高价"),
    ColumnContract("low", "DOUBLE", "当日最低价"),
    ColumnContract("close", "DOUBLE", "当日收盘价"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘价"),
    ColumnContract("change", "DOUBLE", "源站原始变动值字段，raw 层不改名"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 Tushare 股票日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 Tushare 股票日线口径"),
)

RAW_TUSHARE_STK_NINETURN_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "Tushare 源股票代码"),
    ColumnContract("trade_date", "DATE", "Tushare 神奇九转交易日"),
    ColumnContract("freq", "VARCHAR", "九转频率，正式口径固定为 daily"),
    ColumnContract("open", "DOUBLE", "当日开盘价"),
    ColumnContract("high", "DOUBLE", "当日最高价"),
    ColumnContract("low", "DOUBLE", "当日最低价"),
    ColumnContract("close", "DOUBLE", "当日收盘价"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 Tushare 神奇九转口径"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 Tushare 神奇九转口径"),
    ColumnContract("up_count", "DOUBLE", "上九转累计计数，保留源端数值类型"),
    ColumnContract("down_count", "DOUBLE", "下九转累计计数，保留源端数值类型"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，允许 +9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，允许 -9 或空"),
)

RAW_STK_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("freq", "INTEGER", "分钟频度，允许值为 1、5、15、30、60"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘价"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘价"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高价"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低价"),
    ColumnContract("vol", "BIGINT", "成交量，整数契约"),
    ColumnContract("amount", "DOUBLE", "成交额，浮点数契约"),
    ColumnContract("exchange", "VARCHAR", "交易所代码；历史全空分区归一为 VARCHAR"),
    ColumnContract("vwap", "DOUBLE", "成交均价"),
)

RAW_TUSHARE_ADJ_FACTOR_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("adj_factor", "DOUBLE", "复权因子"),
)

RAW_TUSHARE_STOCK_SUSPEND_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("suspend_timing", "VARCHAR", "停牌时段，沿用 Tushare 原始字符串或空"),
    ColumnContract("suspend_type", "VARCHAR", "停复牌类型，沿用 Tushare 原始值"),
)

RAW_TUSHARE_INDEX_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("name", "VARCHAR", "指数简称"),
    ColumnContract("fullname", "VARCHAR", "指数全称"),
    ColumnContract("market", "VARCHAR", "市场或发布方市场分类"),
    ColumnContract("publisher", "VARCHAR", "发布方"),
    ColumnContract("index_type", "VARCHAR", "指数类型"),
    ColumnContract("category", "VARCHAR", "指数分类"),
    ColumnContract("base_date", "VARCHAR", "基日，YYYYMMDD 字符串"),
    ColumnContract("base_point", "DOUBLE", "基点"),
    ColumnContract("list_date", "VARCHAR", "发布日期或上市日期，YYYYMMDD 字符串"),
    ColumnContract("weight_rule", "VARCHAR", "加权方式"),
    ColumnContract("desc", "VARCHAR", "指数说明"),
    ColumnContract("exp_date", "VARCHAR", "终止日期，YYYYMMDD 字符串或空"),
)

RAW_TUSHARE_ETF_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "ETF 代码，Raw 允许 .SH、.SZ 和 .OF"),
    ColumnContract("csname", "VARCHAR", "ETF 中文简称，可为空"),
    ColumnContract("extname", "VARCHAR", "ETF 扩位简称，可为空"),
    ColumnContract("cname", "VARCHAR", "ETF 中文全称，可为空"),
    ColumnContract("index_code", "VARCHAR", "跟踪指数代码，可为空"),
    ColumnContract("index_name", "VARCHAR", "跟踪指数名称，可为空"),
    ColumnContract("setup_date", "VARCHAR", "源端设立日期，YYYYMMDD 字符串或空"),
    ColumnContract("list_date", "VARCHAR", "源端上市日期，YYYYMMDD 字符串或空"),
    ColumnContract("list_status", "VARCHAR", "源端上市状态，只允许 L、P、D"),
    ColumnContract("exchange", "VARCHAR", "源端交易所值，可为空"),
    ColumnContract("mgr_name", "VARCHAR", "管理人简称，可为空"),
    ColumnContract("custod_name", "VARCHAR", "托管人名称，可为空"),
    ColumnContract("mgt_fee", "DOUBLE", "源端管理费率数值，不在 Raw 舍入，可为空"),
    ColumnContract("etf_type", "VARCHAR", "ETF 类型，可为空"),
)

SILVER_ETF_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "沪深场内 ETF 代码，后缀为 .SH 或 .SZ"),
    ColumnContract("csname", "VARCHAR", "ETF 中文简称，可为空"),
    ColumnContract("extname", "VARCHAR", "ETF 扩位简称，可为空"),
    ColumnContract("cname", "VARCHAR", "ETF 中文全称，可为空"),
    ColumnContract("index_code", "VARCHAR", "跟踪指数代码，可为空"),
    ColumnContract("index_name", "VARCHAR", "跟踪指数名称，可为空"),
    ColumnContract("setup_date", "DATE", "标准化设立日期，可为空"),
    ColumnContract("list_date", "DATE", "标准化上市日期，可为空"),
    ColumnContract("list_status", "VARCHAR", "上市状态，完整保留 L、P、D"),
    ColumnContract("exchange", "VARCHAR", "沪深交易所代码 SH 或 SZ"),
    ColumnContract("mgr_name", "VARCHAR", "管理人简称，可为空"),
    ColumnContract("custod_name", "VARCHAR", "托管人名称，可为空"),
    ColumnContract("mgt_fee", "DECIMAL(12,6)", "标准化管理费率，可为空"),
    ColumnContract("etf_type", "VARCHAR", "ETF 类型，可为空"),
)

_FUND_DAILY_COLUMN_DESCRIPTIONS = {
    "ts_code": "Tushare 基金代码；Raw 保留接口返回的全部代码",
    "trade_date": "交易日；Raw 为 YYYYMMDD 字符串，Silver 标准化为 DATE",
    "pre_close": "前一交易日收盘价，源端允许为空",
    "open": "当日开盘价，源端允许为空",
    "high": "当日最高价，源端允许为空",
    "low": "当日最低价，源端允许为空",
    "close": "当日收盘价，源端允许为空",
    "change": "源站原始涨跌额字段，不改名、不修值",
    "pct_chg": "源站原始涨跌幅，单位为百分比",
    "vol": "成交量，沿用 Tushare 基金日线单位",
    "amount": "成交额，沿用 Tushare 基金日线单位",
}

RAW_TUSHARE_FUND_DAILY_SCHEMA = tuple(
    ColumnContract(
        column,
        FUND_DAILY_RAW_COLUMN_TYPES[column],
        _FUND_DAILY_COLUMN_DESCRIPTIONS[column],
    )
    for column in FUND_DAILY_SOURCE_COLUMNS
)

SILVER_ETF_DAILY_SCHEMA = tuple(
    ColumnContract(
        column,
        FUND_DAILY_SILVER_COLUMN_TYPES[column],
        _FUND_DAILY_COLUMN_DESCRIPTIONS[column],
    )
    for column in FUND_DAILY_SOURCE_COLUMNS
)

_FUND_ADJ_COLUMN_DESCRIPTIONS = {
    "ts_code": "Tushare 基金代码；Raw 保留接口返回的全部代码",
    "trade_date": "交易日；Raw 为 YYYYMMDD 字符串，Silver 标准化为 DATE",
    "adj_factor": "基金复权因子，原样保留",
    "discount_rate": "贴水率，允许为空；有限极端值原样保留",
}

RAW_TUSHARE_FUND_ADJ_SCHEMA = tuple(
    ColumnContract(
        column,
        FUND_ADJ_RAW_COLUMN_TYPES[column],
        _FUND_ADJ_COLUMN_DESCRIPTIONS[column],
    )
    for column in FUND_ADJ_SOURCE_COLUMNS
)

SILVER_ETF_ADJ_FACTOR_SCHEMA = tuple(
    ColumnContract(
        column,
        FUND_ADJ_SILVER_COLUMN_TYPES[column],
        _FUND_ADJ_COLUMN_DESCRIPTIONS[column],
    )
    for column in FUND_ADJ_SOURCE_COLUMNS
)

RAW_ETF_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "沪深 ETF 代码，非空"),
    ColumnContract("freq", "VARCHAR", "源端分钟频率，固定为当前资产频率"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间，属于路径交易日"),
    ColumnContract("open", "DOUBLE", "源端开盘价，可为空；质量由 N3 审计"),
    ColumnContract("close", "DOUBLE", "源端收盘价，可为空；质量由 N3 审计"),
    ColumnContract("high", "DOUBLE", "源端最高价，可为空；质量由 N3 审计"),
    ColumnContract("low", "DOUBLE", "源端最低价，可为空；质量由 N3 审计"),
    ColumnContract("vol", "BIGINT", "源端成交量，可为空；质量由 N3 审计"),
    ColumnContract("amount", "DOUBLE", "源端成交额，可为空；质量由 N3 审计"),
    ColumnContract("vwap", "DOUBLE", "源端成交均价，可为空；质量由 N3 审计"),
    ColumnContract("exchange", "VARCHAR", "源分钟交易所原始值，不做改写"),
)

SILVER_ETF_MINS_SCHEMA = tuple(RAW_ETF_MINS_SCHEMA)

RAW_INDEX_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("trade_date", "VARCHAR", "指数日线 raw 交易日，YYYYMMDD 字符串"),
    ColumnContract("open", "DOUBLE", "当日开盘点位"),
    ColumnContract("high", "DOUBLE", "当日最高点位"),
    ColumnContract("low", "DOUBLE", "当日最低点位"),
    ColumnContract("close", "DOUBLE", "当日收盘点位"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘点位"),
    ColumnContract("change", "DOUBLE", "源站原始变动值字段，raw 层不改名"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用指数日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用指数日线口径"),
)

RAW_INDEX_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("freq", "VARCHAR", "源端分钟频率，允许 1min/5min/15min/30min/60min"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘点位"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘点位"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高点位"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低点位"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交金额"),
    ColumnContract("exchange", "VARCHAR", "交易所代码，可为空"),
    ColumnContract("vwap", "DOUBLE", "源端成交均价，可为空"),
)

SILVER_INDEX_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准化指数代码"),
    ColumnContract("freq", "VARCHAR", "原生或派生分钟频率"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘点位"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘点位"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高点位"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低点位"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交金额"),
    ColumnContract("exchange", "VARCHAR", "交易所代码，可为空"),
    ColumnContract("vwap", "DOUBLE", "原生保留；90m/120m 派生固定为空"),
)

RAW_MAJOR_INDEX_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "主要指数代码"),
    ColumnContract("freq", "VARCHAR", "源端分钟频率"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘点位"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘点位"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高点位"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低点位"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交金额"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("vwap", "DOUBLE", "源端成交均价，可为空"),
)

SILVER_MAJOR_INDEX_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准化主要指数代码"),
    ColumnContract("freq", "VARCHAR", "原生或派生分钟频率"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘点位"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘点位"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高点位"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低点位"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交金额"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("vwap", "DOUBLE", "原生保留；90m/120m 固定为空"),
)

GOLD_CN_A_INDEX_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准化指数代码"),
    ColumnContract("freq", "INTEGER", "业务分钟频率"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "业务分钟 bar 收盘时间"),
    ColumnContract("open", "DOUBLE", "分钟 bar 开盘点位"),
    ColumnContract("high", "DOUBLE", "分钟 bar 最高点位"),
    ColumnContract("low", "DOUBLE", "分钟 bar 最低点位"),
    ColumnContract("close", "DOUBLE", "分钟 bar 收盘点位"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交金额"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("vwap", "DOUBLE", "1m 保留源值，其它频率固定为空"),
)

GOLD_INDEX_MINS_SCHEMA = GOLD_CN_A_INDEX_MINS_SCHEMA
GOLD_MAJOR_INDEX_MINS_SCHEMA = GOLD_CN_A_INDEX_MINS_SCHEMA

RAW_INDEX_GLOBAL_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "Tushare 国际指数代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("open", "DOUBLE", "当日开盘点位"),
    ColumnContract("close", "DOUBLE", "当日收盘点位"),
    ColumnContract("high", "DOUBLE", "当日最高点位"),
    ColumnContract("low", "DOUBLE", "当日最低点位"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘点位"),
    ColumnContract("change", "DOUBLE", "源站原始变动值字段，raw 层不改名"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("swing", "DOUBLE", "振幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用国际指数日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，源站允许为空"),
)

RAW_TUSHARE_DC_INDEX_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "东方财富板块代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("name", "VARCHAR", "板块名称"),
    ColumnContract("leading", "VARCHAR", "领涨股票名称"),
    ColumnContract("leading_code", "VARCHAR", "领涨股票代码"),
    ColumnContract("pct_change", "DOUBLE", "板块涨跌幅，百分比"),
    ColumnContract("leading_pct", "DOUBLE", "领涨股票涨跌幅，百分比"),
    ColumnContract("total_mv", "DOUBLE", "板块总市值，万元"),
    ColumnContract("turnover_rate", "DOUBLE", "板块换手率，百分比"),
    ColumnContract("up_num", "INTEGER", "上涨家数"),
    ColumnContract("down_num", "INTEGER", "下跌家数"),
    ColumnContract("idx_type", "VARCHAR", "板块类型"),
    ColumnContract("level", "VARCHAR", "行业层级"),
)

RAW_TUSHARE_DC_MEMBER_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("ts_code", "VARCHAR", "东方财富板块代码"),
    ColumnContract("con_code", "VARCHAR", "成分股票代码"),
    ColumnContract("name", "VARCHAR", "成分股票名称"),
)

RAW_TUSHARE_DC_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "东方财富板块代码"),
    ColumnContract("trade_date", "VARCHAR", "Tushare 原始交易日，YYYYMMDD 字符串"),
    ColumnContract("close", "DOUBLE", "板块收盘点位"),
    ColumnContract("open", "DOUBLE", "板块开盘点位"),
    ColumnContract("high", "DOUBLE", "板块最高点位"),
    ColumnContract("low", "DOUBLE", "板块最低点位"),
    ColumnContract("change", "DOUBLE", "源站原始变动值字段，raw 层不改名"),
    ColumnContract("pct_change", "DOUBLE", "板块涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交额"),
    ColumnContract("swing", "DOUBLE", "振幅，百分比"),
    ColumnContract("turnover_rate", "DOUBLE", "换手率，百分比"),
    ColumnContract("category", "VARCHAR", "板块分类，保留为业务主键组成部分"),
)

SILVER_TRADE_CALENDAR_SCHEMA = (
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("is_open", "BOOLEAN", "是否开市"),
    ColumnContract("pretrade_date", "DATE", "上一交易日"),
)

SILVER_STOCK_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("symbol", "VARCHAR", "股票简称代码"),
    ColumnContract("name", "VARCHAR", "股票名称"),
    ColumnContract("area", "VARCHAR", "地域"),
    ColumnContract("industry", "VARCHAR", "所属行业"),
    ColumnContract("fullname", "VARCHAR", "股票全称"),
    ColumnContract("enname", "VARCHAR", "英文全称"),
    ColumnContract("cnspell", "VARCHAR", "拼音缩写"),
    ColumnContract("market", "VARCHAR", "市场类型"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("curr_type", "VARCHAR", "交易货币"),
    ColumnContract("list_status", "VARCHAR", "上市状态；silver 层仅保留当前上市股票"),
    ColumnContract("list_date", "DATE", "上市日期"),
    ColumnContract("delist_date", "DATE", "退市生效日期；行情有效范围不含当日"),
    ColumnContract("is_hs", "VARCHAR", "沪深港通标识"),
    ColumnContract("act_name", "VARCHAR", "实控人名称"),
    ColumnContract("act_ent_type", "VARCHAR", "实控人企业性质"),
)

SILVER_STOCK_LIFECYCLE_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("symbol", "VARCHAR", "股票简称代码"),
    ColumnContract("name", "VARCHAR", "股票名称"),
    ColumnContract("exchange", "VARCHAR", "交易所代码"),
    ColumnContract("market", "VARCHAR", "市场类型；历史退市股票源站可能为空，仅作解释字段"),
    ColumnContract("curr_type", "VARCHAR", "交易货币"),
    ColumnContract("is_cny_stock", "BOOLEAN", "是否人民币计价股票"),
    ColumnContract("list_status", "VARCHAR", "上市状态，沿用 Tushare 原始值"),
    ColumnContract("list_date", "DATE", "上市日期"),
    ColumnContract("delist_date", "DATE", "退市生效日期，可为空；行情有效范围不含当日"),
)

SILVER_STOCK_IDENTITY_MAP_SCHEMA = (
    ColumnContract("latest_ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("source_ts_code", "VARCHAR", "源代码或历史代码"),
    ColumnContract("valid_from", "DATE", "映射有效起始日期"),
    ColumnContract("valid_to", "DATE", "映射失效生效日期，可为空；有效范围不含当日"),
    ColumnContract("effective_list_date", "DATE", "标准股票上市日期"),
    ColumnContract("effective_delist_date", "DATE", "标准股票退市生效日期，可为空"),
    ColumnContract("identity_source", "VARCHAR", "映射来源枚举"),
    ColumnContract("confidence", "VARCHAR", "映射置信度枚举"),
    ColumnContract("reason", "VARCHAR", "映射原因"),
    ColumnContract("created_at", "TIMESTAMP WITH TIME ZONE", "本次生成时间"),
)

SILVER_STK_MINS_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("freq", "INTEGER", "分钟频度，允许值为 1、5、15、30、60"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "标准化分钟 bar 开盘价"),
    ColumnContract("high", "DOUBLE", "标准化分钟 bar 最高价"),
    ColumnContract("low", "DOUBLE", "标准化分钟 bar 最低价"),
    ColumnContract("close", "DOUBLE", "标准化分钟 bar 收盘价"),
    ColumnContract("vol", "DOUBLE", "标准化成交量"),
    ColumnContract("amount", "DOUBLE", "标准化成交额"),
    ColumnContract("exchange", "VARCHAR", "标准交易所代码，允许值为 SSE、SZSE、BSE"),
)

GOLD_STK_MINS_QFQ_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract(
        "freq",
        "INTEGER",
        "gold qfq 分钟频度，允许值为 1、5、15、30、60、90、120；raw/silver 源频度仍只允许 1、5、15、30、60",
    ),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("open", "DOUBLE", "前复权分钟 bar 开盘价"),
    ColumnContract("high", "DOUBLE", "前复权分钟 bar 最高价"),
    ColumnContract("low", "DOUBLE", "前复权分钟 bar 最低价"),
    ColumnContract("close", "DOUBLE", "前复权分钟 bar 收盘价"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 silver 分钟线事实"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 silver 分钟线事实"),
    ColumnContract("exchange", "VARCHAR", "标准交易所代码，沿用 silver 分钟线事实"),
)

GOLD_STK_MINS_QFQ_NINETURN_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("freq", "INTEGER", "分钟频度，允许值为 30、60、90 或 120"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("up_count", "INTEGER", "连续上九转计数"),
    ColumnContract("down_count", "INTEGER", "连续下九转计数"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，+9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，-9 或空"),
)

GOLD_MAJOR_INDEX_MINS_NINETURN_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准主要指数代码"),
    ColumnContract("freq", "INTEGER", "分钟频度，允许值为 5、15、30、60、90 或 120"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("close", "DOUBLE", "九转使用的不复权指数收盘点位"),
    ColumnContract("up_count", "INTEGER", "连续上九转计数"),
    ColumnContract("down_count", "INTEGER", "连续下九转计数"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，+9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，-9 或空"),
)

GOLD_STK_MINS_QFQ_MACD_KDJ_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract(
        "freq",
        "INTEGER",
        "gold qfq 技术指标分钟频度，允许值为 1、5、15、30、60、90、120",
    ),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("trade_time", "TIMESTAMP", "分钟 bar 时间"),
    ColumnContract("macd_dif_qfq", "DOUBLE", "MACD DIF，基于 qfq close，参数 12/26/9"),
    ColumnContract("macd_dea_qfq", "DOUBLE", "MACD DEA，基于 qfq close，参数 12/26/9"),
    ColumnContract("macd_qfq", "DOUBLE", "MACD 柱，固定为 2 * (DIF - DEA)"),
    ColumnContract("kdj_k_qfq", "DOUBLE", "KDJ K，基于 qfq high/low/close，参数 9/3/3"),
    ColumnContract("kdj_d_qfq", "DOUBLE", "KDJ D，基于 qfq high/low/close，参数 9/3/3"),
    ColumnContract("kdj_qfq", "DOUBLE", "KDJ J，固定为 3 * K - 2 * D"),
    ColumnContract("params_key", "VARCHAR", "固定参数标识，第一版为 macd_12_26_9__kdj_9_3_3"),
    ColumnContract("indicator_version", "INTEGER", "指标算法版本，第一版为 1"),
)

GOLD_STK_MINS_QFQ_MACD_KDJ_STATE_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract(
        "freq",
        "INTEGER",
        "gold qfq 技术指标 state 分钟频度，允许值为 1、5、15、30、60、90、120",
    ),
    ColumnContract("trade_date", "DATE", "state 所属交易日"),
    ColumnContract("last_trade_time", "TIMESTAMP", "该股票该频度在该交易日最后一根已处理 bar"),
    ColumnContract("macd_ema_fast", "DOUBLE", "MACD 内部 fast EMA state，N=12"),
    ColumnContract("macd_ema_slow", "DOUBLE", "MACD 内部 slow EMA state，N=26"),
    ColumnContract("macd_dea", "DOUBLE", "MACD 内部 DEA state，N=9"),
    ColumnContract("kdj_k", "DOUBLE", "KDJ 下一日递推所需 K state"),
    ColumnContract("kdj_d", "DOUBLE", "KDJ 下一日递推所需 D state"),
    ColumnContract("params_key", "VARCHAR", "固定参数标识，第一版为 macd_12_26_9__kdj_9_3_3"),
    ColumnContract("indicator_version", "INTEGER", "指标算法版本，第一版为 1"),
)

SILVER_NAMECHANGE_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("name", "VARCHAR", "该名称区间内实际使用的证券简称"),
    ColumnContract("start_date", "DATE", "名称变更生效日"),
    ColumnContract("end_date", "DATE", "该名称使用结束日；当前仍有效时为空"),
    ColumnContract("ann_date", "DATE", "选中这段名称变更事实的公告日期；源站为空时保留为空"),
    ColumnContract("change_reason", "VARCHAR", "变更原因"),
)

SILVER_STOCK_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("open", "DOUBLE", "当日开盘价"),
    ColumnContract("high", "DOUBLE", "当日最高价"),
    ColumnContract("low", "DOUBLE", "当日最低价"),
    ColumnContract("close", "DOUBLE", "当日收盘价"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘价"),
    ColumnContract("change_amount", "DOUBLE", "收盘价相对前收盘价的变动值"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 Tushare 股票日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 Tushare 股票日线口径"),
)

SILVER_STOCK_NINETURN_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("freq", "VARCHAR", "九转频率，正式口径固定为 daily"),
    ColumnContract("open", "DOUBLE", "当日开盘价"),
    ColumnContract("high", "DOUBLE", "当日最高价"),
    ColumnContract("low", "DOUBLE", "当日最低价"),
    ColumnContract("close", "DOUBLE", "当日收盘价"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交额"),
    ColumnContract("up_count", "INTEGER", "非负上九转累计计数"),
    ColumnContract("down_count", "INTEGER", "非负下九转累计计数"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，允许 +9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，允许 -9 或空"),
)

SILVER_ADJ_FACTOR_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("adj_factor", "DOUBLE", "复权因子"),
)

GOLD_STOCK_DAILY_QFQ_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("open", "DOUBLE", "前复权开盘价"),
    ColumnContract("high", "DOUBLE", "前复权最高价"),
    ColumnContract("low", "DOUBLE", "前复权最低价"),
    ColumnContract("close", "DOUBLE", "前复权收盘价"),
    ColumnContract("pre_close", "DOUBLE", "前复权上一可用交易日收盘价；首个可用交易日为 0"),
    ColumnContract("change_amount", "DOUBLE", "前复权涨跌额；首个可用交易日为 0"),
    ColumnContract("pct_chg", "DOUBLE", "前复权涨跌幅，百分比；首个可用交易日为 0"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 silver_stock_daily 事实"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 silver_stock_daily 事实"),
)

GOLD_STOCK_DAILY_TREND_CHANNEL_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("trade_date", "DATE", "真实前复权行情交易日"),
    ColumnContract("open", "DOUBLE", "当日前复权开盘价"),
    ColumnContract("high", "DOUBLE", "当日前复权最高价"),
    ColumnContract("low", "DOUBLE", "当日前复权最低价"),
    ColumnContract("close", "DOUBLE", "当日前复权收盘价"),
    ColumnContract("short_upper", "DOUBLE", "短期上轨，对外量化到 4 位小数"),
    ColumnContract("short_lower", "DOUBLE", "短期下轨，对外量化到 4 位小数"),
    ColumnContract("short_position", "VARCHAR", "短期位置，ABOVE、INSIDE 或 BELOW"),
    ColumnContract("short_state", "VARCHAR", "短期状态，UNKNOWN、UP 或 DOWN"),
    ColumnContract("long_upper", "DOUBLE", "长期上轨，对外量化到 4 位小数"),
    ColumnContract("long_lower", "DOUBLE", "长期下轨，对外量化到 4 位小数"),
    ColumnContract("long_position", "VARCHAR", "长期位置，ABOVE、INSIDE 或 BELOW"),
    ColumnContract("long_state", "VARCHAR", "长期状态，UNKNOWN、UP 或 DOWN"),
    ColumnContract("combined_state", "VARCHAR", "短期与长期状态的组合状态"),
    ColumnContract(
        "formula_version",
        "VARCHAR",
        "趋势通道公式版本，固定为 stock-daily-trend-channel-v1",
    ),
)

GOLD_STOCK_DAILY_TREND_CHANNEL_STATE_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("trade_date", "DATE", "递推状态快照所属交易日"),
    ColumnContract("state_source_trade_date", "DATE", "最近一次实际使用行情推进状态的日期"),
    ColumnContract("observed_on_partition", "BOOLEAN", "本分区是否存在实际前复权行情"),
    ColumnContract("short_upper_raw", "DOUBLE", "短期上轨未量化精确递推值"),
    ColumnContract("short_lower_raw", "DOUBLE", "短期下轨未量化精确递推值"),
    ColumnContract("short_state", "VARCHAR", "短期状态，UNKNOWN、UP 或 DOWN"),
    ColumnContract("long_upper_raw", "DOUBLE", "长期上轨未量化精确递推值"),
    ColumnContract("long_lower_raw", "DOUBLE", "长期下轨未量化精确递推值"),
    ColumnContract("long_state", "VARCHAR", "长期状态，UNKNOWN、UP 或 DOWN"),
    ColumnContract("combined_state", "VARCHAR", "短期与长期状态的组合状态"),
    ColumnContract(
        "formula_version",
        "VARCHAR",
        "趋势通道公式版本，固定为 stock-daily-trend-channel-v1",
    ),
)

GOLD_STOCK_DAILY_QFQ_NINETURN_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("up_count", "INTEGER", "连续上九转计数"),
    ColumnContract("down_count", "INTEGER", "连续下九转计数"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，+9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，-9 或空"),
)

GOLD_MAJOR_INDEX_QUANTITATIVE_STRUCTURE_SCHEMA = (
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("success", "BOOLEAN", "当日是否成功完成识别"),
    ColumnContract(
        "results",
        "STRUCT(ts_code VARCHAR, period VARCHAR, bar_end_time TIME, "
        "event_type VARCHAR, direction VARCHAR, display_on_chart BOOLEAN)[]",
        "按完成时刻排序的识别事件，日线事件的 bar_end_time 为空",
    ),
)

GOLD_MAJOR_INDEX_DAILY_NINETURN_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "标准主要指数代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("close", "DOUBLE", "九转使用的不复权指数收盘点位"),
    ColumnContract("up_count", "INTEGER", "连续上九转计数"),
    ColumnContract("down_count", "INTEGER", "连续下九转计数"),
    ColumnContract("nine_up_turn", "VARCHAR", "上九转信号，+9 或空"),
    ColumnContract("nine_down_turn", "VARCHAR", "下九转信号，-9 或空"),
)

PROD_CORE_INDEX_DAILY_NINETURN_SCHEMA = (
    *GOLD_MAJOR_INDEX_DAILY_NINETURN_SCHEMA,
    ColumnContract("formula_version", "SMALLINT", "九转公式版本，第一版固定为 1"),
    ColumnContract("published_at", "TIMESTAMPTZ", "发布到 prod serving 的时间"),
)

PROD_CORE_STOCK_DAILY_QFQ_NINETURN_SCHEMA = (
    *GOLD_STOCK_DAILY_QFQ_NINETURN_SCHEMA,
    ColumnContract("formula_version", "SMALLINT", "九转公式版本，第一版固定为 1"),
    ColumnContract("published_at", "TIMESTAMPTZ", "发布到 prod serving 的时间"),
)

GOLD_DC_BOARD_STRENGTH_SCHEMA = (
    ColumnContract("trade_date", "DATE", "开市日"),
    ColumnContract("ts_code", "VARCHAR", "东方财富板块代码"),
    ColumnContract("name", "VARCHAR", "当日板块名称"),
    ColumnContract("board_type", "VARCHAR", "概念或二级行业"),
    ColumnContract("market_traded_count", "INTEGER", "全市场交易股票家数"),
    ColumnContract("market_sealed_count", "INTEGER", "全市场确认封板家数"),
    ColumnContract("member_count", "INTEGER", "当日成分家数"),
    ColumnContract("suspended_count", "INTEGER", "成分中全日停牌家数"),
    ColumnContract("unmatched_count", "INTEGER", "未匹配当日股票状态的成分家数"),
    ColumnContract("traded_count", "INTEGER", "交易成分家数"),
    ColumnContract("sealed_count", "INTEGER", "确认封板家数"),
    ColumnContract("unknown_count", "INTEGER", "交易成分中封板状态未知家数"),
    ColumnContract("conflict_count", "INTEGER", "交易成分中封板证据冲突家数"),
    ColumnContract("quote_missing", "BOOLEAN", "当日未匹配到同类板块行情"),
    ColumnContract("pct_change", "DOUBLE", "板块日线涨跌幅，百分比，可空"),
    ColumnContract("excess_numerator", "BIGINT", "超额封板家数乘全市场交易家数"),
    ColumnContract("excess_sealed_count", "DOUBLE", "扣除市场平均封板水平后的封板家数"),
    ColumnContract("sealed_rank", "INTEGER", "组内按确认封板家数排名，零封板为空"),
    ColumnContract("excess_rank", "INTEGER", "组内按超额封板家数排名，零封板为空"),
    ColumnContract("reported_count_exceeds_members", "BOOLEAN", "目录涨跌家数合计超过成分家数，依据不足为空"),
    ColumnContract("leader_missing", "BOOLEAN", "领涨股缺于成分，未提供代码时为空"),
)


GOLD_DC_DAILY_TECHNICAL_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "东方财富板块代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("category", "VARCHAR", "板块分类，业务主键组成部分"),
    ColumnContract("close", "DOUBLE", "板块收盘价"),
    ColumnContract("ma_5", "DOUBLE", "5 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_10", "DOUBLE", "10 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_15", "DOUBLE", "15 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_20", "DOUBLE", "20 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_30", "DOUBLE", "30 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_60", "DOUBLE", "60 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_120", "DOUBLE", "120 日移动平均；有效观测不足时为空"),
    ColumnContract("ma_250", "DOUBLE", "250 日移动平均；有效观测不足时为空"),
    ColumnContract("kdj_k", "DOUBLE", "KDJ K，参数 9/3/3"),
    ColumnContract("kdj_d", "DOUBLE", "KDJ D，参数 9/3/3"),
    ColumnContract("kdj_j", "DOUBLE", "KDJ J，固定为 3*K-2*D"),
    ColumnContract("macd_dif", "DOUBLE", "MACD DIF，参数 12/26/9"),
    ColumnContract("macd_dea", "DOUBLE", "MACD DEA，参数 12/26/9"),
    ColumnContract("macd", "DOUBLE", "MACD 柱，固定为 2*(DIF-DEA)"),
    ColumnContract("boll_mid", "DOUBLE", "BOLL 中轨，N=20；有效观测不足时为空"),
    ColumnContract("boll_upper", "DOUBLE", "BOLL 上轨，N=20、P=2；有效观测不足时为空"),
    ColumnContract("boll_lower", "DOUBLE", "BOLL 下轨，N=20、P=2；有效观测不足时为空"),
    ColumnContract("observation_count", "INTEGER", "该板块分类序列的有效观测序号"),
    ColumnContract("params_key", "VARCHAR", "固定指标参数标识"),
    ColumnContract("indicator_version", "VARCHAR", "指标算法版本，首版为 v1"),
)

CH_DC_DAILY_TECHNICAL_SERVING_SCHEMA = (
    *GOLD_DC_DAILY_TECHNICAL_SCHEMA,
    ColumnContract("updated_at", "DATETIME", "ClickHouse serving 写入时间"),
)

SILVER_STOCK_SUSPEND_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "股票代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("suspend_timing", "VARCHAR", "停牌时段；全日停牌为空，盘中停牌记录具体时段"),
    ColumnContract("suspend_type", "VARCHAR", "停复牌类型，S 表示停牌，R 表示复牌"),
)

SILVER_STOCK_SUSPEND_CONFIRMED_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "已确认历史证券代码，不做身份重映射"),
    ColumnContract("trade_date", "DATE", "历史全日停牌事实发生日，非发布日期"),
    ColumnContract("suspend_timing", "VARCHAR", "全日停牌，必须为空值"),
    ColumnContract("suspend_type", "VARCHAR", "固定为 S，表示停牌"),
    ColumnContract("merge_mode", "VARCHAR", "add_missing 补缺；replace_confirmed 明确覆盖"),
)

SILVER_INDEX_BASIC_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("name", "VARCHAR", "指数简称"),
    ColumnContract("fullname", "VARCHAR", "指数全称"),
    ColumnContract("market", "VARCHAR", "市场或发布方市场分类"),
    ColumnContract("publisher", "VARCHAR", "发布方"),
    ColumnContract("index_type", "VARCHAR", "指数类型"),
    ColumnContract("category", "VARCHAR", "指数分类"),
    ColumnContract("base_date", "DATE", "基日"),
    ColumnContract("base_point", "DOUBLE", "基点"),
    ColumnContract("list_date", "DATE", "发布日期或上市日期"),
    ColumnContract("weight_rule", "VARCHAR", "加权方式"),
    ColumnContract("desc", "VARCHAR", "指数说明"),
    ColumnContract("exp_date", "DATE", "终止日期；有效指数通常为空"),
)

SILVER_INDEX_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("open", "DOUBLE", "当日开盘点位"),
    ColumnContract("high", "DOUBLE", "当日最高点位"),
    ColumnContract("low", "DOUBLE", "当日最低点位"),
    ColumnContract("close", "DOUBLE", "当日收盘点位"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘点位"),
    ColumnContract("change_amount", "DOUBLE", "收盘点位相对前收盘点位的变动值"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 Tushare 指数日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，沿用 Tushare 指数日线口径"),
)

SILVER_INDEX_GLOBAL_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "国际指数代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("open", "DOUBLE", "当日开盘点位"),
    ColumnContract("high", "DOUBLE", "当日最高点位"),
    ColumnContract("low", "DOUBLE", "当日最低点位"),
    ColumnContract("close", "DOUBLE", "当日收盘点位"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘点位"),
    ColumnContract("change_amount", "DOUBLE", "收盘点位相对前收盘点位的变动值"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("swing", "DOUBLE", "振幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用国际指数日线口径"),
    ColumnContract("amount", "DOUBLE", "成交额，源站允许为空"),
)

SILVER_DC_INDEX_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "规范化东方财富板块代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("name", "VARCHAR", "板块名称"),
    ColumnContract("leading", "VARCHAR", "领涨股票名称"),
    ColumnContract("leading_code", "VARCHAR", "领涨股票代码"),
    ColumnContract("pct_change", "DOUBLE", "板块涨跌幅，百分比"),
    ColumnContract("leading_pct", "DOUBLE", "领涨股票涨跌幅，百分比"),
    ColumnContract("total_mv", "DOUBLE", "板块总市值，万元"),
    ColumnContract("turnover_rate", "DOUBLE", "板块换手率，百分比"),
    ColumnContract("up_num", "INTEGER", "上涨家数"),
    ColumnContract("down_num", "INTEGER", "下跌家数"),
    ColumnContract("idx_type", "VARCHAR", "板块类型"),
    ColumnContract("level", "VARCHAR", "行业层级"),
)

SILVER_DC_INDUSTRY_HIERARCHY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "当前行业板块 BK 代码"),
    ColumnContract("name", "VARCHAR", "东方财富行业名称"),
    ColumnContract("industry_level", "INTEGER", "行业等级，允许值为 1、2、3"),
    ColumnContract("industry_level_name", "VARCHAR", "东方财富行业等级名称"),
    ColumnContract("parent_ts_code", "VARCHAR", "直接父级行业代码；一级行业为空"),
    ColumnContract("parent_name", "VARCHAR", "直接父级行业名称；一级行业为空"),
    ColumnContract("root_ts_code", "VARCHAR", "所属一级行业代码"),
    ColumnContract("root_name", "VARCHAR", "所属一级行业名称"),
    ColumnContract("hierarchy_path", "VARCHAR", "人类可读行业层级路径"),
    ColumnContract("is_leaf", "BOOLEAN", "是否为叶子行业"),
    ColumnContract("display_order", "INTEGER", "东财层级表展示顺序"),
    ColumnContract("baseline_version", "VARCHAR", "版本化行业层级 seed 版本"),
    ColumnContract("source_received_date", "DATE", "运营收到该版东财层级表的日期"),
    ColumnContract("code_reference_trade_date", "DATE", "补齐 BK 代码所用 dc_index 交易日"),
)

SILVER_DC_CONCEPT_CLASSIFICATION_V1_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "东方财富板块 BK 代码"),
    ColumnContract("name", "VARCHAR", "参考交易日的东方财富板块名称"),
    ColumnContract("board_type", "VARCHAR", "映射分类，允许概念板块、风格板块、特殊板块"),
    ColumnContract("baseline_version", "VARCHAR", "批准的板块映射版本"),
    ColumnContract("code_reference_trade_date", "DATE", "核对代码和名称所用 dc_index 交易日"),
)

_DC_CONCEPT_INDUSTRY_TAG_LIST_TYPE = (
    "STRUCT(industry_ts_code VARCHAR, industry_name VARCHAR, member_stock_count INTEGER, "
    "member_share_percent DECIMAL(5,2), is_reference BOOLEAN)[]"
)
SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA = (
    *SILVER_DC_CONCEPT_CLASSIFICATION_V1_SCHEMA,
    ColumnContract("industry_tag_reference_trade_date", "DATE", "概念行业标签测算成分的交易日"),
    ColumnContract("industry_tag_member_stock_count", "INTEGER", "概念当日沪深 A 股去重成分数，两级占比共用"),
    ColumnContract("industry_level_2_tags", _DC_CONCEPT_INDUSTRY_TAG_LIST_TYPE, "二级行业达标标签及补充参考项"),
    ColumnContract("industry_level_3_tags", _DC_CONCEPT_INDUSTRY_TAG_LIST_TYPE, "三级行业达标标签，无达标项为空列表"),
)

PROD_CORE_WEALTH_SECTOR_HIERARCHY_SCHEMA = (
    ColumnContract("sector_code", "VARCHAR", "当前行业板块 BK 代码"),
    ColumnContract("sector_name", "VARCHAR", "东方财富行业名称"),
    ColumnContract("industry_level", "SMALLINT", "行业等级，允许值为 1、2、3"),
    ColumnContract("industry_level_name", "VARCHAR", "东方财富行业等级名称"),
    ColumnContract("parent_sector_code", "VARCHAR", "直接父级行业代码；一级行业为空"),
    ColumnContract("parent_sector_name", "VARCHAR", "直接父级行业名称；一级行业为空"),
    ColumnContract("root_sector_code", "VARCHAR", "所属一级行业代码"),
    ColumnContract("root_sector_name", "VARCHAR", "所属一级行业名称"),
    ColumnContract("hierarchy_path", "VARCHAR", "人类可读行业层级路径"),
    ColumnContract("is_leaf", "BOOLEAN", "是否为叶子行业"),
    ColumnContract("display_order", "INTEGER", "东财层级表展示顺序"),
    ColumnContract("baseline_version", "VARCHAR", "版本化行业层级 seed 版本"),
    ColumnContract("source_received_date", "DATE", "运营收到该版东财层级表的日期"),
    ColumnContract("code_reference_trade_date", "DATE", "补齐 BK 代码所用 dc_index 交易日"),
    ColumnContract("published_at", "TIMESTAMP WITH TIME ZONE", "本次生产发布完成时间"),
)

SILVER_DC_MEMBER_SCHEMA = (
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("ts_code", "VARCHAR", "规范化东方财富板块代码"),
    ColumnContract("con_code", "VARCHAR", "规范化成分股票代码"),
    ColumnContract("name", "VARCHAR", "成分股票名称"),
)

SILVER_DC_DAILY_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "规范化东方财富板块代码"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("close", "DOUBLE", "板块收盘点位"),
    ColumnContract("open", "DOUBLE", "板块开盘点位"),
    ColumnContract("high", "DOUBLE", "板块最高点位"),
    ColumnContract("low", "DOUBLE", "板块最低点位"),
    ColumnContract("change", "DOUBLE", "板块变动值，保留源字段语义"),
    ColumnContract("pct_change", "DOUBLE", "板块涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量"),
    ColumnContract("amount", "DOUBLE", "成交额"),
    ColumnContract("swing", "DOUBLE", "振幅，百分比"),
    ColumnContract("turnover_rate", "DOUBLE", "换手率，百分比"),
    ColumnContract("category", "VARCHAR", "板块分类，业务主键组成部分"),
)

GOLD_MARKET_MAJOR_INDICES_DAILY_SCHEMA = (
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract(
        "rank",
        "INTEGER",
        "主要指数展示顺序，来自 seed 固定排序；历史早期可能不连续",
    ),
    ColumnContract("ts_code", "VARCHAR", "指数代码"),
    ColumnContract("display_name", "VARCHAR", "指数展示名称"),
    ColumnContract("open", "DOUBLE", "当日开盘点位"),
    ColumnContract("high", "DOUBLE", "当日最高点位"),
    ColumnContract("low", "DOUBLE", "当日最低点位"),
    ColumnContract("close", "DOUBLE", "当日收盘点位"),
    ColumnContract("pre_close", "DOUBLE", "前一交易日收盘点位"),
    ColumnContract("change_amount", "DOUBLE", "收盘点位相对前收盘点位的变动值"),
    ColumnContract("pct_chg", "DOUBLE", "涨跌幅，百分比"),
    ColumnContract("vol", "DOUBLE", "成交量，沿用 silver_index_daily / Tushare 指数日线口径"),
    ColumnContract(
        "amount",
        "DOUBLE",
        "成交额，沿用 silver_index_daily / Tushare 指数日线口径",
    ),
)

GOLD_MARKET_BREADTH_DAILY_SCHEMA = (
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("up_count", "BIGINT", "当日上涨股票数量"),
    ColumnContract("down_count", "BIGINT", "当日下跌股票数量"),
    ColumnContract("flat_count", "BIGINT", "当日平盘股票数量"),
    ColumnContract("total_count", "BIGINT", "当日参与统计的股票总数"),
    ColumnContract("red_rate", "DOUBLE", "上涨股票数量占总数的百分比，保留两位小数"),
)

GOLD_STOCK_LIMIT_STREAK_SCHEMA = (
    ColumnContract("trade_date", "DATE", "开市日"),
    ColumnContract("ts_code", "VARCHAR", "日线股票代码"),
    ColumnContract("is_suspended", "BOOLEAN", "全日停牌，承接上日状态"),
    ColumnContract("name", "VARCHAR", "当日名单股票名称"),
    ColumnContract("source_ts_code", "VARCHAR", "当日名单股票原代码"),
    ColumnContract("close", "DECIMAL(18,4)", "未复权收盘价"),
    ColumnContract("up_limit", "DECIMAL(18,4)", "当日涨停价原值"),
    ColumnContract("in_daily_up", "BOOLEAN", "每日涨跌停名单涨停"),
    ColumnContract("in_daily_open", "BOOLEAN", "每日涨跌停名单炸板"),
    ColumnContract("in_ths_up", "BOOLEAN", "同花顺涨停池"),
    ColumnContract("in_ths_open", "BOOLEAN", "同花顺炸板池"),
    ColumnContract("in_ths_streak", "BOOLEAN", "同花顺连板池"),
    ColumnContract("seal_status", "VARCHAR", "收盘封板证据分类"),
    ColumnContract("sealed_days", "INTEGER", "连续封板次数或已知下限"),
    ColumnContract("sealed_days_is_lower_bound", "BOOLEAN", "连续封板次数仅为已知下限"),
    ColumnContract("price_limit_days", "INTEGER", "连续收于涨停价次数"),
    ColumnContract("ladder_days", "INTEGER", "自主计算天梯次数，未入榜为空"),
    ColumnContract("ths_tag", "VARCHAR", "同花顺原标签"),
    ColumnContract("ths_days", "INTEGER", "同花顺标签天数"),
    ColumnContract("ths_boards", "INTEGER", "同花顺标签涨停次数"),
)

GOLD_STOCK_RETURN_DISTRIBUTION_SCHEMA = (
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("down_gt_10_count", "BIGINT", "pct_chg 小于 -10% 的股票数量"),
    ColumnContract(
        "down_7_10_count",
        "BIGINT",
        "pct_chg 大于等于 -10% 且小于 -7% 的股票数量",
    ),
    ColumnContract("down_5_7_count", "BIGINT", "跌幅大于 5% 且小于等于 7% 的股票数量"),
    ColumnContract("down_3_5_count", "BIGINT", "跌幅大于 3% 且小于等于 5% 的股票数量"),
    ColumnContract("down_0_3_count", "BIGINT", "跌幅大于 0% 且小于等于 3% 的股票数量"),
    ColumnContract("flat_count", "BIGINT", "平盘股票数量，pct_chg 等于 0"),
    ColumnContract("up_0_3_count", "BIGINT", "涨幅大于 0% 且小于等于 3% 的股票数量"),
    ColumnContract("up_3_5_count", "BIGINT", "涨幅大于 3% 且小于等于 5% 的股票数量"),
    ColumnContract("up_5_7_count", "BIGINT", "涨幅大于 5% 且小于等于 7% 的股票数量"),
    ColumnContract("up_7_10_count", "BIGINT", "涨幅大于 7% 且小于等于 10% 的股票数量"),
    ColumnContract("up_gt_10_count", "BIGINT", "涨幅大于 10% 的股票数量"),
    ColumnContract("total_count", "BIGINT", "当日参与统计的股票总数"),
)

GOLD_WEALTH_MARKET_TURNOVER_SCHEMA = (
    ColumnContract("type", "VARCHAR", "主体类型，首期固定 stock"),
    ColumnContract("market", "VARCHAR", "市场标识，首期固定 CN_A"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("freq", "SMALLINT", "分钟周期，支持 1/5/15/30/60"),
    ColumnContract("build_status", "VARCHAR", "构建状态，Lake 文件只保存 READY"),
    ColumnContract("latest_trade_time", "TIMESTAMP", "该交易日该频度内最新分钟点"),
    ColumnContract("total_amount", "DECIMAL(20,2)", "全市场成交额，单位千元"),
    ColumnContract("total_vol", "BIGINT", "全市场成交量"),
    ColumnContract("security_count", "INTEGER", "参与统计证券数"),
    ColumnContract("source_row_count", "BIGINT", "参与汇总的 silver 行数"),
    ColumnContract("points_json", "JSON", "完整分钟点数组，按 trade_time 升序"),
    ColumnContract("build_version", "VARCHAR", "构建版本，首期固定 v1"),
    ColumnContract("built_at", "TIMESTAMP WITH TIME ZONE", "本次生成时间"),
    ColumnContract("build_note", "VARCHAR", "构建说明，正常为空"),
)

CH_SHARE_FACT_MARKET_BREADTH_DAILY_SCHEMA = (
    ColumnContract("trade_date", "Date", "交易日"),
    ColumnContract("up_count", "UInt32", "当日上涨股票数量"),
    ColumnContract("down_count", "UInt32", "当日下跌股票数量"),
    ColumnContract("flat_count", "UInt32", "当日平盘股票数量"),
    ColumnContract("total_count", "UInt32", "当日参与统计的股票总数"),
    ColumnContract("red_rate", "Float64", "上涨股票数量占总数的百分比，保留两位小数"),
    ColumnContract("down_gt_10_count", "UInt32", "pct_chg 小于 -10% 的股票数量"),
    ColumnContract(
        "down_7_10_count",
        "UInt32",
        "pct_chg 大于等于 -10% 且小于 -7% 的股票数量",
    ),
    ColumnContract("down_5_7_count", "UInt32", "跌幅大于 5% 且小于等于 7% 的股票数量"),
    ColumnContract("down_3_5_count", "UInt32", "跌幅大于 3% 且小于等于 5% 的股票数量"),
    ColumnContract("down_0_3_count", "UInt32", "跌幅大于 0% 且小于等于 3% 的股票数量"),
    ColumnContract("up_0_3_count", "UInt32", "涨幅大于 0% 且小于等于 3% 的股票数量"),
    ColumnContract("up_3_5_count", "UInt32", "涨幅大于 3% 且小于等于 5% 的股票数量"),
    ColumnContract("up_5_7_count", "UInt32", "涨幅大于 5% 且小于等于 7% 的股票数量"),
    ColumnContract("up_7_10_count", "UInt32", "涨幅大于 7% 且小于等于 10% 的股票数量"),
    ColumnContract("up_gt_10_count", "UInt32", "涨幅大于 10% 的股票数量"),
    ColumnContract("updated_at", "DateTime", "ClickHouse serving 行更新时间"),
)


SILVER_CCTV_NEWS_SCHEMA = (
    ColumnContract("date", "DATE", "新闻联播播出日期"),
    ColumnContract("title", "VARCHAR", "段落标题"),
    ColumnContract("content", "VARCHAR", "段落正文"),
    ColumnContract("row_key_hash", "VARCHAR", "日期、标题和正文的 SHA-256"),
)

SILVER_MAJOR_NEWS_SCHEMA = (
    ColumnContract("src", "VARCHAR", "新闻通讯来源"),
    ColumnContract("pub_time", "TIMESTAMPTZ", "新闻通讯发布时间"),
    ColumnContract("title", "VARCHAR", "新闻通讯标题，可空"),
    ColumnContract("content", "VARCHAR", "新闻通讯正文，可空"),
    ColumnContract("url", "VARCHAR", "原文链接，可空"),
    ColumnContract("row_key_hash", "VARCHAR", "归一化来源、发布时间、标题、正文和链接的 SHA-256"),
)

SILVER_NEWS_SCHEMA = (
    ColumnContract("src", "VARCHAR", "新闻快讯来源"),
    ColumnContract("news_time", "TIMESTAMPTZ", "新闻快讯发布时间"),
    ColumnContract("title", "VARCHAR", "新闻快讯标题，可空"),
    ColumnContract("content", "VARCHAR", "新闻快讯正文，可空"),
    ColumnContract("channels", "VARCHAR", "来源分类，可空"),
    ColumnContract("score", "VARCHAR", "来源分值文本，可空"),
    ColumnContract("row_key_hash", "VARCHAR", "归一化来源、发布时间、标题、正文、分类和分值的 SHA-256"),
)

RAW_ANNS_D_SCHEMA = (
    ColumnContract("ann_date", "VARCHAR", "源公告日期YYYYMMDD；用于自然日分区校验"),
    ColumnContract("ts_code", "VARCHAR", "源上市公司或债券代码；允许NULL"),
    ColumnContract("name", "VARCHAR", "源名称；允许NULL"),
    ColumnContract("title", "VARCHAR", "源公告标题；保留原值和NULL"),
    ColumnContract("url", "VARCHAR", "源公告URL；允许NULL和空字符串"),
    ColumnContract("rec_time", "VARCHAR", "源发布时间文本；允许NULL，不转时区"),
)


from orchestrator.defs.run_contracts.stock_monthly import (
    StockMonthlySource,
    monthly_column_specs,
)


def _monthly_schema(source):
    descriptions = {"ts_code": "Tushare原始股票代码，不改写身份", "trade_date": "源月末日期YYYYMMDD；2020年2月仅20200228", "end_date": "源计算截至日期YYYYMMDD，历史允许NULL及晚于所属月", "freq": "源频率，固定month", "open": "未复权月开盘价", "high": "未复权月最高价", "low": "未复权月最低价", "close": "未复权月收盘价", "pre_close": "源上一周期收盘价，复权接口采用除权价", "vol": "月成交量，保留源单位", "amount": "月成交额，保留源单位", "change": "源月涨跌额", "pct_chg": "源月涨跌幅，保留接口计算口径"}
    for suffix, description in (("qfq", "前复权"), ("hfq", "后复权")):
        for field, label in (("open", "开盘价"), ("high", "最高价"), ("low", "最低价"), ("close", "收盘价")):
            descriptions[field+"_"+suffix] = description+"月"+label
    return tuple(ColumnContract(n, t, descriptions[n]) for n, t in monthly_column_specs(source))


RAW_STK_PERIOD_BAR_ADJ_MONTH_SCHEMA = _monthly_schema(StockMonthlySource.PRIMARY_ADJUSTED)


RAW_TUSHARE_MONEYFLOW_SCHEMA = (
    ColumnContract("ts_code", "VARCHAR", "源股票代码，不过滤市场或上市状态，与交易日组成唯一键"),
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("buy_sm_vol", "BIGINT", "小单买入量（手），允许NULL，保留源值"),
    ColumnContract("buy_sm_amount", "DECIMAL(20,4)", "小单买入金额（万元），允许NULL，保留源值"),
    ColumnContract("sell_sm_vol", "BIGINT", "小单卖出量（手），允许NULL，保留源值"),
    ColumnContract("sell_sm_amount", "DECIMAL(20,4)", "小单卖出金额（万元），允许NULL，保留源值"),
    ColumnContract("buy_md_vol", "BIGINT", "中单买入量（手），允许NULL，保留源值"),
    ColumnContract("buy_md_amount", "DECIMAL(20,4)", "中单买入金额（万元），允许NULL，保留源值"),
    ColumnContract("sell_md_vol", "BIGINT", "中单卖出量（手），允许NULL，保留源值"),
    ColumnContract("sell_md_amount", "DECIMAL(20,4)", "中单卖出金额（万元），允许NULL，保留源值"),
    ColumnContract("buy_lg_vol", "BIGINT", "大单买入量（手），允许NULL，保留源值"),
    ColumnContract("buy_lg_amount", "DECIMAL(20,4)", "大单买入金额（万元），允许NULL，保留源值"),
    ColumnContract("sell_lg_vol", "BIGINT", "大单卖出量（手），允许NULL，保留源值"),
    ColumnContract("sell_lg_amount", "DECIMAL(20,4)", "大单卖出金额（万元），允许NULL，保留源值"),
    ColumnContract("buy_elg_vol", "BIGINT", "特大单买入量（手），允许NULL，保留源值"),
    ColumnContract("buy_elg_amount", "DECIMAL(20,4)", "特大单买入金额（万元），允许NULL，保留源值"),
    ColumnContract("sell_elg_vol", "BIGINT", "特大单卖出量（手），允许NULL，保留源值"),
    ColumnContract("sell_elg_amount", "DECIMAL(20,4)", "特大单卖出金额（万元），允许NULL，保留源值"),
    ColumnContract("net_mf_vol", "BIGINT", "源净流入量（手），允许NULL和负值，不重算"),
    ColumnContract("net_mf_amount", "DECIMAL(20,4)", "源净流入额（万元），允许NULL和负值，不重算"),
)

SILVER_MONEYFLOW_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_MKT_DC_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "原始交易日YYYYMMDD，不得为空"),
    ColumnContract("close_sh", "DECIMAL(18,4)", "上证收盘指数（点），允许NULL"),
    ColumnContract("pct_change_sh", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("close_sz", "DECIMAL(18,4)", "深证收盘指数（点），允许NULL"),
    ColumnContract("pct_change_sz", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源净流入金额（元），允许NULL和负值，不重算"),
    ColumnContract("net_amount_rate", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("buy_elg_amount", "DECIMAL(24,4)", "源净流入金额（元），允许NULL和负值，不重算"),
    ColumnContract("buy_elg_amount_rate", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("buy_lg_amount", "DECIMAL(24,4)", "源净流入金额（元），允许NULL和负值，不重算"),
    ColumnContract("buy_lg_amount_rate", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("buy_md_amount", "DECIMAL(24,4)", "源净流入金额（元），允许NULL和负值，不重算"),
    ColumnContract("buy_md_amount_rate", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
    ColumnContract("buy_sm_amount", "DECIMAL(24,4)", "源净流入金额（元），允许NULL和负值，不重算"),
    ColumnContract("buy_sm_amount_rate", "DECIMAL(10,4)", "涨跌幅或净占比（%），允许NULL，保留源值"),
)

SILVER_MONEYFLOW_MKT_DC_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_MKT_DC_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_IND_THS_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("ts_code", "VARCHAR", "同花顺板块代码，不得为空，与交易日组成唯一键"),
    ColumnContract("industry", "VARCHAR", "源行业名称，允许NULL"),
    ColumnContract("lead_stock", "VARCHAR", "源领涨股票名称，允许NULL"),
    ColumnContract("close", "DECIMAL(18,4)", "行业收盘指数，允许NULL，保留源值"),
    ColumnContract("pct_change", "DECIMAL(10,4)", "行业指数涨跌幅（%），允许NULL"),
    ColumnContract("company_num", "INTEGER", "源公司数量，允许NULL，不舍入"),
    ColumnContract("pct_change_stock", "DECIMAL(10,4)", "领涨股涨跌幅（%），允许NULL"),
    ColumnContract("close_price", "DECIMAL(18,4)", "领涨股最新价，允许NULL"),
    ColumnContract("net_buy_amount", "DECIMAL(24,4)", "源流入资金（亿元），允许NULL和负值"),
    ColumnContract("net_sell_amount", "DECIMAL(24,4)", "源流出资金（亿元），允许NULL和负值"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源净额（亿元），允许NULL和负值，不重算"),
)

SILVER_MONEYFLOW_IND_THS_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_IND_THS_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_CNT_THS_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("ts_code", "VARCHAR", "同花顺概念代码，不得为空，与交易日组成唯一键"),
    ColumnContract("name", "VARCHAR", "源概念名称，允许NULL"),
    ColumnContract("lead_stock", "VARCHAR", "源领涨股票名称，允许NULL"),
    ColumnContract("close_price", "DECIMAL(18,4)", "领涨股最新价，允许NULL"),
    ColumnContract("pct_change", "DECIMAL(10,4)", "概念涨跌幅（%），允许NULL"),
    ColumnContract("industry_index", "DECIMAL(24,4)", "源概念指数，允许NULL，保留源值"),
    ColumnContract("company_num", "INTEGER", "源公司数量，允许NULL，不舍入"),
    ColumnContract("pct_change_stock", "DECIMAL(10,4)", "领涨股涨跌幅（%），允许NULL"),
    ColumnContract("net_buy_amount", "DECIMAL(24,4)", "源流入资金（亿元），允许NULL和负值"),
    ColumnContract("net_sell_amount", "DECIMAL(24,4)", "源流出资金（亿元），允许NULL和负值"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源净额（亿元），允许NULL和负值，不重算"),
)

SILVER_MONEYFLOW_CNT_THS_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_CNT_THS_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_THS_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("ts_code", "VARCHAR", "源股票代码，不得为空，与交易日组成唯一键；正式数据只保留目标日上市期间沪深A股，含源返回的合法全日停牌股票"),
    ColumnContract("name", "VARCHAR", "源股票名称，允许NULL，不作为唯一键"),
    ColumnContract("pct_change", "DECIMAL(10,4)", "涨跌幅（%），允许NULL，保留源值"),
    ColumnContract("latest", "DECIMAL(18,4)", "源最新价（元），允许NULL，保留字段名和源值"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源资金净流入（万元），允许NULL和负值，不重算"),
    ColumnContract("net_d5_amount", "DECIMAL(24,4)", "源5日主力净额（万元），允许NULL和负值，不用日净额重算"),
    ColumnContract("buy_lg_amount", "DECIMAL(24,4)", "源今日大单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_lg_amount_rate", "DECIMAL(10,4)", "大单净流入占比（%），允许NULL"),
    ColumnContract("buy_md_amount", "DECIMAL(24,4)", "源今日中单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_md_amount_rate", "DECIMAL(10,4)", "中单净流入占比（%），允许NULL"),
    ColumnContract("buy_sm_amount", "DECIMAL(24,4)", "源今日小单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_sm_amount_rate", "DECIMAL(10,4)", "小单净流入占比（%），允许NULL"),
)

SILVER_MONEYFLOW_THS_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_THS_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_DC_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("ts_code", "VARCHAR", "源股票代码，不得为空，与交易日组成唯一键，不裁剪证券范围"),
    ColumnContract("name", "VARCHAR", "源股票名称，允许NULL，不作为唯一键"),
    ColumnContract("pct_change", "DECIMAL(10,4)", "涨跌幅（%），允许NULL，保留源值"),
    ColumnContract("close", "DECIMAL(18,4)", "最新价（元），允许NULL，保留源值"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源今日主力净流入额（万元），允许NULL和负值，不重算"),
    ColumnContract("net_amount_rate", "DECIMAL(10,4)", "主力净流入净占比（%），允许NULL"),
    ColumnContract("buy_elg_amount", "DECIMAL(24,4)", "源超大单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_elg_amount_rate", "DECIMAL(10,4)", "超大单净流入占比（%），允许NULL"),
    ColumnContract("buy_lg_amount", "DECIMAL(24,4)", "源大单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_lg_amount_rate", "DECIMAL(10,4)", "大单净流入占比（%），允许NULL"),
    ColumnContract("buy_md_amount", "DECIMAL(24,4)", "源中单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_md_amount_rate", "DECIMAL(10,4)", "中单净流入占比（%），允许NULL"),
    ColumnContract("buy_sm_amount", "DECIMAL(24,4)", "源小单净流入额（万元），允许NULL和负值"),
    ColumnContract("buy_sm_amount_rate", "DECIMAL(10,4)", "小单净流入占比（%），允许NULL"),
)

SILVER_MONEYFLOW_DC_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_DC_SCHEMA
)


RAW_TUSHARE_MONEYFLOW_IND_DC_SCHEMA = (
    ColumnContract("trade_date", "VARCHAR", "源交易日YYYYMMDD，不得为空"),
    ColumnContract("content_type", "VARCHAR", "行业/概念/地域，与交易日和name组成唯一键"),
    ColumnContract("ts_code", "VARCHAR", "源DC板块代码，允许NULL，不作为唯一键"),
    ColumnContract("name", "VARCHAR", "源板块名称，不得为空，与交易日和分类组成唯一键"),
    ColumnContract("pct_change", "DECIMAL(10,4)", "板块涨跌幅（%），允许NULL"),
    ColumnContract("close", "DECIMAL(18,4)", "源板块指数，允许NULL"),
    ColumnContract("net_amount", "DECIMAL(24,4)", "源主力净额（元），允许NULL和负值，不重算"),
    ColumnContract("net_amount_rate", "DECIMAL(10,4)", "主力净额占比（%），允许NULL"),
    ColumnContract("buy_elg_amount", "DECIMAL(24,4)", "源超大单净额（元），允许NULL和负值"),
    ColumnContract("buy_elg_amount_rate", "DECIMAL(10,4)", "超大单净占比（%），允许NULL"),
    ColumnContract("buy_lg_amount", "DECIMAL(24,4)", "源大单净额（元），允许NULL和负值"),
    ColumnContract("buy_lg_amount_rate", "DECIMAL(10,4)", "大单净占比（%），允许NULL"),
    ColumnContract("buy_md_amount", "DECIMAL(24,4)", "源中单净额（元），允许NULL和负值"),
    ColumnContract("buy_md_amount_rate", "DECIMAL(10,4)", "中单净占比（%），允许NULL"),
    ColumnContract("buy_sm_amount", "DECIMAL(24,4)", "源小单净额（元），允许NULL和负值"),
    ColumnContract("buy_sm_amount_rate", "DECIMAL(10,4)", "小单净占比（%），允许NULL"),
    ColumnContract("buy_sm_amount_stock", "VARCHAR", "源主力净流入最大股，允许NULL"),
    ColumnContract("rank", "INTEGER", "源排序，允许NULL，不舍入，不用作唯一键"),
)

SILVER_STOCK_WEEKLY_SCHEMA = RAW_STK_PERIOD_BAR_ADJ_WEEK_SCHEMA
SILVER_STOCK_MONTHLY_SCHEMA = RAW_STK_PERIOD_BAR_ADJ_MONTH_SCHEMA

SILVER_MONEYFLOW_IND_DC_SCHEMA = tuple(
    ColumnContract(column.name, "DATE", "标准化交易日，不得为空")
    if column.name == "trade_date" else column
    for column in RAW_TUSHARE_MONEYFLOW_IND_DC_SCHEMA
)

RAW_TUSHARE_THS_DAILY_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_daily.THS_DAILY_CONTRACT.fields, ths_daily.RAW_TYPES, strict=True)
)
SILVER_THS_DAILY_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_daily.THS_DAILY_CONTRACT.fields, ths_daily.SILVER_TYPES, strict=True)
)
RAW_TUSHARE_LIMIT_LIST_THS_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(limit_list_ths.LIMIT_LIST_THS_CONTRACT.fields, limit_list_ths.RAW_TYPES, strict=True)
)
SILVER_LIMIT_LIST_THS_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(limit_list_ths.LIMIT_LIST_THS_CONTRACT.fields, limit_list_ths.SILVER_TYPES, strict=True)
)
RAW_TUSHARE_THS_INDEX_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_index.THS_INDEX_CONTRACT.fields, ths_index.RAW_TYPES, strict=True)
)
SILVER_THS_INDEX_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_index.THS_INDEX_CONTRACT.fields, ths_index.SILVER_TYPES, strict=True)
)
RAW_TUSHARE_THS_MEMBER_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_member.THS_MEMBER_CONTRACT.fields, ths_member.RAW_TYPES, strict=True)
)
SILVER_THS_MEMBER_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(ths_member.THS_MEMBER_CONTRACT.fields, ths_member.SILVER_TYPES, strict=True)
)


RAW_TUSHARE_LIMIT_LIST_D_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(LIMIT_LIST_D_CONTRACT.fields, LIMIT_LIST_D_RAW_TYPES, strict=True)
)
SILVER_LIMIT_LIST_D_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(LIMIT_LIST_D_CONTRACT.fields, LIMIT_LIST_D_SILVER_TYPES, strict=True)
)

RAW_TUSHARE_STK_LIMIT_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(STK_LIMIT_CONTRACT.fields, STK_LIMIT_RAW_TYPES, strict=True)
)
SILVER_STK_LIMIT_SCHEMA = tuple(
    ColumnContract(field.name, kind, field.description)
    for field, kind in zip(STK_LIMIT_CONTRACT.fields, STK_LIMIT_SILVER_TYPES, strict=True)
)
