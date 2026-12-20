"""Build the monitored ETF turnover and closing quotes from the same DG daily rows."""

import logging
from datetime import date, timedelta
from time import monotonic

from src.biz.queries.wealth.market.date_windows import months_before
from src.biz.queries.wealth.market.major_etf_monitor.major_etf_net_subscription_query import (
    INDEX_BY_CODE,
    query_net_subscription,
)
from src.biz.queries.wealth.market.major_etf_monitor.window_starts import major_etf_window_starts
from src.biz.schemas.wealth.market.major_etf_monitor import (
    MajorEtfMonitorResponseDto,
    MajorEtfQuoteDto,
    MajorEtfTrendPointDto,
)
from src.foundation.clients.local_lake.etf_daily_reader import (
    EtfDailyLakeReader,
    EtfDailyReadError,
    remaining_etf_read_seconds,
)
from src.foundation.clients.reference_data import ReferenceDataReadError, TradeCalendarRow
from src.foundation.config.major_etf_watchlist import load_major_etf_daily_watchlist

_logger = logging.getLogger(__name__)
_REQUEST_SECONDS = 5
_DAILY_COLUMNS = {"trade_date": "DATE", "ts_code": "VARCHAR", "amount": "DOUBLE", "close": "DOUBLE", "pct_chg": "DOUBLE"}
_BASIC_COLUMNS = {"ts_code": "VARCHAR", "csname": "VARCHAR", "extname": "VARCHAR", "cname": "VARCHAR"}


_WATCH_CODES = load_major_etf_daily_watchlist()

_MONITOR_SQL = """
WITH watchlist AS (
    SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::INTEGER[]) AS ordinal, unnest(?::VARCHAR[]) AS index_name
), files AS (
    SELECT unnest(?::VARCHAR[]) AS filename, unnest(?::DATE[]) AS file_day
), daily AS MATERIALIZED (
    SELECT file_day, trade_date, ts_code, amount, close, pct_chg
    FROM read_parquet(?, filename=true, hive_partitioning=false)
    JOIN files USING (filename)
    SEMI JOIN watchlist USING (ts_code)
), latest AS (
    SELECT * FROM daily WHERE file_day = (SELECT max(file_day) FROM files)
), totals AS (
    SELECT file_day,
           CASE
             WHEN count(*) <> count(DISTINCT ts_code)
               OR count(*) FILTER (WHERE trade_date IS DISTINCT FROM file_day
                                      OR amount IS NULL OR NOT isfinite(amount) OR amount < 0) > 0
             THEN error('invalid monitored ETF daily partition')
             WHEN count(*) = (SELECT count(*) FROM watchlist) THEN fsum(amount) * 1000
           END AS amount_yuan
    FROM daily
    GROUP BY file_day
), group_days AS (
    SELECT file_day, index_name, CASE WHEN count(amount) = count(*) THEN fsum(amount) * 1000 END AS amount_yuan
    FROM files CROSS JOIN watchlist LEFT JOIN daily USING (file_day, ts_code)
    GROUP BY file_day, index_name
), group_trends AS (
    SELECT index_name, list(struct_pack(tradeDate := file_day, amountYuan := amount_yuan) ORDER BY file_day) AS trend
    FROM group_days GROUP BY index_name
), names AS MATERIALIZED (
    SELECT ts_code, count(*) AS matched,
           min(coalesce(nullif(trim(csname), ''), nullif(trim(extname), ''), nullif(trim(cname), ''))) AS name
    FROM read_parquet(?, hive_partitioning=false)
    SEMI JOIN watchlist USING (ts_code)
    GROUP BY ts_code
)
SELECT (
    SELECT list(struct_pack(tradeDate := file_day, amountYuan := amount_yuan) ORDER BY file_day)
    FROM files LEFT JOIN totals USING (file_day)
), CASE
    WHEN EXISTS (SELECT 1 FROM names WHERE matched > 1) THEN error('duplicate monitored ETF basic code')
    WHEN EXISTS (
        SELECT 1 FROM latest
        WHERE close IS NULL OR NOT isfinite(close) OR close <= 0
           OR pct_chg IS NULL OR NOT isfinite(pct_chg)
    ) THEN error('invalid monitored ETF closing quote')
    ELSE (
        SELECT list(struct_pack(tsCode := ts_code, name := name, closePrice := close,
                                priceChangePct := pct_chg, amountYuan := amount * 1000) ORDER BY ordinal)
        FROM watchlist
        LEFT JOIN latest USING (ts_code)
        LEFT JOIN names USING (ts_code)
    )
END, EXISTS (SELECT 1 FROM latest), (SELECT list(group_trends) FROM group_trends)
"""


