"""Standalone publication job for one index-weight month."""

import dagster as dg

from orchestrator.defs.assets.index_weight import raw_tushare_index_weight
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_JOB

raw_tushare_index_weight_update_job = dg.define_asset_job(
    name=INDEX_WEIGHT_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_index_weight)
    | dg.AssetSelection.checks_for_assets(raw_tushare_index_weight),
    description="下载或发布一个指数自然月的成分权重 Raw，执行字段及覆盖检查。",
)
