"""Publish the native and standardized files for the same stock limit date."""

from datetime import datetime

import dagster as dg

from orchestrator.defs.asset_guards.stk_limit_recovery import (
    MISSING_CODES,
    NO_STOCKS,
    ready_for_price,
)
from orchestrator.defs.io.stk_limit import (
    BEIJING,
    FIELDS,
    StkLimitInvalid,
    StkLimitPending,
    StkLimitStore,
    download_day,
    file_hash,
)
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_stk_limit_path,
    silver_stk_limit_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_STK_LIMIT_SCHEMA,
    SILVER_STK_LIMIT_SCHEMA,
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
from orchestrator.defs.run_contracts.stk_limit import (
    FIRST_DAY,
    RAW_ASSET,
    RAW_CONTRACT,
    SILVER_ASSET,
    SILVER_CONTRACT,
)
from orchestrator.defs.run_contracts.stock_basic import RECHECK_END
from orchestrator.defs.sensors.readiness import (
    silver_stock_lifecycle_ready_without_freshness,
)
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_SOURCE_DOC


def materialization_digest(instance, asset, day):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(asset), asset_partitions=[day]),
        limit=1,
    ).records
    if records:
        digest = records[0].asset_materialization.metadata.get(
            "goldenshare/file_sha256"
        )
        if digest is not None:
            return digest.value
    return None


def limit_metadata(target, evidence):
    stat = target.stat()
    return build_materialization_metadata(
        uri=target,
        row_count=evidence["rows"],
        observed_columns=FIELDS,
        extra_metadata={
            "file_sha256": evidence["sha"],
            "source_contract_version": "1",
            "file_size": stat.st_size,
            "file_mtime_ns": stat.st_mtime_ns,
            **{
                key: value
                for key, value in evidence.items()
                if key not in ("sha", "base", "state", "rows", "day", "layer")
            },
        },
    )


def _produce(context, lake_root, layer):
    lake_root.ensure_available_for_run()
    store = StkLimitStore(lake_root.root())
    day = context.partition_key
    if day < FIRST_DAY:
        raise StkLimitInvalid("每日涨跌停价格未批准 2024 年以前的日期")
    run_id = context.run.run_id
    parent = context.run.get_parent_run_id()
    asset = RAW_ASSET if layer == "raw" else SILVER_ASSET
    target = store.target(day, layer)

    def cancelled():
        run = context.instance.get_run_by_id(run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    def progress(record):
        if record.page_accepted or record.error_code is not None:
            context.log.info(
                f"{day} requests={record.request_count} retries={record.retry_count} "
                f"rows={record.unit_row_count} error={record.error_code}"
            )

    def deliver():
        with store.lock(day), store.connect(run_id, day, layer) as db:
            operation = next(
                (
                    op
                    for op in (run_id, parent)
                    if op is not None
                    and (store.work(op, day, layer) / "checkpoint.json").is_file()
                ),
                None,
            )
            if operation is not None:
                return store.commit(
                    db,
                    operation,
                    day,
                    layer,
                    base=None,
                    metadata={},
                    cancelled=cancelled,
                )
            base = file_hash(target)
            if base is not None and base != materialization_digest(
                context.instance, asset, day
            ):
                raise StkLimitInvalid(f"{day} 已有正式文件与物化记录不一致")
            if layer == "raw":
                now = datetime.now(BEIJING)
                today = day == now.date().isoformat()
                if context.op_config["morning_retry"] and (
                    not today or now.time() >= RECHECK_END
                ):
                    raise StkLimitInvalid("早盘价格重试已过 10:00，未重新取数")
                ready = (
                    ready_for_price(
                        context.instance,
                        day,
                        now,
                        context.op_config["require_recheck"],
                        lifecycle_path=silver_stock_lifecycle_path(lake_root.root()),
                    )
                    if today
                    else silver_stock_lifecycle_ready_without_freshness(
                        context.instance
                    ).ready
                )
                if not ready:
                    raise StkLimitInvalid("未取得通过检查的股票生命周期")
                try:
                    rows, excluded, statistics = download_day(
                        day, cancelled=cancelled, progress=progress
                    )
                    _, extra = store.build(db, run_id, day, layer, rows=rows)
                except StkLimitPending as error:
                    if base is not None:
                        raise
                    raise dg.Failure(
                        str(error),
                        metadata={
                            "trade_date": day,
                            "reason_code": MISSING_CODES
                            if error.missing_count
                            else NO_STOCKS,
                            "missing_count": error.missing_count,
                            "missing_samples": dg.MetadataValue.json(error.samples),
                        },
                    ) from error
                extra.update(
                    source="tushare",
                    excluded_rows=excluded,
                    requests=statistics.request_count,
                    retries=statistics.retry_count,
                    pages=statistics.accepted_page_count,
                )
            else:
                raw_sha = file_hash(store.target(day, "raw"))
                if raw_sha is None or raw_sha != materialization_digest(
                    context.instance, RAW_ASSET, day
                ):
                    raise StkLimitInvalid(f"{day} Raw 文件和物化指纹不一致")
                _, extra = store.build(db, run_id, day, layer)
                extra.update(source="raw")
            return store.commit(
                db, run_id, day, layer, base=base, metadata=extra, cancelled=cancelled
            )

    evidence = deliver()
    return dg.MaterializeResult(metadata=limit_metadata(target, evidence))


@dg.asset(
    config_schema={
        "morning_retry": dg.Field(bool, default_value=False),
        "require_recheck": dg.Field(bool, default_value=False),
    },
    partitions_def=cn_a_stock_current_trade_days,
    group_name="quote",
    deps=[dg.AssetKey("silver_stock_lifecycle")],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="按交易日保留 Tushare 每日涨跌停价格的七个股票源字段。",
    metadata=build_asset_definition_metadata(
        dataset_id="stk_limit",
        source_system=SourceSystem.TUSHARE,
        data_contract=RAW_CONTRACT,
        column_schema=RAW_TUSHARE_STK_LIMIT_SCHEMA,
        source_api="stk_limit",
        source_doc=STK_LIMIT_SOURCE_DOC,
        path_template=lake_path_template(
            raw_stk_limit_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def raw_tushare_stk_limit(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
):
    return _produce(context, lake_root, "raw")


@dg.asset(
    partitions_def=cn_a_stock_current_trade_days,
    group_name="quote",
    deps=[raw_tushare_stk_limit],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="使用同日股票涨跌停价格 Raw，将交易日转为 DATE。",
    metadata=build_asset_definition_metadata(
        dataset_id="stk_limit",
        source_system=SourceSystem.DERIVED,
        data_contract=SILVER_CONTRACT,
        column_schema=SILVER_STK_LIMIT_SCHEMA,
        path_template=lake_path_template(
            silver_stk_limit_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def silver_stk_limit(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
):
    return _produce(context, lake_root, "silver")
