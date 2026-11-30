from __future__ import annotations

from datetime import date
from typing import Any

from src.biz.services.wealth.market.detail_volume_display import format_daily_volume_display
from src.biz.schemas.wealth.market.stock_detail import (
    StockDetailDataStatusDto,
    StockKlineBarDto,
    StockKlineFactorDto,
    StockQuoteSnapshotDto,
)

from src.biz.schemas.wealth.market.context import MarketPageContextDto
from src.biz.queries.wealth.market.context.market_page_context_query import MarketPageContext
from .stock_daily_kline_contracts import StockDailyKlineRow


def build_page_context(context: MarketPageContext) -> MarketPageContextDto:
    return MarketPageContextDto(
        market="CN_A", tradeDate=context.trade_date, prevTradeDate=context.prev_trade_date,
        isTradingDay=context.is_trading_day, sessionStatus=context.session_status,
        timezone="Asia/Shanghai", generatedAt=context.generated_at, source=context.source,
    )


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    return round(float(value), 10)


def resolve_direction(change_pct: float | None) -> str:
    if change_pct is None:
        return "UNKNOWN"
    if change_pct > 0:
        return "UP"
    if change_pct < 0:
        return "DOWN"
    return "FLAT"


def calculate_amplitude(*, high: float | None, low: float | None, pre_close: float | None) -> float | None:
    if high is None or low is None or pre_close is None or pre_close == 0:
        return None
    return round(((high - low) / pre_close) * 100, 10)


def build_data_status(*, expected_trade_date: date, observed_trade_date: date | None) -> StockDetailDataStatusDto:
    if observed_trade_date is None:
        return StockDetailDataStatusDto(
            status="EMPTY",
            expectedTradeDate=expected_trade_date,
            observedTradeDate=None,
            note="stock detail source is empty",
        )
    if observed_trade_date < expected_trade_date:
        return StockDetailDataStatusDto(
            status="DELAYED",
            expectedTradeDate=expected_trade_date,
            observedTradeDate=observed_trade_date,
            note="stock detail source date lagged",
        )
    return StockDetailDataStatusDto(
        status="READY",
        expectedTradeDate=expected_trade_date,
        observedTradeDate=observed_trade_date,
        note="stock detail source ready",
    )


def build_quote_from_kline_bar(bar: StockKlineBarDto) -> StockQuoteSnapshotDto:
    return StockQuoteSnapshotDto(
        tradeDate=bar.tradeDate,
        price=bar.close,
        change=bar.change,
        changePct=bar.changePct,
        direction=resolve_direction(bar.changePct),  # type: ignore[arg-type]
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        preClose=bar.preClose,
        turnoverRate=bar.turnoverRate,
        volumeRatio=bar.volumeRatio,
        vol=bar.vol,
        volDisplay=bar.volDisplay,
        amount=bar.amount,
    )


def build_kline_bar(row: StockDailyKlineRow, factors: StockKlineFactorDto) -> StockKlineBarDto:
    open_price = to_float(row.open_qfq)
    high_price = to_float(row.high_qfq)
    low_price = to_float(row.low_qfq)
    close_price = to_float(row.close_qfq)
    pre_close = to_float(row.pre_close)
    change_pct = to_float(row.pct_chg)
    vol = to_float(row.vol)
    return StockKlineBarDto(
        tradeDate=row.trade_date,
        open=open_price, high=high_price, low=low_price, close=close_price,
        preClose=pre_close, change=to_float(row.change), changePct=change_pct,
        amplitude=calculate_amplitude(high=high_price, low=low_price, pre_close=pre_close),
        vol=vol, volDisplay=format_daily_volume_display(vol), amount=to_float(row.amount),
        turnoverRate=to_float(row.turnover_rate), volumeRatio=to_float(row.volume_ratio),
        factors=factors,
    )
