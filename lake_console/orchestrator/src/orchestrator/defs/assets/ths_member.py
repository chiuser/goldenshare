"""Collect same-day constituents of all A-share boards from the checked list."""

from time import monotonic, time

import dagster as dg

from orchestrator.defs.asset_guards.ths_member_recovery import resume_operation
from orchestrator.defs.asset_guards.ths_snapshot import index_ready
from orchestrator.defs.assets.ths_index import published_info
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.ths_member import publish
from orchestrator.defs.io.ths_member_download import retryable
from orchestrator.defs.partitions import cn_a_ths_member_trade_days
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_ths_member_path,
    silver_ths_index_path,
    silver_ths_member_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_index
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_THS_MEMBER_SCHEMA,
    SILVER_THS_MEMBER_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.configs import ThsMemberRawConfig
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
    build_materialization_metadata,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.tushare_download.contracts.ths_member import (
    THS_MEMBER_CONTRACT,
    THS_MEMBER_SOURCE_DOC,
)
from orchestrator.tushare_download.download_errors import DownloadError


def _produce(context, lake_root, duckdb, *, silver, resume_run_id=None):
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

    context.log.info(f"{day} 同花顺板块成分 {layer} 开始")
    with duckdb.connect() as db:
        if (
            contract.FIRST_DAY is None
            or day < contract.FIRST_DAY.isoformat()
            or not is_sse_open_day(db, silver_trade_calendar_path(root), day)
        ):
            raise ValueError(f"{day} 同花顺板块成分未到首采日或非开市日")
        if not index_ready(context.instance, root, day):
            raise ValueError(f"{day} 同花顺板块成分需要同日已通过检查的板块列表")
        listing = published_info(
            context.instance,
            ths_index.SILVER_ASSET,
            day,
            silver_ths_index_path(root, day),
        )
        raw_info = (
            published_info(
                context.instance,
                contract.RAW_ASSET,
                day,
                raw_ths_member_path(root, day),
            )
            if silver
            else None
        )
        operation, attempt = context.run.get_root_run_id() or context.run_id, 1
        if resume_run_id is not None:
            operation, attempt = resume_operation(context, day, resume_run_id, time())
        try:
            path, info = publish(
                db,
                root,
                operation,
                day,
                listing,
                raw_info=raw_info,
                cancelled=cancelled,
                log=context.log.info,
            )
        except DownloadError as error:
            if silver or not retryable(error) or cancelled():
                raise
            raise dg.Failure(
                description=f"{day} 同花顺板块成分下载重试耗尽 {error}",
                metadata={
                    "trade_date": day,
                    "operation": operation,
                    "attempt": attempt,
                    "source_contract": THS_MEMBER_CONTRACT.version,
                    "retryable_download": True,
                    "error_code": int(error.code),
                },
                allow_retries=False,
            ) from error
    count = info["source_rows"]
    inputs = info.get("market_rows", count)
    context.log.info(
        f"{day} 同花顺板块成分 {layer} 交付完成 输入={inputs} 输出={count} 确认空板块={info['empty_boards']} 耗时={monotonic() - start:.3f}秒"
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
    partitions_def=cn_a_ths_member_trade_days,
    group_name="board",
    deps=[
        dg.AssetDep(
            dg.AssetKey("silver_ths_index"),
            partition_mapping=dg.IdentityPartitionMapping(),
        )
    ],
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块成分，保留当日列表中全部 A 股板块的成员。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_member",
        source_system=SourceSystem.TUSHARE,
        data_contract=contract.RAW_CONTRACT,
        column_schema=RAW_TUSHARE_THS_MEMBER_SCHEMA,
        source_api="ths_member",
        source_doc=THS_MEMBER_SOURCE_DOC,
        path_template=lake_path_template(
            raw_ths_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def raw_tushare_ths_member(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
    config: ThsMemberRawConfig,
):
    return _produce(
        context, lake_root, duckdb, silver=False, resume_run_id=config.resume_run_id
    )


@dg.asset(
    partitions_def=cn_a_ths_member_trade_days,
    group_name="board",
    deps=[raw_tushare_ths_member],
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.QUOTE_DATA),
    description="同花顺板块成分，沿用同日 Raw 的全部成员，将源交易日转为日期。",
    metadata=build_asset_definition_metadata(
        dataset_id="ths_member",
        source_system=SourceSystem.DERIVED,
        data_contract=contract.SILVER_CONTRACT,
        column_schema=SILVER_THS_MEMBER_SCHEMA,
        path_template=lake_path_template(
            silver_ths_member_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)
def silver_ths_member(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    return _produce(context, lake_root, duckdb, silver=True)
