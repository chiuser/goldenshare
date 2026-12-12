"""Publish the five THS stock limit lists and their standardized timestamps."""

from time import monotonic

import dagster as dg

from orchestrator.defs.asset_guards.ths_snapshot import checked_delivery
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.limit_list_ths import publish
from orchestrator.defs.partitions import cn_a_limit_list_ths_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_LIMIT_LIST_THS_SCHEMA,
    SILVER_LIMIT_LIST_THS_SCHEMA,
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
from orchestrator.tushare_download.contracts.limit_list_ths import (
    LIMIT_LIST_THS_SOURCE_DOC,
)


def _produce(context, lake_root, duckdb, *, silver):
    start = monotonic()
    lake_root.ensure_available_for_run()
    root, day = lake_root.root(), context.partition_key
    if contract.FIRST_DAY is None or day < contract.FIRST_DAY.isoformat():
        raise ValueError(f"{day} 同花顺涨跌停榜单尚未交接日更")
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
                f"{day} 同花顺涨跌停榜单下载 单元={record.unit_ordinal}/{record.total_units} 偏移={record.page_position.offset} 请求={record.request_count} 重试={record.retry_count} 行数={record.unit_row_count} 错误={record.error_code}"
            )

    context.log.info(f"{day} 同花顺涨跌停榜单 {layer} 开始")
    with duckdb.connect() as db:
        if silver and not checked_delivery(
            context.instance,
            day,
            {
                dg.AssetCheckKey(
                    dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK
                ): raw_limit_list_ths_path(root, day)
            },
        ):
            raise ValueError(f"{day} 同花顺涨跌停榜单同日 Raw 检查尚未通过")
        raw_info = (
            published_info(
                context.instance,
                contract.RAW_ASSET,
                day,
                raw_limit_list_ths_path(root, day),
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
        f"{day} 同花顺涨跌停榜单 {layer} 交付完成 输入={count} 输出={count} 耗时={monotonic() - start:.3f}秒"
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
    partitions_def=cn_a_limit_list_ths_trade_days,
    group_name="quote",
    deps=[dg.AssetKey("silver_trade_calendar")],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺涨跌停榜单，按开市日采集五类，保留同股多榜。",
    metadata=build_asset_definition_metadata(
        dataset_id="limit_list_ths",
        source_system=SourceSystem.TUSHARE,
        data_contract=contract.RAW_CONTRACT,
        column_schema=RAW_TUSHARE_LIMIT_LIST_THS_SCHEMA,
        source_api="limit_list_ths",
        source_doc=LIMIT_LIST_THS_SOURCE_DOC,
        path_template=lake_path_template(
            raw_limit_list_ths_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
    ),
)
def raw_tushare_limit_list_ths(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=False)


@dg.asset(
    partitions_def=cn_a_limit_list_ths_trade_days,
    group_name="quote",
    deps=[raw_tushare_limit_list_ths],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺涨跌停榜单，保留同日 Raw 所有字段，转换交易日与四个涨跌停时刻。",
    metadata=build_asset_definition_metadata(
        dataset_id="limit_list_ths",
        source_system=SourceSystem.DERIVED,
        data_contract=contract.SILVER_CONTRACT,
        column_schema=SILVER_LIMIT_LIST_THS_SCHEMA,
        path_template=lake_path_template(
            silver_limit_list_ths_path(
                PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY
            )
        ),
    ),
)
def silver_limit_list_ths(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=True)
