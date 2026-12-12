"""Collect all markets for one SSE trading day and convert only the trading date."""

from time import monotonic

import dagster as dg

from orchestrator.defs.asset_guards.ths_snapshot import checked_delivery
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.ths_daily import publish
from orchestrator.defs.partitions import cn_a_ths_daily_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_ths_daily_path,
    silver_ths_daily_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_daily as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_THS_DAILY_SCHEMA,
    SILVER_THS_DAILY_SCHEMA,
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
from orchestrator.tushare_download.contracts.ths_daily import THS_DAILY_SOURCE_DOC


def _produce(context, lake_root, duckdb, *, silver):
    start = monotonic()
    lake_root.ensure_available_for_run()
    root, day = lake_root.root(), context.partition_key
    layer = "Silver" if silver else "Raw"

    def cancelled():
        run = context.instance.get_run_by_id(context.run_id)
        return run is not None and run.status in (
            dg.DagsterRunStatus.CANCELING,
            dg.DagsterRunStatus.CANCELED,
        )

    def progress(record):
        if record.page_accepted or record.error_code is not None:
            context.log.info(
                f"{day} 同花顺板块日线行情下载 请求={record.request_count} 重试={record.retry_count} 行数={record.unit_row_count} 错误={record.error_code}"
            )

    context.log.info(f"{day} 同花顺板块日线行情 {layer} 开始")
    with duckdb.connect() as db:
        if silver and not checked_delivery(
            context.instance,
            day,
            {
                dg.AssetCheckKey(
                    dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK
                ): raw_ths_daily_path(root, day)
            },
        ):
            raise ValueError(f"{day} 同花顺板块日线行情同日 Raw 检查尚未通过")
        raw_info = (
            published_info(
                context.instance, contract.RAW_ASSET, day, raw_ths_daily_path(root, day)
            )
            if silver
            else None
        )
        path, info = publish(
            db,
            root,
            context.run.get_root_run_id() or context.run_id,
            day,
            raw_info=raw_info,
            cancelled=cancelled,
            progress=progress,
        )
    count = info["source_rows"]
    context.log.info(
        f"{day} 同花顺板块日线行情 {layer} 交付完成 输入={count} 输出={count} 耗时={monotonic() - start:.3f}秒"
    )
    return dg.MaterializeResult(metadata=materialization_metadata(path, info))


def materialization_metadata(path, info):
    return build_materialization_metadata(
        uri=path,
        row_count=info["source_rows"],
        observed_columns=contract.FIELDS,
        extra_metadata={**info, "audit_file_version": stat_version(path)},
    )


@dg.asset(
    partitions_def=cn_a_ths_daily_trade_days,
    group_name="board",
    deps=[dg.AssetKey("silver_trade_calendar")],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块日线行情，按上交所开市日保留全部市场及源字段。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_daily",
        source_system=SourceSystem.TUSHARE,
        data_contract=contract.RAW_CONTRACT,
        column_schema=RAW_TUSHARE_THS_DAILY_SCHEMA,
        source_api="ths_daily",
        source_doc=THS_DAILY_SOURCE_DOC,
        path_template=lake_path_template(
            raw_ths_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def raw_tushare_ths_daily(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=False)


@dg.asset(
    partitions_def=cn_a_ths_daily_trade_days,
    group_name="board",
    deps=[raw_tushare_ths_daily],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块日线行情，保留同日 Raw 所有字段，仅转换交易日期。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_daily",
        source_system=SourceSystem.DERIVED,
        data_contract=contract.SILVER_CONTRACT,
        column_schema=SILVER_THS_DAILY_SCHEMA,
        path_template=lake_path_template(
            silver_ths_daily_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def silver_ths_daily(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=True)
