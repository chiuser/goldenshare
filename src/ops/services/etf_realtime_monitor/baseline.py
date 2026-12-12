"""Build same-minute references and excess-turnover thresholds from 20 sessions."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from statistics import median

from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist
from src.foundation.realtime.etf_minute_history import DayAmounts, HISTORY_DAYS

SESSIONS = (range(9 * 60 + 31, 11 * 60 + 31), range(13 * 60 + 1, 14 * 60 + 58))
MINUTES = tuple(minute for session in SESSIONS for minute in session)
ROLLING_MINUTES = tuple(minute for session in SESSIONS for minute in session[2:])
RULES_VERSION = "v1"
INDEX_GROUPS = (
    ("沪深300", ("510300.SH", "510310.SH", "510330.SH", "159919.SZ")),
    ("上证50", ("510050.SH",)),
    ("中证500", ("510500.SH", "512500.SH")),
    ("中证1000", ("512100.SH", "159845.SZ", "560010.SH", "159629.SZ")),
    ("创业板指", ("159915.SZ", "159977.SZ")),
    ("科创50", ("588000.SH",)),
)


@dataclass(frozen=True)
class MonitorSpec:
    codes: tuple[str, ...]
    groups: tuple[tuple[str, tuple[str, ...]], ...] = INDEX_GROUPS

    @property
    def total_name(self) -> str:
        return f"{len(self.codes)} 只总量"

    @classmethod
    def load(cls, trade_date: date) -> "MonitorSpec":
        watchlist = load_realtime_etf_watchlist()
        if watchlist.version_for(trade_date) == "16":
            return cls(watchlist.expanded_codes, watchlist.index_groups)

        codes = watchlist.legacy_codes
        grouped = tuple(code for _, members in INDEX_GROUPS for code in members)
        if len(grouped) != len(codes) or set(grouped) != set(codes):
            raise ValueError("主要 ETF 名单须恰好覆盖监控方案的六个指数组")
        return cls(codes)


@dataclass(frozen=True)
class Baseline:
    dates: tuple[date, ...]
    spec: MonitorSpec
    medians: dict[tuple[str, int, int], Fraction]
    minute_p90: dict[tuple[str, int], Fraction]
    excess_limits: dict[tuple[str, int], Fraction]


def quantile(values: Sequence[Fraction], p: Fraction) -> Fraction:
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    index = int(position)
    weight = position - index
    if weight:
        return ordered[index] + weight * (ordered[index + 1] - ordered[index])
    return ordered[index]


def build_baseline(history: Mapping[date, DayAmounts], spec: MonitorSpec) -> Baseline:
    if len(history) != HISTORY_DAYS:
        raise ValueError("基准要求完整的前 20 个交易日")
    dates = tuple(sorted(history))
    medians = {}
    minute_p90 = {}
    limits = {}

    def build(
        name: str, window: int, minutes: Sequence[int],
        daily: list[dict[int, Fraction]], percentile: Fraction, *, single: bool = False,
    ) -> None:
        excesses = []
        for minute in minutes:
            sample = [values[minute] for values in daily]
            reference = median(sample)
            medians[name, window, minute] = reference
            excesses.extend(amount - reference for amount in sample)
            if single:
                minute_p90[name, minute] = quantile(sample, Fraction("0.90"))
        limits[name, window] = quantile(excesses, percentile)

    for code in spec.codes:
        daily = [{m: Fraction(history[day][m][code]) for m in MINUTES} for day in dates]
        build(code, 1, MINUTES, daily, Fraction("0.98"), single=True)
        rolling = [{m: values[m - 2] + values[m - 1] + values[m] for m in ROLLING_MINUTES}
                   for values in daily]
        build(code, 3, ROLLING_MINUTES, rolling, Fraction("0.98"))
    total_name = spec.total_name
    for name, members in (*spec.groups, (total_name, spec.codes)):
        daily = [{m: sum(Fraction(history[day][m][code]) for code in members) for m in MINUTES}
                 for day in dates]
        build(name, 1, MINUTES, daily, Fraction("0.95" if name == total_name else "0.90"))
    return Baseline(dates, spec, medians, minute_p90, limits)
