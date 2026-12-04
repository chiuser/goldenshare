"""Verified request contract for Tushare long-form news."""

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

MAJOR_NEWS_DATASET = "major_news"
MAJOR_NEWS_FIELDS = ("src", "pub_time", "title", "content", "url")
MAJOR_NEWS_SOURCE_DOC = "docs/sources/tushare/大模型语料/0195_新闻通讯.md"
MAJOR_NEWS_PAGE_SIZE = 400
MAJOR_NEWS_SOURCES = (
    "新华网",
    "凤凰财经",
    "同花顺",
    "新浪财经",
    "华尔街见闻",
    "中证网",
    "财新网",
    "第一财经",
    "财联社",
)
MAJOR_NEWS_CONTRACT = SourceDatasetContract(
    contract_name=MAJOR_NEWS_DATASET,
    dataset_id=MAJOR_NEWS_DATASET,
    version="1",
    source_api_name=MAJOR_NEWS_DATASET,
    fields=tuple(SourceField(field, SourceKind.STRING) for field in MAJOR_NEWS_FIELDS),
    parameters=(
        ParameterRule("src", SourceKind.STRING, choices=MAJOR_NEWS_SOURCES),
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
        strategy=3,
        effective_limit=MAJOR_NEWS_PAGE_SIZE,
        offset_start=0,
        offset_step=MAJOR_NEWS_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
        split_time_rule_key="timestamp",
    ),
    time_rules=(
        TimeRule(
            "timestamp",
            "1",
            "YYYY-MM-DD HH:MM:SS",
            "YYYY-MM-DD HH:MM:SS",
            "pub_time",
            timezone="Asia/Shanghai",
        ),
    ),
    source_evidence=("https://tushare.pro/document/2?doc_id=195",),
    local_evidence_paths=(MAJOR_NEWS_SOURCE_DOC,),
)
