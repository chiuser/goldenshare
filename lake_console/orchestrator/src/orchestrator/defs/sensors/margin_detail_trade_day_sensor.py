"""Register margin_detail's own prior trading-day partitions."""

from datetime import datetime

import dagster as dg

from orchestrator.defs.asset_guards.bounded_continuity import (
    DEFAULT_CONTINUITY_WINDOW_LIMIT,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_DAILY_START,
    MARGIN_DETAIL_INTERVAL_SECONDS,
    MARGIN_DETAIL_PARTITIONS,
    MARGIN_DETAIL_PROBE_START,
)
from orchestrator.defs.partitions import cn_a_margin_detail_trade_days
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


def load_margin_detail_window(context, now):
    registered = {
        day for day in context.instance.get_dynamic_partitions(MARGIN_DETAIL_PARTITIONS)
        if day >= MARGIN_DETAIL_DAILY_START
    }
    path = silver_trade_calendar_path(context.resources.lake_root.root())
    if not path.is_file():
        return (), registered
    with context.resources.duckdb.connect() as connection:
        previous = connection.execute(
            """
            SELECT CAST(pretrade_date AS VARCHAR)
            FROM read_parquet(?)
            WHERE exchange = 'SSE' AND is_open = true AND trade_date = ?
            """,
            [str(path), now.date()],
        ).fetchone()
        if not previous or not previous[0] or previous[0] < MARGIN_DETAIL_DAILY_START:
            return (), registered
        through = previous[0]
        if not registered:
            return (through,), registered
        rows = connection.execute(
            """
            SELECT CAST(trade_date AS VARCHAR)
            FROM read_parquet(?)
            WHERE exchange = 'SSE' AND is_open = true AND trade_date BETWEEN ? AND ?
            ORDER BY trade_date DESC LIMIT ?
            """,
            [str(path), MARGIN_DETAIL_DAILY_START, through, DEFAULT_CONTINUITY_WINDOW_LIMIT],
        ).fetchall()
    return tuple(row[0] for row in reversed(rows)), registered


def evaluate_margin_detail_partition_registration(context, now):
    def result(reason, summary, day=None, *, register=False):
        return dg.SensorResult(
            dynamic_partitions_requests=(
                [cn_a_margin_detail_trade_days.build_add_request([day])]
                if register
                else []
            ),
            skip_reason=None if register else dg.SkipReason(summary),
            cursor=build_sensor_cursor(
                evaluated_at=now,
                decision="register_partitions" if register else "skip",
                target_date=day,
                selected_count=int(register),
                blocked_count=0,
                sample_keys=[day] if register else [],
                details=build_cursor_details(
                    sensor_name="margin_detail_trade_day_sensor",
                    job_name=None,
                    asset_family="margin_detail",
                    partition_set=MARGIN_DETAIL_PARTITIONS,
                    reason_code=reason,
                    blocked_component=None,
                    summary=summary,
                    next_action="等待融资融券交易明细更新。"
                    if register
                    else "等待下一轮交易日检查。",
                ),
            ),
        )

    if now.time() < MARGIN_DETAIL_PROBE_START:
        return result("before_start", "等待北京时间 08:30。")
    dates, registered = load_margin_detail_window(context, now)
    if not dates:
        return result("no_open_day", "今天没有可用的开市日历记录。")
    missing = next((day for day in dates if day not in registered), None)
    if missing is None:
        return result("already_registered", "融资融券交易明细分区已登记。", dates[-1])
    return result(
        "register_partition",
        f"登记融资融券交易明细 {missing}。",
        missing,
        register=True,
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=MARGIN_DETAIL_INTERVAL_SECONDS,
    required_resource_keys={"lake_root", "duckdb"},
    description="开市日 08:30 起登记融资融券交易明细分区。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
)
def margin_detail_trade_day_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_margin_detail_partition_registration(
        context, datetime.now(CN_A_SENSOR_TIMEZONE)
    )
