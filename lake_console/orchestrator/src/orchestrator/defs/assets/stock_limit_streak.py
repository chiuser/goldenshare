"""Increment one trading day from five Silver partitions and the previous Gold."""

import dagster as dg

from orchestrator.defs.asset_guards.stock_limit_streak import production_inputs
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    gold_stock_limit_streak_path,
    lake_path_template,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import stock_limit_streak as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    GOLD_STOCK_LIMIT_STREAK_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
    build_materialization_metadata,
)


@dg.asset(
    deps=list(contract.INPUTS),
    partitions_def=cn_a_stock_trade_days,
    group_name="breadth",
    tags=build_asset_tags(layer=AssetLayer.GOLD, data_domain=DataDomain.DERIVED_METRIC),
    description="股票收盘封板与连板天梯。区分严格连续封板、收盘达到涨停价和同花顺多日多板。",
    metadata=build_asset_definition_metadata(
        dataset_id=contract.DATASET,
        source_system=SourceSystem.DERIVED,
        data_contract=contract.DATASET,
        column_schema=GOLD_STOCK_LIMIT_STREAK_SCHEMA,
        path_template=lake_path_template(
            gold_stock_limit_streak_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
    ),
)
def gold_stock_limit_streak(
    context: dg.AssetExecutionContext, lake_root: LakeRootResource
):
    day = context.partition_key
    if contract.FIRST_DAY is None or day < contract.FIRST_DAY.isoformat():
        raise ValueError(f"{day} 股票收盘封板与连板天梯尚未启用日更")
    lake_root.ensure_available_for_run()
    root = lake_root.root()

    def cancelled():
        run = context.instance.get_run_by_id(context.run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        previous = io.previous_open_day(db, root, day)
        publications, versions, _ = production_inputs(context.instance, root, day, previous)
        path, info = io.publish(
            db,
            root,
            day,
            previous,
            context.run.get_root_run_id() or context.run_id,
            publications,
            cancelled,
            published_versions=versions,
        )
    context.log.info(
        f"{day} 股票收盘封板与连板天梯发布 {info['output_rows']} 行，入榜 {info['ladder_rows']} 行"
    )
    return dg.MaterializeResult(metadata=materialization_metadata(path, info))


def materialization_metadata(path, info):
    return build_materialization_metadata(
        uri=path,
        row_count=info["output_rows"],
        observed_columns=[c.name for c in GOLD_STOCK_LIMIT_STREAK_SCHEMA],
        extra_metadata={**info, "audit_file_version": stat_version(path)},
    )
