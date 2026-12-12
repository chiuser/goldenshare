import dagster as dg

from orchestrator.defs.assets.ths_index import raw_tushare_ths_index, silver_ths_index

raw_ths_index_update_job = dg.define_asset_job(
    "raw_ths_index_update_job",
    selection=dg.AssetSelection.assets(raw_tushare_ths_index, silver_ths_index),
    description="采集当日同花顺板块列表，交付全部市场的 Raw、Silver 和两层检查。",
)
