from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import cast

from src.biz.schemas.wealth.market.weekly_review import WeeklyIndexTrendResponse, WeeklyReviewDailyBar
from src.biz.services.wealth.config import MajorIndicesStrategyPayload, StrategyConfigService
from src.biz.services.wealth.market.weekly_review.major_index_trend import (
    build_index_row,
    can_switch_week,
    valid_daily_bar,
    week_start,
)
from src.foundation.clients.local_lake.index_weekly_review_reader import (
    IndexWeeklyReviewReadError,
    IndexWeeklyReviewReader,
    remaining_weekly_review_seconds,
)


def _open_days(reader: IndexWeeklyReviewReader, start: date, *, deadline: float) -> list[date]:
    week = [start + timedelta(days=offset) for offset in range(7)]
    calendar = reader.calendar.range_rows(
        exchange="SSE", start=start, end=week[-1], timeout_seconds=remaining_weekly_review_seconds(deadline),
    )
    if [row.trade_date for row in calendar] != week:
        raise IndexWeeklyReviewReadError(f"DG 交易日历未完整覆盖 {start} 至 {week[-1]}")
    return [row.trade_date for row in calendar if row.is_open]


def query_major_index_trend(
    reader: IndexWeeklyReviewReader, *, now: datetime, deadline: float,
) -> WeeklyIndexTrendResponse:
    config = StrategyConfigService().get_config(module_key="majorIndices", market="CN_A")
    codes = cast(MajorIndicesStrategyPayload, config.payload).index_codes
    today = now.date()
    current = week_start(today)
    open_days = _open_days(reader, current, deadline=deadline)
    start = None
    first_rows: list[tuple[str, WeeklyReviewDailyBar]] = []
    trading_dates: list[date] = []
    previous_closes: dict[str, float | None] = {}
    if open_days and can_switch_week(now, open_days[0]):
        first_day = open_days[0]
        first_sources = reader.daily(dates=[first_day], codes=codes, deadline=deadline)
        first_rows = [
            (source.ts_code, bar)
            for source in first_sources
            if (bar := valid_daily_bar(source)) is not None
        ]
        if first_rows:
            start, trading_dates = current, open_days
            previous_closes = {source.ts_code: source.pre_close for source in first_sources}

    if start is None:
        prior = reader.calendar.recent_open_rows(
            exchange="SSE", bound=current, include_bound=False, limit=1,
            timeout_seconds=remaining_weekly_review_seconds(deadline),
        )
        if prior:
            start = week_start(prior[0].trade_date)
            trading_dates = _open_days(reader, start, deadline=deadline)

    end = start + timedelta(days=6) if start is not None else None
    display_first_day = trading_dates[0] if trading_dates else None
    remaining_dates = trading_dates[1:] if first_rows else trading_dates
    daily_by_code: defaultdict[str, list[WeeklyReviewDailyBar]] = defaultdict(list)
    for code, bar in first_rows:
        daily_by_code[code].append(bar)
    try:
        sources = reader.daily(dates=[day for day in remaining_dates if day <= today], codes=codes, deadline=deadline)
        for source in sources:
            if source.trade_date == display_first_day:
                previous_closes[source.ts_code] = source.pre_close
            if (bar := valid_daily_bar(source)) is not None:
                daily_by_code[source.ts_code].append(bar)
        weekly_by_code = (
            reader.weekly(start=start, end=end, codes=codes, deadline=deadline)
            if start is not None and end is not None and daily_by_code else {}
        )
        names = reader.names(codes=codes, deadline=deadline)
    except (IndexWeeklyReviewReadError, TimeoutError) as exc:
        if start is not None:
            exc.add_note(f"展示周={start}至{end}")
        raise
    return WeeklyIndexTrendResponse(
        weekStartDate=start, weekEndDate=end, tradingDates=trading_dates,
        rows=[
            build_index_row(
                code, names.get(code) or code, daily_by_code[code], weekly_by_code.get(code),
                previous_close=previous_closes.get(code),
            )
            for code in codes
        ],
    )
