import dagster as dg

from orchestrator.defs.assets.ths_member import (
    raw_tushare_ths_member,
    silver_ths_member,
)

raw_ths_member_update_job = dg.define_asset_job(
    "raw_ths_member_update_job",
    selection=dg.AssetSelection.assets(raw_tushare_ths_member, silver_ths_member),
    description="按交易日采集同花顺板块成分，交付 A 股全部板块的 Raw、Silver 和两层检查。",
)
