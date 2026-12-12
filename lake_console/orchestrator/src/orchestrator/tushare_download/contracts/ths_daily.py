"""All-market THS board quotes for a single trade date."""

from orchestrator.tushare_download.download_models import DownloadMode
from orchestrator.tushare_download.source_contract import (
    ModeRule,
    PaginationRule,
    ParameterRule,
    SourceDatasetContract,
    SourceField,
    SourceKind,
    TimeRule,
)

THS_DAILY_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=260"
PAGE_SIZE = 3000

THS_DAILY_CONTRACT = SourceDatasetContract(
    contract_name="ths_daily",
    dataset_id="ths_daily",
    source_api_name="ths_daily",
    version="1",
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="板块代码", nullable=False
        ),
        SourceField(
            "trade_date",
            SourceKind.STRING,
            "YYYYMMDD",
            description="交易日",
            nullable=False,
        ),
        SourceField("open", SourceKind.NUMBER, description="开盘点位"),
        SourceField("high", SourceKind.NUMBER, description="最高点位"),
        SourceField("low", SourceKind.NUMBER, description="最低点位"),
        SourceField("close", SourceKind.NUMBER, description="收盘点位"),
        SourceField("pre_close", SourceKind.NUMBER, description="昨日收盘点位"),
        SourceField("avg_price", SourceKind.NUMBER, description="平均价"),
        SourceField("change", SourceKind.NUMBER, description="涨跌点位"),
        SourceField("pct_change", SourceKind.NUMBER, description="涨跌幅（%）"),
        SourceField("vol", SourceKind.NUMBER, description="成交量（手）"),
        SourceField("turnover_rate", SourceKind.NUMBER, description="换手率（%）"),
        SourceField("total_mv", SourceKind.NUMBER, description="总市值（元）"),
        SourceField("float_mv", SourceKind.NUMBER, description="流通市值（元）"),
        SourceField("pe_ttm", SourceKind.NUMBER, description="滚动市盈率"),
        SourceField("pb_mrq", SourceKind.NUMBER, description="市净率"),
    ),
    parameters=(ParameterRule("trade_date", SourceKind.STRING),),
    modes=(ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=PAGE_SIZE,
        offset_start=0,
        offset_step=PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(THS_DAILY_SOURCE_DOC,),
)
