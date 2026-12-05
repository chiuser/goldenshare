"""Tushare daily limit-up, limit-down and failed limit-up events."""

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

LIMIT_LIST_D_SOURCE_DOC = "https://tushare.pro/document/2?doc_id=298"
PAGE_SIZE = 2500

LIMIT_LIST_D_CONTRACT = SourceDatasetContract(
    contract_name="limit_list_d",
    dataset_id="limit_list_d",
    source_api_name="limit_list_d",
    version="1",
    fields=(
        SourceField(
            "trade_date", SourceKind.STRING, "YYYYMMDD", "交易日", nullable=False
        ),
        SourceField(
            "ts_code", SourceKind.STRING, description="证券代码", nullable=False
        ),
        SourceField("industry", SourceKind.STRING, description="源端所属行业"),
        SourceField("name", SourceKind.STRING, description="证券名称"),
        SourceField("close", SourceKind.NUMBER, description="收盘价"),
        SourceField("pct_chg", SourceKind.NUMBER, description="涨跌幅"),
        SourceField("amount", SourceKind.NUMBER, description="成交额"),
        SourceField("limit_amount", SourceKind.NUMBER, description="板上成交金额"),
        SourceField("float_mv", SourceKind.NUMBER, description="流通市值"),
        SourceField("total_mv", SourceKind.NUMBER, description="总市值"),
        SourceField("turnover_ratio", SourceKind.NUMBER, description="换手率"),
        SourceField("fd_amount", SourceKind.NUMBER, description="封单金额"),
        SourceField("first_time", SourceKind.STRING, description="首次封板时间"),
        SourceField("last_time", SourceKind.STRING, description="最后封板时间"),
        SourceField("open_times", SourceKind.INTEGER, description="开板次数"),
        SourceField("up_stat", SourceKind.STRING, description="涨停统计"),
        SourceField("limit_times", SourceKind.INTEGER, description="连续封板次数"),
        SourceField(
            "limit", SourceKind.STRING, description="事件类型 U/D/Z", nullable=False
        ),
        SourceField("swing", SourceKind.NUMBER, description="振幅"),
    ),
    parameters=(ParameterRule("trade_date", SourceKind.STRING),),
    modes=(ModeRule(DownloadMode.BY_POINT, point_param="trade_date"),),
    pagination=PaginationRule(
        strategy=2,
        effective_limit=PAGE_SIZE,
        offset_start=0,
        offset_step=PAGE_SIZE,
        limit_param="limit",
        offset_param="offset",
    ),
    time_rules=(TimeRule("day", "1", "YYYY-MM-DD", "YYYYMMDD", "trade_date"),),
    source_evidence=(LIMIT_LIST_D_SOURCE_DOC,),
)
