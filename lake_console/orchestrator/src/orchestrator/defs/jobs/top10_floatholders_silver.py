"""Manual build and refresh of a single holder reporting period."""

import dagster as dg

from orchestrator.defs.run_contracts.top10_floatholders_silver import (
    SILVER_TOP10_FLOATHOLDERS_ASSET,
    SILVER_TOP10_FLOATHOLDERS_JOB,
)

silver_stock_top10_floatholders_job = dg.define_asset_job(
    SILVER_TOP10_FLOATHOLDERS_JOB,
    selection=dg.AssetSelection.assets(SILVER_TOP10_FLOATHOLDERS_ASSET)
    | dg.AssetSelection.checks_for_assets(SILVER_TOP10_FLOATHOLDERS_ASSET),
    description="人工生成或核验后更新一个报告期的前十大流通股东 Silver。",
)
