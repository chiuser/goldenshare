"""The single-day Raw index indicator publication job."""

import dagster as dg

from orchestrator.defs.assets.index_daily_basic import raw_tushare_index_daily_basic
from orchestrator.defs.index_daily_basic_contract import INDEX_DAILY_BASIC_JOB

raw_tushare_index_daily_basic_update_job = dg.define_asset_job(
    name=INDEX_DAILY_BASIC_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_index_daily_basic)
    | dg.AssetSelection.checks_for_assets(raw_tushare_index_daily_basic),
    description="下载或发布一个开市日的指数每日指标 Raw，并执行字段和覆盖检查。",
)
