"""Shared inputs and handover date for the derived stock ladder."""

from datetime import date

ASSET = "gold_stock_limit_streak"
DATASET = "stock_limit_streak"
CHECK = f"{ASSET}_partition_contract_check"
JOB = f"{ASSET}_update_job"
FIRST_DAY: date | None = date(2026, 12, 14)
DAILY = (
    "silver_stock_daily",
    "silver_stk_limit",
    "silver_stock_suspend_daily",
    "silver_limit_list_d",
    "silver_limit_list_ths",
)
IDENTITY = "silver_stock_identity_map"
INPUTS = (*DAILY, IDENTITY)
