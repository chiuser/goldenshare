"""Check the physical files reported by the latest Raw materialization."""

import dagster as dg

from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io.stock_period_raw import file_digest
from orchestrator.defs.io.top10_floatholders import validate_holder_file
from orchestrator.defs.paths import (
    raw_top10_floatholders_path,
    raw_top10_floatholders_workdir,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata
from orchestrator.defs.run_contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_ASSET,
    TOP10_FLOAT_HOLDERS_CHECK,
)


@dg.asset_check(
    asset=TOP10_FLOAT_HOLDERS_ASSET, name=TOP10_FLOAT_HOLDERS_CHECK, blocking=True
)
def raw_tushare_top10_floatholders_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
) -> dg.AssetCheckResult:
    root = lake_root.root()
    records = context.instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(TOP10_FLOAT_HOLDERS_ASSET)),
        limit=1,
    ).records
    proofs = (
        metadata(records[0].asset_materialization).get("published", {})
        if records
        else {}
    )
    settings = DuckDBConnectionSettings(
        temp_directory=raw_top10_floatholders_workdir(root, context.run.run_id)
        / "check-spill",
    )
    try:
        if not proofs:
            raise ValueError("找不到前十大流通股东的正式发布记录")
        count = 0
        with connect_configured_duckdb(settings) as connection:
            for period, proof in proofs.items():
                path = raw_top10_floatholders_path(root, period)
                rows = validate_holder_file(connection, path, period)
                if rows != proof["row_count"] or file_digest(path) != proof["sha256"]:
                    raise ValueError(f"文件与正式发布记录不一致：{period}")
                count += rows
    except (ValueError, OSError) as exc:
        return dg.AssetCheckResult(
            passed=False,
            metadata=build_check_metadata(
                check_scope=CheckScope.SCHEMA, extra_metadata={"reason": str(exc)}
            ),
        )
    return dg.AssetCheckResult(
        passed=True,
        metadata=build_check_metadata(
            check_scope=CheckScope.SCHEMA, checked_row_count=count
        ),
    )
