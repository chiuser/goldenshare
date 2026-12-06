"""Read the fixed ETF watchlist shared by Wealth and the realtime collector."""

from __future__ import annotations

import json
import re
from pathlib import Path


_WATCHLIST_PATH = Path(__file__).resolve().parents[3] / "config/wealth/major-etf-monitor-codes.json"


def load_major_etf_watchlist() -> tuple[str, ...]:
    codes = json.loads(_WATCHLIST_PATH.read_text(encoding="utf-8"))
    if (
        not isinstance(codes, list)
        or len(codes) != 14
        or any(not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) for code in codes)
        or len(set(codes)) != 14
    ):
        raise ValueError("主要 ETF 名单必须包含 14 个不重复的场内代码")
    return tuple(codes)
