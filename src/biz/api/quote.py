from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.biz.queries.quote_query_service import QuoteQueryService
from src.biz.schemas.quote import (
    QuoteAnnouncementsResponse,
    QuoteRelatedInfoResponse,
)
from src.app.auth.dependencies import require_quote_access
from src.app.auth.domain import AuthenticatedUser
from src.app.dependencies import get_db_session
from src.app.exceptions import WebAppError


router = APIRouter(prefix="/quote", tags=["quote"])


@router.get("/detail/related-info", response_model=QuoteRelatedInfoResponse)
def get_quote_detail_related_info(
    ts_code: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    market: str | None = Query(default=None),
    security_type: str | None = Query(default=None),
    _user: AuthenticatedUser | None = Depends(require_quote_access),
    session: Session = Depends(get_db_session),
) -> QuoteRelatedInfoResponse:
    query_service = QuoteQueryService()
    try:
        instrument = query_service.resolve_instrument(
            session,
            ts_code=ts_code,
            symbol=symbol,
            market=market,
            security_type=security_type,
        )
    except ValueError as exc:
        raise WebAppError(status_code=400, code="INVALID_SYMBOL", message=str(exc)) from exc
    return query_service.build_related_info(session, instrument=instrument)


@router.get("/detail/announcements", response_model=QuoteAnnouncementsResponse)
def get_quote_detail_announcements(
    _user: AuthenticatedUser | None = Depends(require_quote_access),
) -> QuoteAnnouncementsResponse:
    return QuoteQueryService().build_announcements_placeholder()
