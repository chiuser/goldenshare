from datetime import date

from pydantic import BaseModel, FiniteFloat


class EtfBurstDto(BaseModel):
    amountYuan: FiniteFloat
    volume: int


class EtfCostDayDto(BaseModel):
    closePrice: FiniteFloat | None
    bursts: list[EtfBurstDto] | None


class EtfCostFundDto(BaseModel):
    tsCode: str
    days: list[EtfCostDayDto]


class MajorEtfCostResponseDto(BaseModel):
    tradeDate: date
    dates: list[date]
    funds: list[EtfCostFundDto]
