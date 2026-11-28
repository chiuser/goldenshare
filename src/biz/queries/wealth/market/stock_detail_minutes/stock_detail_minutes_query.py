from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class StockMinuteQueryWindow:
    query_end_date: date
    expected_end_date: date | None
