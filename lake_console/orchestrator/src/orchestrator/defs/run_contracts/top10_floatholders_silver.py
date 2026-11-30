"""Manually requested reporting periods for the effective holder lists."""

import dagster as dg
from pydantic import Field

SILVER_TOP10_FLOATHOLDERS_DATASET = "stock_top10_floatholders"
SILVER_TOP10_FLOATHOLDERS_ASSET = "silver_stock_top10_floatholders"
SILVER_TOP10_FLOATHOLDERS_CHECK = f"{SILVER_TOP10_FLOATHOLDERS_ASSET}_contract_check"
SILVER_TOP10_FLOATHOLDERS_JOB = f"{SILVER_TOP10_FLOATHOLDERS_ASSET}_job"
SILVER_TOP10_FLOATHOLDERS_CONTRACT = "stock_top10_floatholders_effective_list"


class SilverTop10FloatholdersConfig(dg.Config):
    report_period: str
    ts_codes: list[str] = Field(default_factory=list)
    original_run_id: str | None = None
