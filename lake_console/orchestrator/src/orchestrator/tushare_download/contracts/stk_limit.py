"""Tushare daily stock limit prices."""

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

STK_LIMIT_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=183"
PAGE_SIZE = 5800
STK_LIMIT_CONTRACT = SourceDatasetContract(
    contract_name="stk_limit",
    dataset_id="stk_limit",
    source_api_name="stk_limit",
    version="1",
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="证券代码", nullable=False
        ),
        SourceField("pre_close", SourceKind.NUMBER, description="源昨收价"),
        SourceField("up_limit", SourceKind.NUMBER, description="涨停价"),
        SourceField("down_limit", SourceKind.NUMBER, description="跌停价"),
        SourceField("exchange", SourceKind.STRING, description="源交易所"),
        SourceField("asset_type", SourceKind.STRING, description="源证券类型"),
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
    source_evidence=(STK_LIMIT_SOURCE_DOC,),
)
