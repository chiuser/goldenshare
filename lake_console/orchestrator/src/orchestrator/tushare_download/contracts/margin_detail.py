"""Margin detail contracts for daily pagination and single-request history."""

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

MARGIN_DETAIL_PAGE_SIZE = 1000
MARGIN_DETAIL_HISTORY_REQUEST_LIMIT = 6000
MARGIN_DETAIL_CONTRACT = SourceDatasetContract(
    contract_name="margin_detail",
    dataset_id="margin_detail",
    version="1",
    source_api_name="margin_detail",
    fields=(
        SourceField(
            "trade_date",
            SourceKind.STRING,
            "YYYYMMDD",
            "交易日期，保留源格式",
            nullable=False,
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="证券代码", nullable=False
        ),
        SourceField(
            "name", SourceKind.STRING, description="证券名称，历史数据允许为空"
        ),
        SourceField("rzye", SourceKind.NUMBER, description="融资余额，元"),
        SourceField("rqye", SourceKind.NUMBER, description="融券余额，元"),
        SourceField("rzmre", SourceKind.NUMBER, description="融资买入额，元"),
        SourceField("rqyl", SourceKind.NUMBER, description="融券余量"),
        SourceField("rzche", SourceKind.NUMBER, description="融资偿还额，元"),
        SourceField("rqchl", SourceKind.NUMBER, description="融券偿还量"),
        SourceField("rqmcl", SourceKind.NUMBER, description="融券卖出量"),
        SourceField("rzrqye", SourceKind.NUMBER, description="融资融券余额，元"),
    ),
    parameters=(
        ParameterRule("trade_date", SourceKind.STRING),
        ParameterRule("ts_code", SourceKind.STRING),
        ParameterRule("start_date", SourceKind.STRING),
        ParameterRule("end_date", SourceKind.STRING),
    ),
    modes=(
        ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),
        ModeRule(
            DownloadMode.BY_OBJECT_POINT,
            object_param="ts_code",
            point_param="trade_date",
        ),
        ModeRule(
            DownloadMode.BY_RANGE,
            range_start_param="start_date",
            range_end_param="end_date",
        ),
    ),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=MARGIN_DETAIL_PAGE_SIZE,
        offset_start=0,
        offset_step=MARGIN_DETAIL_PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
        short_page_ends=True,
        empty_page_ends=True,
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
)

MARGIN_DETAIL_HISTORY_CONTRACT = replace(
    MARGIN_DETAIL_CONTRACT,
    contract_name="margin_detail_history",
    parameters=(
        ParameterRule("trade_date", SourceKind.STRING),
        ParameterRule(
            "limit",
            SourceKind.INTEGER,
            has_default=True,
            default=MARGIN_DETAIL_HISTORY_REQUEST_LIMIT,
        ),
        ParameterRule("offset", SourceKind.INTEGER, has_default=True, default=0),
    ),
    modes=(ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),),
    pagination=PaginationRule(
        strategy=1, truncation_limit=MARGIN_DETAIL_HISTORY_REQUEST_LIMIT
    ),
)
