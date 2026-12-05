import dagster as dg

from orchestrator.defs.assets.limit_list_d import (
    raw_tushare_limit_list_d,
    silver_limit_list_d,
)

raw_limit_list_d_update_job = dg.define_asset_job(
    "raw_limit_list_d_update_job",
    selection=dg.AssetSelection.assets(raw_tushare_limit_list_d, silver_limit_list_d),
    description="按一个股票交易日下载每日涨跌停名单并交付 Raw、Silver 和两层检查。",
)
