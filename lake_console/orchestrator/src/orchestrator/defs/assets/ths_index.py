"""Collect and standardize the same day's all-market board list."""

from time import monotonic

import dagster as dg

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.lake_file_version import matches_file
from orchestrator.defs.io.ths_index import publish
from orchestrator.defs.partitions import cn_a_ths_index_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_ths_index_path,
    silver_ths_index_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_index as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_THS_INDEX_SCHEMA,
    SILVER_THS_INDEX_SCHEMA,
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
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.tushare_download.contracts.ths_index import THS_INDEX_SOURCE_DOC


def published_info(instance, asset, day, path):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(asset), asset_partitions=[day]),
        limit=1,
    ).records
    if not records:
        raise ValueError(f"{day} {asset} 缺少物化记录")
    info = {
        key.removeprefix("goldenshare/"): value.value
        for key, value in records[0].asset_materialization.metadata.items()
    }
    if (
        info.get("as_of_trade_date") != day
        or not matches_file(
            path, info.get("audit_file_version"), stat_version(path),
            info.get("file_sha256"), require_digest=True,
        )
    ):
        raise ValueError(f"{day} {asset} 采集日期或物化版本与文件不一致")
    return info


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
                f"{day} 同花顺板块列表下载 请求={record.request_count} 重试={record.retry_count} 行数={record.unit_row_count} 错误={record.error_code}"
            )

    context.log.info(f"{day} 同花顺板块列表 {layer} 开始")
    with duckdb.connect() as db:
        if (
            contract.FIRST_DAY is None
            or day < contract.FIRST_DAY.isoformat()
            or not is_sse_open_day(db, silver_trade_calendar_path(root), day)
        ):
            raise ValueError(f"{day} 同花顺板块列表未到首采日或非开市日")
        raw_info = (
            published_info(
                context.instance, contract.RAW_ASSET, day, raw_ths_index_path(root, day)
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
        f"{day} 同花顺板块列表 {layer} 交付完成 输入={count} 输出={count} 耗时={monotonic() - start:.3f}秒"
    )
    return dg.MaterializeResult(
        metadata=build_materialization_metadata(
            uri=path,
            row_count=count,
            observed_columns=contract.FIELDS,
            extra_metadata={**info, "audit_file_version": stat_version(path)},
        )
    )


@dg.asset(
    partitions_def=cn_a_ths_index_trade_days,
    group_name="board",
    deps=[dg.AssetKey("silver_trade_calendar")],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块列表，保留采集日的全部市场和分类。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_index",
        source_system=SourceSystem.TUSHARE,
        data_contract=contract.RAW_CONTRACT,
        column_schema=RAW_TUSHARE_THS_INDEX_SCHEMA,
        source_api="ths_index",
        source_doc=THS_INDEX_SOURCE_DOC,
        path_template=lake_path_template(
            raw_ths_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def raw_tushare_ths_index(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=False)


@dg.asset(
    partitions_def=cn_a_ths_index_trade_days,
    group_name="board",
    deps=[raw_tushare_ths_index],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块列表，沿用同日 Raw 的市场、类型与代码，仅转换上市日期。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_index",
        source_system=SourceSystem.DERIVED,
        data_contract=contract.SILVER_CONTRACT,
        column_schema=SILVER_THS_INDEX_SCHEMA,
        path_template=lake_path_template(
            silver_ths_index_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def silver_ths_index(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=True)
