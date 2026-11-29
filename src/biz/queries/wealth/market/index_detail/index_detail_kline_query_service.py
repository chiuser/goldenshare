from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from time import monotonic
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContextQuery
from src.biz.queries.wealth.market.index_detail.index_detail_query import (
    _KLINE_FIELD_NAMES, IndexDetailQuery,
)
from src.biz.schemas.wealth.market.index_detail import (
    IndexDailyNineTurnDataStatusDto,
    IndexDetailDailyKlineResponse,
    IndexDetailDailyKlineResponseDto,
    IndexDetailIndexRefDto,
    IndexDetailKlineMetaDto,
)
from src.biz.schemas.wealth.market.nine_turn import NineTurnMarkerDto
from src.biz.services.wealth.market.index_detail.compose.nine_turn import (
    build_index_daily_nine_turn_from_serving,
    build_index_daily_nine_turn_status,
)
from src.biz.services.wealth.market.index_detail.index_daily_kline_service import IndexDailyKlineService
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import (
    build_kline_bar, build_page_context, require_index_kline_identity,
)
from src.biz.services.wealth.market.index_detail.index_detail_status_resolver import IndexDetailStatusResolver
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailRequestError,
    IndexDetailUniverseService,
)
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import NineTurnContractError
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader
from src.foundation.config.settings import get_settings
from goldenshare_technical_indicators.sources.contracts import CalculationWithSource


_BASE_REQUIRED_FIELDS = ("open", "high", "low", "close", "pre_close", "change", "pct_change", "vol", "amount")
_TECHNICAL_REQUIRED_FIELDS = (
    "boll_upper_bfq",
    "boll_mid_bfq",
    "boll_lower_bfq",
    "macd_dif_bfq",
    "macd_dea_bfq",
    "macd_bfq",
    "kdj_k_bfq",
    "kdj_d_bfq",
    "kdj_bfq",
)
_MA_FIELDS: tuple[tuple[str, int], ...] = (
    ("ma_bfq_5", 5),
    ("ma_bfq_10", 10),
    ("ma_bfq_20", 20),
    ("ma_bfq_30", 30),
    ("ma_bfq_60", 60),
    ("ma_bfq_90", 90),
    ("ma_bfq_250", 250),
)
CalculateRecentDaily = Callable[[date, int], CalculationWithSource]
_SET_NINE_TURN_STATEMENT_TIMEOUT = text("""
    SELECT set_config(
        'statement_timeout',
        CAST(LEAST(:remaining_ms, COALESCE(NULLIF(CAST(setting AS integer), 0), :remaining_ms)) AS text),
        true
    )
    FROM pg_settings WHERE name = 'statement_timeout'
""")


