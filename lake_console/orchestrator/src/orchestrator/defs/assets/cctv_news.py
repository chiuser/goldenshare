"""Daily CCTV transcript materialization through the public downloader."""

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.events import DagsterEventType

from orchestrator.defs.io.cctv_news import (
    FILE_FIELDS,
    CctvNewsError,
    CctvNewsStore,
    update_transcript_day,
)
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    silver_cctv_news_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import SILVER_CCTV_NEWS_SCHEMA
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_ASSET,
    CCTV_NEWS_CHECK,
    CCTV_NEWS_CONTRACT_NAME,
    CCTV_NEWS_START,
    CCTV_NEWS_TIMEZONE,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    SourceSystem,
    build_asset_definition_metadata,
    build_check_metadata,
    build_materialization_metadata,
)
from orchestrator.tushare_download.contracts.cctv_news import (
    CCTV_NEWS_DATASET,
    CCTV_NEWS_SOURCE_DOC,
)
from orchestrator.tushare_download.download_api import TushareDownloader

cctv_news_days = dg.DailyPartitionsDefinition(
    start_date=CCTV_NEWS_START.isoformat(),
    timezone=CCTV_NEWS_TIMEZONE,
    end_offset=1,
)


@dg.asset(
    name=CCTV_NEWS_ASSET,
    partitions_def=cctv_news_days,
    group_name="news",
    output_required=False,
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.NEWS),
    metadata=build_asset_definition_metadata(
        dataset_id=CCTV_NEWS_DATASET,
        source_system=SourceSystem.TUSHARE,
        data_contract=CCTV_NEWS_CONTRACT_NAME,
        column_schema=SILVER_CCTV_NEWS_SCHEMA,
        path_template=lake_path_template(
            silver_cctv_news_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api=CCTV_NEWS_DATASET,
        source_doc=CCTV_NEWS_SOURCE_DOC,
        source_category_path="大模型语料",
    ),
    description="按播出自然日保存新闻联播文字稿。",
)
def silver_cctv_news(context: dg.AssetExecutionContext, lake_root: LakeRootResource):
    day = context.partition_key
    store = CctvNewsStore.for_lake(lake_root.root())
    run_id = context.run.run_id

    def cancelled():
        run = context.instance.get_run_by_id(run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    state = update_transcript_day(
        store,
        TushareDownloader.load(),
        day,
        run_id,
        cancelled=cancelled,
    )
    target = store.target(day)
    exists = target.is_file()
    publication = None
    if exists:
        yield dg.AssetMaterialization(
            asset_key=context.asset_key,
            partition=day,
            metadata=build_materialization_metadata(
                uri=target,
                row_count=state["row_count"],
                observed_columns=FILE_FIELDS if state["candidate"] else None,
                extra_metadata={
                    "cctv_file_sha256": state["candidate"] or state["before"],
                    "source_rows": state["source_rows"],
                    "rejected_rows": state["rejected_rows"],
                    "reject_reason_counts": state["reject_reasons"],
                    "delivery_status": state["state"],
                },
            ),
        )
        records = context.instance.get_records_for_run(
            run_id, of_type=DagsterEventType.ASSET_MATERIALIZATION, limit=1
        ).records
        if (
            not records
            or records[0].partition_key != day
            or records[0].asset_key != context.asset_key
        ):
            raise CctvNewsError(
                f"CCTV current run materialization is unavailable: {day}"
            )
        publication = AssetCheckEvaluationTargetMaterializationData(
            storage_id=records[0].storage_id,
            run_id=run_id,
            timestamp=records[0].timestamp,
        )
    else:
        context.log.warning("Tushare returned no CCTV transcript for %s", day)
    yield AssetCheckEvaluation(
        asset_key=context.asset_key,
        check_name=CCTV_NEWS_CHECK,
        partition=day,
        passed=exists,
        blocking=True,
        target_materialization_data=publication,
        metadata=build_check_metadata(
            check_scope=CheckScope.FILE_EXISTS, file_path=target
        ),
    )
