"""Compute the fixed watchlist's net subscriptions from DG ETF share files."""

from datetime import date
from decimal import Decimal
import logging
from time import monotonic

from src.biz.queries.wealth.market.major_etf_monitor import share_unit_events
from src.biz.queries.wealth.market.major_etf_monitor.window_starts import major_etf_window_starts
from src.biz.schemas.wealth.market.major_etf_monitor import (
    NetSubscriptionDto,
    NetSubscriptionLatestDto,
    NetSubscriptionMissingReason,
    NetSubscriptionTrendPointDto,
)
from src.foundation.clients.local_lake.etf_daily_reader import (
    EtfDailyLakeReader,
    EtfDailyReadError,
    remaining_etf_read_seconds,
)
from src.foundation.clients.reference_data import ReferenceDataReadError, TradeCalendarRow

_logger = logging.getLogger(__name__)
_SHARE_COLUMNS = {
    "trade_date": "VARCHAR",
    "ts_code": "VARCHAR",
    "total_share": "DECIMAL(24,6)",
    "nav": "DECIMAL(18,8)",
}
LatestShareAmounts = dict[str, tuple[float | None, NetSubscriptionMissingReason | None]]

_SHARE_SQL = """
WITH watchlist AS (
    SELECT unnest(?::VARCHAR[]) AS ts_code
), file_days AS (
    SELECT unnest(?::VARCHAR[]) AS filename, unnest(?::DATE[]) AS file_day
), calendar AS (
    SELECT unnest(?::DATE[]) AS trade_day, unnest(?::DATE[]) AS previous_day
), confirmed_changes AS (
    SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::DATE[]) AS trade_day
), bounds AS (
    SELECT ?::DATE AS one_start, ?::DATE AS three_start, ?::DATE AS six_start
), observations AS MATERIALIZED (
    SELECT file_day, ts_code, count(*) AS row_count,
           count(*) FILTER (
               WHERE NOT regexp_full_match(trade_date, '[0-9]{8}')
                  OR CAST(try_strptime(trade_date, '%Y%m%d') AS DATE) IS DISTINCT FROM file_day
           ) AS wrong_dates,
           max(total_share) AS total_share, max(nav) AS nav
    FROM read_parquet(?, filename=true, hive_partitioning=false)
    JOIN file_days USING (filename)
    SEMI JOIN watchlist USING (ts_code)
    GROUP BY file_day, ts_code
), valid AS MATERIALIZED (
    SELECT file_day, ts_code, total_share, nav
    FROM observations
    WHERE row_count = 1 AND wrong_dates = 0 AND total_share > 0
), changes AS (
    SELECT trade_day, ts_code,
           CASE WHEN NOT unit_change THEN current_share - previous_share END AS share_delta,
           nav, unit_change
    FROM (
        SELECT cal.trade_day, watch.ts_code, cur.total_share AS current_share,
               prev.total_share AS previous_share, cur.nav,
               evt.ts_code IS NOT NULL AS unit_change
        FROM calendar cal CROSS JOIN watchlist watch
        LEFT JOIN valid cur ON cur.file_day = cal.trade_day AND cur.ts_code = watch.ts_code
        LEFT JOIN valid prev ON prev.file_day = cal.previous_day AND prev.ts_code = watch.ts_code
        LEFT JOIN confirmed_changes evt ON evt.trade_day = cal.trade_day AND evt.ts_code = watch.ts_code
    )
), amounts AS MATERIALIZED (
    SELECT trade_day, ts_code, share_delta,
           CASE WHEN nav > 0 THEN share_delta * nav END AS amount_wan,
           CASE
             WHEN unit_change THEN 'shareUnitChange'
             WHEN share_delta IS NULL THEN 'shareUnavailable'
             WHEN nav IS NULL OR nav <= 0 THEN 'navUnavailable'
           END AS missing_reason
    FROM changes
), daily AS MATERIALIZED (
    SELECT trade_day,
           CASE WHEN count(amount_wan) = (SELECT count(*) FROM watchlist) THEN sum(amount_wan) END AS amount_wan,
           count(amount_wan) AS amount_coverage, count(share_delta) AS share_coverage,
           count(*) FILTER (WHERE share_delta > 0) AS subscriptions,
           count(*) FILTER (WHERE share_delta < 0) AS redemptions,
           count(*) FILTER (WHERE share_delta = 0) AS unchanged
    FROM amounts GROUP BY trade_day
), cumulative AS (
    SELECT daily.*,
           CASE WHEN trade_day >= one_start AND count(amount_wan) OVER one_month = count(*) OVER one_month
                THEN sum(amount_wan) OVER one_month END AS cumulative_one,
           CASE WHEN trade_day >= three_start AND count(amount_wan) OVER three_months = count(*) OVER three_months
                THEN sum(amount_wan) OVER three_months END AS cumulative_three,
           CASE WHEN trade_day >= six_start AND count(amount_wan) OVER six_months = count(*) OVER six_months
                THEN sum(amount_wan) OVER six_months END AS cumulative_six,
           CASE WHEN count(amount_wan) OVER one_year = count(*) OVER one_year
                THEN sum(amount_wan) OVER one_year END AS cumulative_year
    FROM daily CROSS JOIN bounds
    WINDOW
        one_month AS (PARTITION BY trade_day >= one_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        three_months AS (PARTITION BY trade_day >= three_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        six_months AS (PARTITION BY trade_day >= six_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        one_year AS (ORDER BY trade_day ROWS UNBOUNDED PRECEDING)
), recent AS (
    SELECT amount_wan, row_number() OVER (ORDER BY trade_day DESC) AS ordinal
    FROM daily ORDER BY trade_day DESC LIMIT 20
), recent_totals AS (
    SELECT count(amount_wan) FILTER (WHERE ordinal <= 5) AS five_count,
           CASE WHEN five_count = 5 THEN sum(amount_wan) FILTER (WHERE ordinal <= 5) END AS five_amount,
           count(amount_wan) AS twenty_count,
           CASE WHEN twenty_count = 20 THEN sum(amount_wan) END AS twenty_amount
    FROM recent
)
SELECT (
    SELECT list(struct_pack(
        tradeDate := trade_day, amount_wan := amount_wan, amountCoverageCount := amount_coverage,
        shareChangeCoverageCount := share_coverage, subscriptionCount := subscriptions,
        redemptionCount := redemptions, unchangedCount := unchanged,
        cumulative_one := cumulative_one, cumulative_three := cumulative_three,
        cumulative_six := cumulative_six, cumulative_year := cumulative_year
    ) ORDER BY trade_day) FROM cumulative
), (
    SELECT list(struct_pack(ts_code := ts_code, amount_wan := amount_wan, reason := missing_reason))
    FROM amounts WHERE trade_day = (SELECT max(trade_day) FROM calendar)
), five_amount, five_count, twenty_amount, twenty_count, (
    SELECT count(*) FILTER (WHERE row_count > 1) FROM observations
), (
    SELECT count(*) FILTER (WHERE wrong_dates > 0) FROM observations
)
FROM recent_totals
"""