class IndexDetailKlineQueryService:
    """Assemble index daily K-line responses from the selected source."""

    def __init__(self, *, daily_lake: IndexDailyLakeReader | None = None) -> None:
        self._universe_service = IndexDetailUniverseService()
        self._context_query = MarketPageContextQuery()
        self._query = IndexDetailQuery()
        self._daily_lake = daily_lake
        self._status_resolver = IndexDetailStatusResolver()

    def build_kline(self, session: Session | None, **params) -> IndexDetailDailyKlineResponse:
        return self.query_kline(session, **params)[0]

    def query_kline(
        self,
        session: Session | None,
        *,
        ts_code: str,
        period: str,
        end_date: date | None,
        limit: int,
        calculate_recent: CalculateRecentDaily | None = None,
        check_active: Callable[[], None] | None = None,
        arrived_at: float | None = None,
    ) -> tuple[IndexDetailDailyKlineResponse, int | None]:
        started = monotonic() if arrived_at is None else arrived_at
        if period != "day":
            raise IndexDetailRequestError("指数详情只支持 period=day")
        if limit < 1 or limit > 2000:
            raise IndexDetailRequestError("limit 必须在 1 到 2000 之间")
        self._universe_service.require_supported(ts_code)
        if calculate_recent is not None:
            return self._build_recent_daily_kline(
                ts_code=ts_code, end_date=end_date, limit=limit,
                calculate=calculate_recent, check_active=check_active,
            )
        daily_lake = None if ts_code == "899050.BJ" else self._daily_lake
        history_before = None
        if daily_lake is None:
            identity = require_index_kline_identity(self._query.load_identity(session, ts_code=ts_code), ts_code=ts_code)
            context = self._context_query.resolve_context(session, market="CN_A", requested_trade_date=end_date)
            query_end_date = end_date or context.trade_date
            rows = self._query.load_kline_rows(
                session, ts_code=ts_code, end_date=query_end_date, limit=limit,
            )
        else:
            identity = require_index_kline_identity(daily_lake.index_identity(ts_code), ts_code=ts_code)
            context = self._context_query.resolve_local_context(
                daily_lake, market="CN_A", requested_trade_date=end_date,
            )
            query_end_date = end_date or context.trade_date
            rows, history_before = self._load_lake_rows(
                daily_lake, ts_code=ts_code, end_date=query_end_date, limit=limit,
            )
        observed_trade_date = rows[-1]["trade_date"] if rows else None
        if not rows:
            data_status = self._status_resolver.resolve(
                expected_trade_date=query_end_date,
                observed_trade_date=None,
                empty=True,
                partial=False,
            )
            return IndexDetailDailyKlineResponseDto(
                pageContext=build_page_context(context),
                indexRef=IndexDetailIndexRefDto(tsCode=identity.tsCode, name=identity.name),
                period="day",
                bars=[],
                meta=IndexDetailKlineMetaDto(
                    count=0,
                    limit=limit,
                    startDate=None,
                    endDate=query_end_date,
                ),
                dataStatus=data_status,
                nineTurnMarkers=[],
                nineTurnDataStatus=build_index_daily_nine_turn_status(
                    expected=data_status.expectedTradeDate, observed=None, target_count=0, matched_count=0,
                ),
            ), None

        missing_count = self._count_non_ma_missing(rows)
        ma_missing_after_warmup = self._has_ma_missing_after_effective_history(
            session,
            ts_code=ts_code,
            rows=rows,
            daily_lake=daily_lake,
            history_before=history_before,
        )
        if ma_missing_after_warmup:
            missing_count += 1
        if daily_lake is None:
            latest_daily_date = self._query.load_latest_daily_date(
                session, ts_code=ts_code, end_date=query_end_date,
            )
            factor_lags_completed_daily = latest_daily_date is not None and observed_trade_date < latest_daily_date
        else:
            factor_lags_completed_daily = observed_trade_date < query_end_date and daily_lake.has_daily_after(
                ts_code=ts_code, after=observed_trade_date, end=query_end_date,
            )
        if factor_lags_completed_daily:
            missing_count += 1
        partial = missing_count > 0
        data_status = self._status_resolver.resolve(
            expected_trade_date=query_end_date,
            observed_trade_date=observed_trade_date,
            empty=False,
            partial=partial,
        )
        bars = [build_kline_bar(row) for row in rows]
        expected = data_status.expectedTradeDate
        if daily_lake is None:
            markers, nine_turn_status = self._load_daily_nine_turn(
                session, ts_code=ts_code, dates=[bar.tradeDate for bar in bars],
                expected=expected, started=started,
            )
        else:
            markers = []
            nine_turn_status = build_index_daily_nine_turn_status(
                expected=expected, observed=None, target_count=len(bars), matched_count=0,
            )
        return IndexDetailDailyKlineResponseDto(
            pageContext=build_page_context(context),
            indexRef=IndexDetailIndexRefDto(tsCode=identity.tsCode, name=identity.name),
            period="day",
            bars=bars,
            meta=IndexDetailKlineMetaDto(
                count=len(rows),
                limit=limit,
                startDate=None,
                endDate=query_end_date,
            ),
            dataStatus=data_status,
            nineTurnMarkers=markers,
            nineTurnDataStatus=nine_turn_status,
        ), missing_count

    def _load_daily_nine_turn(
        self, session: Session, *, ts_code: str, dates: list[date], expected: date, started: float,
    ) -> tuple[list[NineTurnMarkerDto], IndexDailyNineTurnDataStatusDto]:
        settings = get_settings()
        remaining_ms = int(
            settings.technical_indicator_total_target_ms - settings.technical_indicator_cleanup_reserve_ms
            - (monotonic() - started) * 1000
        )
        code = "NT_QUERY_FAILED"
        message = "指数日线九转查询超时。"
        if remaining_ms > 0:
            try:
                with session.begin_nested() as savepoint:
                    session.execute(_SET_NINE_TURN_STATEMENT_TIMEOUT, {"remaining_ms": remaining_ms})
                    rows = self._query.load_daily_nine_turn_rows(session, ts_code=ts_code, dates=dates)
                    result = build_index_daily_nine_turn_from_serving(dates=dates, rows=rows, expected=expected)
                    # Rolling back the read-only savepoint also restores the caller's statement_timeout.
                    savepoint.rollback()
                return result
            except DBAPIError:
                message = "指数日线九转查询失败。"
            except NineTurnContractError:
                code = "NT_SOURCE_CONTRACT_INVALID"
                message = "指数日线九转源数据合同校验失败。"
        return [], IndexDailyNineTurnDataStatusDto(
            status="ERROR", code=code, message=message, expectedEndDate=expected,
        )

    def _build_recent_daily_kline(
        self, *, ts_code: str, end_date: date | None, limit: int,
        calculate: CalculateRecentDaily, check_active: Callable[[], None],
    ) -> tuple[IndexDetailDailyKlineResponse, int | None]:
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

    @staticmethod
    def _count_non_ma_missing(rows: list[Mapping[str, Any]]) -> int:
        field_names = _BASE_REQUIRED_FIELDS + _TECHNICAL_REQUIRED_FIELDS
        return sum(1 for row in rows for field_name in field_names if row.get(field_name) is None)

    @staticmethod
    def _load_lake_rows(
        reader: IndexDailyLakeReader,
        *,
        ts_code: str,
        end_date: date,
        limit: int,
    ) -> tuple[list[dict[str, Any]], date | None]:
        dates = reader.factor_dates(start=None, end=end_date)
        rows = []
        stop = len(dates)
        while stop and len(rows) < limit:
            remaining = limit - len(rows)
            start = max(0, stop - remaining)
            rows.extend(reader.factor_rows(
                ts_code=ts_code, dates=dates[start:stop], columns=_KLINE_FIELD_NAMES,
                limit=remaining, descending=True,
            ))
            stop = start
        rows.reverse()
        return rows, dates[stop] if dates else None

    @staticmethod
    def _count_lake_history(
        reader: IndexDailyLakeReader,
        *,
        ts_code: str,
        before: date,
    ) -> int:
        dates = reader.factor_dates(start=None, end=before - timedelta(days=1))
        max_period = max(period for _, period in _MA_FIELDS)
        count = 0
        stop = len(dates)
        while stop and count < max_period:
            remaining = max_period - count
            start = max(0, stop - remaining)
            rows = reader.factor_rows(
                ts_code=ts_code, dates=dates[start:stop], columns=("trade_date", "close"),
                limit=remaining, descending=True,
            )
            count += sum(row["close"] is not None for row in rows)
            stop = start
        return count

    def _has_ma_missing_after_effective_history(
        self,
        session: Session,
        *,
        ts_code: str,
        rows: list[Mapping[str, Any]],
        daily_lake: IndexDailyLakeReader | None,
        history_before: date | None,
    ) -> bool:
        if not any(row.get(field_name) is None for row in rows for field_name, _period in _MA_FIELDS):
            return False
        if daily_lake is None:
            effective_count = self._query.count_effective_history_before(
                session, ts_code=ts_code, first_trade_date=rows[0]["trade_date"],
            )
        else:
            # A newer partition already examined by the chart cannot contain
            # an earlier target row. Only look beyond that window for warmup.
            effective_count = self._count_lake_history(
                daily_lake, ts_code=ts_code, before=history_before or rows[0]["trade_date"],
            )
        for row in rows:
            if row.get("close") is not None:
                effective_count += 1
            for field_name, period in _MA_FIELDS:
                if row.get(field_name) is None and effective_count >= period:
                    return True
        return False
