"""Resolve the post-close date, then read the bounded DG minute window."""

from datetime import date, datetime
import logging
from time import monotonic
from zoneinfo import ZoneInfo

from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContextQuery
from src.biz.queries.wealth.market.major_etf_monitor.major_etf_minute_volume_sql import MINUTE_VOLUME_SQL
from src.biz.queries.wealth.market.major_etf_monitor.major_etf_net_subscription_query import INDEX_BY_CODE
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
from src.foundation.config.major_etf_watchlist import load_major_etf_daily_watchlist

_LOGGER = logging.getLogger(__name__)
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_DISPLAY_DAYS = 5
_HISTORY_DAYS = 20
_SLOTS = 241
_TIMEOUT_SECONDS = 5


class InvalidEtfTradeDate(Exception):
    """A specified date is in the future or is a known non-trading day."""


def _window_dates(
    reader: EtfMinuteVolumeLakeReader, now: datetime, trade_date: date | None, deadline: float,
) -> list[date]:
    today = now.astimezone(_SHANGHAI).date()
    count = _DISPLAY_DAYS + _HISTORY_DAYS
    if trade_date is not None:
        if trade_date > today:
            raise InvalidEtfTradeDate("复盘日不能晚于今天")
        rows = reader.calendar.recent_open_rows(
            exchange="SSE", bound=trade_date, limit=count, include_bound=True,
            timeout_seconds=remaining_seconds(deadline),
        )
        if not rows or rows[-1].trade_date != trade_date:
            calendar_day = reader.calendar.range_rows(
                exchange="SSE", start=trade_date, end=trade_date, timeout_seconds=remaining_seconds(deadline),
            )
            if calendar_day and not calendar_day[0].is_open:
                raise InvalidEtfTradeDate("复盘日必须是开市日")
            raise EtfMinuteVolumeReadError("DG 交易日历缺少复盘日")
        if any(cur.pretrade_date != prev.trade_date for prev, cur in zip(rows, rows[1:])):
            raise EtfMinuteVolumeReadError("DG 交易日历缺少窗口内的开市日")
        return [row.trade_date for row in rows]

    rows = reader.calendar.context_rows(
        exchange="SSE", end=today, recent_open_days=count + 1, timeout_seconds=remaining_seconds(deadline),
    )
    if not any(row.is_open for row in rows):
        return []
    context = MarketPageContextQuery().resolve_local_context(
        None, market="CN_A", requested_trade_date=None, now=now,
        calendar_rows=tuple((row.trade_date, row.is_open, row.pretrade_date) for row in rows),
    )
    return [row.trade_date for row in rows if row.is_open and row.trade_date <= context.trade_date][-count:]


def _minute_time(slot: int) -> str:
    hour, minute = divmod(slot + (570 if slot <= 120 else 660), 60)
    return f"{hour:02d}:{minute:02d}"


def query_major_etf_minute_volume(
    reader: EtfMinuteVolumeLakeReader, *, now: datetime, trade_date: date | None = None,
    request_id: str | None = None,
) -> MajorEtfMinuteVolumeResponseDto:
    started = monotonic()
    deadline = started + _TIMEOUT_SECONDS
    target = None
    files = {}
    stage = "watchlist"
    try:
        codes = load_major_etf_daily_watchlist()
        if set(codes) != INDEX_BY_CODE.keys():
            raise EtfMinuteVolumeReadError("主要 ETF 名单与指数组不一致")
        groups = {name: i for i, name in enumerate(dict.fromkeys(INDEX_BY_CODE.values()), len(codes) + 1)}
        group_ids = [groups[INDEX_BY_CODE[code]] for code in codes]

        stage = "calendar"
        dates = _window_dates(reader, now, trade_date, deadline)
        points_by_day: dict[date, list[EtfMinuteVolumePointDto]] = {}
        ready_slots: dict[date, int] = {}
        if dates:
            target = dates[-1]
            display = dates[-_DISPLAY_DAYS:]
            points_by_day = {day: [] for day in display}
            ready_slots = dict.fromkeys(display, 0)
            stage = "minute_files"
            files = reader.minute_files(dates, deadline=deadline)
            stage = "minute_query"
            for day, slot, amount, multiple, kind, details in reader.query_minutes(
                MINUTE_VOLUME_SQL, [list(codes), group_ids, dates, display, len(codes), len(codes) + len(groups)],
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
