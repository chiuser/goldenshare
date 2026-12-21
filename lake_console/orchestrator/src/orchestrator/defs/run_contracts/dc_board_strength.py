"""Approved scope of the Eastmoney concept and industry rankings."""

from datetime import date

ASSET = "gold_dc_board_strength"
DATASET = "dc_board_strength"
CHECK = f"{ASSET}_partition_contract_check"
JOB = f"{ASSET}_update_job"
HISTORY_START = date(2026, 5, 27)
FIRST_DAY: date | None = None

INPUTS = (
    "silver_dc_index",
    "silver_dc_member",
    "silver_dc_daily",
    "gold_stock_limit_streak",
)
RULE_VERSION = "dc_board_strength_v1"
CONCEPT_VERSION = "eastmoney_dc_concept_classification.cn_a.v3"
INDUSTRY_VERSION = "eastmoney_dc_industry_hierarchy.cn_a.v2"
