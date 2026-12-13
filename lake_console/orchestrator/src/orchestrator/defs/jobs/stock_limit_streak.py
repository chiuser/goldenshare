import dagster as dg

from orchestrator.defs.assets.stock_limit_streak import gold_stock_limit_streak
from orchestrator.defs.run_contracts.stock_limit_streak import JOB

gold_stock_limit_streak_update_job = dg.define_asset_job(
    JOB,
    selection=(
        dg.AssetSelection.assets(gold_stock_limit_streak)
        | dg.AssetSelection.checks_for_assets(gold_stock_limit_streak)
    ),
    description="按开市日增量计算股票收盘封板与连板天梯并核对输入版本。",
)
