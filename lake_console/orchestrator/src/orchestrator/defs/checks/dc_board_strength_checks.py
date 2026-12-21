"""Recheck publication bindings and the day file, without rebuilding either ranking."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.asset_guards.dc_board_strength import (
    check_result,
    production_inputs,
)
from orchestrator.defs.assets.dc_board_strength import gold_dc_board_strength
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io import dc_board_strength as io
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import gold_dc_board_strength_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import dc_board_strength as contract
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


@dg.asset_check(
    asset=gold_dc_board_strength,
    name=contract.CHECK,
    partitions_def=cn_a_stock_trade_days,
    blocking=True,
)
def gold_dc_board_strength_partition_contract_check(
    context: dg.AssetCheckExecutionContext, lake_root: LakeRootResource
):
    root, day = lake_root.root(), context.partition_key
    path = gold_dc_board_strength_path(root, day)
    try:
        inputs, record = production_inputs(
            context.instance, day, io.input_paths(root, day), include_output=True
        )
        if record is None:
            raise ValueError(f"{day} 缺少最强板块统计物化")
        fields = metadata(record.asset_materialization)
        if (
            fields["input_publications"] != inputs["publications"]
            or fields["input_versions"] != inputs["versions"]
            or fields["rule_version"] != contract.RULE_VERSION
            or fields["classification"] != io.classification_metadata()
            or fields["dagster/uri"] != str(path)
            or fields["dagster/row_count"] != fields["output_rows"]
            or fields["audit_file_version"] != stat_version(path)
        ):
            raise ValueError(
                f"{day} 最强板块统计的输入、规则或目标版本不符，请核对物化 {record.storage_id}"
            )
        with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
            check_result(db, path, day, fields)
    except (Error, ValueError, OSError, KeyError) as error:
        return dg.AssetCheckResult(
            passed=False,
            metadata=build_check_metadata(
                check_scope=CheckScope.RECONCILIATION,
                file_path=path,
                extra_metadata={"reason": str(error)},
            ),
        )
    return dg.AssetCheckResult(
        passed=True,
        metadata=build_check_metadata(
            check_scope=CheckScope.RECONCILIATION,
            file_path=path,
            checked_row_count=fields["output_rows"],
            extra_metadata={
                "publication_id": record.storage_id,
                "input_checks": inputs["checks"],
                **{
                    key: fields[key]
                    for key in (
                        "trade_date",
                        "input_publications",
                        "input_versions",
                        "rule_version",
                        "classification",
                        "audit_file_version",
                        "market_traded_count",
                        "market_sealed_count",
                        "groups",
                        "issues",
                        "samples",
                        "sealed_without_industry",
                        "sealed_multiple_industries",
                    )
                },
            },
        ),
    )
