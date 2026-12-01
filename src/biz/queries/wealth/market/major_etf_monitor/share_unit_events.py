"""Confirmed ETF share-unit changes that have been checked against DG."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ShareUnitChange:
    ts_code: str
    share_unit_change_trade_date: date
    announcement_url: str
    announcement_event_date: date


# No announcement-backed event has been registered for the monitored ETFs.
CONFIRMED_SHARE_UNIT_CHANGES: tuple[ShareUnitChange, ...] = ()
