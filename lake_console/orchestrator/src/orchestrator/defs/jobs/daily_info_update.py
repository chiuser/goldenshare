"""Single-date Raw job for Tushare market trading statistics."""

import dagster as dg

from orchestrator.defs.assets.daily_info import raw_tushare_daily_info
from orchestrator.defs.daily_info_contract import DAILY_INFO_JOB

raw_tushare_daily_info_update_job = dg.define_asset_job(
    name=DAILY_INFO_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_daily_info)
    | dg.AssetSelection.checks_for_assets(raw_tushare_daily_info),
    description="写入单日沪深市场每日交易统计 Raw，并执行两项检查。",
)
