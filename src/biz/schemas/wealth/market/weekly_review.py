from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

DayDirection = Literal["UP", "DOWN", "FLAT"]
WeekDirection = Literal["UP", "DOWN", "FLAT", "UNKNOWN"]


class WeeklyReviewDailyBar(BaseModel):
    tradeDate: date
    open: FiniteFloat
    high: FiniteFloat
    low: FiniteFloat
    close: FiniteFloat
    direction: DayDirection


class WeeklyReviewIndexRow(BaseModel):
    tsCode: str
    name: str
    tradeDate: date | None
    point: FiniteFloat | None
    weekChange: FiniteFloat | None
    weekChangePct: FiniteFloat | None
    weekQuoteStatus: Literal["READY", "PENDING", "NO_DAILY"]
    weekDirection: WeekDirection
    dailyBars: list[WeeklyReviewDailyBar]
    weekHigh: FiniteFloat | None
    weekLow: FiniteFloat | None
    weekAmplitudePct: FiniteFloat | None


class WeeklyIndexTrendResponse(BaseModel):
    weekStartDate: date | None
    weekEndDate: date | None
    tradingDates: list[date]
    rows: list[WeeklyReviewIndexRow] = Field(min_length=10, max_length=10)
