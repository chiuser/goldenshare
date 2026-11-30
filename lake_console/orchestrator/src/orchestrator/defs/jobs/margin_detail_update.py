"""Single-date DG Raw job for financing and lending details."""

import dagster as dg

from orchestrator.defs.assets.margin_detail import raw_tushare_margin_detail
from orchestrator.defs.margin_detail_contract import MARGIN_DETAIL_JOB

raw_tushare_margin_detail_update_job = dg.define_asset_job(
    name=MARGIN_DETAIL_JOB,
    selection=dg.AssetSelection.assets(raw_tushare_margin_detail)
    | dg.AssetSelection.checks_for_assets(raw_tushare_margin_detail),
    description="写入单日融资融券交易明细 Raw，并执行源字段和分区覆盖检查。",
)
