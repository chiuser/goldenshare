from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from src.biz.queries.wealth.market.major_etf_monitor.major_etf_minute_volume_query import (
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
        request: Request, response: Response, _user=Depends(auth_dependency),
    ) -> MajorEtfMinuteVolumeResponseDto:
        response.headers["Cache-Control"] = "no-store"
        try:
            return query_major_etf_minute_volume(
                reader, now=clock() if clock is not None else datetime.now(_SHANGHAI),
                request_id=getattr(request.state, "request_id", None),
            )
        except (EtfMinuteVolumeReadError, ReferenceDataReadError, TimeoutError, OSError, ValueError) as exc:
            raise error_factory(
                status_code=503,
                code="MAJOR_ETF_MINUTE_VOLUME_SOURCE_UNAVAILABLE",
                message="成交额异动监测暂不可读取",
            ) from exc

    return router
