from __future__ import annotations

from collections.abc import Callable
from datetime import date

from goldenshare_technical_indicators.errors import SourceReadError
from sqlalchemy.orm import Session

from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContextQuery
from src.biz.queries.wealth.market.index_detail.index_detail_dg_constituents import IndexDetailDgConstituents
from src.biz.queries.wealth.market.index_detail.index_detail_query import IndexDetailQuery
from src.biz.schemas.wealth.market.index_detail import (
    IndexDetailCapabilitiesDto,
    IndexDetailChartDefaultsDto,
    IndexDetailConstituentBreadthDto,
    IndexDetailIdentityDto,
    IndexDetailNineTurnPeriod,
    IndexDetailPageInitResponseDto,
)
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import (
    build_daily_basic,
    build_identity,
    build_page_context,
    build_quote,
)
from src.biz.services.wealth.market.index_detail.index_detail_status_resolver import IndexDetailStatusResolver
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailNotFoundError,
    IndexDetailQueryError,
    IndexDetailUniverseService,
)
from src.foundation.clients.local_lake.index_daily_basic_reader import (
    IndexDailyBasicLakeReader,
    IndexDailyBasicLakeSourceError,
)
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader, IndexDailyLakeSourceError
from src.foundation.clients.technical_indicator_stock_daily import dg_index_daily_origin
from src.foundation.config.local_minute_capability import (
    SUPPORTED_MINUTE_FREQS,
    resolve_index_minute_capability,
)
from src.foundation.config.settings import get_settings


_DAILY_BASIC_FIELDS = ("pe", "pe_ttm", "pb", "turnover_rate", "float_mv", "total_mv")


