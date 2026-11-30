from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

from sqlalchemy.orm import Session

from src.biz.queries.wealth.market.context.market_page_context_query import (
    MarketPageContextQuery,
)
from src.biz.queries.wealth.market.stock_detail.stock_detail_query import StockDetailQuery
from src.biz.schemas.wealth.market.stock_detail import (
    StockChartDefaultsDto,
    StockDetailCapabilitiesDto,
    StockDetailDebugInfoDto,
    StockDetailPageInitResponseDto,
    StockDetailStockIdentityDto,
    StockDetailUserActionsDto,
)
from src.biz.services.wealth.market.stock_detail.stock_detail_field_mapper import build_page_context
from src.biz.services.wealth.market.stock_detail.stock_daily_kline_contracts import (
    StockDailyKlineInput, StockDailyKlinePage, StockDailyKlineRequest, StockDailyKlineRow,
)

from src.foundation.config.local_minute_capability import (
    SUPPORTED_MINUTE_FREQS,
    resolve_local_minute_capability,
)
from src.foundation.config.settings import get_settings
from src.foundation.clients.local_lake.reference_data_reader import (
    STOCK_BASIC_LOCATION, TRADE_CALENDAR_LOCATION,
)
from src.foundation.clients.reference_data import ReferenceData, SecurityReferenceRow, local_reference_data
from src.foundation.models.core_serving.security_serving import Security


class StockDetailNotFoundError(ValueError):
    """Raised when the requested stock does not exist in the serving master."""


class StockDetailQueryService:
    """Assemble wealth stock detail responses from serving facts."""

    def __init__(self, reference_data: ReferenceData | None = None, *, period_capabilities=()) -> None:
        self._reference_data = reference_data
        self._period_capabilities = period_capabilities
        self._context_query = MarketPageContextQuery()
        self._query = StockDetailQuery()

    def build_page_init(
        self,
        session: Session | None,
        *,
        ts_code: str,
        trade_date: date | None,
        debug: bool,
    ) -> StockDetailPageInitResponseDto:
        context = self._context_query.resolve_context(
            session, market="CN_A", requested_trade_date=trade_date, reference_data=self._reference_data,
        )
        security = self.load_security_or_raise(session, ts_code=ts_code)
        chart_defaults, capabilities = self._page_options()
        return StockDetailPageInitResponseDto(
            pageContext=build_page_context(context),
            stock=self._to_stock_identity(security),
            chartDefaults=chart_defaults,
            capabilities=capabilities,
            debugInfo=StockDetailDebugInfoDto(
                sourceTables=(
                    [STOCK_BASIC_LOCATION, TRADE_CALENDAR_LOCATION]
                    if self._reference_data is not None or local_reference_data(session) is not None
                    else ["core_serving.security_serving", "core_serving.trade_calendar"]
                ),
                query={"tsCode": ts_code, "expectedTradeDate": context.trade_date.isoformat()},
            ) if debug else None,
        )

    def _page_options(self) -> tuple[StockChartDefaultsDto, StockDetailCapabilitiesDto]:
        minute_capability = resolve_local_minute_capability(get_settings())

        return (
            StockChartDefaultsDto(
                availablePeriods=["day", *self._period_capabilities],
                availableMainOverlays=["MA", "BOLL", "TREND_CHANNEL"],
            ),
            StockDetailCapabilitiesDto(
                userActions=StockDetailUserActionsDto(alert=True, tradePlan=True),
                supportsMinute=minute_capability.enabled,
                minuteFrequencies=list(SUPPORTED_MINUTE_FREQS) if minute_capability.enabled else [],
                supportsNineTurn=True,
                supportsTrendChannel=True,
                supportsWeeklyMonthly=bool(self._period_capabilities),
                nineTurnPeriods=["day", *self._period_capabilities,
                                 *(["30", "60", "90", "120"] if minute_capability.enabled else [])],
            ),
        )

    def resolve_kline_input(
        self, session: Session | None, request: StockDailyKlineRequest, *,
        remaining_seconds: Callable[[], float] | None = None,
    ) -> StockDailyKlineInput:
        context = self._context_query.resolve_context(
            session, market="CN_A", requested_trade_date=request.end_date or request.trade_date,
            timeout_seconds=remaining_seconds() if remaining_seconds is not None else None,
            reference_data=self._reference_data,
        )
        security = self.load_security_or_raise(
            session, ts_code=request.ts_code,
            timeout_seconds=remaining_seconds() if remaining_seconds is not None else None,
        )
        query_end_date = request.end_date or context.trade_date
        return StockDailyKlineInput(request, context, security.ts_code, security.name, query_end_date, ())

    @staticmethod
    def with_kline_page(source: StockDailyKlineInput, page: StockDailyKlinePage) -> StockDailyKlineInput:
        # Strict indexing distinguishes a missing column from a legitimate SQL NULL.
        bars = tuple(StockDailyKlineRow(
            trade_date=row["trade_date"],
            open_qfq=None, high_qfq=None, low_qfq=None, close_qfq=None, vol=None, amount=None,
            **{name: None if row[name] is None else float(row[name]) for name in (
                "pre_close", "change", "pct_chg", "turnover_rate", "volume_ratio",
            )},
        ) for row in page.rows)
        return replace(source, bars=bars, next_end_date=page.next_end_date)

    def load_security_or_raise(
        self, session: Session | None, *, ts_code: str, timeout_seconds: float | None = None,
    ) -> Security | SecurityReferenceRow:
        if self._reference_data is not None:
            security = self._reference_data.security.get(ts_code=ts_code, timeout_seconds=timeout_seconds)
        else:
            security = self._query.load_security(session, ts_code=ts_code, timeout_seconds=timeout_seconds)
        if security is None:
            raise StockDetailNotFoundError(f"未找到股票标的：{ts_code}")
        return security

    @staticmethod
    def _to_stock_identity(security: Security | SecurityReferenceRow) -> StockDetailStockIdentityDto:
        tags = [value for value in [security.industry, security.area] if value]
        return StockDetailStockIdentityDto(
            tsCode=security.ts_code,
            symbol=security.symbol,
            name=security.name,
            market=security.market,
            exchange=security.exchange,
            industry=security.industry,
            area=security.area,
            listStatus=security.list_status,
            tags=tags,
        )
