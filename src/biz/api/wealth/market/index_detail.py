from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
import re
from time import monotonic

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from src.app.auth.dependencies import require_quote_access
from src.app.auth.domain import AuthenticatedUser
from src.app.dependencies import get_db_session
from src.app.exceptions import WebAppError
from src.biz.queries.realtime_index_rt_min_query_service import read_index_time_share_capability
from src.foundation.realtime import RealtimeStateStore
from src.biz.queries.wealth.market.index_detail.index_detail_dg_constituents import IndexDetailDgConstituents
from src.biz.queries.wealth.market.index_detail.index_detail_page_query_service import (
    IndexDetailPageQueryService,
)
from src.biz.queries.wealth.market.index_detail.index_detail_weights_query_service import (
    IndexDetailWeightsQueryService,
)
from src.biz.schemas.wealth.market.index_detail import (
    IndexDetailDailyKlineResponseDto,
    IndexDetailKlineResponseDto,
    IndexDetailPageInitResponseDto,
    IndexDetailWeightsResponseDto,
)
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailNotFoundError,
    IndexDetailQueryError,
    IndexDetailRequestError,
    IndexDetailUniverseService,
)
from src.foundation.clients.local_lake.index_daily_basic_reader import IndexDailyBasicLakeReader
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader

_ISO_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _validate_query_shape(request: Request, *, allowed: set[str]) -> None:
    supplied = [key for key, _value in request.query_params.multi_items()]
    unknown = sorted(set(supplied) - allowed)
    if unknown:
        raise IndexDetailRequestError(f"不支持的查询参数：{', '.join(unknown)}")
    duplicated = sorted(key for key in set(supplied) if supplied.count(key) > 1)
    if duplicated:
        raise IndexDetailRequestError(f"查询参数不能重复：{', '.join(duplicated)}")


def _parse_date(raw_value: str | None, *, field_name: str) -> date | None:
    if raw_value is None:
        return None
    if not _ISO_DATE_PATTERN.fullmatch(raw_value):
        raise IndexDetailRequestError(f"{field_name} 必须是 YYYY-MM-DD")
    try:
        return date.fromisoformat(raw_value)
    except ValueError as exc:
        raise IndexDetailRequestError(f"{field_name} 不是有效日期") from exc


def _parse_limit(raw_value: str | None) -> int:
    value = "300" if raw_value is None else raw_value
    if not value.isdigit():
        raise IndexDetailRequestError("limit 必须是整数")
    limit = int(value)
    if limit < 1 or limit > 500:
        raise IndexDetailRequestError("limit 必须在 1 到 500 之间")
    return limit


def _normalize_ts_code(raw_value: str | None) -> str:
    return IndexDetailUniverseService.normalize_ts_code(raw_value)


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, IndexDetailRequestError):
        raise WebAppError(status_code=400, code="ID_REQUEST_INVALID", message=str(exc)) from exc
    if isinstance(exc, IndexDetailNotFoundError):
        raise WebAppError(status_code=404, code="ID_NOT_FOUND", message=str(exc)) from exc
    if isinstance(exc, IndexDetailQueryError):
        raise WebAppError(status_code=500, code="ID_QUERY_FAILED", message=str(exc)) from exc
    raise WebAppError(status_code=500, code="ID_QUERY_FAILED", message="指数详情查询失败") from exc


