"""Bounded reads of the official DG ETF 1-minute partitions."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from math import isfinite
from pathlib import Path

from src.foundation.clients.local_lake.etf_minute_volume_reader import (
    EtfMinuteVolumeLakeReader,
    remaining_seconds,
)

ETF_MINUTE_GRID = (*range(9 * 60 + 30, 11 * 60 + 31), *range(13 * 60 + 1, 15 * 60 + 1))
HISTORY_DAYS = 20

_MINUTE_SQL = """
WITH codes AS (
    SELECT ts_code, ordinal
    FROM unnest($1::VARCHAR[]) WITH ORDINALITY AS watch(ts_code, ordinal)
), files AS (
    SELECT unnest($2::DATE[]) AS partition_date, unnest($3::VARCHAR[]) AS filename
)
SELECT partition_date, bars.ts_code, bars.freq, bars.trade_time, bars.amount
FROM read_parquet($3, filename=true, hive_partitioning=false) AS bars
JOIN files USING (filename)
JOIN codes ON codes.ts_code = bars.ts_code
ORDER BY partition_date, bars.trade_time, ordinal
"""

MinuteAmounts = dict[str, Decimal]
DayAmounts = dict[int, MinuteAmounts]


@dataclass(frozen=True)
class EtfMinuteHistory:
    days: dict[date, DayAmounts]
    files: dict[date, Path]
    row_counts: dict[date, int]
    failures: dict[date, str]


def prior_trade_dates(
    reader: EtfMinuteVolumeLakeReader, dates: Sequence[date], *, deadline: float
) -> tuple[dict[date, tuple[date, ...]], dict[date, str]]:
    calendar = reader.calendar
    by_date = {}
    failures = {}
    for day in dates:
        rows = calendar.recent_open_rows(
            exchange="SSE", bound=day, limit=HISTORY_DAYS + 1,
            timeout_seconds=remaining_seconds(deadline),
        )
        if not rows or rows[-1].trade_date != day:
            failures[day] = "目标日不是 SSE 开市日"
        elif len(rows) != HISTORY_DAYS + 1:
            failures[day] = "前 20 个 SSE 交易日的日历范围不完整"
        else:
            by_date[day] = tuple(row.trade_date for row in rows[:-1])
    return by_date, failures


def read_etf_minute_amounts(
    reader: EtfMinuteVolumeLakeReader,
    trade_dates: Sequence[date],
    ts_codes: tuple[str, ...],
    *,
    deadline: float,
) -> EtfMinuteHistory:
    files = reader.minute_files(trade_dates, deadline=deadline)
    failures = {day: "DG Silver ETF 1 分钟分区缺失" for day in trade_dates if day not in files}
    days: dict[date, DayAmounts] = {day: {} for day in files}
    row_counts = dict.fromkeys(files, 0)
    minutes = set(ETF_MINUTE_GRID)
    rows = reader.query_minutes(_MINUTE_SQL, [list(ts_codes)], files=files, deadline=deadline)
    for day, code, freq, stamp, amount in rows:
        row_counts[day] += 1
        if day in failures:
            continue
        if stamp is None or stamp.date() != day or stamp.second or stamp.microsecond or freq != "1min":
            failures[day] = f"{code} 的分钟、日期或频率不符合 1 分钟分区合同：{stamp} / {freq}"
            continue
        minute = stamp.hour * 60 + stamp.minute
        if minute not in minutes:
            failures[day] = f"{code} 存在交易时段外的分钟：{stamp}"
            continue
        if amount is None or not isfinite(amount) or amount < 0:
            failures[day] = f"{code} {stamp:%H:%M} 成交额无效"
            continue
        amounts = days[day].setdefault(minute, {})
        if code in amounts:
            failures[day] = f"{code} {stamp:%H:%M} 有重复 K 线"
            continue
        amounts[code] = Decimal(str(amount))

    for day, amounts_by_minute in days.items():
        if day in failures:
            continue
        missing: dict[str, list[str]] = {}
        for minute in ETF_MINUTE_GRID:
            for code in ts_codes:
                if code not in amounts_by_minute.get(minute, {}):
                    missing.setdefault(code, []).append(f"{minute // 60:02}:{minute % 60:02}")
        if missing:
            details = "；".join(f"{code} {', '.join(times)}" for code, times in missing.items())
            failures[day] = f"缺少 {sum(map(len, missing.values()))} 根 K 线。{details}"
    return EtfMinuteHistory(
        {day: minutes for day, minutes in days.items() if day not in failures},
        files, row_counts, failures,
    )
