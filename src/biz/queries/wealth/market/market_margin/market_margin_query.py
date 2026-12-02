from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
import logging
from time import monotonic

from src.biz.queries.wealth.market.market_margin.market_margin_sql import (
    DETAIL_SQL,
    SHANGHAI_SQL,
    SHENZHEN_SQL,
    SUMMARY_SQL,
    SZSE_STATISTICS_SQL,
)
from src.biz.schemas.wealth.market.market_margin import (
    MarketMarginPeriod,
    MarketMarginPointDto,
    MarketMarginResponseDto,
    MarketMarginStatus,
    MarketMarginWindow,
)
from src.foundation.clients.local_lake.market_margin_reader import (
    MarginDataset,
    MarketMarginLakeReader,
    remaining_market_margin_seconds,
)

_REQUEST_SECONDS = 5.0
_LOG = logging.getLogger(__name__)
_PERIOD_MONTHS: dict[MarketMarginPeriod, int] = {"1m": 1, "3m": 3, "1y": 12, "3y": 36}
_WINDOW_PERIODS: dict[MarketMarginWindow, tuple[MarketMarginPeriod, ...]] = {
    "overview": ("1m", "3m"), "history": ("3m", "1y", "3y"),
}
_DATASET_SQL: tuple[tuple[MarginDataset, str], ...] = (
    ("margin", SUMMARY_SQL), ("daily_info", SHANGHAI_SQL),
    ("sz_daily_info", SHENZHEN_SQL), ("margin_detail", DETAIL_SQL),
)


def _months_before(day: date, months: int) -> date:
    year, month_zero = divmod(day.year * 12 + day.month - 1 - months, 12)
    month = month_zero + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def _total(left: Decimal | None, right: Decimal | None) -> Decimal | None:
    return None if left is None or right is None else left + right


def _percentage(amount: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    if amount is None or denominator is None or denominator <= 0:
        return None
    return amount * 100 / denominator


def _values(point: MarketMarginPointDto) -> tuple[float | None, ...]:
    return (
        point.financeBalanceYuan, point.securitiesLendingBalanceYuan,
        point.financeBalanceToFloatMarketCapPct, point.marginBalanceToFloatMarketCapPct,
        point.financeBuyToStockTurnoverPct,
    )


def query_market_margin(
    reader: MarketMarginLakeReader, *, today: date, window: MarketMarginWindow, request_id: str | None,
) -> MarketMarginResponseDto:
    started = monotonic()
    deadline = started + _REQUEST_SECONDS
    calendar = reader.calendar(deadline=deadline)
    recent = calendar.recent_open_rows(
        exchange="SSE", bound=today, limit=1, include_bound=False,
        timeout_seconds=remaining_market_margin_seconds(deadline),
    )
    if not recent:
        remaining_market_margin_seconds(deadline)
        return MarketMarginResponseDto(
            window=window, status="empty", targetTradeDate=None, rangeStarts={},
            snapshot=None, points=[], requestId=request_id,
        )

    target = recent[0].trade_date
    starts = {period: _months_before(target, _PERIOD_MONTHS[period]) for period in _WINDOW_PERIODS[window]}
    days = [row.trade_date for row in calendar.range_rows(
        exchange="SSE", start=min(starts.values()) + timedelta(days=1), end=target,
        open_only=True, timeout_seconds=remaining_market_margin_seconds(deadline),
    )]
    calendar_ms = (monotonic() - started) * 1000

    aggregation = {}
    file_counts = {}
    row_counts = {}
    sql_ms = {}
    paths_started = monotonic()
    raw_inputs = {dataset: reader.raw_files(dataset, days, deadline=deadline) for dataset, _ in _DATASET_SQL}
    references = reader.stock_reference_files(deadline=deadline) if raw_inputs["margin_detail"] else ()
    path_ms = (monotonic() - paths_started) * 1000
    for dataset, sql in _DATASET_SQL:
        paths = raw_inputs[dataset]
        params = [paths, *references] if dataset == "margin_detail" else [paths]
        sql_started = monotonic()
        rows = reader.query(sql, params, deadline=deadline) if paths else []
        sql_ms[dataset] = round((monotonic() - sql_started) * 1000, 2)
        file_counts[dataset] = len(paths)
        row_counts[dataset] = sum(row[1] for row in rows)
        aggregation[dataset] = {row[0]: row[2:] for row in rows}

    shenzhen = aggregation["sz_daily_info"]
    supplement_days = [day for day in days if None in shenzhen.get(day, (None, None))]
    paths = reader.szse_statistics_files(supplement_days, deadline=deadline)
    if paths:
        sql_started = monotonic()
        rows = reader.query(SZSE_STATISTICS_SQL, [paths], deadline=deadline)
        for day, _, official_cap, official_turnover in rows:
            cap, turnover = shenzhen.get(day, (None, None))
            shenzhen[day] = (official_cap if cap is None else cap, official_turnover if turnover is None else turnover)
        sql_ms["szse_statistics"] = round((monotonic() - sql_started) * 1000, 2)
        file_counts["szse_statistics"] = len(paths)
        row_counts["szse_statistics"] = sum(row[1] for row in rows)

    points = []
    for day in days:
        financing, lending, margin = aggregation["margin"].get(day, (None, None, None))
        sh_market_cap, sh_turnover = aggregation["daily_info"].get(day, (None, None))
        sz_market_cap, sz_turnover = shenzhen.get(day, (None, None))
        _, financing_buy = aggregation["margin_detail"].get(day, (0, None))
        market_cap = _total(sh_market_cap, sz_market_cap)
        turnover = _total(sh_turnover, sz_turnover)
        points.append(MarketMarginPointDto(
            tradeDate=day,
            financeBalanceYuan=financing,
            securitiesLendingBalanceYuan=lending,
            financeBalanceToFloatMarketCapPct=_percentage(financing, market_cap),
            marginBalanceToFloatMarketCapPct=_percentage(margin, market_cap),
            financeBuyToStockTurnoverPct=_percentage(financing_buy, turnover),
        ))

    complete = [point for point in points if all(value is not None for value in _values(point))]
    snapshot = complete[-1] if complete else None
    status: MarketMarginStatus
    if not any(value is not None for point in points for value in _values(point)):
        status = "empty"
    elif snapshot is not None and snapshot.tradeDate != target:
        status = "delayed"
    elif len(complete) < len(points):
        status = "partial"
    else:
        status = "ready"

    remaining_market_margin_seconds(deadline)
    _LOG.info(
        "本地沪深两融 request_id=%s window=%s target=%s status=%s days=%s raw_files=%s "
        "valid_source_rows=%s excluded_detail_rows=%s data_sql_count=%s "
        "calendar_ms=%.2f path_ms=%.2f sql_ms=%s total_ms=%.2f",
        request_id, window, target, status, len(days), file_counts, row_counts,
        sum(values[0] for values in aggregation["margin_detail"].values()),
        sum(count > 0 for count in file_counts.values()), calendar_ms, path_ms, sql_ms,
        (monotonic() - started) * 1000,
    )
    return MarketMarginResponseDto(
        window=window, status=status, targetTradeDate=target, rangeStarts=starts,
        snapshot=snapshot, points=points, requestId=request_id,
    )
