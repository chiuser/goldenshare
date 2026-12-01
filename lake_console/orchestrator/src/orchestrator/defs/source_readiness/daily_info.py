"""Validate complete single-day and quarterly downloads before any lake write."""

from collections import defaultdict

from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_FIELDS,
    daily_info_categories_cover_day,
    daily_info_source_day,
)
from orchestrator.tushare_download.contracts.daily_info import (
    DAILY_INFO_CONTRACT,
    DAILY_INFO_HISTORY_CONTRACT,
    DAILY_INFO_PAGE_SIZE,
)
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadMode,
    DownloadStatus,
    DownloadTask,
    TimeRange,
)
from orchestrator.tushare_download.source_contract import scalar_matches

_FIELDS = {field.name: field for field in DAILY_INFO_CONTRACT.fields}


class DailyInfoValidationError(ValueError):
    """The source or file did not satisfy the daily statistics contract."""


def _download(downloader, task, params, *, control=None):
    with downloader.download(task, control=control) as session:
        (unit,) = session
    if not (
        session.summary.status == DownloadStatus.SUCCEEDED
        and unit.termination.all_scopes_complete
        and len(unit.request_inputs) == 1
        and dict(unit.request_inputs[0]) == params
        and unit.termination.last_position is not None
        and unit.statistics.row_count == len(unit.records)
    ):
        raise DailyInfoValidationError("沪深市场每日交易统计请求未完整结束")
    if not unit.observed_field_sets or any(
        len(fields) != len(_FIELDS) or set(fields) != _FIELDS.keys()
        for fields in unit.observed_field_sets
    ):
        raise DailyInfoValidationError("源响应每页必须包含全部 14 列")
    for record in unit.records:
        for name, value in zip(record.fields, record.values, strict=True):
            field = _FIELDS[name]
            if not scalar_matches(value, field.source_kind, field.nullable):
                raise DailyInfoValidationError(
                    f"沪深市场每日交易统计字段 {name} 的源值类型不符"
                )
    return unit


def _short_point_response(rows, pages, offset):
    return (
        type(rows) is int
        and type(pages) is int
        and type(offset) is int
        and pages > 0
        and offset == (pages - 1) * DAILY_INFO_PAGE_SIZE
        and 0 <= rows - offset < DAILY_INFO_PAGE_SIZE
    )


def _group_rows(records, dates):
    by_source_day = {daily_info_source_day(day): day for day in dates}
    rows_by_day = defaultdict(list)
    keys_by_day = defaultdict(set)
    for record in records:
        values = record.as_mapping()
        day = by_source_day.get(values["trade_date"])
        category = values["exchange"], values["ts_code"]
        if day is None or not category[1].strip() or category in keys_by_day[day]:
            raise DailyInfoValidationError(
                f"沪深统计有错日、无效分类或重复键：{values['trade_date']} {category}"
            )
        keys_by_day[day].add(category)
        rows_by_day[day].append(tuple(values[name] for name in DAILY_INFO_FIELDS))
    for day in dates:
        if not daily_info_categories_cover_day(day, keys_by_day[day]):
            raise DailyInfoValidationError(f"{day} 沪深市场或适用的统计分类缺失")
    return rows_by_day


def download_daily_info_day(day, *, control=None):
    unit = _download(
        TushareDownloader.load(),
        DownloadTask(
            DAILY_INFO_CONTRACT.contract_name, DownloadMode.BY_POINT, points=(day,)
        ),
        {"trade_date": daily_info_source_day(day)},
        control=control,
    )
    pages = unit.statistics.accepted_page_count
    offset = unit.termination.last_position.offset
    if not _short_point_response(len(unit.records), pages, offset):
        raise DailyInfoValidationError("单日统计未按 offset/limit 完整交付")
    return _group_rows(unit.records, (day,))[day], {
        "source_page_count": pages,
        "last_offset": offset,
        "source_request_count": unit.statistics.request_count,
    }


def download_daily_info_window(downloader, start, end, dates):
    unit = _download(
        downloader,
        DownloadTask(
            DAILY_INFO_HISTORY_CONTRACT.contract_name,
            DownloadMode.BY_RANGE,
            time_range=TimeRange(start, end),
        ),
        {
            "start_date": daily_info_source_day(start),
            "end_date": daily_info_source_day(end),
            "limit": DAILY_INFO_PAGE_SIZE,
            "offset": 0,
        },
    )
    count = len(unit.records)
    if unit.statistics.accepted_page_count != 1 or not 0 < count < DAILY_INFO_PAGE_SIZE:
        raise DailyInfoValidationError(f"{start} 至 {end} 未在一页内完整交付")
    return _group_rows(unit.records, dates), {
        "source_window": {
            "start_date": start,
            "end_date": end,
            "row_count": count,
            "page_count": 1,
            "limit": DAILY_INFO_PAGE_SIZE,
            "offset": 0,
            "short_page": True,
            "request_count": unit.statistics.request_count,
        },
    }


def daily_info_delivery_complete(day, evidence):
    rows = evidence.get("source_row_count")
    if (
        type(rows) is not int
        or rows <= 0
        or evidence.get("download_complete") is not True
    ):
        return False
    if "source_window" not in evidence:
        requests, pages = (
            evidence.get("source_request_count"),
            evidence.get("source_page_count"),
        )
        return (
            _short_point_response(rows, pages, evidence.get("last_offset"))
            and type(requests) is int
            and requests >= pages
        )
    window = evidence["source_window"]
    if not isinstance(window, dict):
        return False
    start, end = window.get("start_date"), window.get("end_date")
    count, requests = window.get("row_count"), window.get("request_count")
    return (
        isinstance(start, str)
        and isinstance(end, str)
        and start <= day <= end
        and type(count) is int
        and rows <= count < DAILY_INFO_PAGE_SIZE
        and window.get("limit") == DAILY_INFO_PAGE_SIZE
        and window.get("offset") == 0
        and window.get("page_count") == 1
        and window.get("short_page") is True
        and type(requests) is int
        and requests >= 1
    )
