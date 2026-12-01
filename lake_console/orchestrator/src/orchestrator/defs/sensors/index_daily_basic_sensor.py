"""Register and submit the same-day Raw index indicators update."""

from datetime import datetime, time

import dagster as dg

from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_CHECKS,
    INDEX_DAILY_BASIC_JOB,
    INDEX_DAILY_BASIC_PARTITIONS,
    IndexDailyBasicError,
)
from orchestrator.defs.io.index_daily_basic_raw import (
    INDEX_DAILY_BASIC_KEY,
    index_daily_basic_open_days,
    index_daily_basic_update_in_flight,
)
from orchestrator.defs.jobs.index_daily_basic_update import (
    raw_tushare_index_daily_basic_update_job,
)
from orchestrator.defs.partitions import cn_a_index_daily_basic_trade_days
from orchestrator.defs.paths import (
    raw_index_daily_basic_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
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
from orchestrator.defs.sensors.readiness import (
    CN_A_SENSOR_TIMEZONE,
    AssetReadinessSpec,
    partition_dataset_readiness_status_from_latest_checks,
)

INDEX_DAILY_BASIC_UPDATE_START = time(18, 30)
INDEX_DAILY_BASIC_SENSOR_NAME = "raw_tushare_index_daily_basic_update_job_sensor"
INDEX_DAILY_BASIC_READINESS = AssetReadinessSpec(
    INDEX_DAILY_BASIC_KEY, INDEX_DAILY_BASIC_CHECKS
)


def evaluate_index_daily_basic_update(
    context: dg.SensorEvaluationContext, now: datetime
) -> dg.SensorResult:
    now = now.astimezone(CN_A_SENSOR_TIMEZONE)
    day = now.date().isoformat()

    def result(
        reason, summary, next_action, *, blocked_by=None, request=None, register=False
    ):
        return dg.SensorResult(
            run_requests=[request] if request else [],
            dynamic_partitions_requests=(
                [cn_a_index_daily_basic_trade_days.build_add_request([day])]
                if register
                else []
            ),
            skip_reason=None if request else dg.SkipReason(summary),
            cursor=build_sensor_cursor(
                evaluated_at=now,
                decision="request_runs" if request else "skip",
                target_date=day,
                selected_count=int(request is not None),
                blocked_count=int(blocked_by is not None),
                details=build_cursor_details(
                    sensor_name=INDEX_DAILY_BASIC_SENSOR_NAME,
                    job_name=INDEX_DAILY_BASIC_JOB,
                    asset_family="index_daily_basic",
                    partition_set=INDEX_DAILY_BASIC_PARTITIONS,
                    reason_code=reason,
                    blocked_component=blocked_by,
                    summary=summary,
                    next_action=next_action,
                ),
            ),
        )

    if now.time() < INDEX_DAILY_BASIC_UPDATE_START:
        return result("before_start", "等待北京时间 18:30。", "到点后检查当日更新。")

    cursor = load_sensor_cursor(context.cursor)
    details = sensor_cursor_details(cursor)
    if cursor.get("target_date") == day and details.get("reason_code") in {
        "closed_day",
        "ready",
        "request_run",
    }:
        return dg.SensorResult(
            skip_reason=dg.SkipReason(details["summary"]), cursor=context.cursor
        )

    lake_root = context.resources.lake_root.root()
    if not silver_trade_calendar_path(lake_root).is_file():
        return result(
            "calendar_missing",
            "缺少 SSE 交易日历文件。",
            "等待交易日历恢复。",
            blocked_by="silver_trade_calendar",
        )
    with context.resources.duckdb.connect() as connection:
        try:
            open_days = index_daily_basic_open_days(connection, lake_root, day, day)
        except IndexDailyBasicError as error:
            return result(
                "calendar_incomplete",
                str(error),
                "等待 SSE 交易日历覆盖当日。",
                blocked_by="silver_trade_calendar",
            )
    if not open_days:
        return result("closed_day", f"{day} 为 SSE 休市日。", "等待下一个开市日。")

    instance = context.instance
    if index_daily_basic_update_in_flight(instance, day):
        return result(
            "run_in_progress",
            f"{day} 的指数每日指标作业已排队或正在运行。",
            "等待该次作业完成。",
            blocked_by=INDEX_DAILY_BASIC_JOB,
        )

    delivery = partition_dataset_readiness_status_from_latest_checks(
        instance, (INDEX_DAILY_BASIC_READINESS,), partition_key=day
    )
    has_file = raw_index_daily_basic_path(lake_root, day).is_file()
    if delivery.ready and has_file:
        return result(
            "ready", f"{day} 的指数每日指标已通过检查。", "等待下一个开市日。"
        )
    if has_file or delivery.statuses[0].materialized:
        return result(
            "delivery_requires_review",
            f"{day} 的指数每日指标文件、物化或检查记录需核对。",
            "核对当日文件、物化和两项检查。",
            blocked_by=INDEX_DAILY_BASIC_ASSET,
        )

    return result(
        "request_run",
        f"提交 {day} 的指数每日指标单日作业。",
        "等待当日 Raw 文件和两项检查。",
        request=build_run_request(
            run_key=build_asset_update_run_key(
                subject=INDEX_DAILY_BASIC_ASSET, unit_id=day
            ),
            partition_key=day,
        ),
        register=not instance.has_dynamic_partition(INDEX_DAILY_BASIC_PARTITIONS, day),
    )


@dg.sensor(
    name=INDEX_DAILY_BASIC_SENSOR_NAME,
    job=raw_tushare_index_daily_basic_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=60,
    required_resource_keys={"lake_root", "duckdb"},
    description="SSE 开市日北京时间 18:30 起按需登记当日分区并提交指数每日指标 Raw 更新。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_index_daily_basic_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_index_daily_basic_update(
        context, datetime.now(CN_A_SENSOR_TIMEZONE)
    )
