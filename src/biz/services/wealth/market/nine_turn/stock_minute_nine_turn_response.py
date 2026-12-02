from datetime import date

from src.biz.schemas.wealth.market.nine_turn import NineTurnSeriesDto
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import build_nine_turn_response
from src.foundation.clients.local_lake.nine_turn_minute_contract import encode_nine_turn_minute_cursor
from src.foundation.clients.local_lake.stock_mins_reader import MinuteReadPage, MinuteReadRequest


STOCK_MINUTE_SOURCES = ("silver/quote/stk_mins", "silver/quote/adj_factor")


def build_stock_minute_nine_turn_response(
    page: MinuteReadPage, request: MinuteReadRequest, *, end_date: date, expected_end_date: date | None, debug: bool,
) -> NineTurnSeriesDto:
    code = request.ts_code.strip().upper()
    cursor = None
    if page.has_more:
        first = page.rows[0]
        cursor = encode_nine_turn_minute_cursor(
            dataset="stock_minute_nine_turn", subject_type="stock", ts_code=code, freq=request.freq,
            start_date=None, end_date=request.end_date,
            before_trade_date=first["trade_date"], before_trade_time=first["trade_time"],
        )
    return build_nine_turn_response(
        subject_type="stock", ts_code=code, period=str(request.freq),  # type: ignore[arg-type]
        rows=list(page.rows), source_row_count=page.count, matched_row_count=page.count, missing_row_count=0,
        has_more=page.has_more, next_cursor=cursor,
        start_date=None, end_date=end_date, expected_end_date=expected_end_date,
        observed_start_date=page.observed_start_date, observed_end_date=page.observed_end_date, limit=request.limit,
        debug_info={
            "sourceDatasets": list(STOCK_MINUTE_SOURCES), "scannedFileCount": page.scanned_file_count,
            "elapsedMs": round(page.elapsed_ms, 3),
        } if debug else None,
    )
