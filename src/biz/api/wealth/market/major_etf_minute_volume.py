from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.major_etf_monitor.major_etf_minute_volume_query import (
    InvalidEtfTradeDate,
    query_major_etf_minute_volume,
)
from src.biz.schemas.wealth.market.major_etf_minute_volume import MajorEtfMinuteVolumeResponseDto
from src.foundation.clients.local_lake.etf_minute_volume_reader import (
    EtfMinuteVolumeLakeReader,
    EtfMinuteVolumeReadError,
)
from src.foundation.clients.reference_data import ReferenceDataReadError

_SHANGHAI = ZoneInfo("Asia/Shanghai")


def build_router(
    *,
    reader: EtfMinuteVolumeLakeReader,
    auth_dependency: Callable,
    error_factory: Callable[..., Exception],
    clock: Callable[[], datetime] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market", tags=["wealth-market"])

    @router.get("/major-etf-monitor/minute-volume", response_model=MajorEtfMinuteVolumeResponseDto)
    def get_major_etf_minute_volume(
        request: Request, response: Response, tradeDate: str | None = None, _user=Depends(auth_dependency),
    ) -> MajorEtfMinuteVolumeResponseDto:
        response.headers["Cache-Control"] = "no-store"
        trade_date = None
        if tradeDate is not None:
            try:
                trade_date = date.fromisoformat(tradeDate)
                if trade_date.isoformat() != tradeDate:
                    raise ValueError
            except ValueError as exc:
                raise error_factory(
                    status_code=422, code="validation_error", message="复盘日格式应为 YYYY-MM-DD",
                ) from exc
        try:
            return query_major_etf_minute_volume(
                reader, now=clock() if clock is not None else datetime.now(_SHANGHAI),
                trade_date=trade_date, request_id=getattr(request.state, "request_id", None),
            )
        except InvalidEtfTradeDate as exc:
            raise error_factory(status_code=422, code="validation_error", message=str(exc)) from exc
        except (EtfMinuteVolumeReadError, ReferenceDataReadError, TimeoutError, OSError, ValueError) as exc:
            raise error_factory(
                status_code=503,
                code="MAJOR_ETF_MINUTE_VOLUME_SOURCE_UNAVAILABLE",
                message="成交额异动监测暂不可读取",
            ) from exc

    return router
