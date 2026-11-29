"""Run inputs and natural-date fiscal disclosure windows."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import dagster as dg
from pydantic import Field

TOP10_FLOAT_HOLDERS_ASSET = "raw_tushare_top10_floatholders"
TOP10_FLOAT_HOLDERS_CHECK = f"{TOP10_FLOAT_HOLDERS_ASSET}_contract_check"
TOP10_FLOAT_HOLDERS_HISTORY_JOB = "raw_top10_floatholders_history_job"
TOP10_FLOAT_HOLDERS_UPDATE_JOB = "raw_top10_floatholders_update_job"
TOP10_FLOAT_HOLDERS_PACING_LIMIT = 260
CHINA_TIME = ZoneInfo("Asia/Shanghai")


class Top10FloatHoldersBudget(dg.Config):
    account_requests_per_minute: int = Field(gt=0)
    allocated_daily_requests: int = Field(gt=0)
    max_requests: int = Field(gt=0)
    download_seconds: float = Field(gt=0)
    run_seconds: float = Field(gt=0)
    staging_bytes: int = Field(gt=0)
    memory_limit: str


class Top10FloatHoldersConfig(dg.Config):
    mode: Literal["history", "daily", "period", "replay"]
    budget: Top10FloatHoldersBudget
    business_date: str | None = None
    periods: list[str] = Field(default_factory=list)
    stock_basic_version: list[int] = Field(default_factory=list)
    ts_codes: list[str] = Field(default_factory=list)
    period: str | None = None
    original_run_id: str | None = None
    page_size: int = Field(default=1000, gt=0, le=1000)


def disclosure_periods(day: date) -> tuple[str, ...]:
    year = day.year
    extension = timedelta(days=15)
    windows = (
        (date(year, 1, 1), date(year, 4, 30), date(year - 1, 12, 31)),
        (date(year, 4, 1), date(year, 4, 30), date(year, 3, 31)),
        (date(year, 7, 1), date(year, 8, 31), date(year, 6, 30)),
        (date(year, 10, 1), date(year, 10, 31), date(year, 9, 30)),
    )
    return tuple(
        period.isoformat()
        for start, end, period in windows
        if start <= day <= end + extension
    )


def normalize_report_period(value: str) -> str:
    period = date.fromisoformat(value)
    if (period.month, period.day) not in {(3, 31), (6, 30), (9, 30), (12, 31)}:
        raise ValueError("报告期必须为自然季度末")
    return period.isoformat()


@dataclass(frozen=True)
class HolderRequest:
    ts_code: str
    periods: tuple[str, ...] = ()
