"""Tushare's nine-field 前十大流通股东 source contract."""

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

TOP10_FLOAT_HOLDERS_DATASET = "top10_floatholders"
TOP10_FLOAT_HOLDERS_SOURCE_DOC = (
    "docs/sources/tushare/股票数据/参考数据/0062_前十大流通股东.md"
)

TOP10_FLOAT_HOLDERS_CONTRACT = SourceDatasetContract(
    contract_name=TOP10_FLOAT_HOLDERS_DATASET,
    dataset_id=TOP10_FLOAT_HOLDERS_DATASET,
    version="1",
    source_api_name=TOP10_FLOAT_HOLDERS_DATASET,
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="源证券代码", nullable=False
        ),
        SourceField("ann_date", SourceKind.STRING, "YYYYMMDD", "公告日期"),
        SourceField(
            "end_date", SourceKind.STRING, "YYYYMMDD", "期末报告日期", nullable=False
        ),
        SourceField("holder_name", SourceKind.STRING, description="股东名称"),
        SourceField("hold_amount", SourceKind.NUMBER, description="持股数量（股）"),
        SourceField("hold_ratio", SourceKind.NUMBER, description="占总股本比例（%）"),
        SourceField(
            "hold_float_ratio", SourceKind.NUMBER, description="占流通股本比例（%）"
        ),
        SourceField("hold_change", SourceKind.NUMBER, description="源站持股变动值"),
        SourceField("holder_type", SourceKind.STRING, description="源站股东类型"),
    ),
    parameters=(
        ParameterRule("ts_code", SourceKind.STRING, required=True),
        *(
            ParameterRule(name, SourceKind.STRING)
            for name in ("period", "start_date", "end_date")
        ),
    ),
    modes=(
        ModeRule(DownloadMode.BY_OBJECT, object_param="ts_code"),
        ModeRule(
            DownloadMode.BY_OBJECT_POINT, object_param="ts_code", point_param="period"
        ),
        ModeRule(
            DownloadMode.BY_OBJECT_RANGE,
            object_param="ts_code",
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=1000,
        offset_start=0,
        offset_step=1000,
        limit_param="limit",
        offset_param="offset",
        short_page_ends=True,
        empty_page_ends=True,
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "end_date"),),
    source_evidence=(
        "https://tushare.pro/document/2?doc_id=62",
        "2026-11-29：单股历史、单期、双期区间及期中返回、重复和分页实测见接入方案。",
    ),
    local_evidence_paths=(
        TOP10_FLOAT_HOLDERS_SOURCE_DOC,
        "lake_console/docs/design/dagster-top10-floatholders-onboarding-plan-and-low-level-design-v1.md",
    ),
)
