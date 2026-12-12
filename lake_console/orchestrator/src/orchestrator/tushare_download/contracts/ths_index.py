"""Current board list, all markets in a single Tushare snapshot."""

from orchestrator.tushare_download.download_models import DownloadMode
from orchestrator.tushare_download.source_contract import (
    ModeRule,
    PaginationRule,
    SourceDatasetContract,
    SourceField,
    SourceKind,
)

THS_INDEX_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=259"
THS_INDEX_CONTRACT = SourceDatasetContract(
    contract_name="ths_index",
    dataset_id="ths_index",
    source_api_name="ths_index",
    version="1",
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="板块代码", nullable=False
        ),
        SourceField("name", SourceKind.STRING, description="板块名称"),
        SourceField("count", SourceKind.INTEGER, description="成分个数"),
        SourceField("exchange", SourceKind.STRING, description="市场"),
        SourceField("list_date", SourceKind.STRING, "YYYYMMDD", "上市日期"),
        SourceField("type", SourceKind.STRING, description="板块类型"),
    ),
    parameters=(),
    modes=(ModeRule(DownloadMode.SNAPSHOT),),
    pagination=PaginationRule(strategy=1, truncation_limit=5000),
    source_evidence=(THS_INDEX_SOURCE_DOC,),
)
