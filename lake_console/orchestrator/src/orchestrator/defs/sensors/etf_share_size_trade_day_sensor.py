"""Register the earliest missing ETF share-size trading days."""

from datetime import datetime, timedelta

import dagster as dg

from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_HISTORY_END,
    ETF_SHARE_SIZE_PARTITIONS,
)
from orchestrator.defs.partitions import cn_a_etf_share_size_trade_days
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
from orchestrator.defs.run_contracts.cursors import build_sensor_cursor
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import (
    MAX_PARTITION_KEYS_PER_TICK,
    SAME_DAY_PARTITION_REGISTER_START,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE


def evaluate_etf_share_size_partition_registration(
    context: dg.SensorEvaluationContext, now: datetime
) -> dg.SensorResult:
    calendar = silver_trade_calendar_path(context.resources.lake_root.root())
    upper = now.date()
    if now.time() < SAME_DAY_PARTITION_REGISTER_START:
        upper -= timedelta(days=1)

    days = []
    if calendar.is_file():
        registered = context.instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS)
        with context.resources.duckdb.connect() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT CAST(calendar.trade_date AS DATE) AS day
                FROM read_parquet(?, hive_partitioning=false) AS calendar
                WHERE calendar.exchange = 'SSE' AND calendar.is_open
                  AND calendar.trade_date > CAST(? AS DATE) AND calendar.trade_date <= ?
                  AND NOT EXISTS (
                      SELECT 1 FROM unnest(?::DATE[]) AS registered(day)
                      WHERE registered.day = calendar.trade_date
                  )
                ORDER BY day
                LIMIT ?
                """,
                [
                    str(calendar),
                    ETF_SHARE_SIZE_HISTORY_END,
                    upper,
                    registered,
                    MAX_PARTITION_KEYS_PER_TICK,
                ],
            ).fetchall()
        days = [day.isoformat() for (day,) in rows]
        reason = "register_partitions" if days else "already_registered"
        summary = (
            f"登记 ETF 份额规模分区 {'、'.join(days)}。"
            if days
            else "可登记的 ETF 份额规模交易日已登记。"
        )
        action = "等待本数据集日更。" if days else "等待下一轮交易日检查。"
    else:
        reason = "calendar_missing"
        summary = "ETF 份额规模登记缺少正式 SSE 交易日历。"
        action = "检查正式交易日历文件。"

    return dg.SensorResult(
        dynamic_partitions_requests=[
            cn_a_etf_share_size_trade_days.build_add_request(days)
        ]
        if days
        else [],
        skip_reason=None if days else dg.SkipReason(summary),
        cursor=build_sensor_cursor(
            evaluated_at=now,
            decision="register_partitions" if days else "skip",
            target_date=days[0] if days else None,
            selected_count=len(days),
            sample_keys=days,
            details=build_cursor_details(
                sensor_name="etf_share_size_trade_day_sensor",
                job_name=None,
                asset_family="etf_share_size",
                partition_set=ETF_SHARE_SIZE_PARTITIONS,
                reason_code=reason,
                blocked_component="silver_trade_calendar"
                if reason == "calendar_missing"
                else None,
                summary=summary,
                next_action=action,
                frontier={"eligible_through_date": upper.isoformat()},
            ),
        ),
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=600,
    required_resource_keys={"lake_root", "duckdb"},
    description="北京时间 16:00 起可登记当日 ETF 份额规模分区，每次登记最早两个缺口。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
)
def etf_share_size_trade_day_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_etf_share_size_partition_registration(
        context, datetime.now(CN_A_SENSOR_TIMEZONE)
    )
