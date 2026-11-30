"""Source-preserving margin-detail Raw asset, partitioned by business date."""

import dagster as dg

from orchestrator.defs.io.margin_detail_raw import (
    margin_detail_materialization,
    publish_margin_detail_day,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_DATA_CONTRACT,
    MARGIN_DETAIL_FIELDS,
    MARGIN_DETAIL_SOURCE_DOC,
    RAW_MARGIN_DETAIL_SCHEMA,
)
from orchestrator.defs.partitions import cn_a_margin_detail_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_margin_detail_path,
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
    build_materialization_metadata,
)


@dg.asset(
    partitions_def=cn_a_margin_detail_trade_days,
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="按交易日完整分页保留 Tushare 融资融券交易明细的 11 列数据。",
    metadata=build_asset_definition_metadata(
        dataset_id="margin_detail",
        source_system=SourceSystem.TUSHARE,
        data_contract=MARGIN_DETAIL_DATA_CONTRACT,
        column_schema=RAW_MARGIN_DETAIL_SCHEMA,
        path_template=lake_path_template(
            raw_margin_detail_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api="margin_detail",
        source_category_path="股票数据/两融及转融通",
        source_doc=MARGIN_DETAIL_SOURCE_DOC,
    ),
)
def raw_tushare_margin_detail(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    day = context.partition_key
    previous_run_id = context.run.get_parent_run_id()
    if previous_run_id is None:
        materialization = margin_detail_materialization(context.instance, day)
        if materialization is not None:
            previous_run_id = materialization.run_id

    target, evidence = publish_margin_detail_day(
        duckdb=duckdb,
        lake_root=lake_root.root(),
        day=day,
        run_id=context.run.run_id,
        previous_run_id=previous_run_id,
    )
    return dg.MaterializeResult(
        metadata=build_materialization_metadata(
            uri=target,
            row_count=evidence["source_row_count"],
            observed_columns=MARGIN_DETAIL_FIELDS,
            extra_metadata={
                key: evidence[key]
                for key in (
                    "trade_date",
                    "markets",
                    "source_row_count",
                    "source_request_count",
                    "source_page_count",
                    "last_offset",
                    "download_complete",
                    "file_sha256",
                )
            },
        )
    )