def build_router(
    *, daily_lake: IndexDailyLakeReader | None = None,
    daily_basic_lake: IndexDailyBasicLakeReader | None = None,
    dg_constituents: IndexDetailDgConstituents | None = None,
    run_daily_kline: Callable[..., Awaitable[bytes]] | None = None,
    run_period_kline: Callable[..., Awaitable[bytes]] | None = None,
    period_enabled: Callable[[Request], bool] | None = None,
    minute_read_store: Callable[..., RealtimeStateStore] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/wealth/market/index-detail", tags=["wealth-market"])

    @router.get("/page-init", response_model=IndexDetailPageInitResponseDto)
    def get_index_detail_page_init(
        request: Request,
        ts_code: str | None = Query(default=None, alias="tsCode"),
        trade_date: str | None = Query(default=None, alias="tradeDate"),
        _user: AuthenticatedUser | None = Depends(require_quote_access),
        session: Session = Depends(get_db_session),
        minute_store: RealtimeStateStore | None = Depends(minute_read_store or (lambda: None)),
    ) -> IndexDetailPageInitResponseDto:
        try:
            _validate_query_shape(request, allowed={"tsCode", "tradeDate"})
            service = IndexDetailPageQueryService(
                time_share_enabled=(lambda code: read_index_time_share_capability(minute_store, code))
                if minute_store is not None else None,
                weekly_monthly_enabled=bool(run_period_kline and period_enabled and period_enabled(request)),
                daily_lake=daily_lake,
                daily_basic_lake=daily_basic_lake,
                dg_constituents=dg_constituents,
            )
            return service.build_page_init(
                session, ts_code=_normalize_ts_code(ts_code), trade_date=_parse_date(trade_date, field_name="tradeDate"),
            )
        except Exception as exc:  # noqa: BLE001
            _raise_http_error(exc)
            raise AssertionError("unreachable")

    @router.get(
        "/kline",
        response_model=IndexDetailDailyKlineResponseDto | IndexDetailKlineResponseDto,
    )
    async def get_index_detail_kline(
        request: Request,
        ts_code: str | None = Query(default=None, alias="tsCode"),
        period: str | None = Query(default=None),
        end_date: str | None = Query(default=None, alias="endDate"),
        limit: str | None = Query(default=None),
        _user: AuthenticatedUser | None = Depends(require_quote_access),
    ) -> Response:
        return await query_kline_response(
            request, ts_code=ts_code, period=period, end_date=end_date,
            limit=limit, run_daily_kline=run_daily_kline,
            run_period_kline=run_period_kline, period_enabled=period_enabled,
        )

    @router.get("/weights", response_model=IndexDetailWeightsResponseDto)
    def get_index_detail_weights(
        request: Request,
        ts_code: str | None = Query(default=None, alias="tsCode"),
        trade_date: str | None = Query(default=None, alias="tradeDate"),
        _user: AuthenticatedUser | None = Depends(require_quote_access),
        session: Session = Depends(get_db_session),
    ) -> IndexDetailWeightsResponseDto:
        try:
            _validate_query_shape(request, allowed={"tsCode", "tradeDate"})
            service = IndexDetailWeightsQueryService(daily_lake=daily_lake, dg_constituents=dg_constituents)
            return service.build_weights(
                session, ts_code=_normalize_ts_code(ts_code), trade_date=_parse_date(trade_date, field_name="tradeDate"),
            )
        except Exception as exc:  # noqa: BLE001
            _raise_http_error(exc)
            raise AssertionError("unreachable")

    return router


async def query_kline_response(
    request: Request, *, ts_code: str | None, period: str | None,
    end_date: str | None, limit: str | None,
    run_daily_kline: Callable[..., Awaitable[bytes]] | None,
    run_period_kline=None, period_enabled=None, project=None,
):
    arrived_at = monotonic()
    try:
        requested_period = "day" if period is None else period
        _validate_query_shape(request, allowed={"tsCode", "period", "endDate", "limit"})
        params = dict(
            ts_code=_normalize_ts_code(ts_code), period=requested_period,
            end_date=_parse_date(end_date, field_name="endDate"), limit=_parse_limit(limit),
        )
        if params["period"] in ("week", "month"):
            if run_period_kline is None or period_enabled is None or not period_enabled(request):
                raise IndexDetailRequestError("当前环境未启用指数周月线")
            body = await run_period_kline(request, arrived_at=arrived_at, project=project, **params)
            return Response(content=body, media_type="application/json")
        if params["period"] != "day":
            raise IndexDetailRequestError("指数详情只支持 period=day、week 或 month")
        if run_daily_kline is None:
            raise IndexDetailQueryError(f"{params['ts_code']} 日线指标运行环境未装配")
        body = await run_daily_kline(request, arrived_at=arrived_at, project=project, **params)
        return Response(content=body, media_type="application/json")
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)
        raise AssertionError("unreachable")
