"""Read back the Silver file published by this Dagster run."""

import dagster as dg
import duckdb

from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io.stock_period_raw import read_json
from orchestrator.defs.io.top10_floatholders_silver import verify_holder_publication
from orchestrator.defs.paths import (
    silver_stock_top10_floatholders_path,
    silver_stock_top10_floatholders_workdir,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata
from orchestrator.defs.run_contracts.top10_floatholders import normalize_report_period
from orchestrator.defs.run_contracts.top10_floatholders_silver import (
    SILVER_TOP10_FLOATHOLDERS_ASSET,
    SILVER_TOP10_FLOATHOLDERS_CHECK,
)


@dg.asset_check(
    asset=SILVER_TOP10_FLOATHOLDERS_ASSET,
    name=SILVER_TOP10_FLOATHOLDERS_CHECK,
    blocking=True,
)
def silver_stock_top10_floatholders_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
) -> dg.AssetCheckResult:
    root = lake_root.root()
    work = silver_stock_top10_floatholders_workdir(root, context.run.run_id)
    try:
        result = read_json(work / "result.json")
        period = normalize_report_period(result["report_period"])
        proof = read_json(work / "publication" / f"{period}.json")
        if not proof.get("published") or proof != result["published"]:
            raise ValueError("本次运行没有完整的前十大流通股东 Silver 发布记录")
        settings = DuckDBConnectionSettings(temp_directory=work / "check-duckdb")
        with connect_configured_duckdb(settings) as connection:
            count = verify_holder_publication(
                connection,
                silver_stock_top10_floatholders_path(root, period),
                period,
                proof,
            )
    except (ValueError, OSError, KeyError, duckdb.Error) as exc:
        return dg.AssetCheckResult(
            passed=False,
            metadata=build_check_metadata(
                check_scope=CheckScope.SCHEMA,
                extra_metadata={"reason": str(exc)},
            ),
        )
    return dg.AssetCheckResult(
        passed=True,
        metadata=build_check_metadata(
            check_scope=CheckScope.SCHEMA,
            checked_row_count=count,
            extra_metadata={"report_period": period, "sha256": proof["sha256"]},
        ),
    )
