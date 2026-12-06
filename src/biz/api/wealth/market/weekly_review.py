from collections.abc import Callable
from datetime import datetime
import logging
from time import monotonic
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.weekly_review.major_index_trend_query import query_major_index_trend
from src.biz.schemas.wealth.market.weekly_review import WeeklyIndexTrendResponse
from src.biz.services.wealth.config import StrategyConfigNotFoundError, StrategyConfigValidationError
from src.foundation.clients.local_lake.index_weekly_review_reader import IndexWeeklyReviewReadError, IndexWeeklyReviewReader
from src.foundation.clients.reference_data import ReferenceDataReadError

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_REQUEST_SECONDS = 5.0
_logger = logging.getLogger(__name__)


def build_router(
    *, reader: IndexWeeklyReviewReader, auth_dependency: Callable, error_factory: Callable[..., Exception],
    clock: Callable[[], datetime],
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market/weekly-review", tags=["wealth-market"])

    @router.get("/major-index-trend", response_model=WeeklyIndexTrendResponse)
    def get_major_index_trend(
        request: Request, response: Response, _user=Depends(auth_dependency),
    ) -> WeeklyIndexTrendResponse:
        started = monotonic()
        response.headers["Cache-Control"] = "no-store"
        try:
            return query_major_index_trend(
                reader, now=clock().astimezone(_SHANGHAI), deadline=started + _REQUEST_SECONDS,
            )
        except (IndexWeeklyReviewReadError, ReferenceDataReadError, StrategyConfigNotFoundError,
                StrategyConfigValidationError, TimeoutError) as exc:
            _logger.warning(
                "主要指数周走势读取失败 request_id=%s elapsed_ms=%.1f: %s",
                getattr(request.state, "request_id", None), (monotonic() - started) * 1000,
                " ".join([str(exc), *getattr(exc, "__notes__", ())]),
            )
            raise error_factory(
                status_code=503, code="WEALTH_WEEKLY_REVIEW_SOURCE_UNAVAILABLE",
                message="主要指数周走势暂不可读取",
            ) from exc

    return router
