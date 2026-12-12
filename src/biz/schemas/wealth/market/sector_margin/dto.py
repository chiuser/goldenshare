from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat, model_validator

PositiveValue = Annotated[FiniteFloat, Field(gt=0)]
NonBlankName = Annotated[str, Field(pattern=r"\S")]
SectorMarginStatus = Literal["ready", "delayed", "empty"]


class BoardRankDto(BaseModel):
    rank: Annotated[int, Field(ge=1, le=10)]
    boardCode: Annotated[str, Field(pattern=r"^BK[0-9]{4}\.DC$")]
    boardName: NonBlankName


class FinancingRankDto(BoardRankDto):
    amountYuan: PositiveValue


class LendingRankDto(BoardRankDto):
    shares: PositiveValue


class ConceptLeaderDto(BaseModel):
    leadingStockCode: Annotated[str, Field(pattern=r"^[0-9]{6}\.(SH|SZ)$")]
    leadingStockName: NonBlankName | None


class ConceptFinancingRankDto(FinancingRankDto, ConceptLeaderDto):
    pass


class ConceptLendingRankDto(LendingRankDto, ConceptLeaderDto):
    pass


class IndustryRankingsDto(BaseModel):
    financingBuy: list[FinancingRankDto] = Field(max_length=10)
    securitiesLendingSell: list[LendingRankDto] = Field(max_length=10)


class ConceptRankingsDto(BaseModel):
    financingBuy: list[ConceptFinancingRankDto] = Field(max_length=10)
    securitiesLendingSell: list[ConceptLendingRankDto] = Field(max_length=10)


class SectorMarginResponseDto(BaseModel):
    status: SectorMarginStatus
    targetTradeDate: date | None
    dataTradeDate: date | None
    industry: IndustryRankingsDto
    concept: ConceptRankingsDto
    requestId: str | None

    @model_validator(mode="after")
    def validate_rankings(self):
        rankings = (
            self.industry.financingBuy, self.industry.securitiesLendingSell,
            self.concept.financingBuy, self.concept.securitiesLendingSell,
        )
        target, actual = self.targetTradeDate, self.dataTradeDate
        if self.status == "empty":
            valid_dates = actual is None and not any(rankings)
        elif self.status == "ready":
            valid_dates = actual is not None and actual == target
        else:
            valid_dates = actual is not None and target is not None and actual < target
        if not valid_dates:
            raise ValueError("板块两融榜状态与实算日期不一致")
        for ranking in rankings:
            if [row.rank for row in ranking] != list(range(1, len(ranking) + 1)) or (
                len({row.boardCode for row in ranking}) != len(ranking)
            ):
                raise ValueError("板块两融榜名次或板块代码重复")
        return self
