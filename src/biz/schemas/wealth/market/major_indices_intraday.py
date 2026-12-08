from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class MajorIndexIntradayRowDto(BaseModel):
    tsCode: str
    closes: list[float]
    preClose: float | None


class MajorIndicesIntradayResponseDto(BaseModel):
    tradeDate: date
    rows: list[MajorIndexIntradayRowDto]
