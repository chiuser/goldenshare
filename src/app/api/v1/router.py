from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from fastapi import APIRouter

from src.app.api.v1 import health, qtf, trading_assistant
from src.app.runtime.announcement_archive_lifespan import include_data_center
from src.app.auth.api import admin, admin_users, auth, users
from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import get_db_session
from src.app.dependencies.index_daily_technical_indicators import run_index_daily_kline
from src.app.dependencies.index_period_technical_indicators import run_index_period_kline, supports_index_period_kline
from src.app.exceptions import WebAppError
from src.biz.api import market as biz_market
from src.biz.api import quote as biz_quote
from src.biz.api import realtime as biz_realtime
from src.biz.api.wealth.market import breadth as wealth_market_breadth
from src.biz.api.wealth.market import context as wealth_market_context
from src.biz.api.wealth.market import index_detail as wealth_market_index_detail
from src.biz.api.wealth.market import index_detail_debug, index_detail_xxm, index_detail_xxm_forecast
from src.biz.api.wealth.market import leaderboards as wealth_market_leaderboards
from src.biz.api.wealth.market import limit_up as wealth_market_limit_up
from src.biz.api.wealth.market import major_indices as wealth_market_major_indices
from src.biz.api.wealth.market import money_flow as wealth_market_money_flow
from src.biz.api.wealth.market import news_briefs as wealth_market_news_briefs
from src.biz.api.wealth.market import news_communications as wealth_market_news_communications
from src.biz.api.wealth.market import news_item as wealth_market_news_item
from src.biz.api.wealth.market import sector_overview as wealth_market_sector_overview
from src.biz.api.wealth.market import sector_analysis as wealth_market_sector_analysis
from src.biz.api.wealth.market import stock_detail as wealth_market_stock_detail
from src.biz.api.wealth.market import stock_detail_news as wealth_market_stock_detail_news
from src.biz.api.wealth.market.stock_money_flow import router as stock_money_flow
from src.biz.api.wealth.market import stock_search as wealth_market_stock_search
from src.biz.api.wealth.market import watchlist as wealth_market_watchlist
from src.biz.api.wealth.market import streak_ladder as wealth_market_streak_ladder
from src.biz.api.wealth.market import style as wealth_market_style
from src.biz.api.wealth.market import summary as wealth_market_summary
from src.biz.api.wealth.market import turnover as wealth_market_turnover
from src.biz.api.wealth.market import turnover_insight as wealth_market_turnover_insight
from src.biz.queries.wealth.market.index_detail.index_detail_dg_constituents import IndexDetailDgConstituents
from src.foundation.clients.local_lake.index_constituent_lake_reader import IndexConstituentLakeReader
from src.foundation.clients.local_lake.index_daily_basic_reader import IndexDailyBasicLakeReader
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader
from src.foundation.clients.local_lake.index_weight_reader import IndexWeightLakeReader
from src.foundation.clients.local_lake.reference_data_reader import LakeSecurityReferenceReader, LakeTradeCalendarReader
from src.foundation.clients.local_lake.major_index_mins_contract import FORMAL_LAKE_ROOT
from src.foundation.clients.local_lake.stock_money_flow_reader import StockMoneyFlowLakeReader
from src.foundation.config.etf_activity import etf_activity_enabled
from src.foundation.config.market_margin import market_margin_enabled
from src.foundation.config.local_minute_capability import (
    resolve_index_minute_capability,
    resolve_local_minute_capability,
)
from src.foundation.config.settings import Settings, get_settings
from src.foundation.config.weekly_review import weekly_review_enabled
from src.app.dependencies.realtime import get_index_minute_read_store, index_minute_universe
from src.ops.api.router import build_router as build_ops_router


def _xxm_local_environment_enabled(settings: Settings) -> bool:
    return (
        "app_env" in settings.model_fields_set
        and settings.app_env.strip().lower() in {"dev", "local"}
    )


def _configured_lake_root(settings: Settings) -> Path | None:
    configured_root = settings.goldenshare_lake_root.strip()
    root = Path(configured_root).expanduser().resolve() if configured_root else None
    return root if root == FORMAL_LAKE_ROOT.resolve() else None


def _resolve_index_daily_lake(settings: Settings) -> IndexDailyLakeReader | None:
    if not _xxm_local_environment_enabled(settings):
        return None
    return IndexDailyLakeReader(_configured_lake_root(settings))


def _resolve_stock_money_flow_lake(settings: Settings) -> StockMoneyFlowLakeReader | None:
    if not _xxm_local_environment_enabled(settings):
        return None
    return StockMoneyFlowLakeReader(_configured_lake_root(settings))


