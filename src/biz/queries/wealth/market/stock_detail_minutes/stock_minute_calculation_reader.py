"""Translate the stock minute HTTP window to one indicator calculation."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from time import perf_counter
from zoneinfo import ZoneInfo

from goldenshare_technical_indicators.contracts import CalculationRequest
from goldenshare_technical_indicators.sources.contracts import CalculationWithSource

from src.biz.queries.wealth.market.stock_detail_minutes.stock_detail_minutes_query import (
    StockMinuteQueryWindow,
)
from src.foundation.clients.local_lake.stock_mins_reader import (
    MinuteReadPage,
    MinuteReadRequest,
    MinuteRequestError,
    decode_stock_minute_cursor,
    encode_stock_minute_cursor,
    normalize_stock_minute_code,
    validate_stock_minute_frequency,
)
from src.foundation.clients.local_lake.stock_nine_turn_contract import SUPPORTED_STOCK_NINE_TURN_FREQS


SHANGHAI = ZoneInfo("Asia/Shanghai")
PARAMS_KEY = "macd_12_26_9__kdj_9_3_3"
INDICATOR_VERSION = 1

_PRICE = {"calculation_id": "price", "parameters": {}}
_INDICATORS = (
    {"calculation_id": "macd", "parameters": {"fast": 12, "slow": 26, "signal": 9}},
    {"calculation_id": "kdj", "parameters": {"window": 9, "k_period": 3, "d_period": 3}},
)
_NINE_TURN = {"calculation_id": "nineturn", "parameters": {}}
_RESULT_FIELDS = {
    "price": {
        "open": "open", "high": "high", "low": "low", "close": "close", "volume": "vol", "amount": "amount",
    },
    "macd": {"dif": "macd_dif_qfq", "dea": "macd_dea_qfq", "hist": "macd_qfq"},
    "kdj": {"k": "kdj_k_qfq", "d": "kdj_d_qfq", "j": "kdj_qfq"},
    "nineturn": {"up_count": "up_count", "down_count": "down_count"},
}


class StockMinuteCalculationReader:
    def __init__(self, calculate: Callable[[CalculationRequest], CalculationWithSource]) -> None:
        self._calculate = calculate

    def read(self, request: MinuteReadRequest) -> tuple[MinuteReadPage, StockMinuteQueryWindow]:
        window = StockMinuteQueryWindow(
            query_end_date=request.end_date or datetime.now(SHANGHAI).date(),
            expected_end_date=request.end_date,
        )

        request = replace(
            request, ts_code=normalize_stock_minute_code(request.ts_code),
            freq=validate_stock_minute_frequency(request.freq),
        )
        end = datetime.combine(window.query_end_date, time.max, SHANGHAI)
        cursor_request = replace(request, start_date=None, end_date=window.query_end_date)
        cursor = _read_bars_cursor(cursor_request)
        if cursor is not None:
            before = datetime.combine(
                date.fromisoformat(cursor["beforeTradeDate"]), time.fromisoformat(cursor["beforeTradeTime"]), SHANGHAI,
            )
            if before == datetime.min.replace(tzinfo=SHANGHAI):
                return _empty_page(), window
            # The existing cursor is exclusive. The calculation end is inclusive.
            end = min(end, before - timedelta(microseconds=1))

        started = perf_counter()
        calculated = self._calculate(CalculationRequest(
            security_type="stock", ts_code=request.ts_code, period=f"{request.freq}m", adjustment="qfq",
            end=end, latest_rows=request.limit, calculations=stock_minute_calculations(request.freq),
        ))
        result = calculated.result
        if result is None:
            return _empty_page(
                scanned_file_count=calculated.source_facts.scanned_file_count, elapsed_ms=(perf_counter() - started) * 1000,
            ), window

        columns = {
            _RESULT_FIELDS[item.calculation_id][field]: values
            for item in result.calculations
            for field, values in item.fields
        }
        columns["exchange"] = calculated.source_facts.target_exchanges
        common = {
            "ts_code": request.ts_code, "freq": request.freq,
            "params_key": PARAMS_KEY, "indicator_version": INDICATOR_VERSION,
        }
        # Counts in the response policy are integers. The operator returns DOUBLE for all indicators.
        for name in ("up_count", "down_count"):
            if name in columns:
                columns[name] = tuple(map(int, columns[name]))
        if "up_count" in columns:
            common["nine_turn_matched"] = True
        rows = tuple(
            {**common, "trade_time": stamp, "trade_date": stamp.date(), **dict(zip(columns, values, strict=True))}
            for stamp, *values in zip(result.times, *columns.values(), strict=True)
        )
        has_more = calculated.source_facts.has_more
        first, last = result.times[0], result.times[-1]
        next_cursor = None
        if has_more:
            next_cursor = encode_stock_minute_cursor(
                dataset="bars", request=cursor_request, before_trade_date=first.date(), before_trade_time=first,
            )
        return MinuteReadPage(
            rows=rows, count=len(rows), has_more=has_more, next_cursor=next_cursor,
            observed_start_date=first.date(), observed_end_date=last.date(),
            scanned_file_count=result.statistics.source_files, elapsed_ms=result.statistics.elapsed_ms,
        ), window


def stock_minute_calculations(freq: int) -> tuple[dict, ...]:
    if freq in SUPPORTED_STOCK_NINE_TURN_FREQS:
        return (_PRICE, *_INDICATORS, _NINE_TURN)
    return (_PRICE, *_INDICATORS)


def _read_bars_cursor(request: MinuteReadRequest) -> dict | None:
    if not request.cursor:
        return None
    cursor = decode_stock_minute_cursor(request.cursor)
    expected = {
        "dataset": "bars", "tsCode": request.ts_code, "freq": request.freq,
        "startDate": None,
        "endDate": request.end_date.isoformat(),
    }
    for key, value in expected.items():
        if cursor[key] != value:
            raise MinuteRequestError(f"cursor 与当前 {key} 不匹配。")
    return cursor


def _empty_page(*, scanned_file_count: int = 0, elapsed_ms: float = 0) -> MinuteReadPage:
    return MinuteReadPage(
        rows=(), count=0, has_more=False, next_cursor=None,
        observed_start_date=None, observed_end_date=None, scanned_file_count=scanned_file_count, elapsed_ms=elapsed_ms,
    )
