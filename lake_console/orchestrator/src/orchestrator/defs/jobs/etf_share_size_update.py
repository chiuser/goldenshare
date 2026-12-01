"""Single-date ETF share-size Raw Job selection."""

import dagster as dg

from orchestrator.defs.assets.etf_share_size import raw_tushare_etf_share_size
from orchestrator.defs.etf_share_size_contract import ETF_SHARE_SIZE_JOB

raw_tushare_etf_share_size_update_job = dg.define_asset_job(
    name=ETF_SHARE_SIZE_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_etf_share_size)
    | dg.AssetSelection.checks_for_assets(raw_tushare_etf_share_size),
    description="下载或发布一个开市日的 ETF 份额规模 Raw，并执行两项检查。",
)
