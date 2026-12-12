import dagster as dg

from orchestrator.defs.assets.limit_list_ths import (
    raw_tushare_limit_list_ths,
    silver_limit_list_ths,
)

raw_limit_list_ths_update_job = dg.define_asset_job(
    "raw_limit_list_ths_update_job",
    selection=dg.AssetSelection.assets(
        raw_tushare_limit_list_ths, silver_limit_list_ths
    ),
    description="按交易日采集同花顺涨跌停榜单，交付五类榜单的 Raw、Silver 和两层检查。",
)
