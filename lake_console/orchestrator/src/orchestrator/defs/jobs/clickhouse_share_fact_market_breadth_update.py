import dagster as dg

from orchestrator.defs.assets.clickhouse_serving import (
    ch_share_fact_market_breadth_daily,
)
from orchestrator.defs.partitions import cn_a_stock_trade_days


def _empty_check_refresh_run_config(_partition_key: str) -> dict[str, object]:
    return {}


clickhouse_share_fact_market_breadth_update_job = dg.define_asset_job(
    name="clickhouse_share_fact_market_breadth_update_job",
    selection=(
        dg.AssetSelection.assets(ch_share_fact_market_breadth_daily)
        | dg.AssetSelection.checks_for_assets(ch_share_fact_market_breadth_daily)
    ),
    description="更新 ClickHouse 行情事实市场宽度日表 serving 副本。",
)


clickhouse_share_fact_market_breadth_check_refresh_job = dg.define_asset_job(
    name="clickhouse_share_fact_market_breadth_check_refresh_job",
    selection=dg.AssetSelection.checks_for_assets(ch_share_fact_market_breadth_daily),
    config=dg.PartitionedConfig(
        partitions_def=cn_a_stock_trade_days,
        run_config_for_partition_key_fn=_empty_check_refresh_run_config,
    ),
    partitions_def=cn_a_stock_trade_days,
    description="仅检查本机 ClickHouse 市场宽度日表及其与 Gold 的一致性，不改写数据。",
)
