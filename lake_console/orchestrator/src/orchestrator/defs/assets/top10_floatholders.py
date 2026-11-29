"""The DG Raw asset for Tushare 前十大流通股东."""

from collections.abc import Iterator

import dagster as dg

from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_top10_floatholders_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TOP10_FLOAT_HOLDERS_SCHEMA,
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
from orchestrator.defs.run_contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_ASSET,
    Top10FloatHoldersConfig,
)
from orchestrator.defs.top10_floatholders_execution import execute_top10_floatholders
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
    TOP10_FLOAT_HOLDERS_DATASET,
    TOP10_FLOAT_HOLDERS_SOURCE_DOC,
)


@dg.asset(
    name=TOP10_FLOAT_HOLDERS_ASSET,
    group_name="basic",
    deps=["silver_stock_basic", "silver_stock_lifecycle", "silver_stock_identity_map"],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.BASIC_DATA),
    metadata=build_asset_definition_metadata(
        dataset_id=TOP10_FLOAT_HOLDERS_DATASET,
        source_system=SourceSystem.TUSHARE,
        data_contract=TOP10_FLOAT_HOLDERS_DATASET,
        source_api=TOP10_FLOAT_HOLDERS_DATASET,
        source_doc=TOP10_FLOAT_HOLDERS_SOURCE_DOC,
        column_schema=RAW_TOP10_FLOAT_HOLDERS_SCHEMA,
        path_template=lake_path_template(
            raw_top10_floatholders_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            ),
        ),
    ),
    output_required=False,
    description="按报告日期保存 Tushare 前十大流通股东全部源字段和范围内原始记录。",
)
def raw_tushare_top10_floatholders(
    context: dg.AssetExecutionContext,
    config: Top10FloatHoldersConfig,
    lake_root: LakeRootResource,
) -> Iterator[dg.MaterializeResult]:
    lake_root.ensure_available_for_run()
    result = execute_top10_floatholders(context, config, lake_root.root())
    proofs = result["published"]
    if proofs:
        yield dg.MaterializeResult(
            metadata=build_materialization_metadata(
                uri=next(iter(proofs.values()))["target"] if len(proofs) == 1 else None,
                row_count=sum(proof["row_count"] for proof in proofs.values()),
                observed_columns=TOP10_FLOAT_HOLDERS_CONTRACT.field_names,
                extra_metadata=result,
            ),
        )
