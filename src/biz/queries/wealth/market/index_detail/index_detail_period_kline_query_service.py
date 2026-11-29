from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from goldenshare_technical_indicators.contracts import CalculationResult

from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContext, MarketPageContextQuery
from src.biz.queries.wealth.market.index_detail.index_detail_query import IndexDetailQuery
from src.biz.schemas.wealth.market.index_detail import IndexDetailIndexRefDto
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import require_index_kline_identity
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailQueryError, IndexDetailUniverseService,
)
from src.biz.services.wealth.market.index_detail.index_period_kline_service import IndexPeriodKlineService
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader


@dataclass(frozen=True)
class IndexPeriodPage:
    context: MarketPageContext
    index_ref: IndexDetailIndexRefDto
    rows: tuple[Mapping[str, Any], ...]
    periods: tuple[date, ...]
    cutoffs: tuple[date, ...]
    end: date
    expected: date
    next_end: date | None
    result: CalculationResult | None = None


class IndexDetailPeriodKlineQueryService:
    """Select one index-period page and join the aligned price and indicator result."""

    def __init__(self, *, daily_lake: IndexDailyLakeReader | None = None) -> None:
        self._universe_service = IndexDetailUniverseService()
        self._context_query = MarketPageContextQuery()
        self._query = IndexDetailQuery()
        self._daily_lake = daily_lake
        self._kline_service = IndexPeriodKlineService()

    def resolve_page_context(self, session, *, ts_code, end_date, control):
        self._universe_service.require_supported(ts_code)
        control.check_active()
        if self._daily_lake is None:
            identity_row = self._query.load_identity(session, ts_code=ts_code)
            context = self._context_query.resolve_context(session, market="CN_A", requested_trade_date=end_date)
        else:
            identity_row = self._daily_lake.index_identity(ts_code)
            now = datetime.now(ZoneInfo("Asia/Shanghai"))
            control.check_active()
            calendar = self._daily_lake.calendar_rows(
                end=end_date or now.date(), recent_open_days=2, timeout_seconds=control.work_until - control.clock(),
            )
            context = self._context_query.resolve_local_context(
                None, market="CN_A", requested_trade_date=end_date, now=now, calendar_rows=calendar,
            )
        identity = require_index_kline_identity(identity_row, ts_code=ts_code)
        end = end_date
        if end is None:
            control.check_active()
            quote = self._query.load_latest_quote(session, ts_code=ts_code, expected_trade_date=context.trade_date)
            if quote is None:
                raise IndexDetailQueryError(f"{ts_code} 无可用指数日行情截止日")
            end = quote["trade_date"]
        expected = end if end_date is None or context.is_trading_day else context.prev_trade_date
        return context, identity, end, expected

    def read_page(self, context, identity, end, expected, *, ts_code, period, limit, control, calculate):
        calculation = calculate(end, limit)
        result, facts = calculation.result, calculation.source_facts
        labels = tuple(bar.position for bar in facts.target_bars)
        cutoffs = tuple(bar.trade_date for bar in facts.target_bars)
        ordered = tuple(dict(pre_close=bar.pre_close, change_amount=bar.change_amount, pct_chg=bar.pct_chg)
                        for bar in facts.target_bars)
        control.check_active()
        if any(a >= b for a, b in zip(labels, labels[1:])) or any(a >= b for a, b in zip(cutoffs, cutoffs[1:])):
            raise IndexDetailQueryError(f"{ts_code} {period} 行情日期重复或顺序错误")

        if not ordered:
            if expected is not None:
                if facts.first_available_period is None or end >= facts.first_available_period:
                    raise IndexDetailQueryError(f"{ts_code} {period} 应有行情未读到")
            else:
                expected = end
        else:
            if expected is None or cutoffs[-1] > expected:
                raise IndexDetailQueryError(f"{ts_code} {period} 行情日期与交易日历不一致")
            if cutoffs[-1] < expected:
                if facts.latest_available_date is None or facts.latest_available_date >= expected:
                    raise IndexDetailQueryError(f"{ts_code} {period} 已发布范围内缺少行情")
        return IndexPeriodPage(
            context, IndexDetailIndexRefDto(tsCode=identity.tsCode, name=identity.name),
            ordered, labels, cutoffs, end, expected, facts.previous_target_date, result,
        )

    def query_period_kline(self, page, *, ts_code, period, limit):
        return self._kline_service.assemble(
            ts_code=ts_code, context=page.context, index_ref=page.index_ref, auxiliary_rows=page.rows,
            periods=page.periods, cutoffs=page.cutoffs, end=page.end, expected=page.expected, next_end=page.next_end,
            result=page.result, pct_scale=100 if self._daily_lake is None else 1,
            period=period, start_date=None, limit=limit,
        )
