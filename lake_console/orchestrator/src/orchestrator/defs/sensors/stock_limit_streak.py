"""Only the earliest missing Gold partition may consume the preceding trading day."""

from datetime import datetime

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.asset_guards.bounded_continuity import (
    DEFAULT_CONTINUITY_WINDOW_LIMIT,
    load_expected_trade_date_window,
)
from orchestrator.defs.asset_guards.stock_limit_streak import (
    checked_id,
    load_batch,
    target,
)
from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.daily_data_audit.registry import SHANGHAI
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.jobs.stock_limit_streak import gold_stock_limit_streak_update_job
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts import limit_list_ths
from orchestrator.defs.run_contracts import stock_limit_streak as contract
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


def evaluate_stock_limit_streak(context, at):
    today = at.date().isoformat()

    def cursor(day, message, action, selected=False):
        return build_sensor_cursor(
            evaluated_at=at,
            decision=SensorCursorDecision.REQUEST_RUNS
            if selected
            else SensorCursorDecision.SKIP,
            target_date=day,
            selected_count=int(selected),
            details={"summary": message, "next_action": action},
        )

    def skip(message, day=today, action="等待下一次检查"):
        return dg.SensorResult(
            skip_reason=f"{day} 股票收盘封板与连板天梯 {message}",
            cursor=cursor(day, message, action),
        )

    first = contract.FIRST_DAY
    if first is None or at.date() < first:
        return skip("尚未启用日更")
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        window = load_expected_trade_date_window(
            db,
            silver_trade_calendar_path(lake.root()),
            evaluated_at=at,
            window_limit=DEFAULT_CONTINUITY_WINDOW_LIMIT + 1,
        ).expected_trade_dates
    if not window or window[-1] != today:
        return skip("休市或日历未更新")
    days = [
        d
        for d in window[-DEFAULT_CONTINUITY_WINDOW_LIMIT:]
        if d >= first.isoformat()
        and (d != today or at.time() >= limit_list_ths.RELEASE_TIME)
    ]
    if not days:
        return skip("未到同花顺涨跌停榜单交付时间")
    if days[0] == window[0]:
        return skip("缺少首日前一交易日")
    earlier = window[window.index(days[0]) - 1]
    instance = context.instance
    registered = instance.event_log_storage.get_existing_dynamic_partitions(
        cn_a_stock_trade_days.name, [earlier, *days]
    )
    items = tuple(target(contract.ASSET, d) for d in [earlier, *days])
    history = load_batch(instance, items, at)
    previous_id = None
    for item in items:
        day = item.partition
        if day not in registered:
            return skip("缺少交易日分区", day)
        entry = history[contract.ASSET, day]
        if not entry.materialization and day != earlier:
            break
        try:
            current_id = checked_id(item, entry)
        except ValueError as error:
            return skip(
                str(error), day, "核对缺口、原运行和分区检查，超出窗口需专项恢复"
            )
        if previous_id is not None:
            inputs = metadata(entry.materialization.asset_materialization).get(
                "input_publications", {}
            )
            if inputs.get(contract.ASSET) != previous_id:
                return skip("前日连板状态版本变化", day, "核对上游修订及影响日期")
        previous_id = current_id
    else:
        return skip("近期应交付日均已有通过检查的结果")
    sources = tuple(target(k, day) for k in contract.INPUTS)
    evidence = load_batch(instance, sources, at)
    for item in sources:
        try:
            checked_id(item, evidence[item.asset_key, item.partition])
        except ValueError as error:
            return skip(str(error), day)
    runs = instance.get_runs(
        filters=dg.RunsFilter(job_name=contract.JOB, tags={PARTITION_NAME_TAG: day}),
        limit=1,
    )
    if runs:
        return skip(f"已有运行 {runs[0].run_id}", day, "核对原运行并按检查点恢复")
    return dg.SensorResult(
        run_requests=[
            build_run_request(
                run_key=build_asset_update_run_key(subject=contract.ASSET, unit_id=day),
                partition_key=day,
            )
        ],
        cursor=cursor(day, "提交连板天梯计算", "等待发布及分区检查", True),
    )


@dg.sensor(
    job=gold_stock_limit_streak_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.DERIVED_METRIC,
        target_layer=SensorTargetLayer.GOLD,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="等待同日五项输入、代码映射及前日连板状态，只推进最早缺失日。",
)
def gold_stock_limit_streak_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_stock_limit_streak(context, datetime.now(SHANGHAI))
