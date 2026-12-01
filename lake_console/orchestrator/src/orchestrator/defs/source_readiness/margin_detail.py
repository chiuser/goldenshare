"""Download margin details and check the three publishing samples."""

from dataclasses import dataclass

from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_FIELDS,
    margin_detail_markets_for_day,
    margin_detail_source_day,
)
from orchestrator.tushare_download.contracts.margin_detail import (
    MARGIN_DETAIL_CONTRACT,
    MARGIN_DETAIL_HISTORY_CONTRACT,
    MARGIN_DETAIL_HISTORY_REQUEST_LIMIT,
    MARGIN_DETAIL_PAGE_SIZE,
)
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_errors import DownloadError
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadStatus,
    DownloadTask,
    UnitResult,
)
from orchestrator.tushare_download.source_contract import scalar_matches


class MarginDetailValidationError(ValueError):
    """The source or the publication evidence failed the detail contract."""


@dataclass(frozen=True, slots=True)
class MarginDetailProbe:
    ready_codes: tuple[str, ...]
    blocked_code: str | None = None
    reason: str | None = None


MARGIN_DETAIL_PROBE_CODES = ("600000.SH", "000001.SZ", "920992.BJ")


def margin_detail_pagination_complete(rows: int, pages: int, last_offset: int) -> bool:
    return (
        type(rows) is int
        and type(pages) is int
        and type(last_offset) is int
        and pages >= 1
        and last_offset == (pages - 1) * MARGIN_DETAIL_PAGE_SIZE
        and 0 <= rows - last_offset < MARGIN_DETAIL_PAGE_SIZE
    )


def margin_detail_delivery_complete(day, evidence) -> bool:
    if evidence.get("download_complete") is not True:
        return False
    day_rows = evidence.get("source_row_count")
    if "source_window" not in evidence:
        return margin_detail_pagination_complete(
            day_rows, evidence.get("source_page_count"), evidence.get("last_offset")
        )
    window = evidence["source_window"]
    if not isinstance(window, dict):
        return False
    start, end = window.get("start_date"), window.get("end_date")
    rows, pages = window.get("row_count"), window.get("page_count")
    offset = window.get("last_offset")
    requests = window.get("request_count")
    if not isinstance(start, str) or not isinstance(end, str) or type(day_rows) is not int:
        return False
    try:
        margin_detail_source_day(start)
        margin_detail_source_day(end)
    except ValueError:
        return False
    if "page_size" in window:
        return (
            start == day == end
            and type(rows) is int
            and 0 < rows == day_rows < MARGIN_DETAIL_HISTORY_REQUEST_LIMIT
            and window["page_size"] == MARGIN_DETAIL_HISTORY_REQUEST_LIMIT
            and type(pages) is int
            and pages == 1
            and type(offset) is int
            and offset == 0
            and type(requests) is int
            and requests >= pages
        )
    return (
        start <= day <= end
        and margin_detail_pagination_complete(rows, pages, offset)
        and 0 < day_rows <= rows
        and type(requests) is int
        and requests >= pages
    )


def _download_detail(
    downloader: TushareDownloader,
    day: str,
    *,
    code: str | None = None,
    control: DownloadControl | None = None,
) -> UnitResult:
    expected_params = {"trade_date": margin_detail_source_day(day)}
    if code is not None:
        expected_params["ts_code"] = code
    task = DownloadTask(
        "margin_detail",
        DownloadMode.BY_POINT if code is None else DownloadMode.BY_OBJECT_POINT,
        points=(day,),
        objects=None if code is None else (code,),
    )
    unit = _download_detail_unit(downloader, task, expected_params, control)
    if not margin_detail_pagination_complete(
        len(unit.records),
        unit.statistics.accepted_page_count,
        unit.termination.last_position.offset,
    ):
        raise MarginDetailValidationError("融资融券交易明细分页未完整结束")
    return unit


