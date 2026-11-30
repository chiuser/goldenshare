"""Same-partition physical and source coverage checks for index weight."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_CHECKS,
)
from orchestrator.defs.io.index_weight_raw import (
    audit_index_weight_file,
    index_weight_file_sha256,
    index_weight_materialization,
)
from orchestrator.defs.partitions import index_weight_index_months
from orchestrator.defs.paths import raw_index_weight_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata


@dg.multi_asset_check(
    specs=[
        dg.AssetCheckSpec(
            name=name,
            asset=INDEX_WEIGHT_ASSET,
            blocking=True,
            partitions_def=index_weight_index_months,
            description=description,
        )
        for name, description in zip(
            INDEX_WEIGHT_CHECKS,
            (
                "四个物理列、类型和非空主键。",
                "指数、自然月和源批次行数与发布证据一致。",
            ),
            strict=True,
        )
    ],
    can_subset=True,
)
def index_weight_raw_checks(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    partition = context.partition_key
    path = raw_index_weight_path(lake_root.root(), partition)
    selected = {key.name for key in context.selected_asset_check_keys}
    try:
        with duckdb.connect() as connection:
            audit = audit_index_weight_file(connection, path, partition)
    except (duckdb_package.Error, OSError):
        audit = None

    for i, name in enumerate(INDEX_WEIGHT_CHECKS):
        if name not in selected:
            continue
        failure = ""
        if audit is None:
            failure = "Raw 文件不存在或不可读。"
        elif i == 0 and not audit.schema_valid:
            failure = "四个物理字段的名称、顺序、类型或非空键不符。"
        elif i == 1:
            if not audit.coverage_valid:
                failure = "指数、自然月、批次日期或业务键不符。"
            else:
                record = index_weight_materialization(context.instance, partition)
                evidence = (
                    {
                        key: item.value
                        for key, item in record.asset_materialization.metadata.items()
                    }
                    if record
                    else {}
                )
                if not (
                    evidence.get("goldenshare/partition") == partition
                    and evidence.get("goldenshare/download_complete") is True
                    and evidence.get("goldenshare/batch_rows") == audit.batch_rows
                    and evidence.get("goldenshare/file_sha256")
                    == index_weight_file_sha256(path)
                ):
                    failure = "实际批次行数或文件指纹与完整源下载记录不符。"
        yield dg.AssetCheckResult(
            asset_key=INDEX_WEIGHT_ASSET,
            check_name=name,
            passed=not failure,
            metadata=build_check_metadata(
                check_scope="schema" if i == 0 else "reconciliation",
                file_path=path,
                checked_row_count=sum(audit.batch_rows.values()) if audit else 0,
                extra_metadata={"summary": failure or "核对通过。"},
            ),
        )
