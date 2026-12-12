"""Check both physical versions and provide same-day audit evidence."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.assets.ths_daily import (
    raw_tushare_ths_daily,
    silver_ths_daily,
)
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.io.ths_daily import validate_file, validate_pages
from orchestrator.defs.partitions import cn_a_ths_daily_trade_days
from orchestrator.defs.paths import raw_ths_daily_path, silver_ths_daily_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_daily as contract
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


def _check(context, lake_root, duckdb, *, silver):
    root, day = lake_root.root(), context.partition_key
    raw = raw_ths_daily_path(root, day)
    path = silver_ths_daily_path(root, day) if silver else raw
    inputs = {}
    try:
        source = published_info(context.instance, contract.RAW_ASSET, day, raw)
        validate_pages(source)
        info = source
        if silver:
            info = published_info(context.instance, contract.SILVER_ASSET, day, path)
            if info.get("raw_sha256") != source["file_sha256"]:
                raise ValueError(f"{day} 同花顺板块日线行情 Silver 输入版本不匹配")
            inputs[contract.RAW_ASSET] = source["file_sha256"]
        rows = source["source_rows"]
        with duckdb.connect() as db:
            keys = validate_file(db, path, day, rows, raw=raw if silver else None)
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
        passed=True, metadata=coverage_metadata(path, source, info, keys, inputs)
    )


def coverage_metadata(path, source, info, keys, inputs):
    rows = source["source_rows"]
    return build_check_metadata(
        check_scope=CheckScope.RECONCILIATION,
        checked_row_count=rows,
        file_path=path,
        extra_metadata={
            "unique_codes": keys,
            "page_count": source["page_count"],
            "last_offset": source["last_offset"],
            "request_count": source["request_count"],
            "audit_coverage": {
                "rule_version": "ths_daily_v1",
                "file_version": info["audit_file_version"],
                "inputs": inputs,
                "status": "complete",
                "expected_count": rows,
                "actual_count": keys,
                "missing_count": 0,
                "extra_count": 0,
                "samples": [],
            },
        },
    )


@dg.asset_check(
    asset=raw_tushare_ths_daily,
    name=contract.RAW_CHECK,
    partitions_def=cn_a_ths_daily_trade_days,
    blocking=True,
)
def raw_tushare_ths_daily_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=False)


@dg.asset_check(
    asset=silver_ths_daily,
    name=contract.SILVER_CHECK,
    partitions_def=cn_a_ths_daily_trade_days,
    blocking=True,
)
def silver_ths_daily_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=True)
