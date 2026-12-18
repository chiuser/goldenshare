"""Return daily closes and only the qualifying minute trades, aligned on the SSE calendar."""

from datetime import date
from time import monotonic

from src.biz.queries.wealth.market.date_windows import months_before
from src.biz.queries.wealth.market.major_etf_monitor.major_etf_cost_sql import BURST_SQL, CLOSE_SQL
from src.biz.schemas.wealth.market.major_etf_cost import EtfCostDayDto, EtfCostFundDto, MajorEtfCostResponseDto
from src.foundation.clients.local_lake.etf_daily_reader import EtfDailyLakeReader, remaining_etf_read_seconds
from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader
from src.foundation.config.major_etf_watchlist import load_major_etf_daily_watchlist

_HISTORY_DAYS = 20
_TIMEOUT_SECONDS = 5
_CLOSE_COLUMNS = {"ts_code": "VARCHAR", "trade_date": "DATE", "close": "DOUBLE"}


def query_major_etf_cost(
    daily: EtfDailyLakeReader, minutes: EtfMinuteVolumeLakeReader, *, trade_date: date,
) -> MajorEtfCostResponseDto:
    deadline = monotonic() + _TIMEOUT_SECONDS
    codes = load_major_etf_daily_watchlist()
    start = months_before(trade_date, 12)
    rows = minutes.calendar.context_rows(
        exchange="SSE", end=trade_date, recent_open_days=(trade_date - start).days + 1 + _HISTORY_DAYS,
        timeout_seconds=remaining_etf_read_seconds(deadline),
    )
    opens = [row.trade_date for row in rows if row.is_open]
    dates = [day for day in opens if day >= start]
    if not dates:
        return MajorEtfCostResponseDto(tradeDate=trade_date, dates=[], funds=[])
    history = opens[-(len(dates) + _HISTORY_DAYS):]
    daily_files = daily.daily_files(through=trade_date, deadline=deadline, require_directory=True)
    files = {day: daily_files[day] for day in dates if day in daily_files}
    closes = {}
    if files:
        closes = {(code, day): close for code, day, close in daily.query_parquet(
            CLOSE_SQL, [[str(p) for p in files.values()], list(files), list(codes)],
            columns_by_file={p: _CLOSE_COLUMNS for p in files.values()}, deadline=deadline,
        )}
    partitions = minutes.minute_files(history, deadline=deadline)
    events = {(code, day): bursts for code, day, bursts in minutes.query_minute_trades(
        BURST_SQL, [list(codes), history, len(history) - len(dates) + 1], files=partitions, deadline=deadline,
    )}
    funds = [EtfCostFundDto(tsCode=code, days=[
        EtfCostDayDto(closePrice=closes.get((code, day)), bursts=events.get((code, day))) for day in dates
    ]) for code in codes]
    remaining_etf_read_seconds(deadline)
    return MajorEtfCostResponseDto(tradeDate=trade_date, dates=dates, funds=funds)
