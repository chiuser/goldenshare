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

DAILY_INFO_PAGE_SIZE = 4000
DAILY_INFO_CONTRACT = SourceDatasetContract(
    contract_name="daily_info",
    dataset_id="daily_info",
    version="1",
    source_api_name="daily_info",
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日期", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="市场分类代码", nullable=False
        ),
        SourceField("ts_name", SourceKind.STRING, description="市场分类名称"),
        SourceField("com_count", SourceKind.INTEGER, description="挂牌数"),
        SourceField("total_share", SourceKind.NUMBER, description="总股本，亿股"),
        SourceField("float_share", SourceKind.NUMBER, description="流通股本，亿股"),
        SourceField("total_mv", SourceKind.NUMBER, description="总市值，亿元"),
        SourceField("float_mv", SourceKind.NUMBER, description="流通市值，亿元"),
        SourceField("amount", SourceKind.NUMBER, description="成交额，亿元"),
        SourceField("vol", SourceKind.NUMBER, description="成交量，亿股"),
        SourceField("trans_count", SourceKind.INTEGER, description="成交笔数，万笔"),
        SourceField("pe", SourceKind.NUMBER, description="市盈率"),
        SourceField("tr", SourceKind.NUMBER, description="换手率，%"),
        SourceField(
            "exchange", SourceKind.STRING, description="交易所", nullable=False
        ),
    ),
    parameters=(
        ParameterRule("trade_date", SourceKind.STRING),
        ParameterRule("ts_code", SourceKind.STRING),
        ParameterRule("exchange", SourceKind.STRING),
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_OBJECT_POINT,
            object_param="ts_code",
            point_param="trade_date",
            allowed_filters=("exchange",),
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=DAILY_INFO_PAGE_SIZE,
        offset_start=0,
        offset_step=DAILY_INFO_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
        short_page_ends=True,
        empty_page_ends=True,
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
)

DAILY_INFO_HISTORY_CONTRACT = replace(
    DAILY_INFO_CONTRACT,
    contract_name="daily_info_history",
    parameters=(
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
        ParameterRule(
            "limit", SourceKind.INTEGER, has_default=True, default=DAILY_INFO_PAGE_SIZE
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
    pagination=PaginationRule(strategy=1, truncation_limit=DAILY_INFO_PAGE_SIZE),
)
