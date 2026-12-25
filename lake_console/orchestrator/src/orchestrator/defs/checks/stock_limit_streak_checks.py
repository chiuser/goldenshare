"""Reconcile a Gold stock ladder against the exact checked publications."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.asset_guards.stock_limit_streak import production_inputs
from orchestrator.defs.assets.stock_limit_streak import gold_stock_limit_streak
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import gold_stock_limit_streak_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import stock_limit_streak as contract
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


@dg.asset_check(
    asset=gold_stock_limit_streak,
    name=contract.CHECK,
    partitions_def=cn_a_stock_trade_days,
    blocking=True,
)
def gold_stock_limit_streak_partition_contract_check(
    context: dg.AssetCheckExecutionContext, lake_root: LakeRootResource
):
    root, day = lake_root.root(), context.partition_key
    path = gold_stock_limit_streak_path(root, day)
    try:
        with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
            previous = io.previous_open_day(db, root, day)
            publications, versions, output = production_inputs(
                context.instance, root, day, previous, include_output=True
            )
            files = io.input_paths(root, day, previous)
            if (
                output["previous_trade_date"] != previous
                or output["input_publications"] != publications
                or output["input_versions"] != io.file_versions(files)
                or any(output["input_versions"][k] != v for k, v in versions.items())
                or output["audit_file_version"] != stat_version(path)
            ):
                raise ValueError(f"{day} 连板天梯输入或输出版本不符")
            metadata = reconcile(db, files, path, day, previous, output)
    except (Error, ValueError, OSError, KeyError) as error:
        return dg.AssetCheckResult(
            passed=False,
            metadata=build_check_metadata(
                check_scope=CheckScope.RECONCILIATION,
                file_path=path,
                extra_metadata={"reason": str(error)},
            ),
        )
    return dg.AssetCheckResult(passed=True, metadata=metadata)


def reconcile(db, files, path, day, previous, output):
    counts = io.prepare(db, files, day, previous)
    io.validate(db, path, day)
    if counts != tuple(
        output[k] for k in ("output_rows", "ladder_rows", "conflicts", "unknowns")
    ):
        raise ValueError(f"{day} 连板天梯物化计数错误")
    return build_check_metadata(
        check_scope=CheckScope.RECONCILIATION,
        checked_row_count=counts[0],
        file_path=path,
        extra_metadata={
            "input_publications": output["input_publications"],
            "previous_trade_date": previous,
            "ladder_rows": counts[1],
            "conflicts": counts[2],
            "unknowns": counts[3],
        },
    )
