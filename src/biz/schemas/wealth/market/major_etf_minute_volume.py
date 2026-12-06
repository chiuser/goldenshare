from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat

NonnegativeAmount = Annotated[FiniteFloat, Field(ge=0)]


class EtfMinuteVolumeInstrumentDto(BaseModel):
    tsCode: str
    name: str | None


class EtfMinuteVolumeDetailDto(BaseModel):
    tsCode: str
    amountYuan: NonnegativeAmount
    rollingOnly: bool


class EtfMinuteVolumePointDto(BaseModel):
    slotIndex: int = Field(ge=0, le=240)
    time: str
    amountYuan: NonnegativeAmount | None
    multiple: NonnegativeAmount | None
    detailKind: Literal["single", "contribution", "none", "notEvaluated"]
    details: list[EtfMinuteVolumeDetailDto]


class EtfMinuteVolumeDayDto(BaseModel):
    tradeDate: date
    status: Literal["ready", "partial", "missing"]
    readySlots: int = Field(ge=0, le=241)
    points: list[EtfMinuteVolumePointDto]


class MajorEtfMinuteVolumeResponseDto(BaseModel):
    status: Literal["ready", "empty"]
    targetTradeDate: date | None
    instruments: list[EtfMinuteVolumeInstrumentDto]
    days: list[EtfMinuteVolumeDayDto]
