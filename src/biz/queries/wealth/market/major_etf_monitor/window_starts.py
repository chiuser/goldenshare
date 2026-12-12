"""Calendar boundaries shared by the daily ETF turnover and subscription series."""

from datetime import date
from typing import TypedDict

from src.biz.queries.wealth.market.date_windows import months_before


class MajorEtfWindowStarts(TypedDict):
    oneMonthStartDate: date
    threeMonthStartDate: date
    sixMonthStartDate: date
    oneYearStartDate: date


def major_etf_window_starts(day: date) -> MajorEtfWindowStarts:
    return {
        "oneMonthStartDate": months_before(day, 1),
        "threeMonthStartDate": months_before(day, 3),
        "sixMonthStartDate": months_before(day, 6),
        "oneYearStartDate": months_before(day, 12),
    }
