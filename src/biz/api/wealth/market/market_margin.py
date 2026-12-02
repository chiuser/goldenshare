from collections.abc import Callable
from datetime import datetime
import logging
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.market_margin.market_margin_query import query_market_margin
from src.biz.schemas.wealth.market.market_margin import MarketMarginResponseDto, MarketMarginWindow
from src.foundation.clients.local_lake.market_margin_reader import MarketMarginLakeReader, MarketMarginReadError
from src.foundation.clients.reference_data import ReferenceDataReadError

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_LOG = logging.getLogger(__name__)


def build_router(
    *, reader: MarketMarginLakeReader, auth_dependency: Callable, error_factory: Callable[..., Exception],
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market", tags=["wealth-market"])

    @router.get("/market-margin", response_model=MarketMarginResponseDto)
    def get_market_margin(
        request: Request, response: Response, window: MarketMarginWindow = "overview",
        _user=Depends(auth_dependency),
    ) -> MarketMarginResponseDto:
        response.headers["Cache-Control"] = "no-store"
        request_id = getattr(request.state, "request_id", None)
        try:
            return query_market_margin(
                reader, today=datetime.now(_SHANGHAI).date(), window=window, request_id=request_id,
            )
        except (MarketMarginReadError, ReferenceDataReadError, TimeoutError) as exc:
            _LOG.warning("本地沪深两融读取失败 request_id=%s window=%s error=%s", request_id, window, exc)
            raise error_factory(
                status_code=503, code="WEALTH_MARKET_MARGIN_SOURCE_UNAVAILABLE",
                message="两融数据暂不可读取，请重试",
            ) from exc

    return router
