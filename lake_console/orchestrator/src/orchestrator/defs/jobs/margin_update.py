"""The standalone, single-date margin job."""

import dagster as dg

from orchestrator.defs.assets.margin import raw_tushare_margin
from orchestrator.defs.margin_contract import MARGIN_JOB

raw_tushare_margin_update_job = dg.define_asset_job(
    name=MARGIN_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_margin)
    | dg.AssetSelection.checks_for_assets(raw_tushare_margin),
    description="写入单日融资融券交易汇总 Raw，并执行源字段和交易所覆盖检查。",
)
