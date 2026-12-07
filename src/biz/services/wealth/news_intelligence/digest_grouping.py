"""Fixed-edition display groups, applied after news is ranked and selected."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TypeVar


Item = TypeVar("Item")

OTHER = "其他重点"
_TOPICS = {
    "政治与外交": {"POLITICAL_DECISION", "DIPLOMATIC_AGREEMENT"},
    "战争军事": {"CONFLICT_CHANGE", "MILITARY_MILESTONE"},
    "国际贸易": {"TRADE_TALKS", "TRADE_MEASURE"},
    "国家政策": {"POLICY_ACTION"},
    "资本市场": {"RATE_DECISION", "MACRO_RELEASE", "MARKET_RULE", "MARKET_DISRUPTION", "BENCHMARK_CHANGE"},
    "产业企业": {"COMPANY_MILESTONE", "INDUSTRY_REPORT", "SUPPLY_CHANGE", "LEADERSHIP_LOSS"},
    "突发公共安全": {"BREAKING", "PUBLIC_INCIDENT", "OUTSIDE_IMPACT"},
}
_CATEGORY = {kind: label for label, kinds in _TOPICS.items() for kind in kinds}


def event_category(event: dict) -> str:
    return event.get("category") or _CATEGORY.get(event["kind"], OTHER)


def group_ranked_items(items: Iterable[Item], placement: Callable[[Item], tuple[str, str]]) -> dict[str, dict[str, list[Item]]]:
    """Keep category, subject and item order by their first ranked occurrence."""
    groups = {}
    for item in items:
        category, subject = placement(item)
        subjects = groups.setdefault(category or OTHER, {})
        subjects.setdefault(subject or "", []).append(item)
    return groups
