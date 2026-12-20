"""Materialize the daily Tushare list and its same-day Silver partition."""

import json

import dagster as dg

from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListStore,
    download_day,
    fingerprint,
    write_source,
)
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_limit_list_d_path,
    silver_limit_list_d_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_LIMIT_LIST_D_SCHEMA,
    SILVER_LIMIT_LIST_D_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.limit_list_d import (
    FIELDS,
    RAW_ASSET,
    RAW_CONTRACT,
    SILVER_ASSET,
    SILVER_CONTRACT,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
    build_materialization_metadata,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_SOURCE_DOC


def materialization_digest(instance, asset, day):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(asset), asset_partitions=[day]),
        limit=1,
    ).records
    if records:
        return getattr(
            records[0].asset_materialization.metadata.get("goldenshare/file_sha256"),
            "value",
            None,
        )
    return None


def materialization_metadata(path, evidence):
    stat = path.stat()
    return build_materialization_metadata(
        uri=path,
        row_count=evidence["rows"],
        observed_columns=FIELDS,
        extra_metadata={
            "file_sha256": evidence["sha"],
            "file_size": stat.st_size,
            "file_mtime_ns": stat.st_mtime_ns,
            "limit_up_rows": evidence["up"],
            "limit_down_rows": evidence["down"],
            "failed_limit_up_rows": evidence["broken"],
            **evidence["metadata"],
            **({"raw_sha256": evidence["raw_sha"]} if evidence["layer"] == "silver" else {}),
        },
    )


def _produce(context, lake_root, layer):
    lake_root.ensure_available_for_run()
    store = LimitListStore(lake_root.root())
    day = context.partition_key
    operation = context.run.get_root_run_id() or context.run_id
    target = store.target(day, layer)

    def cancelled():
        run = context.instance.get_run_by_id(context.run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    def progress(record):
        if record.page_accepted or record.error_code is not None:
            context.log.info(
                f"{day} 每日涨跌停名单单日下载 requests={record.request_count} "
                f"retries={record.retry_count} rows={record.unit_row_count} error={record.error_code}"
            )

    with store.lock(day), store.connect(operation) as db:
        if layer == "raw" and not is_sse_open_day(
            db, silver_trade_calendar_path(store.root), day
        ):
            raise LimitListError(f"{day} 非股票交易日")
        checkpoint = store.checkpoint(operation, day, layer)
        baseline = (
            json.loads(checkpoint.read_text())["baseline"]
            if checkpoint.exists()
            else materialization_digest(
                context.instance, RAW_ASSET if layer == "raw" else SILVER_ASSET, day
            )
        )
        source = None
        metadata = {
            "source": "tushare" if layer == "raw" else "raw_tushare_limit_list_d"
        }
        if not checkpoint.exists() and layer == "raw":
            rows, _ = download_day(day, cancelled=cancelled, progress=progress)
            source = store.operation(operation) / day / "source.parquet"
            source.parent.mkdir(parents=True, exist_ok=True)
            write_source(db, rows, source)
        if layer == "silver" and fingerprint(
            store.target(day, "raw")
        ) != materialization_digest(context.instance, RAW_ASSET, day):
            raise LimitListError(f"{day} 同日 Raw 文件与物化指纹不一致")
        evidence = store.publish(
            db,
            operation,
            day,
            layer,
            baseline=baseline,
            source=source,
            metadata=metadata,
            cancelled=cancelled,
        )
    context.log.info(
        f"{day} {layer} 已交付 {evidence['rows']} 行，涨停={evidence['up']} 跌停={evidence['down']} 炸板={evidence['broken']}"
    )
    return dg.MaterializeResult(metadata=materialization_metadata(target, evidence))


@dg.asset(
    partitions_def=cn_a_stock_trade_days,
    group_name="quote",
    deps=[dg.AssetKey("silver_trade_calendar")],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="每日涨跌停名单的涨停、跌停、炸板事件和全部 Tushare 字段。",
    metadata=build_asset_definition_metadata(
        dataset_id="limit_list_d",
        source_system=SourceSystem.TUSHARE,
        data_contract=RAW_CONTRACT,
        column_schema=RAW_TUSHARE_LIMIT_LIST_D_SCHEMA,
        source_api="limit_list_d",
        source_doc=LIMIT_LIST_D_SOURCE_DOC,
        path_template=lake_path_template(
            raw_limit_list_d_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def raw_tushare_limit_list_d(
    context: dg.AssetExecutionContext, lake_root: LakeRootResource
):
    return _produce(context, lake_root, "raw")


@dg.asset(
    partitions_def=cn_a_stock_trade_days,
    group_name="quote",
    deps=[raw_tushare_limit_list_d],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="每日涨跌停名单的同日 Raw 标准化结果，保留事件和源值。",
    metadata=build_asset_definition_metadata(
        dataset_id="limit_list_d",
        source_system=SourceSystem.DERIVED,
        data_contract=SILVER_CONTRACT,
        column_schema=SILVER_LIMIT_LIST_D_SCHEMA,
        path_template=lake_path_template(
            silver_limit_list_d_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
    ),
)
def silver_limit_list_d(context: dg.AssetExecutionContext, lake_root: LakeRootResource):
    return _produce(context, lake_root, "silver")
