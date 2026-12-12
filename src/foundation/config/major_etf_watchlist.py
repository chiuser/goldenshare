"""Read the fixed ETF watchlists for daily and realtime monitoring."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path


_WATCHLIST_PATH = Path(__file__).resolve().parents[3] / "config/wealth/major-etf-monitor-codes.json"
_DAILY_WATCHLIST_PATH = _WATCHLIST_PATH.with_name("major-etf-daily-monitor-codes.json")
_REALTIME_WATCHLIST_PATH = _WATCHLIST_PATH.with_name("major-etf-realtime-monitor.json")
MAJOR_ETF_DAILY_COUNT = 16


def load_major_etf_watchlist() -> tuple[str, ...]:
    return _load_codes(_WATCHLIST_PATH, 14)


def load_major_etf_daily_watchlist() -> tuple[str, ...]:
    return _load_codes(_DAILY_WATCHLIST_PATH, MAJOR_ETF_DAILY_COUNT)


def _load_codes(path: Path, expected_count: int) -> tuple[str, ...]:
    return _validate_codes(json.loads(path.read_text(encoding="utf-8")), expected_count)


def _validate_codes(codes: object, expected_count: int) -> tuple[str, ...]:
    if (
        not isinstance(codes, list)
        or len(codes) != expected_count
        or any(not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) for code in codes)
        or len(set(codes)) != expected_count
    ):
        raise ValueError(f"主要 ETF 名单必须包含 {expected_count} 个不重复的场内代码")
    return tuple(codes)


@dataclass(frozen=True)
class RealtimeEtfWatchlist:
    legacy_codes: tuple[str, ...]
    expanded_codes: tuple[str, ...]
    index_groups: tuple[tuple[str, tuple[str, ...]], ...]
    activations: tuple[tuple[date, str], ...]

    def version_for(self, trade_date: date) -> str:
        return next((version for boundary, version in reversed(self.activations) if boundary <= trade_date), "14")

    def codes_for(self, trade_date: date) -> tuple[str, ...]:
        return self.expanded_codes if self.version_for(trade_date) == "16" else self.legacy_codes


def load_realtime_etf_watchlist() -> RealtimeEtfWatchlist:
    return _load_realtime_etf_watchlist(_REALTIME_WATCHLIST_PATH, _WATCHLIST_PATH)


@cache
def _load_realtime_etf_watchlist(path: Path, legacy_path: Path) -> RealtimeEtfWatchlist:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("盘中 ETF 名单配置须为对象")

    groups = config.get("index_groups")
    if not isinstance(groups, list) or len(groups) != 7 or any(
        not isinstance(group, dict)
        or not isinstance(group.get("name"), str)
        or not group["name"].strip()
        or not isinstance(group.get("codes"), list)
        or not group["codes"]
        for group in groups
    ) or len({group["name"] for group in groups}) != 7:
        raise ValueError("盘中 ETF 名单须配置七个不重复的非空指数组")
    expanded = _validate_codes([code for group in groups for code in group["codes"]], 16)
    legacy = _load_codes(legacy_path, 14)
    if tuple(code for code in expanded if code in legacy) != legacy:
        raise ValueError("盘中 ETF 扩容须保留原 14 只及其相对顺序")
    index_groups = tuple((group["name"], tuple(group["codes"])) for group in groups)

    entries = config.get("activations")
    if not isinstance(entries, list):
        raise ValueError("盘中 ETF 名单须配置生效日期列表")
    activations: list[tuple[date, str]] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("watchlist_version") not in ("14", "16"):
            raise ValueError("盘中 ETF 名单生效版本须为 14 或 16")
        day_text = entry.get("effective_trade_date")
        try:
            effective = date.fromisoformat(day_text)
        except (TypeError, ValueError):
            raise ValueError("盘中 ETF 名单生效日期须为 YYYY-MM-DD") from None
        if effective.isoformat() != day_text or (activations and effective <= activations[-1][0]):
            raise ValueError("盘中 ETF 名单生效日期须为 YYYY-MM-DD 且严格递增")
        activations.append((effective, entry["watchlist_version"]))
    return RealtimeEtfWatchlist(legacy, expanded, index_groups, tuple(activations))
