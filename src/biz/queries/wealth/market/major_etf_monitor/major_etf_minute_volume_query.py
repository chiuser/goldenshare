"""Resolve the post-close date, then read the bounded DG minute window."""

from datetime import date, datetime
import logging
from time import monotonic
from zoneinfo import ZoneInfo

from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContextQuery
from src.biz.queries.wealth.market.major_etf_monitor.major_etf_minute_volume_sql import MINUTE_VOLUME_SQL
from src.biz.schemas.wealth.market.major_etf_minute_volume import (
    EtfMinuteVolumeDayDto,
    EtfMinuteVolumeInstrumentDto,
    EtfMinuteVolumePointDto,
    MajorEtfMinuteVolumeResponseDto,
)
from src.foundation.clients.local_lake.etf_minute_volume_reader import (
    EtfMinuteVolumeLakeReader,
    EtfMinuteVolumeReadError,
    remaining_seconds,
)
from src.foundation.clients.reference_data import ReferenceDataReadError
from src.foundation.config.major_etf_watchlist import load_major_etf_watchlist

_LOGGER = logging.getLogger(__name__)
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_DISPLAY_DAYS = 5
_HISTORY_DAYS = 20
_SLOTS = 241
_TIMEOUT_SECONDS = 5
# Membership from the same-index groups in the Ops monitoring research.
_INDEX_GROUPS = (
    ("510300.SH", "510310.SH", "510330.SH", "159919.SZ"),  # 沪深300
    ("510050.SH",),                                      # 上证50
    ("510500.SH", "512500.SH"),                           # 中证500
    ("512100.SH", "159845.SZ", "560010.SH", "159629.SZ"),  # 中证1000
    ("159915.SZ", "159977.SZ"),                           # 创业板指
    ("588000.SH",),                                      # 科创50
)
_GROUP_ID = {code: group_id for group_id, codes in enumerate(_INDEX_GROUPS, 15) for code in codes}


def _minute_time(slot: int) -> str:
    hour, minute = divmod(slot + (570 if slot <= 120 else 660), 60)
    return f"{hour:02d}:{minute:02d}"


def query_major_etf_minute_volume(
    reader: EtfMinuteVolumeLakeReader, *, now: datetime, request_id: str | None = None,
) -> MajorEtfMinuteVolumeResponseDto:
    started = monotonic()
    deadline = started + _TIMEOUT_SECONDS
    target = None
    files = {}
    stage = "watchlist"
    try:
        codes = load_major_etf_watchlist()
        if set(codes) != _GROUP_ID.keys() or sum(map(len, _INDEX_GROUPS)) != len(codes):
            raise EtfMinuteVolumeReadError("主要 ETF 名单与指数组不一致")

        stage = "calendar"
        rows = reader.calendar.context_rows(
            exchange="SSE", end=now.astimezone(_SHANGHAI).date(),
            recent_open_days=_DISPLAY_DAYS + _HISTORY_DAYS + 1,
            timeout_seconds=remaining_seconds(deadline),
        )
        calendar = tuple((row.trade_date, row.is_open, row.pretrade_date) for row in rows)
        open_dates = [day for day, opened, _ in calendar if opened]
        points_by_day: dict[date, list[EtfMinuteVolumePointDto]] = {}
        ready_slots: dict[date, int] = {}
        if open_dates:
            context = MarketPageContextQuery().resolve_local_context(
                None, market="CN_A", requested_trade_date=None, now=now, calendar_rows=calendar,
            )
            target = context.trade_date
            dates = [day for day in open_dates if day <= target][-(_DISPLAY_DAYS + _HISTORY_DAYS):]
            display = dates[-_DISPLAY_DAYS:]
            points_by_day = {day: [] for day in display}
            ready_slots = dict.fromkeys(display, 0)
            stage = "minute_files"
            files = reader.minute_files(dates, deadline=deadline)
            stage = "minute_query"
            for day, slot, amount, multiple, kind, details in reader.query_minutes(
                MINUTE_VOLUME_SQL, [list(codes), [_GROUP_ID[code] for code in codes], dates, display],
                files=files, deadline=deadline,
            ):
                points_by_day[day].append(EtfMinuteVolumePointDto(
                    slotIndex=slot, time=_minute_time(slot), amountYuan=amount,
                    multiple=multiple, detailKind=kind, details=details or [],
                ))
                ready_slots[day] += amount is not None

        days = [
            EtfMinuteVolumeDayDto(
                tradeDate=day,
                status="ready" if ready_slots[day] == _SLOTS else "partial" if ready_slots[day] else "missing",
                readySlots=ready_slots[day],
                points=points if ready_slots[day] or any(point.detailKind == "single" for point in points) else [],
            )
            for day, points in points_by_day.items()
        ]
        stage = "names"
        names = {}
        latest_readable_day = next((day.tradeDate for day in reversed(days) if day.points), None)
        if latest_readable_day is not None:
            try:
                names = reader.names(
                    day=latest_readable_day, minute_file=files[latest_readable_day],
                    codes=codes, deadline=deadline,
                )
            except EtfMinuteVolumeReadError:
                _LOGGER.warning(
                    "DG ETF minute names unavailable request_id=%s target=%s source_day=%s partitions=%d elapsed_ms=%.1f",
                    request_id, target, latest_readable_day, len(files), (monotonic() - started) * 1000,
                    exc_info=True,
                )
        instruments = [EtfMinuteVolumeInstrumentDto(tsCode=code, name=names.get(code)) for code in codes]
        remaining_seconds(deadline)
        _LOGGER.info(
            "DG ETF minutes request_id=%s target=%s stage=complete partitions=%d ready_slots=%s "
            "missing_names=%s elapsed_ms=%.1f",
            request_id, target, len(files), ready_slots, [code for code in codes if not names.get(code)],
            (monotonic() - started) * 1000,
        )
        return MajorEtfMinuteVolumeResponseDto(
            status="ready" if any(ready_slots.values()) else "empty",
            targetTradeDate=target, instruments=instruments, days=days,
        )
    except (EtfMinuteVolumeReadError, ReferenceDataReadError, TimeoutError, OSError, ValueError):
        _LOGGER.warning(
            "DG ETF minutes unavailable request_id=%s target=%s stage=%s partitions=%d elapsed_ms=%.1f",
            request_id, target, stage, len(files), (monotonic() - started) * 1000, exc_info=True,
        )
        raise
