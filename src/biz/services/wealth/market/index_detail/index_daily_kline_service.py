"""Compose calculated index daily K-lines from the already selected page."""

from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any, cast

from goldenshare_technical_indicators.contracts import CalculationResult
from goldenshare_technical_indicators.sources.contracts import CalculationWithSource

from src.biz.schemas.wealth.market.index_detail import (
    IndexDailyKlineBarDto,
    IndexDailyKlineFactorsDto,
    IndexDetailDailyKlineResponseDto,
    IndexDetailIdentityDto,
    IndexDetailIndexRefDto,
    IndexDetailSseKlineMetaDto,
)
from src.biz.schemas.wealth.market.nine_turn import NineTurnMarkerDto
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import build_nine_turn_marker

from .compose.common import build_index_common_factors
from .compose.nine_turn import build_index_daily_nine_turn_status
from .compose.trend_channel import build_index_trend_channel_factors
from .index_detail_field_mapper import MarketPageContextLike, build_index_kline_bar_fields, build_page_context
from .index_detail_status_resolver import IndexDetailStatusResolver
from .index_detail_universe import IndexDetailQueryError
from .index_kline_calculations import index_daily_calculations
from .index_kline_result import (
    IndexCalculationFields,
    IndexFieldColumns,
    count_calculated_kline_missing,
    validate_index_common_calculation_fields,
)


@dataclass(frozen=True, slots=True)
class IndexDailyCalculatedPage:
    rows: list[dict[str, Any]]
    common_fields: IndexCalculationFields
    trend_fields: IndexFieldColumns
    nine_turn_markers: list[NineTurnMarkerDto]
    missing_count: int


def _split_daily_results(ts_code, result):
    expected = {(item["calculation_id"], tuple(sorted(item["parameters"].items())))
                for item in index_daily_calculations()}
    actual = {(item.calculation_id, tuple(sorted(item.parameters))): item for item in result.calculations}
    versions = {"ma": "1.0.0", "boll": "1.0.0", "macd": "2.0.0", "kdj": "2.0.0",
                "price": "1.0.0", "nineturn": "1.0.0", "trend_channel": "1.0.0"}
    if (len(actual) != len(result.calculations) or set(actual) != expected
            or any(item.algorithm_version != versions[item.calculation_id] for item in result.calculations)):
        raise IndexDetailQueryError(f"{ts_code} 本页指标实例、参数或版本不完整")
    trend_result = actual[("trend_channel", ())]
    channel = dict(trend_result.fields)
    if (len(trend_result.fields) != 4
            or set(channel) != {"short_upper", "short_lower", "long_upper", "long_lower"}
            or any(len(values) != len(result.times)
                   or any(type(value) not in (int, float) or not isfinite(value) for value in values)
                   for values in channel.values())):
        raise IndexDetailQueryError(f"{ts_code} 趋势通道结果字段不完整或数值无效")
    indicators = tuple(item for item in result.calculations if item.calculation_id not in ("price", "nineturn", "trend_channel"))
    direct = {item.calculation_id: item for item in result.calculations if item.calculation_id in ("price", "nineturn")}
    return indicators, direct, channel


def _build_nine_turn_markers(ts_code, dates, calculation) -> list[NineTurnMarkerDto]:
    counts = dict(calculation.fields)
    up = counts.get("up_count", ())
    down = counts.get("down_count", ())
    if len(up) != len(dates) or len(down) != len(dates):
        raise IndexDetailQueryError(f"{ts_code} 九转结果与本页行情根数不一致")

    markers = []
    for day, up_count, down_count in zip(dates, up, down, strict=True):
        if (up_count not in range(14) or down_count not in range(14)
                or (up_count > 0 and down_count > 0)):
            raise IndexDetailQueryError(f"{ts_code} {day} 九转计数无效")
        marker = build_nine_turn_marker(
            trade_date=day, trade_time=None, up_count=int(up_count), down_count=int(down_count),
        )
        if marker is not None:
            markers.append(marker)
    return markers


class IndexDailyKlineService:
    @staticmethod
    def prepare_calculated_result(
        ts_code: str, calculated: CalculationWithSource, *, use_source_units: bool = False,
    ) -> IndexDailyCalculatedPage:
        result = cast(CalculationResult, calculated.result)
        facts = calculated.source_facts
        dates = tuple(bar.trade_date for bar in facts.target_bars)
        if dates != result.times or len(dates) != result.range.count:
            raise IndexDetailQueryError(f"{ts_code} 指标结果日期或根数与本页行情不一致")
        indicators, direct_outputs, trend_fields = _split_daily_results(ts_code, result)
        values = dict(direct_outputs["price"].fields)
        markers = _build_nine_turn_markers(ts_code, dates, direct_outputs["nineturn"])
        rows = []
        for index, bar in enumerate(facts.target_bars):
            if not use_source_units:
                vol, amount = values["volume"][index], values["amount"][index]
                vol, amount = (None if vol is None else vol / 100, None if amount is None else amount / 1000)
            else:
                vol, amount = bar.volume, bar.amount
            rows.append({
                "trade_date": bar.trade_date,
                **{name: values[name][index] for name in ("open", "high", "low", "close")},
                "pre_close": bar.pre_close, "change": bar.change_amount, "pct_change": bar.pct_chg,
                "vol": vol, "amount": amount,
            })
        common_fields = validate_index_common_calculation_fields(ts_code, indicators, len(rows))
        missing_count = count_calculated_kline_missing(rows, common_fields, calculated.selection.preceding_rows)
        return IndexDailyCalculatedPage(rows, common_fields, trend_fields, markers, missing_count)

    @staticmethod
    def assemble(
        *, context: MarketPageContextLike, identity: IndexDetailIdentityDto,
        page: IndexDailyCalculatedPage | None, limit: int,
        next_end: date | None,
    ) -> tuple[IndexDetailDailyKlineResponseDto, int | None]:
        rows = page.rows if page is not None else []
        missing_count = page.missing_count if page is not None else None
        query_end = context.trade_date
        expected_end = query_end if context.is_trading_day else context.prev_trade_date
        data_status = IndexDetailStatusResolver.resolve(
            expected_trade_date=expected_end or query_end,
            observed_trade_date=rows[-1]["trade_date"] if rows else None,
            empty=not rows, partial=bool(missing_count),
        )
        bars: list[IndexDailyKlineBarDto] = []
        if page is not None:
            for index, row in enumerate(rows):
                bars.append(IndexDailyKlineBarDto(
                    **build_index_kline_bar_fields(row),
                    factors=IndexDailyKlineFactorsDto(
                        **build_index_common_factors(page.common_fields, index),
                        trendChannel=build_index_trend_channel_factors(page.trend_fields, index),
                    ),
                ))
        response = IndexDetailDailyKlineResponseDto(
            pageContext=build_page_context(context),
            indexRef=IndexDetailIndexRefDto(tsCode=identity.tsCode, name=identity.name),
            period="day",
            bars=bars,
            meta=IndexDetailSseKlineMetaDto(
                count=len(rows), limit=limit, startDate=None, endDate=query_end, nextEndDate=next_end,
            ),
            dataStatus=data_status,
            nineTurnMarkers=page.nine_turn_markers if page is not None else [],
            nineTurnDataStatus=build_index_daily_nine_turn_status(
                expected=data_status.expectedTradeDate, observed=data_status.observedTradeDate,
                target_count=len(rows), matched_count=len(rows),
            ),
        )
        return response, missing_count
