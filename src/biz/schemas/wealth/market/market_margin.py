from datetime import date
from typing import Literal

from pydantic import BaseModel, FiniteFloat

MarketMarginWindow = Literal["overview", "history"]
MarketMarginPeriod = Literal["1m", "3m", "1y", "3y"]
MarketMarginStatus = Literal["ready", "delayed", "partial", "empty"]


class MarketMarginPointDto(BaseModel):
    tradeDate: date
    financeBalanceYuan: FiniteFloat | None
    securitiesLendingBalanceYuan: FiniteFloat | None
    financeBalanceToFloatMarketCapPct: FiniteFloat | None
    marginBalanceToFloatMarketCapPct: FiniteFloat | None
    financeBuyToStockTurnoverPct: FiniteFloat | None


class MarketMarginResponseDto(BaseModel):
    window: MarketMarginWindow
    status: MarketMarginStatus
    targetTradeDate: date | None
    rangeStarts: dict[MarketMarginPeriod, date]
    snapshot: MarketMarginPointDto | None
    points: list[MarketMarginPointDto]
    requestId: str | None
