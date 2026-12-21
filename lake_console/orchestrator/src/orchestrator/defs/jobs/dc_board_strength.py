import dagster as dg

from orchestrator.defs.assets.dc_board_strength import gold_dc_board_strength
from orchestrator.defs.run_contracts.dc_board_strength import JOB

gold_dc_board_strength_update_job = dg.define_asset_job(
    JOB,
    selection=dg.AssetSelection.assets(gold_dc_board_strength)
    | dg.AssetSelection.checks_for_assets(gold_dc_board_strength),
    description="按股票开市日新增一份东方财富最强板块统计并检查。中断后核对原运行，通过其检查点恢复。",
)
