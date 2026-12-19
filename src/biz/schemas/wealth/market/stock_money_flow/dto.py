from datetime import date
from typing import Literal

from pydantic import BaseModel

FlowDirection = Literal["UP", "DOWN", "FLAT", "UNKNOWN"]


class OrderSizeFlow(BaseModel):
    size: Literal["elg", "lg", "md", "sm"]
    buyAmount: float | None
    sellAmount: float | None
    netAmount: float | None
    direction: FlowDirection
    barPercent: float | None
    sharePercent: float | None


class StockMoneyFlow(BaseModel):
    tsCode: str
    tradeDate: date
    status: Literal["READY", "PARTIAL", "EMPTY"]
    netAmount: float | None
    direction: FlowDirection
    rows: list[OrderSizeFlow]
