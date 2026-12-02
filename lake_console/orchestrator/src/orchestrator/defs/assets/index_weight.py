"""Tushare index constituents and weights by index and calendar month."""

import dagster as dg
from pydantic import Field

from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_DATA_CONTRACT,
    RAW_INDEX_WEIGHT_SCHEMA,
)
from orchestrator.defs.io.index_weight_raw import (
    index_weight_delivery_metadata,
    publish_index_weight_month,
)
from orchestrator.defs.partitions import index_weight_index_months
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_index_weight_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
)
from orchestrator.tushare_download.contracts.index_weight import INDEX_WEIGHT_SOURCE_DOC


class IndexWeightConfig(dg.Config):
    history_batch_id: str | None = None
    max_source_requests: int | None = Field(default=None, gt=0)
    resume_from_checkpoint_only: bool = False


@dg.asset(
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    partitions_def=index_weight_index_months,
    description="保存一个指数自然月内全部 Tushare 成分权重批次。",
    metadata=build_asset_definition_metadata(
        dataset_id="index_weight",
        source_system=SourceSystem.TUSHARE,
        data_contract=INDEX_WEIGHT_DATA_CONTRACT,
        column_schema=RAW_INDEX_WEIGHT_SCHEMA,
        path_template=lake_path_template(
            raw_index_weight_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api="index_weight",
        source_category_path="指数专题",
        source_doc=INDEX_WEIGHT_SOURCE_DOC,
    ),
)
def raw_tushare_index_weight(
    context: dg.AssetExecutionContext,
    config: IndexWeightConfig,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    context.log.info(
        "指数成分权重 %s %s",
        context.partition_key,
        "发布历史候选" if config.history_batch_id else "下载单月并发布",
    )
    target, evidence = publish_index_weight_month(
        duckdb=duckdb,
        lake_root=lake_root.root(),
        partition=context.partition_key,
        run_id=context.run.run_id,
        previous_run_id=context.run.get_parent_run_id(),
        history_batch_id=config.history_batch_id,
        max_source_requests=config.max_source_requests,
        resume_from_checkpoint_only=config.resume_from_checkpoint_only,
    )
    return dg.MaterializeResult(
        metadata=index_weight_delivery_metadata(target, evidence)
    )
