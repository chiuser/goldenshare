"""Effective quarterly lists derived from the existing Raw holder files."""

from collections.abc import Iterator

import dagster as dg

from orchestrator.defs.io.top10_floatholders_silver import execute_silver_holders
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    silver_stock_top10_floatholders_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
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
from orchestrator.defs.run_contracts.top10_floatholders import TOP10_FLOAT_HOLDERS_ASSET
from orchestrator.defs.run_contracts.top10_floatholders_silver import (
    SILVER_TOP10_FLOATHOLDERS_ASSET,
    SILVER_TOP10_FLOATHOLDERS_CONTRACT,
    SILVER_TOP10_FLOATHOLDERS_DATASET,
    SilverTop10FloatholdersConfig,
)


@dg.asset(
    name=SILVER_TOP10_FLOATHOLDERS_ASSET,
    group_name="basic",
    deps=[TOP10_FLOAT_HOLDERS_ASSET],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.BASIC_DATA),
    metadata=build_asset_definition_metadata(
        dataset_id=SILVER_TOP10_FLOATHOLDERS_DATASET,
        source_system=SourceSystem.DERIVED,
        data_contract=SILVER_TOP10_FLOATHOLDERS_CONTRACT,
        column_schema=SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
        path_template=lake_path_template(
            silver_stock_top10_floatholders_path(
                PATH_TEMPLATE_LAKE_ROOT,
                PATH_TEMPLATE_PARTITION_KEY,
            )
        ),
    ),
    output_required=False,
    description="按自然季度末生成去重后的有效流通股东名单，已发布名单的变化经人工核验后更新。",
)
def silver_stock_top10_floatholders(
    context: dg.AssetExecutionContext,
    config: SilverTop10FloatholdersConfig,
    lake_root: LakeRootResource,
) -> Iterator[dg.MaterializeResult]:
    lake_root.ensure_available_for_run()
    result = execute_silver_holders(context, config, lake_root.root())
    proof = result["published"]
    if proof:
        yield dg.MaterializeResult(
            metadata=build_materialization_metadata(
                uri=proof["target"],
                row_count=proof["row_count"],
                observed_columns=tuple(
                    col.name for col in SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA
                ),
                extra_metadata={
                    key: value for key, value in result.items() if key != "groups"
                },
            )
        )
