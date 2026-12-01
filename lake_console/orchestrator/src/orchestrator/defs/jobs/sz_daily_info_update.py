"""Single-date Raw job for Tushare market trading statistics."""

import dagster as dg

from orchestrator.defs.assets.sz_daily_info import raw_tushare_sz_daily_info
from orchestrator.defs.sz_daily_info_contract import SZ_DAILY_INFO_JOB

raw_tushare_sz_daily_info_update_job = dg.define_asset_job(
    name=SZ_DAILY_INFO_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_sz_daily_info)
    | dg.AssetSelection.checks_for_assets(raw_tushare_sz_daily_info),
    description="写入单日深圳市场每日交易概况 Raw，并执行两项检查。",
)
