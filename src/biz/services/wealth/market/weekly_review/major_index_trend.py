from datetime import date, datetime, time, timedelta
from decimal import Decimal
from math import isfinite

from src.biz.schemas.wealth.market.weekly_review import DayDirection, WeeklyReviewDailyBar, WeeklyReviewIndexRow
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import calculate_amplitude
from src.foundation.clients.local_lake.index_weekly_review_reader import IndexDailyBar, IndexWeeklyBar


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def can_switch_week(now: datetime, first_open: date) -> bool:
    return now >= datetime.combine(first_open, time(20), tzinfo=now.tzinfo)


def _direction(change: float | Decimal) -> DayDirection:
    if change > 0:
        return "UP"
    return "DOWN" if change < 0 else "FLAT"


def valid_daily_bar(bar: IndexDailyBar) -> WeeklyReviewDailyBar | None:
    opening, high, low, close = bar.open, bar.high, bar.low, bar.close
    if any(value is None or not isfinite(value) for value in (opening, high, low, close)):
        return None
    if not (low <= opening <= high and low <= close <= high):
        return None
    return WeeklyReviewDailyBar(
        tradeDate=bar.trade_date, open=opening, high=high, low=low, close=close,
        direction=_direction(close - opening),
    )


def build_index_row(
    code: str, name: str, daily: list[WeeklyReviewDailyBar], weekly: IndexWeeklyBar | None, *,
    previous_close: float | None,
) -> WeeklyReviewIndexRow:
    if not daily:
        return WeeklyReviewIndexRow(
            tsCode=code, name=name, tradeDate=None, point=None, weekChange=None, weekChangePct=None,
            weekQuoteStatus="NO_DAILY", weekDirection="UNKNOWN", dailyBars=[], weekHigh=None, weekLow=None,
            weekAmplitudePct=None,
        )

    daily.sort(key=lambda bar: bar.tradeDate)
    latest = daily[-1]
    ready = weekly is not None and weekly.trade_date == latest.tradeDate and all(
        value is not None and value.is_finite()
        for value in (weekly.close, weekly.change_amount, weekly.pct_chg)
    )
    week_high = max(bar.high for bar in daily)
    week_low = min(bar.low for bar in daily)
    amplitude = (
        calculate_amplitude(high=week_high, low=week_low, pre_close=previous_close)
        if previous_close is not None and isfinite(previous_close) and previous_close > 0 else None
    )
    return WeeklyReviewIndexRow(
        tsCode=code, name=name, tradeDate=latest.tradeDate, point=weekly.close if ready else latest.close,
        weekChange=weekly.change_amount if ready else None, weekChangePct=weekly.pct_chg if ready else None,
        weekQuoteStatus="READY" if ready else "PENDING",
        weekDirection=_direction(weekly.change_amount) if ready else "UNKNOWN",
        dailyBars=daily, weekHigh=week_high, weekLow=week_low, weekAmplitudePct=amplitude,
    )
