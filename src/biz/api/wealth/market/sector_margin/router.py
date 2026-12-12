from collections.abc import Callable
from datetime import datetime
import logging
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.sector_margin.sector_margin_query import query_sector_margin
from src.biz.schemas.wealth.market.sector_margin.dto import SectorMarginResponseDto
from src.foundation.clients.local_lake.market_margin_reader import MarketMarginReadError
from src.foundation.clients.local_lake.sector_margin_reader import SectorMarginLakeReader
from src.foundation.clients.reference_data import ReferenceDataReadError

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_LOG = logging.getLogger(__name__)


def build_router(
    *, reader: SectorMarginLakeReader, auth_dependency: Callable, error_factory: Callable[..., Exception],
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market", tags=["wealth-market"])

    @router.get("/sector-margin", response_model=SectorMarginResponseDto)
    def get_sector_margin(
        request: Request, response: Response, _user=Depends(auth_dependency),
    ) -> SectorMarginResponseDto:
        response.headers["Cache-Control"] = "no-store"
        request_id = getattr(request.state, "request_id", None)
        try:
            return query_sector_margin(reader, today=datetime.now(_SHANGHAI).date(), request_id=request_id)
        except (MarketMarginReadError, ReferenceDataReadError, TimeoutError) as exc:
            _LOG.warning("本地板块两融读取失败 request_id=%s error=%s", request_id, exc)
            raise error_factory(
                status_code=503, code="WEALTH_SECTOR_MARGIN_SOURCE_UNAVAILABLE", message="板块两融榜加载失败",
            ) from exc

    return router
