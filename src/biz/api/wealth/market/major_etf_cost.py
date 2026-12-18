from collections.abc import Callable
from datetime import date
import logging
from time import monotonic

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.major_etf_monitor.major_etf_cost_query import query_major_etf_cost
from src.biz.schemas.wealth.market.major_etf_cost import MajorEtfCostResponseDto
from src.foundation.clients.local_lake.etf_daily_reader import EtfDailyLakeReader, EtfDailyReadError
from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader, EtfMinuteVolumeReadError
from src.foundation.clients.reference_data import ReferenceDataReadError

_logger = logging.getLogger(__name__)


def build_router(
    *, daily: EtfDailyLakeReader, minutes: EtfMinuteVolumeLakeReader,
    auth_dependency: Callable, error_factory: Callable[..., Exception],
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market", tags=["wealth-market"])

    @router.get("/major-etf-monitor/cost", response_model=MajorEtfCostResponseDto)
    def get_major_etf_cost(
        tradeDate: date, request: Request, response: Response, _user=Depends(auth_dependency),
    ) -> MajorEtfCostResponseDto:
        response.headers["Cache-Control"] = "no-store"
        started = monotonic()
        try:
            return query_major_etf_cost(daily, minutes, trade_date=tradeDate)
        except (EtfMinuteVolumeReadError, EtfDailyReadError, ReferenceDataReadError, TimeoutError, OSError) as exc:
            _logger.warning("主要ETF成本估算读取失败 request_id=%s 行情日=%s 耗时_ms=%.1f: %s",
                            getattr(request.state, "request_id", None), tradeDate, (monotonic() - started) * 1000, exc)
            raise error_factory(status_code=503, code="MAJOR_ETF_COST_SOURCE_UNAVAILABLE",
                                message="主要ETF成本估算暂不可读取，请重试") from exc

    return router