_settings = get_settings()
_index_daily_lake = _resolve_index_daily_lake(_settings)
_index_daily_basic_lake = (
    IndexDailyBasicLakeReader(_index_daily_lake.root) if _index_daily_lake is not None else None
)
_index_dg_constituents = (
    IndexDetailDgConstituents(
        IndexWeightLakeReader(_index_daily_lake.root),
        IndexConstituentLakeReader(_index_daily_lake.root),
        LakeSecurityReferenceReader(_index_daily_lake.root),
    )
    if _index_daily_lake is not None else None
)
router = APIRouter(prefix="/v1")
router.include_router(health.router)
router.include_router(qtf.router)
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(admin.router)
router.include_router(admin_users.router)
router.include_router(build_ops_router(index_minute_universe=index_minute_universe))
router.include_router(biz_quote.router)
router.include_router(biz_market.router)
router.include_router(biz_realtime.router)
router.include_router(wealth_market_context.router)
router.include_router(wealth_market_index_detail.build_router(
    minute_read_store=get_index_minute_read_store,
    daily_lake=_index_daily_lake,
    daily_basic_lake=_index_daily_basic_lake,
    dg_constituents=_index_dg_constituents,
    run_daily_kline=partial(run_index_daily_kline, daily_lake=_index_daily_lake),
    run_period_kline=run_index_period_kline, period_enabled=supports_index_period_kline,
))
router.include_router(index_detail_debug.build_router(
    daily_lake=_index_daily_lake,
    daily_basic_lake=_index_daily_basic_lake,
    dg_constituents=_index_dg_constituents,
    run_daily_kline=partial(run_index_daily_kline, daily_lake=_index_daily_lake),
    run_period_kline=run_index_period_kline, period_enabled=supports_index_period_kline,
))
router.include_router(wealth_market_summary.router)
router.include_router(wealth_market_major_indices.router)
router.include_router(wealth_market_breadth.router)
router.include_router(wealth_market_style.router)
router.include_router(wealth_market_turnover.router)
router.include_router(wealth_market_turnover_insight.router)
router.include_router(wealth_market_money_flow.router)
router.include_router(wealth_market_leaderboards.router)
router.include_router(wealth_market_limit_up.router)
router.include_router(wealth_market_streak_ladder.router)
router.include_router(wealth_market_stock_detail.build_router(local=_xxm_local_environment_enabled(_settings)))
router.include_router(stock_money_flow.build_router(reader=_resolve_stock_money_flow_lake(_settings)))
router.include_router(wealth_market_stock_detail_news.router)
router.include_router(wealth_market_stock_search.router)
router.include_router(wealth_market_watchlist.router)
router.include_router(trading_assistant.router)
router.include_router(wealth_market_sector_overview.router)
router.include_router(wealth_market_sector_analysis.router)
router.include_router(wealth_market_news_briefs.router)
router.include_router(wealth_market_news_communications.router)
router.include_router(wealth_market_news_item.router)


def _include_local_xxm_routers(
    target_router: APIRouter,
    settings: Settings,
    *,
    daily_lake: IndexDailyLakeReader | None = None,
) -> None:
    if not _xxm_local_environment_enabled(settings):
        return
    if daily_lake is None:
        daily_lake = _resolve_index_daily_lake(settings)
    capability = resolve_index_minute_capability(settings)
    root = capability.lake_root if capability.enabled else None

    def lake_root():
        return root

    def open_daily_wave_session(*, budget):
        from src.app.dependencies.daily_wave import daily_wave_session_factory

        return daily_wave_session_factory(
            budget=budget, calendar_reader=LakeTradeCalendarReader(daily_lake.root),
        )

    target_router.include_router(index_detail_debug.build_daily_wave_router(
        session_factory=open_daily_wave_session,
    ))
    target_router.include_router(index_detail_xxm.build_router(
        db_dependency=get_db_session, auth_dependency=require_quote_access, error_factory=WebAppError,
        daily_lake=daily_lake,
    ))
    target_router.include_router(index_detail_xxm_forecast.build_router(
        db_dependency=get_db_session, auth_dependency=require_quote_access,
        lake_dependency=lake_root, error_factory=WebAppError, daily_lake=daily_lake,
    ))
    if root is not None:
        from src.biz.api.wealth.market import index_detail_minute_xxm

        target_router.include_router(index_detail_minute_xxm.build_router(
            db_dependency=get_db_session, auth_dependency=require_quote_access,
            lake_dependency=lake_root, error_factory=WebAppError, daily_lake=daily_lake,
        ))
    target_router.include_router(index_detail_debug.build_xxm_router(
        daily_lake=daily_lake, lake_dependency=lake_root, minute_enabled=root is not None,
    ))


