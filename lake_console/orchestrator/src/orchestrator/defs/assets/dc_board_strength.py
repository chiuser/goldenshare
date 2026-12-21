"""Publish the two rankings for one trading date, without updating the inputs."""

from time import perf_counter

import dagster as dg

from orchestrator.defs import paths
from orchestrator.defs.asset_guards.dc_board_strength import (
    production_inputs,
    require_partitions,
)
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io import dc_board_strength as io
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import dc_board_strength as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    GOLD_DC_BOARD_STRENGTH_SCHEMA,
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
    deps=[
        dg.AssetDep(key, partition_mapping=dg.IdentityPartitionMapping())
        for key in contract.INPUTS
    ],
    partitions_def=cn_a_stock_trade_days,
    group_name="board",
    tags=build_asset_tags(layer=AssetLayer.GOLD, data_domain=DataDomain.DERIVED_METRIC),
    description="东方财富最强板块统计。按当日成分分别为概念和二级行业计算封板家数榜和超额榜，采用概念分类 v3 和行业层级 v2。",
    metadata=build_asset_definition_metadata(
        dataset_id=contract.DATASET,
        source_system=SourceSystem.DERIVED,
        data_contract=contract.DATASET,
        column_schema=GOLD_DC_BOARD_STRENGTH_SCHEMA,
        path_template=paths.lake_path_template(
            paths.gold_dc_board_strength_path(
                paths.PATH_TEMPLATE_LAKE_ROOT, paths.PATH_TEMPLATE_PARTITION_KEY
            )
        ),
    ),
)
def gold_dc_board_strength(
    context: dg.AssetExecutionContext, lake_root: LakeRootResource
):
    day = context.partition_key
    if contract.FIRST_DAY is None or day < contract.FIRST_DAY.isoformat():
        raise ValueError(f"{day} 东方财富最强板块统计尚未启用日更")
    root = lake_root.root()
    lake_root.ensure_available_for_run()
    started = perf_counter()
    require_partitions(context.instance, day)
    inputs, _ = production_inputs(context.instance, day, io.input_paths(root, day))
    run = context.run
    context.log.info(
        f"{day} 四项输入已通过检查，取证耗时 {perf_counter() - started:.3f} 秒"
    )

    def cancelled():
        current = context.instance.get_run_by_id(run.run_id)
        return current is not None and current.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        path, record = io.publish(
            db,
            root,
            day,
            run.get_root_run_id() or run.run_id,
            cancelled=cancelled,
            **inputs,
        )
    info = record["result"]
    context.log.info(
        f"{day} 东方财富最强板块统计已发布并读回 {info['output_rows']} 行，"
        f"分组 {info['groups']}，异常 {info['issues']}，总耗时 {perf_counter() - started:.3f} 秒"
    )
    return dg.MaterializeResult(
        metadata=build_materialization_metadata(
            uri=path,
            row_count=info["output_rows"],
            observed_columns=[col.name for col in GOLD_DC_BOARD_STRENGTH_SCHEMA],
            extra_metadata={**record["identity"], **info},
        )
    )
