"""Check the complete physical contract and source evidence for each Raw day."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.assets.sz_daily_info import raw_tushare_sz_daily_info
from orchestrator.defs.io.sz_daily_info_raw import (
    audit_sz_daily_info_file,
    sz_daily_info_evidence,
    sz_daily_info_file_matches,
)
from orchestrator.defs.partitions import trade_date_partition_raw_sz_daily_info
from orchestrator.defs.paths import raw_sz_daily_info_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata
from orchestrator.defs.sz_daily_info_contract import (
    SZ_DAILY_INFO_ASSET,
    SZ_DAILY_INFO_CHECKS,
)


def sz_daily_info_check_result(path, day, audit, evidence, *, coverage):
    if audit is None:
        message = "正式深圳市场每日交易概况文件缺失或不可读。"
    elif coverage and not sz_daily_info_file_matches(path, audit, day, evidence):
        message = "交易日期、分类、源交付行数或正式文件指纹不一致。"
    elif not coverage and not audit.schema_valid:
        message = "9 个物理列的名称、顺序、类型或非空键不符。"
    else:
        message = None
    return dg.AssetCheckResult(
        passed=message is None,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata=build_check_metadata(
            check_scope="reconciliation" if coverage else "schema",
            checked_row_count=audit.row_count if audit else 0,
            file_path=path,
            extra_metadata={"summary": message or "核对通过。"},
        ),
    )


def _check(context, lake_root, duckdb, *, coverage):
    day = context.partition_key
    path = raw_sz_daily_info_path(lake_root.root(), day)
    try:
        with duckdb.connect() as connection:
            audit = audit_sz_daily_info_file(connection, path, day)
    except (duckdb_package.Error, OSError):
        audit = None
    record = None
    if coverage and audit is not None:
        records = context.instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=dg.AssetKey(SZ_DAILY_INFO_ASSET), asset_partitions=[day]
            ),
            limit=1,
        ).records
        record = records[0] if records else None
    return sz_daily_info_check_result(
        path, day, audit, sz_daily_info_evidence(record), coverage=coverage
    )


@dg.asset_check(
    asset=raw_tushare_sz_daily_info,
    name=SZ_DAILY_INFO_CHECKS[0],
    partitions_def=trade_date_partition_raw_sz_daily_info,
    blocking=True,
    description="核对全部 9 列的名称、顺序、物理类型与非空业务键。",
)
def raw_tushare_sz_daily_info_source_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _check(context, lake_root, duckdb, coverage=False)


@dg.asset_check(
    asset=raw_tushare_sz_daily_info,
    name=SZ_DAILY_INFO_CHECKS[1],
    partitions_def=trade_date_partition_raw_sz_daily_info,
    blocking=True,
    description="核对目标日期、分类键、适用深市分类、源端行数与文件指纹。",
)
def raw_tushare_sz_daily_info_partition_coverage_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _check(context, lake_root, duckdb, coverage=True)
