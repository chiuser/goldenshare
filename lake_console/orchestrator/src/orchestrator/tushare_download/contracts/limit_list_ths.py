"""THS daily stock limit lists, one download unit per source category."""

from orchestrator.tushare_download.download_models import DownloadMode
from orchestrator.tushare_download.source_contract import (
    EnumRule,
    ModeRule,
    PaginationRule,
    ParameterRule,
    SourceDatasetContract,
    SourceField,
    SourceKind,
    TimeRule,
)

LIMIT_LIST_THS_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=355"
PAGE_SIZE = 4000
# The source spells the second category with 扳. 板 returns a silent empty list.
CATEGORIES = ("涨停池", "连扳池", "冲刺涨停", "炸板池", "跌停池")

LIMIT_LIST_THS_CONTRACT = SourceDatasetContract(
    contract_name="limit_list_ths",
    dataset_id="limit_list_ths",
    source_api_name="limit_list_ths",
    version="1",
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="证券代码", nullable=False
        ),
        SourceField("name", SourceKind.STRING, description="证券名称"),
        SourceField("price", SourceKind.NUMBER, description="价格（元）"),
        SourceField("pct_chg", SourceKind.NUMBER, description="涨跌幅（%）"),
        SourceField("open_num", SourceKind.INTEGER, description="打开次数"),
        SourceField("lu_desc", SourceKind.STRING, description="涨停原因"),
        SourceField(
            "limit_type", SourceKind.STRING, description="榜单类别", nullable=False
        ),
        SourceField("tag", SourceKind.STRING, description="涨停标签"),
        SourceField("status", SourceKind.STRING, description="涨停状态"),
        SourceField(
            "first_lu_time", SourceKind.STRING, "YYYY-MM-DD HH:MM:SS", "首次涨停时间"
        ),
        SourceField(
            "last_lu_time", SourceKind.STRING, "YYYY-MM-DD HH:MM:SS", "最后涨停时间"
        ),
        SourceField(
            "first_ld_time", SourceKind.STRING, "YYYY-MM-DD HH:MM:SS", "首次跌停时间"
        ),
        SourceField(
            "last_ld_time", SourceKind.STRING, "YYYY-MM-DD HH:MM:SS", "最后跌停时间"
        ),
        SourceField("limit_order", SourceKind.NUMBER, description="封单量"),
        SourceField("limit_amount", SourceKind.NUMBER, description="封单金额"),
        SourceField("turnover_rate", SourceKind.NUMBER, description="换手率（%）"),
        SourceField("free_float", SourceKind.NUMBER, description="实际流通"),
        SourceField("lu_limit_order", SourceKind.NUMBER, description="最大封单"),
        SourceField(
            "limit_up_suc_rate", SourceKind.NUMBER, description="近一年涨停封板率"
        ),
        SourceField("turnover", SourceKind.NUMBER, description="成交额"),
        SourceField("rise_rate", SourceKind.NUMBER, description="涨速"),
        SourceField("sum_float", SourceKind.NUMBER, description="总市值"),
        SourceField("market_type", SourceKind.STRING, description="市场类型"),
    ),
    parameters=(
        ParameterRule("trade_date", SourceKind.STRING, required=True),
        ParameterRule(
            "limit_type", SourceKind.STRING, required=True, choices=CATEGORIES
        ),
    ),
    modes=(
        ModeRule(
            DownloadMode.BY_POINT,
            point_param="trade_date",
            enum_dimensions=(EnumRule("limit_type", CATEGORIES),),
            unit_enum_dimensions=("limit_type",),
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=PAGE_SIZE,
        offset_start=0,
        offset_step=PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(LIMIT_LIST_THS_SOURCE_DOC,),
)
