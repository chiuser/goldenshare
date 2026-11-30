"""Source-preserving daily index indicators, one Raw file per trading day."""

import dagster as dg
from pydantic import Field

from orchestrator.defs.index_daily_basic_contract import INDEX_DAILY_BASIC_DATA_CONTRACT
from orchestrator.defs.io.index_daily_basic_raw import (
    index_daily_basic_delivery_metadata,
    publish_index_daily_basic_day,
)
from orchestrator.defs.partitions import cn_a_index_daily_basic_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_index_daily_basic_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_INDEX_DAILY_BASIC_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
)
from orchestrator.tushare_download.contracts.index_daily_basic import (
    INDEX_DAILY_BASIC_SOURCE_DOC,
)


class IndexDailyBasicConfig(dg.Config):
    history_batch_id: str | None = None
    max_source_requests: int | None = Field(default=None, gt=0)


@dg.asset(
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    partitions_def=cn_a_index_daily_basic_trade_days,
    deps=[dg.AssetKey("silver_trade_calendar")],
    description="按交易日保存 Tushare 指数每日指标源值，或发布已核验的历史日候选。",
    metadata=build_asset_definition_metadata(
        dataset_id="index_daily_basic",
        source_system=SourceSystem.TUSHARE,
        data_contract=INDEX_DAILY_BASIC_DATA_CONTRACT,
        column_schema=RAW_INDEX_DAILY_BASIC_SCHEMA,
        path_template=lake_path_template(
            raw_index_daily_basic_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
        source_api="index_dailybasic",
        source_category_path="指数专题",
        source_doc=INDEX_DAILY_BASIC_SOURCE_DOC,
    ),
)
def raw_tushare_index_daily_basic(
    context: dg.AssetExecutionContext,
    config: IndexDailyBasicConfig,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    context.log.info(
        "指数每日指标 %s %s",
        context.partition_key,
        "发布历史候选" if config.history_batch_id else "下载单日并发布",
    )
    target, facts = publish_index_daily_basic_day(
        duckdb=duckdb,
        lake_root=lake_root.root(),
        day=context.partition_key,
        run_id=context.run.run_id,
        log=context.log,
        previous_run_id=context.run.get_parent_run_id(),
        history_batch_id=config.history_batch_id,
        max_source_requests=config.max_source_requests,
    )
    return dg.MaterializeResult(
        metadata=index_daily_basic_delivery_metadata(target, facts)
    )
