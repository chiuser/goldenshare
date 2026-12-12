"""Register and request only today's list, without probing the source."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.asset_guards.ths_snapshot import checked_delivery
from orchestrator.defs.io.ths_index import now
from orchestrator.defs.jobs.ths_index import raw_ths_index_update_job
from orchestrator.defs.partitions import cn_a_ths_index_trade_days
from orchestrator.defs.paths import (
    raw_ths_index_path,
    silver_ths_index_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import ths_index as contract
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day


def evaluate_snapshot(
    context,
    at,
    *,
    register,
    contract,
    label,
    partitions,
    job,
    raw_path,
    silver_path,
    upstream_ready=None,
):
    day = at.date().isoformat()

    def cursor(decision, summary, action, selected=0):
        return build_sensor_cursor(
            evaluated_at=at,
            decision=decision,
            target_date=day,
            selected_count=selected,
            details={"summary": summary, "next_action": action},
        )

    def skip(reason, action="等待下次检查"):
        return dg.SensorResult(
            skip_reason=f"{day} {label}{reason}",
            cursor=cursor(SensorCursorDecision.SKIP, reason, action),
        )

    if contract.FIRST_DAY is None or at.date() < contract.FIRST_DAY:
        return skip("未到首次应交付日")
    if not register and at.time() < contract.RELEASE_TIME:
        return skip("未到采集时间")
    registered = context.instance.has_dynamic_partition(partitions.name, day)
    if register and registered:
        return skip("已注册")
    if not register and not registered:
        return skip("等待当天分区")
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    root = lake.root()
    with context.resources.duckdb.connect() as db:
        if not is_sse_open_day(db, silver_trade_calendar_path(root), day):
            return skip("非开市日或日历未就绪")
    if register:
        return dg.SensorResult(
            dynamic_partitions_requests=[partitions.build_add_request([day])],
            cursor=cursor(
                SensorCursorDecision.REGISTER_PARTITIONS, "登记当天分区", "等待采集", 1
            ),
        )
    delivered = checked_delivery(
        context.instance,
        day,
        {
            dg.AssetCheckKey(
                dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK
            ): raw_path(root, day),
            dg.AssetCheckKey(
                dg.AssetKey(contract.SILVER_ASSET), contract.SILVER_CHECK
            ): silver_path(root, day),
        },
    )
    if delivered:
        return skip("两层已交付")
    if delivered is False or context.instance.get_runs(
        filters=dg.RunsFilter(job_name=job.name, tags={PARTITION_NAME_TAG: day}),
        limit=1,
    ):
        return skip("存在运行或交付未完成", "核对当天运行和文件，从原运行恢复")
    if upstream_ready and not upstream_ready(context.instance, root, day):
        return skip("等待同日板块列表 Silver 检查通过")
    return dg.SensorResult(
        run_requests=[
            build_run_request(
                run_key=build_asset_update_run_key(
                    subject=job.name.removesuffix("_update_job"), unit_id=day
                ),
                partition_key=day,
            )
        ],
        cursor=cursor(
            SensorCursorDecision.REQUEST_RUNS, f"申请当天{label}", "等待两层交付", 1
        ),
    )


def evaluate_ths_index(context, at, *, register=False):
    return evaluate_snapshot(
        context,
        at,
        register=register,
        contract=contract,
        label="同花顺板块列表",
        partitions=cn_a_ths_index_trade_days,
        job=raw_ths_index_update_job,
        raw_path=raw_ths_index_path,
        silver_path=silver_ths_index_path,
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
    description="仅登记同花顺板块列表当天的上交所开市日分区。",
)
def ths_index_trade_day_partition_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_index(context, now(), register=True)


@dg.sensor(
    job=raw_ths_index_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="只申请采集当天同花顺板块列表，不回填历史。",
)
def raw_ths_index_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_index(context, now())
