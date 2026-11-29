"""History and update jobs write the same Raw asset through the DG queue."""

import dagster as dg

from orchestrator.defs.run_contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_ASSET,
    TOP10_FLOAT_HOLDERS_HISTORY_JOB,
    TOP10_FLOAT_HOLDERS_UPDATE_JOB,
)

_SELECTION = dg.AssetSelection.assets(
    TOP10_FLOAT_HOLDERS_ASSET
) | dg.AssetSelection.checks_for_assets(
    TOP10_FLOAT_HOLDERS_ASSET,
)
raw_top10_floatholders_history_job = dg.define_asset_job(
    TOP10_FLOAT_HOLDERS_HISTORY_JOB,
    selection=_SELECTION,
    description="按 A 股股票生命周期同步前十大流通股东 Raw 历史及人工整轮重跑。",
)
raw_top10_floatholders_update_job = dg.define_asset_job(
    TOP10_FLOAT_HOLDERS_UPDATE_JOB,
    selection=_SELECTION,
    description="按披露窗口补缺、指定期刷新或按原配置整轮重跑。",
)
