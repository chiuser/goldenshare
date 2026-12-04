import dagster as dg

from orchestrator.defs.assets.stk_limit import raw_tushare_stk_limit, silver_stk_limit

raw_stk_limit_update_job = dg.define_asset_job(
    "raw_stk_limit_update_job",
    selection=dg.AssetSelection.assets(raw_tushare_stk_limit, silver_stk_limit),
    description="抓取当日股票涨跌停价格并交付 Raw、Silver 和两层检查。",
)
