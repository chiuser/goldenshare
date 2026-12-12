"""All-market board membership and individual board verification."""

from orchestrator.tushare_download.download_models import DownloadMode
from orchestrator.tushare_download.source_contract import (
    ModeRule,
    PaginationRule,
    ParameterRule,
    SourceDatasetContract,
    SourceField,
    SourceKind,
)

THS_MEMBER_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=261"
PAGE_SIZE = 6000
THS_MEMBER_CONTRACT = SourceDatasetContract(
    contract_name="ths_member",
    dataset_id="ths_member",
    source_api_name="ths_member",
    version="1",
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="板块代码", nullable=False
        ),
        SourceField(
            "con_code", SourceKind.STRING, description="成分证券代码", nullable=False
        ),
        SourceField("con_name", SourceKind.STRING, description="成分名称"),
        SourceField("weight", SourceKind.NUMBER, description="权重"),
        SourceField("in_date", SourceKind.STRING, "YYYYMMDD", "纳入日"),
        SourceField("out_date", SourceKind.STRING, "YYYYMMDD", "剔除日"),
        SourceField("is_new", SourceKind.STRING, description="是否最新"),
    ),
    parameters=(ParameterRule("ts_code", SourceKind.STRING),),
    modes=(
        ModeRule(DownloadMode.SNAPSHOT),
        ModeRule(DownloadMode.BY_OBJECT, object_param="ts_code"),
    ),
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
