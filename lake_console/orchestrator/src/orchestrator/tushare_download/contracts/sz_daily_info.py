"""Point and closed-range contracts for Tushare market trading statistics."""

from dataclasses import replace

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

SZ_DAILY_INFO_PAGE_SIZE = 2000
SZ_DAILY_INFO_CONTRACT = SourceDatasetContract(
    contract_name="sz_daily_info",
    dataset_id="sz_daily_info",
    version="1",
    source_api_name="sz_daily_info",
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日期", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="市场分类代码", nullable=False
        ),
        SourceField("count", SourceKind.INTEGER, description="证券个数"),
        SourceField("amount", SourceKind.NUMBER, description="成交金额，元"),
        SourceField("vol", SourceKind.INTEGER, description="成交量"),
        SourceField("total_share", SourceKind.NUMBER, description="总股本"),
        SourceField("total_mv", SourceKind.NUMBER, description="总市值，元"),
        SourceField("float_share", SourceKind.NUMBER, description="流通股本"),
        SourceField("float_mv", SourceKind.NUMBER, description="流通市值，元"),
    ),
    parameters=(ParameterRule("trade_date", SourceKind.STRING),),
    modes=(ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=SZ_DAILY_INFO_PAGE_SIZE,
        offset_start=0,
        offset_step=SZ_DAILY_INFO_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
        short_page_ends=True,
        empty_page_ends=True,
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
)

SZ_DAILY_INFO_HISTORY_CONTRACT = replace(
    SZ_DAILY_INFO_CONTRACT,
    contract_name="sz_daily_info_history",
    parameters=(
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
        ParameterRule(
            "limit",
            SourceKind.INTEGER,
            has_default=True,
            default=SZ_DAILY_INFO_PAGE_SIZE,
        ),
        ParameterRule("offset", SourceKind.INTEGER, has_default=True, default=0),
    ),
    modes=(
        ModeRule(
            DownloadMode.BY_RANGE,
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(strategy=1, truncation_limit=SZ_DAILY_INFO_PAGE_SIZE),
)
