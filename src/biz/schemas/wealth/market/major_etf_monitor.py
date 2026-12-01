from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat


class MajorEtfTrendPointDto(BaseModel):
    tradeDate: date
    amountYuan: FiniteFloat | None


NetSubscriptionMissingReason = Literal["shareUnavailable", "navUnavailable", "shareUnitChange"]


class MajorEtfQuoteDto(BaseModel):
    tsCode: str
    name: str | None
    closePrice: FiniteFloat | None
    priceChangePct: FiniteFloat | None
    amountYuan: FiniteFloat | None
    netSubscriptionAmountYuan: FiniteFloat | None = None
    netSubscriptionMissingReason: NetSubscriptionMissingReason | None = None


class NetSubscriptionDayDto(BaseModel):
    tradeDate: date
    netSubscriptionAmountYuan: FiniteFloat | None
    amountCoverageCount: int = Field(ge=0, le=14)
    shareChangeCoverageCount: int = Field(ge=0, le=14)
    subscriptionCount: int = Field(ge=0, le=14)
    redemptionCount: int = Field(ge=0, le=14)
    unchangedCount: int = Field(ge=0, le=14)


class NetSubscriptionLatestDto(NetSubscriptionDayDto):
    fiveTradeDayNetSubscriptionAmountYuan: FiniteFloat | None
    fiveTradeDayCoverageCount: int = Field(ge=0, le=5)


class NetSubscriptionDto(BaseModel):
    status: Literal["ready", "empty", "unavailable"]
    shareTradeDate: date | None = None
    oneMonthStartDate: date | None = None
    trend: list[NetSubscriptionDayDto] = Field(default_factory=list)
    latest: NetSubscriptionLatestDto | None = None


class MajorEtfMonitorResponseDto(BaseModel):
    status: Literal["ready", "empty"]
    tradeDate: date | None = None
    oneMonthStartDate: date | None = None
    trend: list[MajorEtfTrendPointDto] = Field(default_factory=list)
    quotes: list[MajorEtfQuoteDto] = Field(default_factory=list)
    netSubscription: NetSubscriptionDto
