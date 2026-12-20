"""News flash delivery and per-publication-day file events."""

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.events import DagsterEventType

from orchestrator.defs.io.news import (
    FILE_FIELDS,
    NewsError,
    NewsStore,
    fingerprint,
)
from orchestrator.defs.io.news_update import update_news
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    silver_news_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_NEWS_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    SourceSystem,
    build_asset_definition_metadata,
    build_check_metadata,
    build_materialization_metadata,
)
from orchestrator.defs.run_contracts.news import (
    NEWS_ASSET,
    NEWS_CHECK,
    NEWS_CONTRACT_NAME,
    NEWS_START,
    NEWS_TIMEZONE,
    date_keys,
    update_boundary,
    window_start,
)
from orchestrator.tushare_download.contracts.news import (
    NEWS_DATASET,
    NEWS_SOURCE_DOC,
)
from orchestrator.tushare_download.download_api import TushareDownloader

news_days = dg.DailyPartitionsDefinition(
    start_date=NEWS_START.isoformat(),
    timezone=NEWS_TIMEZONE,
    end_offset=1,
)


class NewsUpdateConfig(dg.Config):
    expected_boundary: str
    scheduled_boundary: str


@dg.asset(
    name=NEWS_ASSET,
    partitions_def=news_days,
    group_name="news",
    output_required=False,
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.NEWS),
    metadata=build_asset_definition_metadata(
        dataset_id=NEWS_DATASET,
        source_system=SourceSystem.TUSHARE,
        data_contract=NEWS_CONTRACT_NAME,
        column_schema=SILVER_NEWS_SCHEMA,
        path_template=lake_path_template(
            silver_news_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
        source_api=NEWS_DATASET,
        source_doc=NEWS_SOURCE_DOC,
        source_category_path="大模型语料",
    ),
    description="按北京时间发布日期交付独立的新闻快讯日文件。",
)
def silver_news(
    context: dg.AssetExecutionContext,
    config: NewsUpdateConfig,
    lake_root: LakeRootResource,
):
    start = update_boundary(config.expected_boundary)
    end = update_boundary(config.scheduled_boundary)
    days = date_keys(window_start(start), end)
    if set(context.partition_keys) != set(days):
        raise NewsError(
            "News flash run partitions do not match the requested source window"
        )
    store = NewsStore.for_lake(lake_root.root())
    run_id = context.run.run_id

    def cancelled():
        run = context.instance.get_run_by_id(run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    outcome = update_news(
        store,
        config.expected_boundary,
        config.scheduled_boundary,
        TushareDownloader.load,
        cancelled=cancelled,
    )
    if outcome["stale"]:
        context.log.info("新闻快讯窗口已由其他运行推进。")
        return
    files = {day: store.target(day) for day in days}
    for day, path in files.items():
        if path.is_file():
            record = outcome["records"].get(day)
            yield dg.AssetMaterialization(
                asset_key=context.asset_key,
                partition=day,
                metadata=build_materialization_metadata(
                    uri=path,
                    row_count=record["rows"] if record else None,
                    observed_columns=FILE_FIELDS
                    if record and record["candidate"]
                    else None,
                    extra_metadata={"news_file_sha256": fingerprint(path)},
                ),
            )

    materializations = context.instance.get_records_for_run(
        run_id,
        of_type=DagsterEventType.ASSET_MATERIALIZATION,
        limit=len(days),
    ).records
    by_day = {record.partition_key: record for record in materializations}
    for day, path in files.items():
        exists = path.is_file()
        material = by_day.get(day)
        if exists and material is None:
            raise NewsError(
                f"News flash current run materialization is unavailable: {day}"
            )
        yield AssetCheckEvaluation(
            asset_key=context.asset_key,
            check_name=NEWS_CHECK,
            partition=day,
            passed=exists,
            blocking=True,
            metadata=build_check_metadata(
                check_scope=CheckScope.FILE_EXISTS,
                file_path=path,
                extra_metadata={
                    "news_window": {
                        **outcome["news_window"],
                        "file_sha256": material.asset_materialization.metadata[
                            "goldenshare/news_file_sha256"
                        ].value,
                    }
                }
                if exists
                else None,
            ),
            target_materialization_data=(
                AssetCheckEvaluationTargetMaterializationData(
                    storage_id=material.storage_id,
                    run_id=run_id,
                    timestamp=material.timestamp,
                )
                if exists
                else None
            ),
        )