class IndexDetailPageQueryService:
    """Assemble the index-detail page initialization contract."""

    def __init__(
        self, *, weekly_monthly_enabled: bool = False, daily_lake: IndexDailyLakeReader | None = None,
        daily_basic_lake: IndexDailyBasicLakeReader | None = None,
        dg_constituents: IndexDetailDgConstituents | None = None,
        time_share_enabled: Callable[[str], bool] | None = None,
    ) -> None:
        self._universe_service = IndexDetailUniverseService()
        self._context_query = MarketPageContextQuery()
        self._query = IndexDetailQuery()
        self._status_resolver = IndexDetailStatusResolver()
        self._weekly_monthly_enabled = weekly_monthly_enabled
        self._daily_lake = daily_lake
        self._daily_basic_lake = daily_basic_lake
        self._dg_constituents = dg_constituents
        self._time_share_enabled = time_share_enabled

    def build_page_init(self, session: Session, *, ts_code: str,
                        trade_date: date | None) -> IndexDetailPageInitResponseDto:
        return self.query_page_init(session, ts_code=ts_code, trade_date=trade_date)[0]

    def query_page_init(
        self,
        session: Session,
        *,
        ts_code: str,
        trade_date: date | None,
    ) -> tuple[IndexDetailPageInitResponseDto, int, int]:
        self._universe_service.require_supported(ts_code)
        if self._daily_lake is None:
            identity = self._require_identity(self._query.load_identity(session, ts_code=ts_code), ts_code)
            context = self._context_query.resolve_context(
                session, market="CN_A", requested_trade_date=trade_date,
            )
            quote_row = self._query.load_latest_quote(
                session, ts_code=ts_code, expected_trade_date=context.trade_date,
            )
        else:
            try:
                identity = self._require_identity(self._daily_lake.index_identity(ts_code), ts_code)
                context = self._context_query.resolve_local_context(
                    self._daily_lake, market="CN_A", requested_trade_date=trade_date,
                )
                quote_row = self._daily_lake.latest_daily_quote(
                    ts_code, start=dg_index_daily_origin(ts_code), end=context.trade_date,
                )
            except (IndexDailyLakeSourceError, SourceReadError) as exc:
                raise IndexDetailQueryError(f"{ts_code} 读取 DG 指数行情失败") from exc
        if quote_row is None:
            data_status = self._status_resolver.resolve(
                expected_trade_date=context.trade_date,
                observed_trade_date=None,
                empty=True,
                partial=False,
            )
            return IndexDetailPageInitResponseDto(
                pageContext=build_page_context(context),
                asOfTradeDate=None,
                index=identity,
                quote=None,
                dailyBasic=None,
                constituentBreadth=None,
                chartDefaults=self._build_chart_defaults(),
                capabilities=self._build_capabilities(weekly_monthly_enabled=self._weekly_monthly_enabled),
                dataStatus=data_status,
            ), 0, 0

        as_of_trade_date = quote_row["trade_date"]
        vol, amount = quote_row["vol"], quote_row["amount"]
        quote_missing_count = sum(value is None for value in (vol, amount))

        if self._daily_lake is None:
            daily_basic_row = self._query.load_daily_basic(session, ts_code=ts_code, trade_date=as_of_trade_date)
        else:
            if self._daily_basic_lake is None:
                raise IndexDetailQueryError("本机 DG 指数每日指标来源未配置。")
            try:
                daily_basic_row = self._daily_basic_lake.read_daily_basic(ts_code, trade_date=as_of_trade_date)
            except IndexDailyBasicLakeSourceError as exc:
                raise IndexDetailQueryError(str(exc)) from exc
        daily_basic_missing_count = (
            len(_DAILY_BASIC_FIELDS)
            if daily_basic_row is None
            else sum(1 for field_name in _DAILY_BASIC_FIELDS if daily_basic_row.get(field_name) is None)
        )

        if self._daily_lake is None:
            weight_trade_date = self._query.load_weight_trade_date(
                session, ts_code=ts_code, contribution_trade_date=as_of_trade_date,
            )
            breadth_counts = self._query.load_breadth(
                session, ts_code=ts_code, contribution_trade_date=as_of_trade_date,
                weight_trade_date=weight_trade_date,
            ) if weight_trade_date is not None else None
        else:
            if self._dg_constituents is None:
                raise IndexDetailQueryError("本机 DG 指数成分来源未配置。")
            weight_trade_date, constituents = self._dg_constituents.load_dg_constituents(
                ts_code, trade_date=as_of_trade_date,
            )
            changes = [row["pct_chg"] for row in constituents if row["pct_chg"] is not None]
            breadth_counts = {
                "total_count": len(constituents),
                "matched_count": len(changes),
                "up_count": sum(change > 0 for change in changes),
                "flat_count": sum(change == 0 for change in changes),
                "down_count": sum(change < 0 for change in changes),
            }
        breadth = None
        breadth_missing_count: int | None = None
        if weight_trade_date is not None and breadth_counts is not None:
            breadth_missing_count = breadth_counts["total_count"] - breadth_counts["matched_count"]
            if (
                breadth_counts["up_count"] + breadth_counts["flat_count"] + breadth_counts["down_count"]
                != breadth_counts["matched_count"]
                or breadth_counts["matched_count"] + breadth_missing_count != breadth_counts["total_count"]
            ):
                raise ValueError("constituent breadth count invariant failed")
            breadth_status = self._status_resolver.resolve(
                expected_trade_date=as_of_trade_date,
                observed_trade_date=as_of_trade_date,
                empty=False,
                partial=False,
            )
            breadth = IndexDetailConstituentBreadthDto(
                tradeDate=as_of_trade_date,
                weightTradeDate=weight_trade_date,
                upCount=breadth_counts["up_count"],
                flatCount=breadth_counts["flat_count"],
                downCount=breadth_counts["down_count"],
                totalConstituentCount=breadth_counts["total_count"],
                matchedCount=breadth_counts["matched_count"],
                missingCount=breadth_missing_count,
                dataStatus=breadth_status,
            )

        partial = (
            quote_missing_count > 0
            or daily_basic_missing_count > 0
            or weight_trade_date is None
        )
        data_status = self._status_resolver.resolve(
            expected_trade_date=context.trade_date,
            observed_trade_date=as_of_trade_date,
            empty=False,
            partial=partial,
        )
        time_share = (
            trade_date is None and ts_code.endswith((".SH", ".SZ"))
            and self._time_share_enabled is not None and self._time_share_enabled(ts_code)
        )
        return IndexDetailPageInitResponseDto(
            pageContext=build_page_context(context),
            asOfTradeDate=as_of_trade_date,
            index=identity,
            quote=build_quote(quote_row, vol=vol, amount=amount),
            dailyBasic=build_daily_basic(daily_basic_row) if daily_basic_row is not None else None,
            constituentBreadth=breadth,
            chartDefaults=self._build_chart_defaults(time_share=time_share),
            capabilities=self._build_capabilities(
                weekly_monthly_enabled=self._weekly_monthly_enabled, time_share=time_share,
            ),
            dataStatus=data_status,
        ), quote_missing_count, daily_basic_missing_count

    def _build_chart_defaults(self, *, time_share: bool = False) -> IndexDetailChartDefaultsDto:
        capability = resolve_index_minute_capability(get_settings())
        available_periods = ["day"]
        if self._weekly_monthly_enabled:
            available_periods.extend(["week", "month"])
        if capability.enabled:
            available_periods.extend(["m1", "m5", "m15", "m30", "m60", "m90", "m120"])
        if time_share:
            available_periods.append("timeShare")
        return IndexDetailChartDefaultsDto(
            defaultPeriod="day",
            availablePeriods=available_periods,  # type: ignore[arg-type]
            availableMainOverlays=["MA", "BOLL", "TREND_CHANNEL"],
            availableIndicatorTabs=["VOL", "amount", "MA", "MACD", "KDJ", "BOLL"],
        )

    @staticmethod
    def _build_capabilities(*, weekly_monthly_enabled: bool = False, time_share: bool = False) -> IndexDetailCapabilitiesDto:
        capability = resolve_index_minute_capability(get_settings())
        nine_turn_periods: list[IndexDetailNineTurnPeriod] = ["day"]
        if capability.enabled:
            nine_turn_periods.extend(["5", "15", "30", "60", "90", "120"])
        return IndexDetailCapabilitiesDto(
            supportsTimeShare=time_share,
            supportsWeeklyMonthly=weekly_monthly_enabled,
            supportsMinute=capability.enabled,
            minuteFrequencies=list(SUPPORTED_MINUTE_FREQS) if capability.enabled else [],
            supportsTrendChannel=True,
            supportsNineTurn=True,
            nineTurnPeriods=nine_turn_periods,
            supportsTechnicalConclusion=False,
            supportsTradePlanEntry=True,
        )

    @staticmethod
    def _require_identity(identity_row: dict | None, ts_code: str) -> IndexDetailIdentityDto:
        if identity_row is None:
            raise IndexDetailNotFoundError(f"未找到指数身份：{ts_code}")
        try:
            return build_identity(identity_row)
        except ValueError as exc:
            raise IndexDetailNotFoundError(f"指数身份缺少名称：{ts_code}") from exc
