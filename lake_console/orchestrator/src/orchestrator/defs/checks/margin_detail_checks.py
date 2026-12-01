"""Check the physical schema and complete partition delivery for margin details."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.io.margin_detail_raw import (
    audit_margin_detail_file,
    margin_detail_materialization,
    margin_detail_sha256,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_ASSET,
    MARGIN_DETAIL_CHECKS,
)
from orchestrator.defs.partitions import cn_a_margin_detail_trade_days
from orchestrator.defs.paths import raw_margin_detail_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata
from orchestrator.defs.source_readiness.margin_detail import (
    margin_detail_delivery_complete,
)


def margin_detail_check_result(path, day, audit, evidence, *, coverage):
    count = audit.row_count if audit else 0
    failed = None
    if audit is None:
        failed = "正式融资融券交易明细文件缺失或不可读"
    elif coverage:
        if not audit.coverage_valid:
            failed = "目标日期、证券键或适用市场覆盖不完整"
        elif not (
            evidence.get("trade_date") == day
            and evidence.get("source_row_count") == count
            and evidence.get("markets") == list(audit.markets)
            and margin_detail_delivery_complete(day, evidence)
            and evidence.get("file_sha256") == margin_detail_sha256(path)
        ):
            failed = "正式文件与源端交付记录、行数或指纹不一致"
    elif not audit.schema_and_keys_valid:
        failed = "11 个物理字段的名称、顺序、类型或非空证券键不符"

    return dg.AssetCheckResult(
        passed=failed is None,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata=build_check_metadata(
            check_scope="reconciliation" if coverage else "schema",
            checked_row_count=count,
            file_path=path,
            extra_metadata={
                "summary": failed or "核对通过。",
                "next_action": "查看源端请求和正式发布记录。"
                if failed
                else "可继续使用。",
            },
        ),
    )


def _detail_check(context, lake_root, duckdb, *, coverage):
    day = context.partition_key
    path = raw_margin_detail_path(lake_root.root(), day)
    try:
        with duckdb.connect() as connection:
            audit = audit_margin_detail_file(connection, path, day)
        record = (
            margin_detail_materialization(context.instance, day) if coverage else None
        )
        metadata = record.asset_materialization.metadata if record else {}
        evidence = {
            key.removeprefix("goldenshare/"): value.value
            for key, value in metadata.items()
        }
        return margin_detail_check_result(path, day, audit, evidence, coverage=coverage)
    except (duckdb_package.Error, OSError):
        return margin_detail_check_result(path, day, None, {}, coverage=coverage)


@dg.asset_check(
    asset=MARGIN_DETAIL_ASSET,
    name=MARGIN_DETAIL_CHECKS[0],
    partitions_def=cn_a_margin_detail_trade_days,
    blocking=True,
    description="核对 11 个物理列、类型和非空业务键，保留合法空名称和小数。",
)
def raw_tushare_margin_detail_source_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _detail_check(context, lake_root, duckdb, coverage=False)


@dg.asset_check(
    asset=MARGIN_DETAIL_ASSET,
    name=MARGIN_DETAIL_CHECKS[1],
    partitions_def=cn_a_margin_detail_trade_days,
    blocking=True,
    description="核对日期和唯一证券键、当日适用市场、源端交付完整性和文件指纹。",
)
def raw_tushare_margin_detail_partition_coverage_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _detail_check(context, lake_root, duckdb, coverage=True)
