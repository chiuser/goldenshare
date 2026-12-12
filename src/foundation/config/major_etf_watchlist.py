"""Read the fixed ETF watchlists for daily and realtime monitoring."""

from __future__ import annotations

import json
import re
from pathlib import Path


_WATCHLIST_PATH = Path(__file__).resolve().parents[3] / "config/wealth/major-etf-monitor-codes.json"
_DAILY_WATCHLIST_PATH = _WATCHLIST_PATH.with_name("major-etf-daily-monitor-codes.json")
MAJOR_ETF_DAILY_COUNT = 16


def load_major_etf_watchlist() -> tuple[str, ...]:
    return _load_codes(_WATCHLIST_PATH, 14)


def load_major_etf_daily_watchlist() -> tuple[str, ...]:
    return _load_codes(_DAILY_WATCHLIST_PATH, MAJOR_ETF_DAILY_COUNT)


def _load_codes(path: Path, expected_count: int) -> tuple[str, ...]:
    codes = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(codes, list)
        or len(codes) != expected_count
        or any(not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) for code in codes)
        or len(set(codes)) != expected_count
    ):
        raise ValueError(f"主要 ETF 名单必须包含 {expected_count} 个不重复的场内代码")
    return tuple(codes)
