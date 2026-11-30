"""Blocking physical schema and source coverage checks on the same daily file."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_CHECKS,
)
from orchestrator.defs.io.index_daily_basic_raw import (
    INDEX_DAILY_BASIC_KEY,
    audit_index_daily_basic_file,
    index_daily_basic_file_sha,
)
from orchestrator.defs.partitions import cn_a_index_daily_basic_trade_days
from orchestrator.defs.paths import raw_index_daily_basic_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata


@dg.multi_asset_check(
    specs=[
        dg.AssetCheckSpec(
            name=name,
            asset=INDEX_DAILY_BASIC_KEY,
            blocking=True,
            partitions_def=cn_a_index_daily_basic_trade_days,
            description=description,
        )
        for name, description in zip(
            INDEX_DAILY_BASIC_CHECKS,
            ("核对十二个物理列、类型和非空主键。", "核对开市日内代码覆盖及文件指纹。"),
            strict=True,
        )
    ],
    can_subset=True,
)
def index_daily_basic_raw_checks(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    day = context.partition_key
    path = raw_index_daily_basic_path(lake_root.root(), day)
    try:
        with duckdb.connect() as connection:
            schema_valid, coverage_valid, codes = audit_index_daily_basic_file(
                connection, path, day
            )
    except (duckdb_package.Error, OSError):
        schema_valid, coverage_valid, codes = False, False, []

    selected = {key.name for key in context.selected_asset_check_keys}
    if INDEX_DAILY_BASIC_CHECKS[1] in selected and coverage_valid:
        records = context.instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=INDEX_DAILY_BASIC_KEY, asset_partitions=[day]
            ),
            limit=1,
        ).records
        evidence = (
            {
                key: value.value
                for key, value in records[0].asset_materialization.metadata.items()
            }
            if records
            else {}
        )
        coverage_valid = (
            evidence.get("goldenshare/trade_date") == day
            and evidence.get("goldenshare/codes") == codes
            and evidence.get("dagster/row_count") == len(codes)
            and evidence.get("goldenshare/file_sha256")
            == index_daily_basic_file_sha(path)
            and bool(evidence.get("goldenshare/source"))
        )

    for name, passed, scope, failure in zip(
        INDEX_DAILY_BASIC_CHECKS,
        (schema_valid, coverage_valid),
        ("schema", "reconciliation"),
        ("十二列、类型或非空主键不符。", "交易日、代码覆盖或文件交付证据不符。"),
        strict=True,
    ):
        if name in selected:
            yield dg.AssetCheckResult(
                asset_key=INDEX_DAILY_BASIC_ASSET,
                check_name=name,
                passed=passed,
                metadata=build_check_metadata(
                    check_scope=scope,
                    file_path=path,
                    checked_row_count=len(codes),
                    extra_metadata={"summary": "核对通过。" if passed else failure},
                ),
            )
