"""One trade-date partition of the Tushare ETF share-size source data."""

import dagster as dg

from orchestrator.defs.etf_share_size_contract import ETF_SHARE_SIZE_DATA_CONTRACT
from orchestrator.defs.io.etf_share_size_raw import publish_etf_share_size_day
from orchestrator.defs.partitions import cn_a_etf_share_size_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_etf_share_size_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_ETF_SHARE_SIZE_SCHEMA,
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
from orchestrator.tushare_download.contracts.etf_share_size import (
    ETF_SHARE_SIZE_DATASET,
    ETF_SHARE_SIZE_SOURCE_DOC,
)


class EtfShareSizeCorrectionConfig(dg.Config):
    original_run_id: str
    ts_code: str
    nav: str
    total_size: str


class EtfShareSizeConfig(dg.Config):
    history_batch_id: str | None = None
    correction: EtfShareSizeCorrectionConfig | None = None


@dg.asset(
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    partitions_def=cn_a_etf_share_size_trade_days,
    deps=[dg.AssetKey("silver_trade_calendar")],
    description="按交易日保存 Tushare 全市场 ETF 份额规模，或发布已核验的历史日候选。",
    metadata=build_asset_definition_metadata(
        dataset_id=ETF_SHARE_SIZE_DATASET,
        source_system=SourceSystem.TUSHARE,
        data_contract=ETF_SHARE_SIZE_DATA_CONTRACT,
        column_schema=RAW_ETF_SHARE_SIZE_SCHEMA,
        path_template=lake_path_template(
            raw_etf_share_size_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
        source_api=ETF_SHARE_SIZE_DATASET,
        source_category_path="ETF专题",
        source_doc=ETF_SHARE_SIZE_SOURCE_DOC,
    ),
)
def raw_tushare_etf_share_size(
    context: dg.AssetExecutionContext,
    config: EtfShareSizeConfig,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    metadata = publish_etf_share_size_day(
        duckdb=duckdb,
        lake_root=lake_root.root(),
        day=context.partition_key,
        run_id=context.run.run_id,
        log=context.log,
        previous_run_id=context.run.get_parent_run_id(),
        history_batch_id=config.history_batch_id,
        correction=config.correction.model_dump()
        if config.correction is not None
        else None,
    )
    return dg.MaterializeResult(metadata=metadata)