_include_local_xxm_routers(router, _settings, daily_lake=_index_daily_lake)


def _include_local_minute_router(target_router: APIRouter) -> None:
    capability = resolve_local_minute_capability(get_settings())
    if capability.enabled:
        from src.app.dependencies.stock_minute_technical_indicators import run_stock_minute_page
        from src.biz.api.wealth.market import stock_detail_minutes

        target_router.include_router(stock_detail_minutes.build_router(run_page=run_stock_minute_page))

    index_capability = resolve_index_minute_capability(get_settings())
    if index_capability.enabled:
        from src.app.dependencies.index_minute_technical_indicators import run_index_minute_page
        from src.biz.api.wealth.market import (
            index_detail_minute_nine_turn,
            index_detail_minutes,
            index_turnover_insight,
            major_indices_intraday,
        )

        target_router.include_router(index_detail_minutes.build_router(run_page=run_index_minute_page))
        target_router.include_router(index_detail_minute_nine_turn.build_router(run_page=run_index_minute_page))
        target_router.include_router(index_turnover_insight.router)
        if index_capability.lake_root is not None:
            target_router.include_router(major_indices_intraday.build_router(lake_root=index_capability.lake_root))


_include_local_minute_router(router)


def _include_local_etf_activity(target_router: APIRouter, settings: Settings) -> None:
    if not etf_activity_enabled(settings):
        return

    from src.biz.api.wealth.market import etf_activity, major_etf_cost, major_etf_minute_volume, major_etf_monitor
    from src.foundation.clients.local_lake.etf_daily_reader import EtfDailyLakeReader
    from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader

    configured_root = settings.goldenshare_lake_root.strip()
    root = Path(configured_root).expanduser().resolve() if configured_root else None
    local_root = root if root == FORMAL_LAKE_ROOT.resolve() else None
    reader = EtfDailyLakeReader(local_root)
    target_router.include_router(etf_activity.build_router(
        reader=reader, auth_dependency=require_quote_access, error_factory=WebAppError,
    ))
    target_router.include_router(major_etf_monitor.build_router(
        reader=reader, auth_dependency=require_quote_access, error_factory=WebAppError,
    ))
    minutes = EtfMinuteVolumeLakeReader(local_root)
    target_router.include_router(major_etf_cost.build_router(
        daily=reader, minutes=minutes, auth_dependency=require_quote_access, error_factory=WebAppError,
    ))
    target_router.include_router(major_etf_minute_volume.build_router(
        reader=minutes,
        auth_dependency=require_quote_access,
        error_factory=WebAppError,
    ))


_include_local_etf_activity(router, _settings)


def _include_local_market_margin(target_router: APIRouter, settings: Settings) -> None:
    if not market_margin_enabled(settings):
        return

    from src.biz.api.wealth.market import market_margin
    from src.biz.api.wealth.market.sector_margin import router as sector_margin
    from src.foundation.clients.local_lake.market_margin_reader import MarketMarginLakeReader
    from src.foundation.clients.local_lake.sector_margin_reader import SectorMarginLakeReader

    configured_root = settings.goldenshare_lake_root.strip()
    try:
        root = Path(configured_root).expanduser().resolve() if configured_root else None
        if root != FORMAL_LAKE_ROOT.resolve():
            root = None
    except (OSError, ValueError, RuntimeError):
        root = None
    target_router.include_router(market_margin.build_router(
        reader=MarketMarginLakeReader(root), auth_dependency=require_quote_access, error_factory=WebAppError,
    ))
    target_router.include_router(sector_margin.build_router(
        reader=SectorMarginLakeReader(root), auth_dependency=require_quote_access, error_factory=WebAppError,
    ))


_include_local_market_margin(router, _settings)


def _include_local_weekly_review(
    target_router: APIRouter, settings: Settings, *, clock: Callable[[], datetime] = partial(datetime.now, UTC),
) -> None:
    if not weekly_review_enabled(settings):
        return

    from src.biz.api.wealth.market import weekly_review
    from src.foundation.clients.local_lake.index_weekly_review_reader import IndexWeeklyReviewReader

    configured_root = settings.goldenshare_lake_root.strip()
    try:
        root = Path(configured_root).expanduser().resolve() if configured_root else None
        if root != FORMAL_LAKE_ROOT.resolve():
            root = None
    except (OSError, ValueError, RuntimeError):
        root = None
    target_router.include_router(weekly_review.build_router(
        reader=IndexWeeklyReviewReader(root), auth_dependency=require_quote_access, error_factory=WebAppError,
        clock=clock,
    ))


_include_local_weekly_review(router, _settings)


include_data_center(router)
