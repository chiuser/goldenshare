"""Tushare ETF share and size, verified for market-wide dates and date ranges."""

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

ETF_SHARE_SIZE_DATASET = "etf_share_size"
ETF_SHARE_SIZE_SOURCE_DOC = "docs/sources/tushare/ETF专题/0408_ETF份额规模.md"
ETF_SHARE_SIZE_PAGE_SIZE = 5000

ETF_SHARE_SIZE_CONTRACT = SourceDatasetContract(
    contract_name=ETF_SHARE_SIZE_DATASET,
    dataset_id=ETF_SHARE_SIZE_DATASET,
    version="1",
    source_api_name=ETF_SHARE_SIZE_DATASET,
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日期", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="ETF代码", nullable=False
        ),
        SourceField("etf_name", SourceKind.STRING, description="ETF名称"),
        SourceField("total_share", SourceKind.NUMBER, description="总份额（万份）"),
        SourceField("total_size", SourceKind.NUMBER, description="总规模（万元）"),
        SourceField("nav", SourceKind.NUMBER, description="单位净值（元/份）"),
        SourceField("close", SourceKind.NUMBER, description="收盘价（元）"),
        SourceField("exchange", SourceKind.STRING, description="源交易所标签"),
    ),
    parameters=tuple(
        ParameterRule(name, SourceKind.STRING)
        for name in ("trade_date", "start_date", "end_date")
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_RANGE,
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=ETF_SHARE_SIZE_PAGE_SIZE,
        offset_start=0,
        offset_step=ETF_SHARE_SIZE_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(
        "https://tushare.pro/document/2?doc_id=408",
        "2026-11-23 至 27：全市场八列共 8,715 行，分页与五个单日回包一致。",
    ),
    local_evidence_paths=(
        ETF_SHARE_SIZE_SOURCE_DOC,
        "lake_console/docs/design/dagster-etf-share-size-raw-onboarding-plan-v1.md",
    ),
)
