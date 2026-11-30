"""Tushare large-index daily indicators, verified in date and code-range modes."""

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

INDEX_DAILY_BASIC_SOURCE_DOC = "docs/sources/tushare/指数专题/0128_大盘指数每日指标.md"
INDEX_DAILY_BASIC_PAGE_SIZE = 3000

INDEX_DAILY_BASIC_CONTRACT = SourceDatasetContract(
    contract_name="index_daily_basic",
    dataset_id="index_daily_basic",
    version="1",
    source_api_name="index_dailybasic",
    fields=(
        SourceField(
            "ts_code", SourceKind.STRING, description="指数代码", nullable=False
        ),
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日期", nullable=False
        ),
        *(
            SourceField(name, SourceKind.NUMBER, description=description)
            for name, description in (
                ("total_mv", "总市值（元）"),
                ("float_mv", "流通市值（元）"),
                ("total_share", "总股本（股）"),
                ("float_share", "流通股本（股）"),
                ("free_share", "自由流通股本（股）"),
                ("turnover_rate", "换手率"),
                ("turnover_rate_f", "自由流通股本口径换手率"),
                ("pe", "市盈率"),
                ("pe_ttm", "滚动市盈率"),
                ("pb", "市净率"),
            )
        ),
    ),
    parameters=tuple(
        ParameterRule(name, SourceKind.STRING)
        for name in (
            "trade_date",
            "ts_code",
            "start_date",
            "end_date",
        )
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_OBJECT_RANGE,
            object_param="ts_code",
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=INDEX_DAILY_BASIC_PAGE_SIZE,
        offset_start=0,
        offset_step=INDEX_DAILY_BASIC_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(
        "https://tushare.pro/document/2?doc_id=128",
        "2026-11-30：15 个代码按 2020 年区间取得 3,512 行，核对 SSE 开市日及两天单日结果。",
    ),
    local_evidence_paths=(
        INDEX_DAILY_BASIC_SOURCE_DOC,
        "lake_console/docs/design/dagster-index-daily-basic-raw-low-level-design-v1.md",
    ),
)
