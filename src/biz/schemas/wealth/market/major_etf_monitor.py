from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

from src.foundation.config.major_etf_watchlist import MAJOR_ETF_DAILY_COUNT


class MajorEtfWindowStartsDto(BaseModel):
    oneMonthStartDate: date | None = None
    threeMonthStartDate: date | None = None
    sixMonthStartDate: date | None = None
    oneYearStartDate: date | None = None


class MajorEtfTrendPointDto(BaseModel):
    tradeDate: date
    amountYuan: FiniteFloat | None


NetSubscriptionMissingReason = Literal["shareUnavailable", "navUnavailable", "shareUnitChange"]


class MajorEtfFundPointDto(BaseModel):
    tradeDate: date
    totalShares: FiniteFloat | None
    netSubscriptionAmountYuan: FiniteFloat | None


class MajorEtfPeriodsDto(BaseModel):
    fiveTradeDayNetSubscriptionAmountYuan: FiniteFloat | None
    twentyTradeDayNetSubscriptionAmountYuan: FiniteFloat | None


class MajorEtfShareDetailDto(MajorEtfPeriodsDto):
    indexName: str
    totalShares: FiniteFloat | None
    shareChange: FiniteFloat | None
    fundSizeYuan: FiniteFloat | None
    trend: list[MajorEtfFundPointDto]


class MajorEtfIndexGroupDto(MajorEtfPeriodsDto):
    indexName: str
    fundCount: int
    netSubscriptionAmountYuan: FiniteFloat | None


class MajorEtfQuoteDto(BaseModel):
    tsCode: str
    name: str | None
    closePrice: FiniteFloat | None
    priceChangePct: FiniteFloat | None
    amountYuan: FiniteFloat | None
    netSubscriptionAmountYuan: FiniteFloat | None = None
    netSubscriptionMissingReason: NetSubscriptionMissingReason | None = None
    shareDetail: MajorEtfShareDetailDto | None


class NetSubscriptionDayDto(BaseModel):
    tradeDate: date
    netSubscriptionAmountYuan: FiniteFloat | None
    amountCoverageCount: int = Field(ge=0, le=MAJOR_ETF_DAILY_COUNT)
    shareChangeCoverageCount: int = Field(ge=0, le=MAJOR_ETF_DAILY_COUNT)
    subscriptionCount: int = Field(ge=0, le=MAJOR_ETF_DAILY_COUNT)
    redemptionCount: int = Field(ge=0, le=MAJOR_ETF_DAILY_COUNT)
    unchangedCount: int = Field(ge=0, le=MAJOR_ETF_DAILY_COUNT)


class NetSubscriptionTrendPointDto(NetSubscriptionDayDto):
    oneMonthCumulativeNetSubscriptionAmountYuan: FiniteFloat | None
    threeMonthCumulativeNetSubscriptionAmountYuan: FiniteFloat | None
    sixMonthCumulativeNetSubscriptionAmountYuan: FiniteFloat | None
    oneYearCumulativeNetSubscriptionAmountYuan: FiniteFloat | None


class NetSubscriptionLatestDto(NetSubscriptionDayDto):
    totalShares: FiniteFloat | None
    fundSizeYuan: FiniteFloat | None
    fiveTradeDayNetSubscriptionAmountYuan: FiniteFloat | None
    fiveTradeDayCoverageCount: int = Field(ge=0, le=5)
    twentyTradeDayNetSubscriptionAmountYuan: FiniteFloat | None
    twentyTradeDayCoverageCount: int = Field(ge=0, le=20)


class NetSubscriptionDto(MajorEtfWindowStartsDto):
    status: Literal["ready", "empty", "unavailable"]
    shareTradeDate: date | None = None
    trend: list[NetSubscriptionTrendPointDto] = Field(default_factory=list)
    latest: NetSubscriptionLatestDto | None = None
    indexGroups: list[MajorEtfIndexGroupDto] = Field(default_factory=list)


class MajorEtfMonitorResponseDto(MajorEtfWindowStartsDto):
    status: Literal["ready", "empty"]
    tradeDate: date | None = None
    watchlistCount: int = MAJOR_ETF_DAILY_COUNT
    trend: list[MajorEtfTrendPointDto] = Field(default_factory=list)
    quotes: list[MajorEtfQuoteDto] = Field(default_factory=list)
    netSubscription: NetSubscriptionDto
