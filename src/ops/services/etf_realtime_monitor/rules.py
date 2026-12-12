"""Evaluate one frozen ETF minute without event or notification state."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from typing import Literal

from .baseline import ROLLING_MINUTES, Baseline

Status = Literal["hit", "miss", "unknown"]


@dataclass(frozen=True)
class Metric:
    status: Status
    reason: str
    amount: Fraction | None
    baseline: Fraction | None
    limit: Fraction | None

    @property
    def multiple(self) -> Fraction | None:
        if self.amount is not None and self.baseline:
            return self.amount / self.baseline
        return None

    @property
    def excess(self) -> Fraction | None:
        if self.amount is not None and self.baseline is not None:
            return self.amount - self.baseline
        return None


@dataclass(frozen=True)
class Sync:
    status: Status
    pairs: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class MinuteInput:
    day: date
    minute: int
    amounts: Mapping[str, Decimal | None]
    recent: Mapping[int, Mapping[str, Decimal | None]]
    source_state: str = "historical"


@dataclass(frozen=True)
class MinuteEvaluation:
    input: MinuteInput
    used_codes: tuple[str, ...]
    missing_details: dict[str, str]
    single: dict[str, dict[int, Metric]]
    groups: dict[str, Metric]
    synchronization: dict[str, Sync]
    total: Metric

    def single_status(self, code: str) -> Status:
        states = {metric.status for metric in self.single[code].values()}
        if "hit" in states:
            return "hit"
        return "unknown" if "unknown" in states else "miss"


def _valid(value: Decimal | None) -> bool:
    return value is not None and value.is_finite() and value >= 0


def _metric(
    baseline: Baseline, name: str, window: int, minute: int,
    amount: Fraction | None, minimum: int, *, missing_reason: str,
) -> Metric:
    reference = baseline.medians.get((name, window, minute))
    limit = baseline.excess_limits.get((name, window))
    result = Metric("unknown", missing_reason, amount, reference, limit)
    if amount is None:
        return result
    if reference is None or limit is None:
        return replace(result, reason="missing_baseline")
    if reference == 0:
        return replace(result, reason="zero_baseline")
    if amount >= minimum * reference and amount - reference >= limit:
        return replace(result, status="hit", reason="thresholds_met")
    return replace(result, status="miss", reason="below_threshold")


def _rolling(
    source: MinuteInput, baseline: Baseline, code: str, current: Fraction | None
) -> Metric:
    minute = source.minute
    first = source.recent.get(minute - 2, {}).get(code)
    second = source.recent.get(minute - 1, {}).get(code)
    if current is None or not _valid(first) or not _valid(second):
        return _metric(baseline, code, 3, minute, None, 2, missing_reason="incomplete_rolling")
    items = (Fraction(first), Fraction(second), current)
    metric = _metric(baseline, code, 3, minute, sum(items), 2, missing_reason="incomplete_rolling")
    if metric.status != "hit":
        return metric
    p90 = [baseline.minute_p90.get((code, slot)) for slot in range(minute - 2, minute + 1)]
    above = sum(limit is not None and amount > limit for amount, limit in zip(items, p90, strict=True))
    if above >= 2:
        return metric
    if above + p90.count(None) >= 2:
        return replace(metric, status="unknown", reason="missing_baseline")
    return replace(metric, status="miss", reason="p90_support_below_two")


def _synchronization(members: tuple[str, ...], single: dict[str, dict[int, Metric]]) -> Sync:
    hits = []
    unknown = False
    for left, right in combinations(members, 2):
        first, second = single[left][1], single[right][1]
        if "miss" in (first.status, second.status):
            continue
        if first.status == second.status == "hit":
            lower, upper = sorted((first.multiple, second.multiple))
            if upper <= 2 * lower:
                hits.append((left, right))
        else:
            unknown = True
    if hits:
        return Sync("hit", tuple(hits))
    return Sync("unknown" if unknown else "miss", ())


def evaluate_minute(input: MinuteInput, baseline: Baseline) -> MinuteEvaluation:
    spec = baseline.spec
    amounts = {}
    missing = {}
    single = {}
    for code in spec.codes:
        value = input.amounts.get(code)
        if _valid(value):
            amounts[code] = Fraction(value)
        else:
            missing[code] = "invalid_amount" if code in input.amounts else "missing_bar"
        amount = amounts.get(code)
        metrics = {1: _metric(baseline, code, 1, input.minute, amount, 4, missing_reason=missing.get(code, ""))}
        if input.minute in ROLLING_MINUTES:
            metrics[3] = _rolling(input, baseline, code, amount)
        single[code] = metrics

    groups = {
        name: _metric(
            baseline, name, 1, input.minute,
            sum(amounts[code] for code in members) if amounts.keys() >= set(members) else None,
            2, missing_reason="incomplete_group",
        )
        for name, members in spec.groups
    }
    total = _metric(
        baseline, spec.total_name, 1, input.minute, None if missing else sum(amounts.values()),
        3, missing_reason="incomplete_total",
    )
    if total.status != "miss" and not missing:
        qualified = sum(metric.status == "hit" for metric in groups.values())
        unknown = sum(metric.status == "unknown" for metric in groups.values())
        if qualified + unknown < 2:
            total = replace(total, status="miss", reason="fewer_than_two_groups")
        elif total.status == "hit" and qualified < 2:
            total = replace(total, status="unknown", reason="group_coverage_unknown")
    return MinuteEvaluation(
        input, tuple(amounts), missing, single, groups,
        {name: _synchronization(members, single) for name, members in spec.groups}, total,
    )
