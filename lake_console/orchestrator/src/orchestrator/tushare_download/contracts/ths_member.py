"""Trade-date scoped board membership and individual board verification."""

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

THS_MEMBER_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=261"
PAGE_SIZE = 6000
THS_MEMBER_CONTRACT = SourceDatasetContract(
    contract_name="ths_member",
    dataset_id="ths_member",
    source_api_name="ths_member",
    version="2",
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="板块代码", nullable=False
        ),
        SourceField(
            "con_code", SourceKind.STRING, description="成分证券代码", nullable=False
        ),
        SourceField("con_name", SourceKind.STRING, description="成分名称"),
        SourceField("weight", SourceKind.NUMBER, description="权重"),
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日", nullable=False
        ),
    ),
    parameters=(
        ParameterRule("ts_code", SourceKind.STRING),
        ParameterRule("trade_date", SourceKind.STRING),
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_OBJECT_POINT,
            object_param="ts_code",
            point_param="trade_date",
        ),
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=PAGE_SIZE,
        offset_start=0,
        offset_step=PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    source_evidence=(THS_MEMBER_SOURCE_DOC,),
)
