"""Submit the current index-weight month and revisit its gaps for seven days."""

from datetime import datetime, time, timedelta

import dagster as dg

from orchestrator.defs.assets.index_weight import IndexWeightConfig
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_CHECKS,
    INDEX_WEIGHT_JOB,
    INDEX_WEIGHT_PARTITIONS,
    index_weight_indices,
    index_weight_month_bounds,
)
from orchestrator.defs.io.index_weight_raw import (
    IndexWeightError,
    index_weight_runs_in_flight,
    index_weight_staging_root,
    latest_index_weight_run,
)
from orchestrator.defs.jobs.index_weight_update import (
    raw_tushare_index_weight_update_job,
)
from orchestrator.defs.partitions import index_weight_index_months
from orchestrator.defs.paths import (
    RAW,
    raw_index_weight_path,
    raw_index_weight_staging_path,
)
from orchestrator.defs.run_contracts.cursor_payloads import (
    build_cursor_details,
    cursor_runtime_state,
)
from orchestrator.defs.run_contracts.cursors import (
    build_sensor_cursor,
    load_sensor_cursor,
    sensor_cursor_details,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE

INDEX_WEIGHT_SENSOR = "raw_tushare_index_weight_update_job_sensor"
INDEX_WEIGHT_UPDATE_START = time(19)
INDEX_WEIGHT_UPDATE_DAYS = 7
INDEX_WEIGHT_UPDATE_MAX_SOURCE_REQUESTS = 4


def _check_delivered_partitions(instance, partitions):
    asset_key = dg.AssetKey(INDEX_WEIGHT_ASSET)
    materializations = instance.event_log_storage.get_latest_storage_id_by_partition(
        asset_key, dg.DagsterEventType.ASSET_MATERIALIZATION, partitions=set(partitions)
    )
    if len(materializations) > len(partitions):
        raise IndexWeightError("指数成分权重物化记录超出目标分区范围")
    checked = {partition: set() for partition in materializations}
    if materializations:
        checks = instance.event_log_storage.get_asset_check_partition_info(
            [dg.AssetCheckKey(asset_key, name) for name in INDEX_WEIGHT_CHECKS],
            partition_keys=list(materializations),
        )
        if len(checks) > len(checked) * len(INDEX_WEIGHT_CHECKS):
            raise IndexWeightError("指数成分权重检查记录超出目标分区范围")
        for info in checks:
            if (
                info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id
                == materializations[info.partition_key]
            ):
                checked[info.partition_key].add(info.check_key.name)
    return checked


def evaluate_index_weight_update(
    context: dg.SensorEvaluationContext, now: datetime
) -> dg.SensorResult:
    now = now.astimezone(CN_A_SENSOR_TIMEZONE)
    today = now.date()
    month_end = index_weight_month_bounds(now.strftime("%Y-%m"))[1]
    if today != month_end:
        month_end = today.replace(day=1) - timedelta(days=1)
    month = month_end.strftime("%Y-%m")
    window_closed = (today - month_end).days >= INDEX_WEIGHT_UPDATE_DAYS

    if not window_closed and now.time() < INDEX_WEIGHT_UPDATE_START:
        return dg.SensorResult(
            skip_reason=dg.SkipReason("等待北京时间 19:00。"),
            cursor=context.cursor,
        )

    cursor = load_sensor_cursor(context.cursor)
    details = sensor_cursor_details(cursor)
    state = cursor_runtime_state(details)
    if state.get("target_month") == month and (
        state.get("closed") or cursor.get("target_date") == today.isoformat()
    ):
        return dg.SensorResult(
            skip_reason=dg.SkipReason(details["summary"]),
            cursor=context.cursor,
        )

    partitions = [
        f"{code}__{month}"
        for code, first_month in index_weight_indices().items()
        if first_month <= month
    ]
    if not partitions:
        return dg.SensorResult(skip_reason=dg.SkipReason(f"{month} 没有生效的指数。"))

    lake_root = context.resources.lake_root.root()
    if not (lake_root / RAW).is_dir():
        raise IndexWeightError("指数成分权重 Raw 目录不可用，暂停本轮提交")

    instance = context.instance
    in_flight = index_weight_runs_in_flight(instance, partitions)
    checked = _check_delivered_partitions(instance, partitions)
    required_checks = set(INDEX_WEIGHT_CHECKS)
    staging = None
    ready = []
    selected = []
    pending = {}
    for partition in partitions:
        if run := in_flight.get(partition):
            pending[partition] = {"reason": "run_in_progress", "run_id": run.run_id}
            continue

        has_file = raw_index_weight_path(lake_root, partition).is_file()
        if has_file and checked.get(partition) == required_checks:
            ready.append(partition)
            continue

        has_delivery = has_file or partition in checked
        run = (
            latest_index_weight_run(instance, partition)
            if window_closed or not has_delivery
            else None
        )
        if has_delivery:
            pending[partition] = {"reason": "delivery_requires_review"}
            if run:
                pending[partition]["run_id"] = run.run_id
            continue

        if run:
            if staging is None:
                staging = index_weight_staging_root(lake_root)
            run_ids = dict.fromkeys(
                (run.run_id, run.get_parent_run_id(), run.get_root_run_id())
            )
            checkpoint_run = next(
                (
                    run_id
                    for run_id in run_ids
                    if run_id
                    and raw_index_weight_staging_path(staging, partition, run_id=run_id)
                    .with_name("checkpoint.json")
                    .is_file()
                ),
                None,
            )
            if checkpoint_run:
                pending[partition] = {
                    "reason": "checkpoint_available",
                    "run_id": checkpoint_run,
                }
                continue
            if run.status is dg.DagsterRunStatus.SUCCESS:
                pending[partition] = {
                    "reason": "delivery_requires_review",
                    "run_id": run.run_id,
                }
                continue

        if window_closed:
            pending[partition] = {"reason": "delivery_missing"}
            if run:
                pending[partition].update(run_id=run.run_id, status=run.status.value)
        else:
            selected.append(partition)

    closed = len(ready) == len(partitions) or window_closed
    if len(ready) == len(partitions):
        reason = "ready"
        summary = f"{month} 的 {len(ready)} 只指数已交付成分权重。"
        next_action = "等待下一个自然月的更新。"
    elif window_closed:
        reason = "window_closed"
        summary = f"{month} 的补查窗口已结束，已交付 {len(ready)} 只，待核 {len(pending)} 只。"
        next_action = "在途作业继续执行，运营按运行记录核对其余缺口。"
    else:
        reason = "request_runs" if selected else "waiting"
        summary = f"{month} 已交付 {len(ready)} 只，本轮提交 {len(selected)} 只，待核 {len(pending)} 只。"
        next_action = "窗口内次日补查未完成分区，需恢复或核对的分区交运营。"

    run_config = dg.RunConfig(
        ops={
            INDEX_WEIGHT_ASSET: IndexWeightConfig(
                max_source_requests=INDEX_WEIGHT_UPDATE_MAX_SOURCE_REQUESTS,
            )
        },
    ).to_config_dict()
    return dg.SensorResult(
        run_requests=[
            build_run_request(
                run_key=build_asset_update_run_key(
                    subject=INDEX_WEIGHT_ASSET,
                    unit_id=f"{partition}__{today.isoformat()}",
                ),
                partition_key=partition,
                run_config=run_config,
            )
            for partition in selected
        ],
        dynamic_partitions_requests=(
            [index_weight_index_months.build_add_request(selected)] if selected else []
        ),
        skip_reason=None if selected else dg.SkipReason(summary),
        cursor=build_sensor_cursor(
            evaluated_at=now,
            decision="request_runs" if selected else "skip",
            target_date=today.isoformat(),
            selected_count=len(selected),
            blocked_count=len(pending),
            details=build_cursor_details(
                sensor_name=INDEX_WEIGHT_SENSOR,
                job_name=INDEX_WEIGHT_JOB,
                asset_family="index_weight",
                partition_set=INDEX_WEIGHT_PARTITIONS,
                reason_code=reason,
                blocked_component=INDEX_WEIGHT_ASSET if pending else None,
                summary=summary,
                next_action=next_action,
                runtime_state={
                    "target_month": month,
                    "closed": closed,
                    "ready": ready,
                    "pending": pending,
                },
            ),
        ),
    )


@dg.sensor(
    name=INDEX_WEIGHT_SENSOR,
    job=raw_tushare_index_weight_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=60,
    required_resource_keys={"lake_root"},
    description="自然月末北京时间 19:00 起更新指数成分权重 Raw，七天内补查缺口。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_index_weight_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_index_weight_update(context, datetime.now(CN_A_SENSOR_TIMEZONE))
