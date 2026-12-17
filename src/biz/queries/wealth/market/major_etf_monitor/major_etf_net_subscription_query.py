"""Compute the fixed watchlist's net subscriptions from DG ETF share files."""

from datetime import date
from decimal import Decimal
import logging
from time import monotonic

from src.biz.queries.wealth.market.major_etf_monitor import share_unit_events
from src.biz.queries.wealth.market.major_etf_monitor.window_starts import major_etf_window_starts
from src.biz.schemas.wealth.market.major_etf_monitor import (
    MajorEtfConcentrationDto,
    MajorEtfIndexGroupDto,
    MajorEtfShareDetailDto,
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
from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist

_logger = logging.getLogger(__name__)
_SHARE_COLUMNS = {
    "trade_date": "VARCHAR",
    "ts_code": "VARCHAR",
    "total_share": "DECIMAL(24,6)",
    "total_size": "DECIMAL(24,6)",
    "nav": "DECIMAL(18,8)",
}
LatestShareAmounts = dict[str, tuple[float | None, NetSubscriptionMissingReason | None, MajorEtfShareDetailDto]]
# Only the static membership is shared. Daily monitoring does not follow intraday activation dates.
INDEX_BY_CODE = {code: name for name, members in load_realtime_etf_watchlist().index_groups for code in members}

_SHARE_SQL = """
WITH watchlist AS (
    SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::VARCHAR[]) AS index_name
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
           max(total_share) AS total_share, max(total_size) AS total_size, max(nav) AS nav
    FROM read_parquet(?, filename=true, hive_partitioning=false)
    JOIN file_days USING (filename)
    SEMI JOIN watchlist USING (ts_code)
    GROUP BY file_day, ts_code
), valid AS MATERIALIZED (
    SELECT file_day, ts_code, CASE WHEN total_share > 0 THEN total_share END AS total_share,
           CASE WHEN total_size > 0 THEN total_size END AS total_size, nav
    FROM observations
    WHERE row_count = 1 AND wrong_dates = 0
), changes AS (
    SELECT trade_day, ts_code, index_name, current_share, total_size,
           CASE WHEN NOT unit_change THEN current_share - previous_share END AS share_delta,
           nav, unit_change
    FROM (
        SELECT cal.trade_day, watch.ts_code, watch.index_name, cur.total_share AS current_share, cur.total_size,
               prev.total_share AS previous_share, cur.nav,
               evt.ts_code IS NOT NULL AS unit_change
        FROM calendar cal CROSS JOIN watchlist watch
        LEFT JOIN valid cur ON cur.file_day = cal.trade_day AND cur.ts_code = watch.ts_code
        LEFT JOIN valid prev ON prev.file_day = cal.previous_day AND prev.ts_code = watch.ts_code
        LEFT JOIN confirmed_changes evt ON evt.trade_day = cal.trade_day AND evt.ts_code = watch.ts_code
    )
), amounts AS MATERIALIZED (
    SELECT trade_day, ts_code, index_name, current_share, total_size, share_delta,
           CASE WHEN nav > 0 THEN share_delta * nav END AS amount_wan,
           CASE
             WHEN unit_change THEN 'shareUnitChange'
             WHEN share_delta IS NULL THEN 'shareUnavailable'
             WHEN nav IS NULL OR nav <= 0 THEN 'navUnavailable'
           END AS missing_reason
    FROM changes
), funds AS MATERIALIZED (
    SELECT ts_code, index_name,
           first(current_share ORDER BY trade_day DESC) AS shares,
           first(total_size ORDER BY trade_day DESC) AS size_wan,
           first(share_delta ORDER BY trade_day DESC) AS delta,
           first(amount_wan ORDER BY trade_day DESC) AS day_wan,
           first(missing_reason ORDER BY trade_day DESC) AS reason,
           CASE WHEN count(amount_wan) FILTER (WHERE pos <= 5) = 5
                THEN sum(amount_wan) FILTER (WHERE pos <= 5) END AS five_wan,
           CASE WHEN count(amount_wan) FILTER (WHERE pos <= 20) = 20
                THEN sum(amount_wan) FILTER (WHERE pos <= 20) END AS twenty_wan,
           list(struct_pack(tradeDate := trade_day, totalShares := current_share * 10000, shareChange := share_delta * 10000,
                            netSubscriptionAmountYuan := amount_wan * 10000) ORDER BY trade_day) AS trend
    FROM (SELECT *, row_number() OVER (PARTITION BY ts_code ORDER BY trade_day DESC) AS pos FROM amounts)
    GROUP BY ts_code, index_name
), groups_by_index AS (
    SELECT index_name, count(*) AS members,
           CASE WHEN count(shares) = count(*) THEN sum(shares) END AS shares,
           CASE WHEN count(size_wan) = count(*) THEN sum(size_wan) END AS size_wan,
           CASE WHEN count(day_wan) = count(*) THEN sum(day_wan) END AS day_wan,
           CASE WHEN count(five_wan) = count(*) THEN sum(five_wan) END AS five_wan,
           CASE WHEN count(twenty_wan) = count(*) THEN sum(twenty_wan) END AS twenty_wan
    FROM funds GROUP BY index_name
), daily AS MATERIALIZED (
    SELECT trade_day, index_name,
           CASE WHEN count(amount_wan) = count(*) THEN sum(amount_wan) END AS amount_wan,
           CASE WHEN count(share_delta) = count(*) THEN sum(share_delta) * 10000 END AS change_shares,
           count(amount_wan) AS amount_coverage, count(share_delta) AS share_coverage,
           count(*) FILTER (WHERE share_delta > 0) AS subscriptions,
           count(*) FILTER (WHERE share_delta < 0) AS redemptions,
           count(*) FILTER (WHERE share_delta = 0) AS unchanged
    FROM amounts GROUP BY GROUPING SETS ((trade_day), (trade_day, index_name))
), index_trends AS (
    SELECT index_name,
           count(amount_wan) FILTER (WHERE pos <= 5) AS five_count,
           count(amount_wan) FILTER (WHERE pos <= 20) AS twenty_count,
           list(struct_pack(
               tradeDate := trade_day, netSubscriptionAmountYuan := amount_wan * 10000, shareChange := change_shares,
               amountCoverageCount := amount_coverage, shareChangeCoverageCount := share_coverage,
               subscriptionCount := subscriptions, redemptionCount := redemptions, unchangedCount := unchanged
           ) ORDER BY trade_day) AS trend
    FROM (SELECT *, row_number() OVER (PARTITION BY index_name ORDER BY trade_day DESC) AS pos
          FROM daily WHERE index_name IS NOT NULL)
    GROUP BY index_name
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
    WHERE index_name IS NULL
    WINDOW
        one_month AS (PARTITION BY trade_day >= one_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        three_months AS (PARTITION BY trade_day >= three_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        six_months AS (PARTITION BY trade_day >= six_start ORDER BY trade_day ROWS UNBOUNDED PRECEDING),
        one_year AS (ORDER BY trade_day ROWS UNBOUNDED PRECEDING)
), recent AS (
    SELECT amount_wan, row_number() OVER (ORDER BY trade_day DESC) AS ordinal
    FROM daily WHERE index_name IS NULL ORDER BY trade_day DESC LIMIT 20
), recent_totals AS (
    SELECT count(amount_wan) FILTER (WHERE ordinal <= 5) AS five_count,
           CASE WHEN five_count = 5 THEN sum(amount_wan) FILTER (WHERE ordinal <= 5) END AS five_amount,
           count(amount_wan) AS twenty_count,
           CASE WHEN twenty_count = 20 THEN sum(amount_wan) END AS twenty_amount
    FROM recent
)
SELECT (
    SELECT list(struct_pack(
        tradeDate := trade_day, amount_wan := amount_wan, shareChange := change_shares, amountCoverageCount := amount_coverage,
        shareChangeCoverageCount := share_coverage, subscriptionCount := subscriptions,
        redemptionCount := redemptions, unchangedCount := unchanged,
        cumulative_one := cumulative_one, cumulative_three := cumulative_three,
        cumulative_six := cumulative_six, cumulative_year := cumulative_year
    ) ORDER BY trade_day) FROM cumulative
), (
    SELECT list(funds) FROM funds
), (
    SELECT list(g ORDER BY index_name) FROM (
        SELECT * FROM groups_by_index JOIN index_trends USING (index_name)
    ) g
), (
    SELECT CASE WHEN count(shares) = count(*) THEN sum(shares) END FROM funds
), (
    SELECT CASE WHEN count(size_wan) = count(*) THEN sum(size_wan) END FROM funds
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


def _from_wan(value: Decimal | None) -> float | None:
    # Multiplication by a power of ten is exact before conversion to a JSON number.
    if value is None:
        return None
    parts = value.as_tuple()
    return float(Decimal((parts.sign, parts.digits, int(parts.exponent) + 4)))


def _concentration(groups: list[dict], field: str) -> MajorEtfConcentrationDto | None:
    # Each row is one complete index period in 万元, in the same stable order as the table.
    if any(group[field] is None for group in groups):
        return None
    positive = [group for group in groups if group[field] > 0]
    total = sum((group[field] for group in positive), Decimal(0))
    leader = max(positive, key=lambda group: group[field], default=None)
    return MajorEtfConcentrationDto(
        positiveCount=len(positive), positiveAmountYuan=_from_wan(total),
        leadingIndexName=leader["index_name"] if leader else None,
        leadingAmountYuan=_from_wan(leader[field]) if leader else None,
        leadingSharePct=float(leader[field] * 100 / total) if leader else None,
        otherAmountYuan=_from_wan(sum(group[field] for group in groups if group is not leader)) if leader else None,
    )


def query_net_subscription(
    reader: EtfDailyLakeReader, *, codes: tuple[str, ...], today: date, deadline: float, request_id: str | None,
    turnovers: dict[str, list[dict]],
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
        [(points, funds, groups, shares, size, five, five_count, twenty, twenty_count,
          duplicate_keys, wrong_date_keys)] = reader.query_parquet(
            _SHARE_SQL,
            [
                list(codes), [INDEX_BY_CODE[code] for code in codes], paths, input_days, actual_days, previous_days,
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
            point["netSubscriptionAmountYuan"] = _from_wan(point.pop("amount_wan"))
            one = _from_wan(point.pop("cumulative_one"))
            three = _from_wan(point.pop("cumulative_three"))
            six = _from_wan(point.pop("cumulative_six"))
            year = _from_wan(point.pop("cumulative_year"))
            trend.append(NetSubscriptionTrendPointDto(
                **point,
                oneMonthCumulativeNetSubscriptionAmountYuan=one,
                threeMonthCumulativeNetSubscriptionAmountYuan=three,
                sixMonthCumulativeNetSubscriptionAmountYuan=six,
                oneYearCumulativeNetSubscriptionAmountYuan=year,
            ))
        latest = NetSubscriptionLatestDto(
            **points[-1], totalShares=_from_wan(shares), fundSizeYuan=_from_wan(size),
            fiveTradeDayNetSubscriptionAmountYuan=_from_wan(five),
            fiveTradeDayCoverageCount=five_count,
            twentyTradeDayNetSubscriptionAmountYuan=_from_wan(twenty),
            twentyTradeDayCoverageCount=twenty_count,
        )
        result = NetSubscriptionDto(
            status="ready", shareTradeDate=share_day, trend=trend, latest=latest, **starts,
            concentration={
                "netSubscriptionAmountYuan": _concentration(groups, "day_wan"),
                "fiveTradeDayNetSubscriptionAmountYuan": _concentration(groups, "five_wan"),
                "twentyTradeDayNetSubscriptionAmountYuan": _concentration(groups, "twenty_wan"),
            },
            indexGroups=[
                MajorEtfIndexGroupDto(
                    indexName=row["index_name"], fundCount=row["members"],
                    totalShares=_from_wan(row["shares"]), fundSizeYuan=_from_wan(row["size_wan"]),
                    fiveTradeDayCoverageCount=row["five_count"], twentyTradeDayCoverageCount=row["twenty_count"],
                    trend=row["trend"], turnoverTrend=turnovers.get(row["index_name"], []),
                    netSubscriptionAmountYuan=_from_wan(row["day_wan"]),
                    fiveTradeDayNetSubscriptionAmountYuan=_from_wan(row["five_wan"]),
                    twentyTradeDayNetSubscriptionAmountYuan=_from_wan(row["twenty_wan"]),
                ) for row in groups
            ],
        )
        latest_amounts: LatestShareAmounts = {}
        for row in funds:
            detail = MajorEtfShareDetailDto(
                indexName=row["index_name"], totalShares=_from_wan(row["shares"]),
                shareChange=_from_wan(row["delta"]), fundSizeYuan=_from_wan(row["size_wan"]),
                fiveTradeDayNetSubscriptionAmountYuan=_from_wan(row["five_wan"]),
                twentyTradeDayNetSubscriptionAmountYuan=_from_wan(row["twenty_wan"]),
                trend=row["trend"],
            )
            latest_amounts[row["ts_code"]] = (_from_wan(row["day_wan"]), row["reason"], detail)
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
