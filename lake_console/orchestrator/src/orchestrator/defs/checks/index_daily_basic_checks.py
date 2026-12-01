"""Blocking physical schema and source coverage checks on the same daily file."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_CHECKS,
    index_daily_basic_history_indices,
)
from orchestrator.defs.io.index_daily_basic_raw import (
    INDEX_DAILY_BASIC_KEY,
    audit_index_daily_basic_file,
    index_daily_basic_evidence_matches,
    index_daily_basic_file_sha,
    index_daily_basic_history_delivery_codes,
)
from orchestrator.defs.partitions import cn_a_index_daily_basic_trade_days
from orchestrator.defs.paths import raw_index_daily_basic_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata


def index_daily_basic_check_results(path, file_facts, selected, *, day, metadata, sha):
    schema_valid, coverage_valid, codes = file_facts
    source_value = metadata.get("goldenshare/source")
    source = source_value.value if source_value else {}
    confirmed = source.get("confirmed_missing_codes", [])
    if INDEX_DAILY_BASIC_CHECKS[1] in selected and coverage_valid:
        coverage_valid = sha is not None and index_daily_basic_evidence_matches(
            metadata, day, codes, sha
        )
        if confirmed:
            indices = index_daily_basic_history_indices()
            expected = [code for code, listed in indices.items() if listed <= day]
            coverage_valid = (
                coverage_valid
                and codes
                == index_daily_basic_history_delivery_codes(day, expected, source)
            )

    for name, passed, scope, failure in zip(
        INDEX_DAILY_BASIC_CHECKS,
        (schema_valid, coverage_valid),
        ("schema", "reconciliation"),
        ("十二列、类型或非空主键不符。", "交易日、代码覆盖或文件交付证据不符。"),
        strict=True,
    ):
        if name in selected:
            details = {"summary": "核对通过。" if passed else failure}
            if name == INDEX_DAILY_BASIC_CHECKS[1] and confirmed:
                details["confirmed_missing_codes"] = confirmed
            yield dg.AssetCheckResult(
                asset_key=INDEX_DAILY_BASIC_ASSET,
                check_name=name,
                passed=passed,
                metadata=build_check_metadata(
                    check_scope=scope,
                    file_path=path,
                    checked_row_count=len(codes),
                    extra_metadata=details,
                ),
            )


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
            file_facts = audit_index_daily_basic_file(connection, path, day)
    except (duckdb_package.Error, OSError):
        file_facts = False, False, []

    selected = {key.name for key in context.selected_asset_check_keys}
    metadata, sha = {}, None
    if INDEX_DAILY_BASIC_CHECKS[1] in selected and file_facts[1]:
        records = context.instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=INDEX_DAILY_BASIC_KEY, asset_partitions=[day]
            ),
            limit=1,
        ).records
        if records:
            metadata = records[0].asset_materialization.metadata
            sha = index_daily_basic_file_sha(path)
    yield from index_daily_basic_check_results(
        path, file_facts, selected, day=day, metadata=metadata, sha=sha
    )
