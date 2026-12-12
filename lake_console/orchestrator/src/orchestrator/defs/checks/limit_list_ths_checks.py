"""Check both physical versions and provide same-day audit evidence."""

import dagster as dg
from duckdb import Error

from orchestrator.defs.assets.limit_list_ths import (
    raw_tushare_limit_list_ths,
    silver_limit_list_ths,
)
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.io.limit_list_ths import validate_file, validate_pages
from orchestrator.defs.partitions import cn_a_limit_list_ths_trade_days
from orchestrator.defs.paths import raw_limit_list_ths_path, silver_limit_list_ths_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


def _check(context, lake_root, duckdb, *, silver):
    root, day = lake_root.root(), context.partition_key
    raw = raw_limit_list_ths_path(root, day)
    path = silver_limit_list_ths_path(root, day) if silver else raw
    inputs = {}
    try:
        source = published_info(context.instance, contract.RAW_ASSET, day, raw)
        validate_pages(source)
        info = source
        if silver:
            info = published_info(context.instance, contract.SILVER_ASSET, day, path)
            if info.get("raw_sha256") != source["file_sha256"]:
                raise ValueError(f"{day} 同花顺涨跌停榜单 Silver 输入版本不匹配")
            if (
                info.get("categories") != source["categories"]
                or info.get("source_rows") != source["source_rows"]
            ):
                raise ValueError(f"{day} 同花顺涨跌停榜单两层分类计数不符")
            inputs[contract.RAW_ASSET] = source["file_sha256"]
        with duckdb.connect() as db:
            keys = validate_file(db, path, day, source, raw=raw if silver else None)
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
        passed=True, metadata=coverage_metadata(path, source, info, keys, inputs)
    )


def coverage_metadata(path, source, info, keys, inputs):
    rows = source["source_rows"]
    return build_check_metadata(
        check_scope=CheckScope.RECONCILIATION,
        checked_row_count=rows,
        file_path=path,
        extra_metadata={
            "unique_keys": keys,
            "categories": source["categories"],
            "retry_count": source["retry_count"],
            "request_count": source["request_count"],
            "audit_coverage": {
                "rule_version": "limit_list_ths_v1",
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
    asset=raw_tushare_limit_list_ths,
    name=contract.RAW_CHECK,
    partitions_def=cn_a_limit_list_ths_trade_days,
    blocking=True,
)
def raw_tushare_limit_list_ths_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=False)


@dg.asset_check(
    asset=silver_limit_list_ths,
    name=contract.SILVER_CHECK,
    partitions_def=cn_a_limit_list_ths_trade_days,
    blocking=True,
)
def silver_limit_list_ths_partition_contract_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _check(context, lake_root, duckdb, silver=True)
