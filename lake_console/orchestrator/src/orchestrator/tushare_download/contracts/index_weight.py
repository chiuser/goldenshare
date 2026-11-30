"""Tushare index constituents and weights, verified with a twelve-month range."""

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

INDEX_WEIGHT_SOURCE_DOC = "docs/sources/tushare/指数专题/0096_指数成分和权重.md"
INDEX_WEIGHT_PAGE_SIZE = 7000

INDEX_WEIGHT_CONTRACT = SourceDatasetContract(
    contract_name="index_weight",
    dataset_id="index_weight",
    version="1",
    source_api_name="index_weight",
    fields=(
        SourceField(
            "index_code", SourceKind.STRING, description="指数代码", nullable=False
        ),
        SourceField(
            "con_code", SourceKind.STRING, description="成分代码", nullable=False
        ),
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "源批次日期", nullable=False
        ),
        SourceField("weight", SourceKind.NUMBER, description="权重，保留源值"),
    ),
    parameters=(
        ParameterRule("index_code", SourceKind.STRING, required=True),
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
    ),
    modes=(
        ModeRule(
            DownloadMode.BY_OBJECT_RANGE,
            object_param="index_code",
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=INDEX_WEIGHT_PAGE_SIZE,
        offset_start=0,
        offset_step=INDEX_WEIGHT_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(
        "https://tushare.pro/document/2?doc_id=96",
        "2026-11-30：上证综指 12 个月 26,824 行，7,000 行分页与独立分段取数一致。",
    ),
    local_evidence_paths=(
        INDEX_WEIGHT_SOURCE_DOC,
        "lake_console/docs/design/dagster-index-weight-raw-low-level-design-v1.md",
    ),
)
