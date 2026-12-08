from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.app.auth.dependencies import require_quote_access
from src.app.auth.domain import AuthenticatedUser
from src.app.exceptions import WebAppError
from src.biz.queries.wealth.market.major_indices.major_indices_intraday_query import query_major_indices_intraday
from src.biz.schemas.wealth.market.major_indices_intraday import MajorIndicesIntradayResponseDto
from src.biz.services.wealth.config.strategy_config_models import (
    StrategyConfigNotFoundError,
    StrategyConfigValidationError,
)
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader
from src.foundation.clients.local_lake.major_index_mins_reader import IndexMinuteReaderError, MajorIndexMinsLakeReader


logger = logging.getLogger(__name__)


def build_router(*, lake_root: Path) -> APIRouter:
    router = APIRouter(prefix="/wealth/market/major-indices", tags=["wealth-market"])

    @router.get("/intraday", response_model=MajorIndicesIntradayResponseDto)
    def get_major_indices_intraday(
        trade_date: Annotated[str, Query(alias="tradeDate", pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")],
        _user: Annotated[AuthenticatedUser | None, Depends(require_quote_access)],
    ) -> MajorIndicesIntradayResponseDto:
        try:
            day = date.fromisoformat(trade_date)
        except ValueError as exc:
            raise WebAppError(status_code=422, code="validation_error", message="交易日不合法。") from exc

        try:
            return query_major_indices_intraday(
                MajorIndexMinsLakeReader(lake_root), IndexDailyLakeReader(lake_root), trade_date=day,
            )
        except StrategyConfigNotFoundError as exc:
            raise WebAppError(status_code=500, code="MI_CONFIG_MISSING", message="主要指数配置缺失。") from exc
        except StrategyConfigValidationError as exc:
            raise WebAppError(status_code=500, code="MI_CONFIG_INVALID", message="主要指数配置无效。") from exc
        except IndexMinuteReaderError as exc:
            logger.exception("主要指数五分钟行情读取失败，交易日 %s", day)
            raise WebAppError(status_code=500, code="MI_QUERY_FAILED", message="主要指数分时行情读取失败。") from exc

    return router