def _download_detail_unit(downloader, task, expected_params, control):
    with downloader.download(task, control=control) as session:
        (unit,) = session
    if not (
        session.summary.status == DownloadStatus.SUCCEEDED
        and unit.termination.all_scopes_complete
        and len(unit.request_inputs) == 1
        and dict(unit.request_inputs[0]) == expected_params
        and unit.termination.last_position
    ):
        raise MarginDetailValidationError("融资融券交易明细分页未完整结束")
    field_specs = {field.name: field for field in MARGIN_DETAIL_CONTRACT.fields}
    if not unit.observed_field_sets or any(
        len(fields) != len(MARGIN_DETAIL_FIELDS) or set(fields) != field_specs.keys()
        for fields in unit.observed_field_sets
    ):
        raise MarginDetailValidationError("源响应每页必须包含全部 11 列")
    specs_in_source_order = {
        fields: tuple(field_specs[name] for name in fields)
        for fields in unit.observed_field_sets
    }
    for record in unit.records:
        if not all(
            scalar_matches(value, field.source_kind, field.nullable)
            for field, value in zip(
                specs_in_source_order[record.fields], record.values, strict=True
            )
        ):
            raise MarginDetailValidationError("融资融券交易明细的源字段值类型不符")
    return unit


def download_margin_detail_day(
    day: str, *, control: DownloadControl | None = None
) -> UnitResult:
    return _download_detail(TushareDownloader.load(), day, control=control)


def download_margin_detail_history_day(downloader, day: str):
    source_day = margin_detail_source_day(day)
    unit = _download_detail_unit(
        downloader,
        DownloadTask(
            MARGIN_DETAIL_HISTORY_CONTRACT.contract_name,
            DownloadMode.BY_POINT,
            points=(day,),
        ),
        {
            "trade_date": source_day,
            "limit": MARGIN_DETAIL_HISTORY_REQUEST_LIMIT,
            "offset": 0,
        },
        None,
    )
    if (
        unit.statistics.accepted_page_count != 1
        or not 0 < len(unit.records) < MARGIN_DETAIL_HISTORY_REQUEST_LIMIT
    ):
        raise MarginDetailValidationError(f"{day} 融资融券交易明细单次请求未完整交付")
    keys = set()
    markets = set()
    for record in unit.records:
        row = record.as_mapping()
        code = row["ts_code"]
        if row["trade_date"] != source_day or not code.strip() or code in keys:
            raise MarginDetailValidationError(
                f"历史明细有错日、空证券代码或重复键：{row['trade_date']} {code}"
            )
        keys.add(code)
        markets.add(code.rsplit(".", 1)[-1])
    if missing := margin_detail_markets_for_day(day) - markets:
        raise MarginDetailValidationError(
            f"{day} 明细缺少市场：{', '.join(sorted(missing))}"
        )
    return unit.records, {
        "start_date": day,
        "end_date": day,
        "row_count": len(unit.records),
        "page_count": 1,
        "last_offset": 0,
        "page_size": MARGIN_DETAIL_HISTORY_REQUEST_LIMIT,
        "request_count": unit.statistics.request_count,
    }


def probe_margin_detail(day: str, *, control: DownloadControl) -> MarginDetailProbe:
    downloader = TushareDownloader.load()
    target = margin_detail_source_day(day)
    ready = []
    for code in MARGIN_DETAIL_PROBE_CODES:
        try:
            unit = _download_detail(downloader, day, code=code, control=control)
        except (DownloadError, MarginDetailValidationError) as error:
            return MarginDetailProbe(tuple(ready), code, str(error))
        row = unit.records[0].as_mapping() if len(unit.records) == 1 else {}
        if (row.get("trade_date"), row.get("ts_code")) != (target, code):
            return MarginDetailProbe(tuple(ready), code, "尚无匹配目标日和证券的明细")
        ready.append(code)
    return MarginDetailProbe(tuple(ready))
