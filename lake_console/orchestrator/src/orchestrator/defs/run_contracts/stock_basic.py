"""Scheduled full snapshots are identified by business date, stage and Raw content."""

from datetime import time

import dagster as dg

RAW = "raw_tushare_stock_basic"
BASIC = "silver_stock_basic"
LIFECYCLE = "silver_stock_lifecycle"
SNAPSHOTS = (RAW, BASIC, LIFECYCLE)
MORNING = "morning"
RECHECK = "morning_recheck"
AFTERNOON = "afternoon"
START = time(8, 30)
RECHECK_START = time(9, 10)
CLOSE_REFRESH = time(17)
RECHECK_END = time(10)
STAGE_KEY = "goldenshare/stock_basic_stage"
DAY_KEY = "goldenshare/stock_basic_date"
SOURCE_KEY = "goldenshare/stock_basic_raw_sha256"

SNAPSHOT_CONFIG = dg.Shape(
    {
        "trade_date": dg.Field(str, default_value=""),
        "stage": dg.Field(
            dg.Enum(
                "StockBasicStage",
                [
                    dg.EnumValue(name)
                    for name in ("manual", MORNING, RECHECK, AFTERNOON)
                ],
            ),
            default_value="manual",
        ),
        "raw_sha256": dg.Field(str, default_value=""),
    }
)


def build_stock_basic_run_config(
    day: str, stage: str, *, raw_sha256: str | None = None
) -> dict:
    values = {"trade_date": day, "stage": stage}
    if raw_sha256 is not None:
        values["raw_sha256"] = raw_sha256
    assets = (RAW,) if raw_sha256 is None else (BASIC, LIFECYCLE)
    return {"ops": {asset: {"config": values} for asset in assets}}
