"""Register Raw market-statistics partitions from the official SSE calendar."""

from datetime import datetime

import dagster as dg

from orchestrator.defs.asset_guards.bounded_continuity import (
    DEFAULT_CONTINUITY_WINDOW_LIMIT,
)
from orchestrator.defs.partitions import trade_date_partition_raw_sz_daily_info
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
from orchestrator.defs.run_contracts.cursors import build_sensor_cursor
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.defs.sz_daily_info_contract import (
    SZ_DAILY_INFO_DAILY_START_ENV,
    SZ_DAILY_INFO_INTERVAL_SECONDS,
    SZ_DAILY_INFO_PARTITIONS,
    SZ_DAILY_INFO_PROBE_START,
    sz_daily_info_daily_start,
)


def load_sz_daily_info_sensor_window(context, now):
    if now.time() < SZ_DAILY_INFO_PROBE_START:
        return (), "before_start", "等待北京时间 19:00。"
    start = sz_daily_info_daily_start()
    if start is None:
        return (
            (),
            "daily_start_unset",
            f"等待正式日更起点 {SZ_DAILY_INFO_DAILY_START_ENV}。",
        )
    path = silver_trade_calendar_path(context.resources.lake_root.root())
    if not path.is_file():
        return (), "calendar_missing", "等待正式 SSE 交易日历。"
    with context.resources.duckdb.connect() as connection:
        rows = connection.execute(
            """WITH calendar AS (
                   SELECT trade_date
                   FROM read_parquet(?, hive_partitioning=false)
                   WHERE exchange = 'SSE' AND is_open
               )
               SELECT DISTINCT CAST(trade_date AS VARCHAR) AS day
               FROM calendar
               WHERE trade_date BETWEEN ? AND (
                   SELECT trade_date FROM calendar WHERE trade_date = ?
               )
               ORDER BY day DESC LIMIT ?""",
            [str(path), start, now.date(), DEFAULT_CONTINUITY_WINDOW_LIMIT],
        ).fetchall()
    if not rows:
        return (), "no_target", "今天没有符合日更条件的交易日。"
    return tuple(row[0] for row in reversed(rows)), None, None


def evaluate_sz_daily_info_partition_registration(context, now):
    dates, reason, summary = load_sz_daily_info_sensor_window(context, now)
    day = None
    if dates:
        registered = set(
            context.instance.get_dynamic_partitions(SZ_DAILY_INFO_PARTITIONS)
        )
        day = next((day for day in dates if day not in registered), None)
        reason = "register_partition" if day else "already_registered"
        summary = (
            f"登记深圳市场每日交易概况 {day}。" if day else "窗口内数据分区已登记。"
        )
    return dg.SensorResult(
        dynamic_partitions_requests=[
            trade_date_partition_raw_sz_daily_info.build_add_request([day])
        ]
        if day
        else [],
        skip_reason=None if day else dg.SkipReason(summary),
        cursor=build_sensor_cursor(
            evaluated_at=now,
            decision="register_partitions" if day else "skip",
            target_date=day or (dates[-1] if dates else None),
            selected_count=int(day is not None),
            blocked_count=0,
            sample_keys=[day] if day else [],
            details=build_cursor_details(
                sensor_name="sz_daily_info_trade_day_sensor",
                job_name=None,
                asset_family="sz_daily_info",
                partition_set=SZ_DAILY_INFO_PARTITIONS,
                reason_code=reason,
                blocked_component=None,
                summary=summary,
                next_action="等待本数据集日更。" if day else "等待下一轮交易日检查。",
            ),
        ),
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=SZ_DAILY_INFO_INTERVAL_SECONDS,
    required_resource_keys={"lake_root", "duckdb"},
    description="开市日 19:00 起登记含当天在内的深圳市场每日交易概况分区。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
)
def sz_daily_info_trade_day_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_sz_daily_info_partition_registration(
        context, datetime.now(CN_A_SENSOR_TIMEZONE)
    )