def _validate_calendar(rows: tuple[TradeCalendarRow, ...], start: date, end: date) -> list[TradeCalendarRow]:
    if len(rows) != (end - start).days + 1:
        raise EtfDailyReadError("DG 交易日历未覆盖 ETF 份额查询窗口")
    days = [row for row in rows if row.is_open]
    if not days or days[-1].trade_date != end:
        raise EtfDailyReadError("DG ETF 份额数据日不是开市日")
    previous = days[0].pretrade_date
    if previous is None or previous >= days[0].trade_date or any(
        current.pretrade_date != prior.trade_date for prior, current in zip(days, days[1:])
    ):
        raise EtfDailyReadError("DG ETF 份额查询窗口的前一交易日关系不一致")
    return days


def _to_yuan(amount_wan: Decimal | None) -> float | None:
    # Multiplication by a power of ten is exact before conversion to a JSON number.
    if amount_wan is None:
        return None
    parts = amount_wan.as_tuple()
    return float(Decimal((parts.sign, parts.digits, int(parts.exponent) + 4)))


def query_net_subscription(
    reader: EtfDailyLakeReader, *, codes: tuple[str, ...], today: date, deadline: float, request_id: str | None,
) -> tuple[NetSubscriptionDto, LatestShareAmounts]:
    started_at = monotonic()
    stage = "ETF 份额分区枚举"
    share_day = None
    try:
        files = reader.share_files(through=today, deadline=deadline)
        if not files:
            return NetSubscriptionDto(status="empty"), {}
        share_day = max(files)
        starts = major_etf_window_starts(share_day)
        start = starts["oneYearStartDate"]
        listing_ms = (monotonic() - started_at) * 1000

        stage = "ETF 份额交易日历核对"
        days = _validate_calendar(reader.share_calendar(start=start, end=share_day, deadline=deadline), start, share_day)
        calendar_ms = (monotonic() - started_at) * 1000 - listing_ms
        actual_days = [day.trade_date for day in days]
        previous_days = [day.pretrade_date for day in days]
        input_days = sorted(set(files).intersection(actual_days + previous_days))

        stage = "ETF 份额 Parquet 核对与计算"
        paths = [str(files[day]) for day in input_days]
        events = sorted({
            (event.ts_code, event.share_unit_change_trade_date)
            for event in share_unit_events.CONFIRMED_SHARE_UNIT_CHANGES
            if event.ts_code in codes and start <= event.share_unit_change_trade_date <= share_day
        })
        [(points, amounts, five, five_count, twenty, twenty_count, duplicate_keys, wrong_date_keys)] = reader.query_parquet(
            _SHARE_SQL,
            [
                list(codes), paths, input_days, actual_days, previous_days,
                [code for code, _ in events], [day for _, day in events],
                starts["oneMonthStartDate"], starts["threeMonthStartDate"], starts["sixMonthStartDate"], paths,
            ],
            columns_by_file={files[day]: _SHARE_COLUMNS for day in input_days},
            deadline=deadline,
        )
        sql_ms = (monotonic() - started_at) * 1000 - listing_ms - calendar_ms
        if duplicate_keys or wrong_date_keys:
            _logger.warning(
                "ETF 份额记录无效 request_id=%s 份额日=%s 重复键=%s 日期无效键=%s",
                request_id, share_day, duplicate_keys, wrong_date_keys,
            )
        stage = "ETF 份额响应"
        trend = []
        for point in points:
            point["netSubscriptionAmountYuan"] = _to_yuan(point.pop("amount_wan"))
            one = _to_yuan(point.pop("cumulative_one"))
            three = _to_yuan(point.pop("cumulative_three"))
            six = _to_yuan(point.pop("cumulative_six"))
            year = _to_yuan(point.pop("cumulative_year"))
            trend.append(NetSubscriptionTrendPointDto(
                **point,
                oneMonthCumulativeNetSubscriptionAmountYuan=one,
                threeMonthCumulativeNetSubscriptionAmountYuan=three,
                sixMonthCumulativeNetSubscriptionAmountYuan=six,
                oneYearCumulativeNetSubscriptionAmountYuan=year,
            ))
        latest = NetSubscriptionLatestDto(
            **points[-1],
            fiveTradeDayNetSubscriptionAmountYuan=_to_yuan(five),
            fiveTradeDayCoverageCount=five_count,
            twentyTradeDayNetSubscriptionAmountYuan=_to_yuan(twenty),
            twentyTradeDayCoverageCount=twenty_count,
        )
        result = NetSubscriptionDto(
            status="ready", shareTradeDate=share_day, trend=trend, latest=latest, **starts,
        )
        latest_amounts = {row["ts_code"]: (_to_yuan(row["amount_wan"]), row["reason"]) for row in amounts}
        remaining_etf_read_seconds(deadline)
        _logger.debug(
            "ETF 份额读取 request_id=%s 份额日=%s 文件数=%s 开市日=%s 金额覆盖=%s 份额覆盖=%s "
            "目录_ms=%.1f 日历_ms=%.1f Parquet及SQL_ms=%.1f 总耗时_ms=%.1f",
            request_id, share_day, len(input_days), len(days), latest.amountCoverageCount,
            latest.shareChangeCoverageCount, listing_ms, calendar_ms, sql_ms, (monotonic() - started_at) * 1000,
        )
        return result, latest_amounts
    except (EtfDailyReadError, ReferenceDataReadError, OSError, TimeoutError) as exc:
        _logger.warning(
            "主要ETF 净申购额读取失败 request_id=%s 阶段=%s 份额日=%s 异常=%s 耗时_ms=%.1f: %s",
            request_id, stage, share_day, type(exc).__name__, (monotonic() - started_at) * 1000, exc,
        )
        return NetSubscriptionDto(status="unavailable"), {}
