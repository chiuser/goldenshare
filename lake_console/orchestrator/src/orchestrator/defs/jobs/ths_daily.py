import dagster as dg

from orchestrator.defs.assets.ths_daily import raw_tushare_ths_daily, silver_ths_daily

raw_ths_daily_update_job = dg.define_asset_job(
    "raw_ths_daily_update_job",
    selection=dg.AssetSelection.assets(raw_tushare_ths_daily, silver_ths_daily),
    description="按交易日采集同花顺板块日线行情，交付全部市场的 Raw、Silver 和两层检查。",
)
