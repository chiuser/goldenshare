"""Physical schema and partition delivery checks for Tushare margin."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.io.margin_raw import (
    audit_margin_file,
    margin_file_sha256,
    margin_materialization,
)
from orchestrator.defs.margin_contract import (
    MARGIN_ASSET,
    MARGIN_CHECKS,
    margin_exchanges_for_day,
)
from orchestrator.defs.partitions import cn_a_margin_trade_days
from orchestrator.defs.paths import raw_margin_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata


def margin_check_result(path, day, audit, evidence, *, coverage):
    failure = None
    count = audit.row_count if audit else 0
    if audit is None:
        failure = "正式 Parquet 文件缺失或不可读"
    elif coverage:
        if not audit.coverage_valid:
            failure = "交易日期错误、交易所缺失或业务键重复"
        elif not (
            evidence.get("goldenshare/trade_date") == day
            and evidence.get("goldenshare/exchanges") == list(margin_exchanges_for_day(day))
            and evidence.get("goldenshare/source_row_count") == count
            and evidence.get("goldenshare/download_complete") is True
            and evidence.get("goldenshare/source_page_count") == 1
            and evidence.get("goldenshare/file_sha256") == margin_file_sha256(path)
        ):
            failure = "源端完成记录、交易所、行数或正式文件指纹不一致"
    elif not audit.schema_valid:
        failure = "九个物理字段的名称、顺序、类型或非空键不符"

    return dg.AssetCheckResult(
        passed=failure is None,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata=build_check_metadata(
            check_scope="reconciliation" if coverage else "schema",
            checked_row_count=count,
            file_path=path,
            extra_metadata={
                "summary": failure or "核对通过。",
                "next_action": "查看同日源响应与发布记录。"
                if failure
                else "可继续使用。",
            },
        ),
    )


def _margin_check(context, lake_root, duckdb, *, coverage):
    day = context.partition_key
    path = raw_margin_path(lake_root.root(), day)
    try:
        with duckdb.connect() as connection:
            audit = audit_margin_file(connection, path, day)
        record = margin_materialization(context.instance, day) if coverage else None
        metadata = record.asset_materialization.metadata if record else {}
        return margin_check_result(
            path, day, audit, {key: value.value for key, value in metadata.items()}, coverage=coverage
        )
    except (duckdb_package.Error, OSError):
        return margin_check_result(path, day, None, {}, coverage=coverage)


@dg.asset_check(
    asset=MARGIN_ASSET,
    name=MARGIN_CHECKS[0],
    partitions_def=cn_a_margin_trade_days,
    blocking=True,
    description="检查全部九个物理字段的名称、顺序、类型和非空键。",
)
def raw_tushare_margin_source_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _margin_check(context, lake_root, duckdb, coverage=False)


@dg.asset_check(
    asset=MARGIN_ASSET,
    name=MARGIN_CHECKS[1],
    partitions_def=cn_a_margin_trade_days,
    blocking=True,
    description="按日期检查适用交易所各一行，并与完整下载的行数和正式文件指纹对账。",
)
def raw_tushare_margin_partition_coverage_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    return _margin_check(context, lake_root, duckdb, coverage=True)
