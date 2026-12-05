"""Verified source contract for one CCTV transcript broadcast date."""

from ..download_models import DownloadMode
from ..source_contract import (
    ModeRule,
    PaginationRule,
    ParameterRule,
    SourceDatasetContract,
    SourceField,
    SourceKind,
    TimeRule,
)

CCTV_NEWS_DATASET = "cctv_news"
CCTV_NEWS_FIELDS = ("date", "title", "content")
CCTV_NEWS_SOURCE_DOC = "docs/sources/tushare/大模型语料/0154_新闻联播.md"
CCTV_NEWS_PAGE_SIZE = 100

CCTV_NEWS_CONTRACT = SourceDatasetContract(
    contract_name=CCTV_NEWS_DATASET,
    dataset_id=CCTV_NEWS_DATASET,
    version="1",
    source_api_name=CCTV_NEWS_DATASET,
    fields=tuple(SourceField(field, SourceKind.STRING) for field in CCTV_NEWS_FIELDS),
    parameters=(ParameterRule("date", SourceKind.STRING),),
    modes=(ModeRule(DownloadMode.BY_POINT, point_param="date"),),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=CCTV_NEWS_PAGE_SIZE,
        offset_start=0,
        offset_step=CCTV_NEWS_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "date"),),
    source_evidence=("https://tushare.pro/document/2?doc_id=154",),
    local_evidence_paths=(CCTV_NEWS_SOURCE_DOC,),
)
