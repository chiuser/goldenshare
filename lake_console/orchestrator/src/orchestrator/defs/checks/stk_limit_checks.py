"""Blocking physical contracts for the two stock-limit assets."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.assets.stk_limit import (
    materialization_digest,
    raw_tushare_stk_limit,
    silver_stk_limit,
)
from orchestrator.defs.io.stk_limit import (
    StkLimitInvalid,
    StkLimitStore,
    audit_file,
    file_hash,
)
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.stk_limit import (
    RAW_ASSET,
    RAW_CHECK,
    SILVER_ASSET,
    SILVER_CHECK,
)


def _check(context, lake_root, duckdb, layer):
    day = context.partition_key
    path = StkLimitStore(lake_root.root()).target(day, layer)
    try:
        with duckdb.connect() as db:
            rows = audit_file(db, path, day, layer)
        asset_name = RAW_ASSET if layer == "raw" else SILVER_ASSET
        if file_hash(path) != materialization_digest(context.instance, asset_name, day):
            raise StkLimitInvalid("文件指纹与物化记录不一致")
    except (StkLimitInvalid, Error, OSError) as ex:
        return dg.AssetCheckResult(
            passed=False,
            severity=dg.AssetCheckSeverity.ERROR,
            metadata={"path": str(path), "reason": str(ex)},
        )
    return dg.AssetCheckResult(
        passed=True, metadata={"path": str(path), "row_count": rows}
    )


@dg.asset_check(
    asset=raw_tushare_stk_limit,
    name=RAW_CHECK,
    partitions_def=cn_a_stock_current_trade_days,
    blocking=True,
)
def raw_tushare_stk_limit_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, "raw")


@dg.asset_check(
    asset=silver_stk_limit,
    name=SILVER_CHECK,
    partitions_def=cn_a_stock_current_trade_days,
    blocking=True,
)
def silver_stk_limit_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, "silver")
