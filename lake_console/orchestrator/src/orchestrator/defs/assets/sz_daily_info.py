"""Preserve the full daily Tushare market statistics response in DG Raw."""

import dagster as dg

from orchestrator.defs.io.sz_daily_info_raw import (
    publish_sz_daily_info_file,
    recover_sz_daily_info_file,
    sz_daily_info_materialization_metadata,
    sz_daily_info_staging_root,
    verify_sz_daily_info_staging,
)
from orchestrator.defs.partitions import trade_date_partition_raw_sz_daily_info
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_sz_daily_info_path,
    raw_sz_daily_info_staging_path,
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
from orchestrator.defs.source_readiness.sz_daily_info import (
    SzDailyInfoValidationError,
    download_sz_daily_info_day,
)
from orchestrator.defs.sz_daily_info_contract import (
    RAW_SZ_DAILY_INFO_SCHEMA,
    SZ_DAILY_INFO_ASSET,
    SZ_DAILY_INFO_DATA_CONTRACT,
    SZ_DAILY_INFO_SOURCE_DOC,
)


@dg.asset(
    partitions_def=trade_date_partition_raw_sz_daily_info,
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="按交易日完整分页保留 Tushare 深圳市场每日交易概况的 9 列数据。",
    metadata=build_asset_definition_metadata(
        dataset_id="sz_daily_info",
        source_system=SourceSystem.TUSHARE,
        data_contract=SZ_DAILY_INFO_DATA_CONTRACT,
        column_schema=RAW_SZ_DAILY_INFO_SCHEMA,
        path_template=lake_path_template(
            raw_sz_daily_info_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api="sz_daily_info",
        source_category_path="指数专题",
        source_doc=SZ_DAILY_INFO_SOURCE_DOC,
    ),
)
def raw_tushare_sz_daily_info(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    lake_root.ensure_available_for_run()
    root = lake_root.root()
    day = context.partition_key
    target = raw_sz_daily_info_path(root, day)
    stage = sz_daily_info_staging_root(root)
    verify_sz_daily_info_staging(stage, root)
    with duckdb.connect() as connection:
        parent_run = context.run.get_parent_run_id()
        if parent_run is not None:
            parent_candidate = raw_sz_daily_info_staging_path(stage, parent_run, day)
            if not parent_candidate.exists():
                evidence = recover_sz_daily_info_file(
                    connection,
                    target,
                    day,
                    parent_candidate.with_name("checkpoint.json"),
                    parent_run,
                )
                if evidence is not None:
                    return dg.MaterializeResult(
                        metadata=sz_daily_info_materialization_metadata(
                            target, evidence
                        )
                    )

        existing_sha256 = None
        if target.exists():
            records = context.instance.fetch_materializations(
                dg.AssetRecordsFilter(
                    asset_key=dg.AssetKey(SZ_DAILY_INFO_ASSET), asset_partitions=[day]
                ),
                limit=1,
            ).records
            if records:
                digest = records[0].asset_materialization.metadata.get(
                    "goldenshare/file_sha256"
                )
                existing_sha256 = digest.value if digest else None
            if existing_sha256 is None:
                raise SzDailyInfoValidationError(
                    f"{day} 已有正式文件但缺少对应物化，请核对"
                )
        rows, delivery = download_sz_daily_info_day(day)
        target, evidence, _ = publish_sz_daily_info_file(
            connection,
            root,
            stage,
            day,
            context.run.run_id,
            rows,
            delivery,
            replace_sha256=existing_sha256,
        )
    return dg.MaterializeResult(
        metadata=sz_daily_info_materialization_metadata(target, evidence)
    )
