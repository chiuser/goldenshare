"""Tushare margin, verified through the native HTTP downloader on 2026-11-27."""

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

MARGIN_CONTRACT = SourceDatasetContract(
    contract_name="margin",
    dataset_id="margin",
    version="1",
    source_api_name="margin",
    fields=(
        SourceField(
            "trade_date",
            SourceKind.STRING,
            format="YYYYMMDD",
            nullable=False,
            description="交易日期，保留源格式 YYYYMMDD",
        ),
        SourceField(
            "exchange_id",
            SourceKind.STRING,
            nullable=False,
            description="交易所代码（SSE、SZSE、BSE）",
        ),
        SourceField("rzye", SourceKind.NUMBER, description="融资余额，元"),
        SourceField("rzmre", SourceKind.NUMBER, description="融资买入额，元"),
        SourceField("rzche", SourceKind.NUMBER, description="融资偿还额，元"),
        SourceField("rqye", SourceKind.NUMBER, description="融券余额，元"),
        SourceField("rqmcl", SourceKind.NUMBER, description="融券卖出量"),
        SourceField("rzrqye", SourceKind.NUMBER, description="融资融券余额，元"),
        SourceField("rqyl", SourceKind.NUMBER, description="融券余量"),
    ),
    parameters=(
        ParameterRule("trade_date", SourceKind.STRING),
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_RANGE,
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(strategy=1, truncation_limit=4000),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
)
