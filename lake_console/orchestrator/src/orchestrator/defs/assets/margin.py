"""Single-day, source-preserving Raw asset for Tushare margin."""

import dagster as dg

from orchestrator.defs.io.margin_raw import margin_materialization, publish_margin_day
from orchestrator.defs.margin_contract import (
    MARGIN_DATA_CONTRACT,
    MARGIN_FIELDS,
    MARGIN_SOURCE_DOC,
    RAW_MARGIN_SCHEMA,
    margin_exchanges_for_day,
)
from orchestrator.defs.partitions import cn_a_margin_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_margin_path,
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
    partitions_def=cn_a_margin_trade_days,
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="保留 Tushare 融资融券交易汇总的全部九列，按日期校验当日各适用交易所各一行。",
    metadata=build_asset_definition_metadata(
        dataset_id="margin",
        source_system=SourceSystem.TUSHARE,
        data_contract=MARGIN_DATA_CONTRACT,
        column_schema=RAW_MARGIN_SCHEMA,
        path_template=lake_path_template(
            raw_margin_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api="margin",
        source_category_path="股票数据/两融及转融通",
        source_doc=MARGIN_SOURCE_DOC,
    ),
)
def raw_tushare_margin(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    day = context.partition_key
    previous_run_id = context.run.get_parent_run_id()
    if previous_run_id is None:
        current = margin_materialization(context.instance, day)
        if current is not None:
            previous_run_id = current.run_id

    target, evidence = publish_margin_day(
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
            observed_columns=MARGIN_FIELDS,
            extra_metadata={
                "trade_date": day,
                "exchanges": list(margin_exchanges_for_day(day)),
                "source_row_count": evidence["source_row_count"],
                "source_request_count": evidence["source_request_count"],
                "source_page_count": evidence["source_page_count"],
                "download_complete": evidence["download_complete"],
                "file_sha256": evidence["file_sha256"],
            },
        )
    )
