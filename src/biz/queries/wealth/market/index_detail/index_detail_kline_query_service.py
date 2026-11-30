from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from goldenshare_technical_indicators.sources.contracts import CalculationWithSource
from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContextQuery
from src.biz.queries.wealth.market.index_detail.index_detail_query import IndexDetailQuery
from src.biz.schemas.wealth.market.index_detail import IndexDetailDailyKlineResponseDto
from src.biz.services.wealth.market.index_detail.index_daily_kline_service import IndexDailyKlineService
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import require_index_kline_identity
from src.biz.services.wealth.market.index_detail.index_detail_universe import IndexDetailUniverseService
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader


CalculateRecentDaily = Callable[[date, int], CalculationWithSource]


class IndexDetailKlineQueryService:
    """Assemble index daily K-line responses from the selected source."""

    def __init__(self, *, daily_lake: IndexDailyLakeReader | None = None) -> None:
        self._universe_service = IndexDetailUniverseService()
        self._context_query = MarketPageContextQuery()
        self._query = IndexDetailQuery()
        self._daily_lake = daily_lake

    def query_kline(
        self, *, ts_code: str, end_date: date | None, limit: int,
        calculate_recent: CalculateRecentDaily, check_active: Callable[[], None],
    ) -> tuple[IndexDetailDailyKlineResponseDto, int | None]:
        self._universe_service.require_supported(ts_code)
        return self._build_recent_daily_kline(
            ts_code=ts_code, end_date=end_date, limit=limit,
            calculate=calculate_recent, check_active=check_active,
        )

    def _build_recent_daily_kline(
        self, *, ts_code: str, end_date: date | None, limit: int,
        calculate: CalculateRecentDaily, check_active: Callable[[], None],
    ) -> tuple[IndexDetailDailyKlineResponseDto, int | None]:
        check_active()
        identity = require_index_kline_identity(self._daily_lake.index_identity(ts_code), ts_code=ts_code)
        check_active()
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        context = None
        if end_date is None:
            context = self._context_query.resolve_local_context(
                self._daily_lake, market="CN_A", requested_trade_date=None, now=now,
            )
            query_end = context.trade_date
        else:
            query_end = end_date
        calculated = calculate(query_end, limit)
        facts = calculated.source_facts
        page = (IndexDailyKlineService.prepare_calculated_result(ts_code, calculated)
                if calculated.result is not None else None)
        if context is None:
            calendar = tuple((day.trade_date, day.is_open, day.pretrade_date) for day in facts.calendar_days)
            context = self._context_query.resolve_local_context(
                self._daily_lake, market="CN_A", requested_trade_date=end_date, now=now, calendar_rows=calendar,
            )
        check_active()
        return IndexDailyKlineService.assemble(
            context=context, identity=identity, page=page, limit=limit,
            next_end=facts.previous_target_date,
        )

    def resolve_prod_context(self, session: Session, *, ts_code: str, end_date: date | None):
        self._universe_service.require_supported(ts_code)
        identity_row = self._query.load_identity(session, ts_code=ts_code)
        context = self._context_query.resolve_context(session, market="CN_A", requested_trade_date=end_date)
        return context, require_index_kline_identity(identity_row, ts_code=ts_code)

    @staticmethod
    def query_prod_kline(*, context, identity, limit: int, calculate: CalculateRecentDaily):
        end = context.trade_date if context.is_trading_day else context.prev_trade_date
        calculated = calculate(end, limit) if end is not None else None
        page = None
        if calculated is not None and calculated.result is not None:
            page = IndexDailyKlineService.prepare_calculated_result(
                identity.tsCode, calculated, use_source_units=True,
            )
        return IndexDailyKlineService.assemble(
            context=context, identity=identity, page=page, limit=limit,
            next_end=calculated.source_facts.previous_target_date if calculated is not None else None,
        )
