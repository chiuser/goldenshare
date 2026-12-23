"""Check both physical versions and provide same-day audit evidence."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.asset_guards.ths_snapshot import index_ready
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.assets.ths_member import (
    raw_tushare_ths_member,
    silver_ths_member,
)
from orchestrator.defs.io.ths_member import directory, validate_file, verify_list
from orchestrator.defs.partitions import cn_a_ths_member_trade_days
from orchestrator.defs.paths import (
    raw_ths_member_path,
    silver_ths_index_path,
    silver_ths_member_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_index
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


def _check(context, lake_root, duckdb, *, silver):
    root, day = lake_root.root(), context.partition_key
    raw = raw_ths_member_path(root, day)
    path = silver_ths_member_path(root, day) if silver else raw
    listing = silver_ths_index_path(root, day)
    try:
        if not index_ready(context.instance, root, day):
            raise ValueError(f"{day} 同花顺板块列表未通过当日检查")
        upstream = published_info(
            context.instance, ths_index.SILVER_ASSET, day, listing
        )
        inputs = {ths_index.SILVER_ASSET: upstream["file_sha256"]}
        source = published_info(context.instance, contract.RAW_ASSET, day, raw)
        verify_list(source, upstream)
        info = source
        if silver:
            info = published_info(context.instance, contract.SILVER_ASSET, day, path)
            verify_list(info, upstream)
            if info["empty_codes"] != source["empty_codes"]:
                raise ValueError(f"{day} 同花顺板块成分空板块记录不一致")
            if info.get("raw_sha256") != source["file_sha256"]:
                raise ValueError(f"{day} 同花顺板块成分 Silver 输入版本不匹配")
            inputs[contract.RAW_ASSET] = source["file_sha256"]
        rows = source["source_rows"]
        with duckdb.connect() as db:
            counts = validate_file(
                db, path, source, directory(db, listing), raw=raw if silver else None
            )
    except (Error, ValueError, OSError) as error:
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
            checked_row_count=rows,
            file_path=path,
            extra_metadata={
                **counts,
                "request_count": source["request_count"],
                "audit_coverage": {
                    "rule_version": "ths_member_trade_date_v2",
                    "file_version": info["audit_file_version"],
                    "inputs": inputs,
                    "status": "complete",
                    "expected_count": counts["target_boards"],
                    "actual_count": counts["nonempty_boards"] + counts["empty_boards"],
                    "missing_count": 0,
                    "extra_count": 0,
                    "samples": [],
                },
            },
        ),
    )


@dg.asset_check(
    asset=raw_tushare_ths_member,
    name=contract.RAW_CHECK,
    partitions_def=cn_a_ths_member_trade_days,
    blocking=True,
)
def raw_tushare_ths_member_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=False)


@dg.asset_check(
    asset=silver_ths_member,
    name=contract.SILVER_CHECK,
    partitions_def=cn_a_ths_member_trade_days,
    blocking=True,
)
def silver_ths_member_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=True)