def query_major_etf_monitor(
    reader: EtfDailyLakeReader, *, today: date, request_id: str | None,
) -> MajorEtfMonitorResponseDto:
    started_at = monotonic()
    deadline = started_at + _REQUEST_SECONDS
    trade_date, trend, quote_rows, has_quotes, turnovers = _read_market(
        reader, today=today, deadline=deadline, request_id=request_id,
    )
    subscription, amounts, calendar = query_net_subscription(
        reader, codes=_WATCH_CODES, today=today, deadline=deadline, request_id=request_id, turnovers=turnovers,
    )
    # A partial group history is usable only when the index view is available.
    if not has_quotes and not any(day.amountYuan is not None for day in trend) and not any(
        day.amountYuan is not None for group in subscription.indexGroups for day in group.turnoverTrend
    ):
        trade_date, trend = None, []
    elif trade_date and (not subscription.shareTradeDate or subscription.shareTradeDate < trade_date):
        _fill_market_gaps(
            reader, trade_date=trade_date, share_day=subscription.shareTradeDate, trend=trend,
            calendar=calendar, deadline=deadline, request_id=request_id,
        )
    quotes = []
    if has_quotes or subscription.status == "ready":
        if not quote_rows:
            quote_rows = [
                {"tsCode": code, "name": None, "closePrice": None, "priceChangePct": None, "amountYuan": None}
                for code in _WATCH_CODES
            ]
        for row in quote_rows:
            amount, reason, detail = amounts.get(row["tsCode"], (None, None, None))
            quotes.append(MajorEtfQuoteDto(
                **row, netSubscriptionAmountYuan=amount, netSubscriptionMissingReason=reason, shareDetail=detail,
            ))
    result = MajorEtfMonitorResponseDto(
        status="ready" if trade_date is not None or subscription.status == "ready" else "empty",
        tradeDate=trade_date,
        trend=trend,
        quotes=quotes,
        netSubscription=subscription,
        **(major_etf_window_starts(trade_date) if trade_date is not None else {}),
    )
    _logger.debug(
        "主要ETF（国家队）监测响应 request_id=%s 行情日=%s 份额日=%s 耗时_ms=%.1f",
        request_id, trade_date, subscription.shareTradeDate, (monotonic() - started_at) * 1000,
    )
    return result


def _fill_market_gaps(
    reader: EtfDailyLakeReader, *, trade_date: date, share_day: date | None, trend: list[MajorEtfTrendPointDto],
    calendar: tuple[TradeCalendarRow, ...], deadline: float, request_id: str | None,
) -> None:
    start, end = months_before(trade_date, 12), trade_date
    missing = {row.trade_date for row in calendar if row.is_open and start <= row.trade_date <= end}
    # The share timeline already covers the overlap. On a share error reuse its calendar instead.
    if share_day:
        start = max(start, share_day + timedelta(days=1))
    elif calendar:
        if calendar[0].trade_date > start:
            end = min(end, calendar[0].trade_date - timedelta(days=1))
        else:
            start = max(start, calendar[-1].trade_date + timedelta(days=1))
    if start <= end and start < trade_date:
        try:
            rows = reader.share_calendar(start=start, end=end, deadline=deadline)
            missing.update(row.trade_date for row in rows if row.is_open)
        except (EtfDailyReadError, ReferenceDataReadError, TimeoutError, OSError) as exc:
            _logger.warning("主要ETF 行情日期补齐失败 request_id=%s: %s", request_id, exc)
    missing.difference_update(point.tradeDate for point in trend)
    if missing:
        trend.extend(MajorEtfTrendPointDto(tradeDate=day, amountYuan=None) for day in missing)
        trend.sort(key=lambda point: point.tradeDate)


def _read_market(
    reader: EtfDailyLakeReader, *, today: date, deadline: float, request_id: str | None,
) -> tuple[date | None, list[MajorEtfTrendPointDto], list[dict], bool, dict[str, list[dict]]]:
    started_at = monotonic()
    stage = "ETF 日线分区枚举"
    trade_date = None
    try:
        files = reader.daily_files(through=today, deadline=deadline, require_directory=True)
        remaining_etf_read_seconds(deadline)
        if not files:
            return None, [], [], False, {}
        trade_date = max(files)
        start = months_before(trade_date, 12)
        days = sorted(day for day in files if day >= start)
        paths = [str(files[day]) for day in days]

        stage = "同日 ETF 基础信息引用"
        basic_file = reader.basic_file(day=trade_date, daily_file=files[trade_date], deadline=deadline)
        stage = "DG Parquet 核对与计算"
        [(trend, quotes, has_quotes, groups)] = reader.query_parquet(
            _MONITOR_SQL,
            [list(_WATCH_CODES), list(range(len(_WATCH_CODES))), [INDEX_BY_CODE[c] for c in _WATCH_CODES],
             paths, days, paths, str(basic_file)],
            columns_by_file={**{files[day]: _DAILY_COLUMNS for day in days}, basic_file: _BASIC_COLUMNS},
            deadline=deadline,
        )
    except (EtfDailyReadError, TimeoutError) as exc:
        _logger.warning(
            "主要ETF（国家队）监测读取失败 request_id=%s 阶段=%s 交易日=%s 耗时_ms=%.1f: %s",
            request_id, stage, trade_date, (monotonic() - started_at) * 1000, exc,
        )
        raise

    turnovers = {group["index_name"]: group["trend"] for group in groups}
    return trade_date, [MajorEtfTrendPointDto(**point) for point in trend], quotes, has_quotes, turnovers
