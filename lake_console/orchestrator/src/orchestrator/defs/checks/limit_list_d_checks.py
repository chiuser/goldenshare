"""Blocking physical contracts for the two daily limit-list assets."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.assets.limit_list_d import (
    materialization_digest,
    raw_tushare_limit_list_d,
    silver_limit_list_d,
)
from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListStore,
    fingerprint,
)
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.limit_list_d import (
    RAW_ASSET,
    RAW_CHECK,
    SILVER_ASSET,
    SILVER_CHECK,
)


def _check(context, lake_root, duckdb, layer, asset):
    day = context.partition_key
    store = LimitListStore(lake_root.root())
    try:
        with duckdb.connect() as db:
            counts = store.audit(db, day, layer)
        if fingerprint(store.target(day, layer)) != materialization_digest(
            context.instance, asset, day
        ):
            raise LimitListError(f"{day} 文件指纹与当前物化不一致")
    except (Error, LimitListError, OSError) as error:
        return dg.AssetCheckResult(passed=False, metadata={"reason": str(error)})
    return dg.AssetCheckResult(passed=True, metadata=counts)


@dg.asset_check(
    asset=raw_tushare_limit_list_d,
    name=RAW_CHECK,
    partitions_def=cn_a_stock_trade_days,
    blocking=True,
)
def raw_tushare_limit_list_d_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, "raw", RAW_ASSET)


@dg.asset_check(
    asset=silver_limit_list_d,
    name=SILVER_CHECK,
    partitions_def=cn_a_stock_trade_days,
    blocking=True,
)
def silver_limit_list_d_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, "silver", SILVER_ASSET)
