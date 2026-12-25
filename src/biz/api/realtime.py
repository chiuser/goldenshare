from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from src.app.auth.dependencies import require_quote_access
from src.app.auth.domain import AuthenticatedUser
from src.app.dependencies import get_db_session, get_index_minute_read_store, get_realtime_state_store
from src.app.exceptions import WebAppError
from src.biz.queries.realtime_index_rt_min_query_service import (
    IndexMinuteNotEnabled, RealtimeIndexRtMinQueryService,
)
from src.biz.schemas.realtime import IndexRtMinResponse
from src.biz.queries.realtime_index_rt_daily_query_service import RealtimeIndexRtDailyQueryService
from src.biz.queries.realtime_stock_rt_daily_query_service import (
    RealtimeQueryValidationError,
    RealtimeStockRtDailyQueryService,
)
from src.biz.queries.realtime_stock_rt_min_query_service import (
    RealtimeStockRtMinQueryService,
    RealtimeStockRtMinQueryValidationError,
)
from src.biz.schemas.realtime import IndexRtDailyResponse, StockRtDailySnapshotResponse, StockRtMinSnapshotResponse
from src.foundation.realtime import RealtimeFeedUnavailable, RealtimeStateStore, RealtimeStateStoreUnavailable


router = APIRouter(prefix="/realtime", tags=["realtime"])


@router.get("/stock-rt-daily", response_model=StockRtDailySnapshotResponse)
def get_stock_rt_daily_snapshot(
    ts_codes: str | None = Query(default=None),
    _user: AuthenticatedUser | None = Depends(require_quote_access),
    session: Session = Depends(get_db_session),
    store: RealtimeStateStore = Depends(get_realtime_state_store),
) -> StockRtDailySnapshotResponse:
    try:
        return RealtimeStockRtDailyQueryService(store=store).build_snapshot(session, ts_codes=ts_codes)
    except RealtimeQueryValidationError as exc:
        raise WebAppError(status_code=400, code=exc.code, message=exc.message) from exc
    except RealtimeFeedUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_FEED_UNAVAILABLE", message=str(exc)) from exc
    except RealtimeStateStoreUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_STATE_UNAVAILABLE", message=str(exc)) from exc


@router.get("/stock-rt-min", response_model=StockRtMinSnapshotResponse)
def get_stock_rt_min_snapshot(
    request: Request,
    freq: str | None = Query(default=None),
    ts_codes: str | None = Query(default=None),
    _user: AuthenticatedUser | None = Depends(require_quote_access),
    session: Session = Depends(get_db_session),
    store: RealtimeStateStore = Depends(get_realtime_state_store),
) -> StockRtMinSnapshotResponse:
    unsupported_params = sorted({"limit", "offset"}.intersection(request.query_params.keys()))
    if unsupported_params:
        joined_params = ", ".join(unsupported_params)
        raise WebAppError(status_code=400, code="UNSUPPORTED_QUERY_PARAM", message=f"实时分钟查询不支持参数：{joined_params}")
    try:
        return RealtimeStockRtMinQueryService(store=store).build_snapshot(session, freq=freq, ts_codes=ts_codes)
    except RealtimeStockRtMinQueryValidationError as exc:
        raise WebAppError(status_code=400, code=exc.code, message=exc.message) from exc
    except RealtimeFeedUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_FEED_UNAVAILABLE", message=str(exc)) from exc
    except RealtimeStateStoreUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_STATE_UNAVAILABLE", message=str(exc)) from exc


@router.get("/index-rt-min", response_model=IndexRtMinResponse)
def get_index_rt_min_snapshot(
    request: Request,
    response: Response,
    ts_code: str | None = Query(default=None),
    _user: AuthenticatedUser | None = Depends(require_quote_access),
    store: RealtimeStateStore = Depends(get_index_minute_read_store),
) -> IndexRtMinResponse:
    response.headers["Cache-Control"] = "no-store"
    if set(request.query_params) - {"ts_code"}:
        raise WebAppError(status_code=400, code="UNSUPPORTED_QUERY_PARAM", message="仅支持 ts_code")
    if len(request.query_params.getlist("ts_code")) > 1:
        raise WebAppError(status_code=400, code="INVALID_TS_CODE", message="一次只能查询一只指数")
    try:
        return RealtimeIndexRtMinQueryService(store=store).build_snapshot(ts_code)
    except RealtimeQueryValidationError as exc:
        raise WebAppError(status_code=400, code=exc.code, message=exc.message) from exc
    except IndexMinuteNotEnabled as exc:
        raise WebAppError(status_code=404, code="INDEX_MINUTE_NOT_ENABLED", message=str(exc)) from exc
    except RealtimeFeedUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_FEED_UNAVAILABLE", message=str(exc)) from exc
    except RealtimeStateStoreUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_STATE_UNAVAILABLE", message="指数分钟行情暂不可用") from exc


@router.get("/index-rt-daily", response_model=IndexRtDailyResponse)
def get_index_rt_daily_snapshot(
    response: Response,
    ts_codes: str | None = Query(default=None),
    _user: AuthenticatedUser | None = Depends(require_quote_access),
    session: Session = Depends(get_db_session),
    store: RealtimeStateStore = Depends(get_realtime_state_store),
) -> IndexRtDailyResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return RealtimeIndexRtDailyQueryService(store=store).build_snapshot(session, ts_codes=ts_codes)
    except RealtimeQueryValidationError as exc:
        raise WebAppError(status_code=400, code=exc.code, message=exc.message) from exc
    except RealtimeFeedUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_FEED_UNAVAILABLE", message="首页指数名单不可用") from exc
    except RealtimeStateStoreUnavailable as exc:
        raise WebAppError(status_code=503, code="REALTIME_STATE_UNAVAILABLE", message="指数行情暂不可用") from exc
