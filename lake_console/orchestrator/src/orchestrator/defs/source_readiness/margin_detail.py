"""Download margin details and check the three publishing samples."""

from dataclasses import dataclass

from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_FIELDS,
    margin_detail_source_day,
)
from orchestrator.tushare_download.contracts.margin_detail import (
    MARGIN_DETAIL_CONTRACT,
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
    with downloader.download(task, control=control) as session:
        (unit,) = session
    position = unit.termination.last_position
    if not (
        session.summary.status == DownloadStatus.SUCCEEDED
        and unit.termination.all_scopes_complete
        and len(unit.request_inputs) == 1
        and dict(unit.request_inputs[0]) == expected_params
        and position
        and margin_detail_pagination_complete(
            len(unit.records), unit.statistics.accepted_page_count, position.offset
        )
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
