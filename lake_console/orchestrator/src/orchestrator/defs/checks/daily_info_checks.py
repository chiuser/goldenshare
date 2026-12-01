"""Check the complete physical contract and source evidence for each Raw day."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.assets.daily_info import raw_tushare_daily_info
from orchestrator.defs.daily_info_contract import DAILY_INFO_ASSET, DAILY_INFO_CHECKS
from orchestrator.defs.io.daily_info_raw import (
    audit_daily_info_file,
    daily_info_evidence,
    daily_info_file_matches,
)
from orchestrator.defs.partitions import trade_date_partition_raw_daily_info
from orchestrator.defs.paths import raw_daily_info_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata


def daily_info_check_result(path, day, audit, evidence, *, coverage):
    if audit is None:
        message = "正式沪深市场每日交易统计文件缺失或不可读。"
    elif coverage and not daily_info_file_matches(path, audit, day, evidence):
        message = "交易日期、分类、源交付行数或正式文件指纹不一致。"
    elif not coverage and not audit.schema_valid:
        message = "14 个物理列的名称、顺序、类型或非空键不符。"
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
    path = raw_daily_info_path(lake_root.root(), day)
    try:
        with duckdb.connect() as connection:
            audit = audit_daily_info_file(connection, path, day)
    except (duckdb_package.Error, OSError):
        audit = None
    record = None
    if coverage and audit is not None:
        records = context.instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=dg.AssetKey(DAILY_INFO_ASSET), asset_partitions=[day]
            ),
            limit=1,
        ).records
        record = records[0] if records else None
    return daily_info_check_result(
        path, day, audit, daily_info_evidence(record), coverage=coverage
    )


@dg.asset_check(
    asset=raw_tushare_daily_info,
    name=DAILY_INFO_CHECKS[0],
    partitions_def=trade_date_partition_raw_daily_info,
    blocking=True,
    description="核对全部 14 列的名称、顺序、物理类型与非空业务键。",
)
def raw_tushare_daily_info_source_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _check(context, lake_root, duckdb, coverage=False)


@dg.asset_check(
    asset=raw_tushare_daily_info,
    name=DAILY_INFO_CHECKS[1],
    partitions_def=trade_date_partition_raw_daily_info,
    blocking=True,
    description="核对目标日期、分类键、适用沪深分类、源端行数与文件指纹。",
)
def raw_tushare_daily_info_partition_coverage_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _check(context, lake_root, duckdb, coverage=True)
