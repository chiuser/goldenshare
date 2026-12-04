"""Verified request contract for Tushare news flash."""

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

NEWS_DATASET = "news"
NEWS_FIELDS = ("datetime", "title", "content", "channels", "score")
NEWS_SOURCE_DOC = "docs/sources/tushare/大模型语料/0143_新闻快讯.md"
NEWS_PAGE_SIZE = 1500
NEWS_SOURCES = (
    "sina",
    "wallstreetcn",
    "10jqka",
    "eastmoney",
    "yuncaijing",
    "fenghuang",
    "jinrongjie",
    "cls",
    "yicai",
)
NEWS_CONTRACT = SourceDatasetContract(
    contract_name=NEWS_DATASET,
    dataset_id=NEWS_DATASET,
    version="1",
    source_api_name=NEWS_DATASET,
    fields=tuple(SourceField(field, SourceKind.STRING) for field in NEWS_FIELDS),
    parameters=(
        ParameterRule("src", SourceKind.STRING, choices=NEWS_SOURCES),
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
    ),
    modes=(
        ModeRule(
            DownloadMode.BY_OBJECT_RANGE,
            object_param="src",
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=NEWS_PAGE_SIZE,
        offset_start=0,
        offset_step=NEWS_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(
        TimeRule(
            "timestamp",
            "1",
            "YYYY-MM-DD HH:MM:SS",
            "YYYY-MM-DD HH:MM:SS",
            "datetime",
            timezone="Asia/Shanghai",
        ),
    ),
    source_evidence=("https://tushare.pro/document/2?doc_id=143",),
    local_evidence_paths=(NEWS_SOURCE_DOC,),
)
