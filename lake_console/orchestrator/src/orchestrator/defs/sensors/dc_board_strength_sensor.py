"""Schedule the oldest unfilled trading day after its four inputs pass."""

from datetime import datetime

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.asset_guards.bounded_continuity import (
    load_expected_trade_date_window,
)
from orchestrator.defs.asset_guards.dc_board_strength import (
    input_evidence,
    read_batch,
    require_partitions,
)
from orchestrator.defs.asset_guards.stock_limit_streak import checked_id, target
from orchestrator.defs.daily_data_audit.registry import SHANGHAI
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.jobs.dc_board_strength import gold_dc_board_strength_update_job
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts import dc_board_strength as contract
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
    load_sensor_cursor,
)
from orchestrator.defs.run_contracts.dc_board import (
    DC_BOARD_CURRENT_DAY_REFERENCE_NOT_BEFORE,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)


def evaluate_dc_board_strength(context, at):
    def skip(message, day=None, action="等待下一次检查"):
        return dg.SensorResult(
            skip_reason=f"{day or at.date()} 东方财富最强板块统计 {message}。{action}",
            cursor=build_sensor_cursor(
                evaluated_at=at,
                decision=SensorCursorDecision.SKIP,
                target_date=day,
                blocked_count=int(day is not None),
                details={"summary": message, "next_action": action},
            ),
        )

    first = contract.FIRST_DAY
    if first is None or at.date() < first:
        return skip("尚未启用日更")
    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        days = load_expected_trade_date_window(
            db,
            silver_trade_calendar_path(context.resources.lake_root.root()),
            evaluated_at=at,
            min_trade_date=first.isoformat(),
            same_day_register_start=DC_BOARD_CURRENT_DAY_REFERENCE_NOT_BEFORE,
        ).expected_trade_dates
    if not days:
        return skip("当前没有应交付的开市日")
    previous = load_sensor_cursor(context.cursor).get("target_date")
    if previous and previous < days[0]:
        return skip(
            "上次待核对日期已超出十日窗口", previous, "请专项核对缺口后恢复传感器"
        )

    instance = context.instance
    registered = instance.event_log_storage.get_existing_dynamic_partitions(
        cn_a_stock_trade_days.name, list(days)
    )
    items = tuple(target(contract.ASSET, d) for d in days)
    try:
        batch = read_batch(instance, items, at)
    except ValueError as error:
        return skip(str(error), action="核对物化与检查绑定")
    for item in items:
        day = item.partition
        if day not in registered:
            return skip("等待股票交易日分区登记", day)
        entry = batch[contract.ASSET, day]
        if not entry.materialization:
            break
        try:
            checked_id(item, entry)
        except ValueError as error:
            return skip(str(error), day, "核对原运行及绑定检查，不重复提交")
    else:
        return skip("近期应交付日均已通过检查")

    runs = instance.get_runs(
        filters=dg.RunsFilter(job_name=contract.JOB, tags={PARTITION_NAME_TAG: day}),
        limit=1,
    )
    if runs:
        return skip(f"已有运行 {runs[0].run_id}", day, "核对原运行进度或检查点")
    try:
        require_partitions(instance, day, stock=False)
        input_evidence(instance, day, at)
    except ValueError as error:
        return skip(str(error), day, "等待上游交付或核对原检查")
    return dg.SensorResult(
        run_requests=[
            build_run_request(
                run_key=build_asset_update_run_key(subject=contract.ASSET, unit_id=day),
                partition_key=day,
            )
        ],
        cursor=build_sensor_cursor(
            evaluated_at=at,
            decision=SensorCursorDecision.REQUEST_RUNS,
            target_date=day,
            selected_count=1,
            details={
                "summary": "提交最强板块统计",
                "next_action": "等待发布及分区检查",
            },
        ),
    )


@dg.sensor(
    job=gold_dc_board_strength_update_job,
    minimum_interval_seconds=600,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.DERIVED_METRIC,
        target_layer=SensorTargetLayer.GOLD,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="默认停用。只推进最早缺日，等待同日东财板块列表、成分、日线和股票收盘封板与连板天梯通过检查。",
)
def gold_dc_board_strength_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_dc_board_strength(context, datetime.now(SHANGHAI))
