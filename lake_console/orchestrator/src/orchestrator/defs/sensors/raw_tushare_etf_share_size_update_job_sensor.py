"""Submit the earliest eligible ETF share-size Raw update."""

from datetime import datetime, time, timedelta

import dagster as dg
from dagster._core.storage.dagster_run import NOT_FINISHED_STATUSES

from orchestrator.defs.asset_guards.bounded_continuity import (
    DEFAULT_CONTINUITY_WINDOW_LIMIT,
)
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_HISTORY_END,
    ETF_SHARE_SIZE_JOB,
    ETF_SHARE_SIZE_PARTITIONS,
)
from orchestrator.defs.io.etf_share_size_delivery import (
    etf_share_size_delivery_states,
    latest_etf_share_size_run,
)
from orchestrator.defs.jobs.etf_share_size_update import (
    raw_tushare_etf_share_size_update_job,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
from orchestrator.defs.run_contracts.cursors import build_sensor_cursor
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE

ETF_SHARE_SIZE_DAILY_START = time(8, 35)


def evaluate_etf_share_size_update(
    context: dg.SensorEvaluationContext, now: datetime
) -> dg.SensorResult:
    upper = now.date() - timedelta(
        days=1 if now.time() >= ETF_SHARE_SIZE_DAILY_START else 2
    )
    dates: tuple[str, ...] = ()

    def result(
        reason, summary, action, *, day=None, blocked_by=None, request=None, run=None
    ):
        return dg.SensorResult(
            run_requests=[request] if request else [],
            skip_reason=None if request else dg.SkipReason(summary),
            cursor=build_sensor_cursor(
                evaluated_at=now,
                decision="request_runs" if request else "skip",
                target_date=day,
                selected_count=int(request is not None),
                blocked_count=int(day is not None and blocked_by is not None),
                sample_keys=[day] if day else [],
                details=build_cursor_details(
                    sensor_name="raw_tushare_etf_share_size_update_job_sensor",
                    job_name=ETF_SHARE_SIZE_JOB,
                    asset_family="etf_share_size",
                    partition_set=ETF_SHARE_SIZE_PARTITIONS,
                    reason_code=reason,
                    blocked_component=blocked_by,
                    summary=summary,
                    next_action=action,
                    frontier={
                        "eligible_through_date": upper.isoformat(),
                        "date_count": len(dates),
                    },
                    evidence={"run_id": run.run_id, "run_status": run.status.value}
                    if run
                    else None,
                ),
            ),
        )

    lake_root = context.resources.lake_root.root()
    calendar = silver_trade_calendar_path(lake_root)
    if not calendar.is_file():
        return result(
            "calendar_missing",
            "ETF 份额规模日更缺少正式 SSE 交易日历。",
            "检查正式交易日历文件。",
            blocked_by="silver_trade_calendar",
        )

    with context.resources.duckdb.connect() as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT CAST(trade_date AS DATE) AS day
            FROM read_parquet(?, hive_partitioning=false)
            WHERE exchange = 'SSE' AND is_open
              AND trade_date > CAST(? AS DATE) AND trade_date <= ?
            ORDER BY day DESC
            LIMIT ?
            """,
            [
                str(calendar),
                ETF_SHARE_SIZE_HISTORY_END,
                upper,
                DEFAULT_CONTINUITY_WINDOW_LIMIT,
            ],
        ).fetchall()
    dates = tuple(day.isoformat() for (day,) in reversed(rows))
    if not dates:
        return result(
            "no_target", "没有到达日更时间的 ETF 份额规模交易日。", "等待下次评估。"
        )

    instance = context.instance
    registered = set(instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS))
    states = etf_share_size_delivery_states(instance, lake_root, dates)
    day = next(
        (key for key in dates if key not in registered or states[key] != "ready"), None
    )
    if day is None:
        return result(
            "ready",
            "窗口内 ETF 份额规模已齐备。",
            "等待下个到期交易日。",
            day=dates[-1],
        )
    if day not in registered:
        return result(
            "missing_partition",
            f"{day} 的 ETF 份额规模分区尚未登记。",
            "等待分区登记。",
            day=day,
            blocked_by=ETF_SHARE_SIZE_PARTITIONS,
        )

    active_run = latest_etf_share_size_run(
        instance, day, statuses=NOT_FINISHED_STATUSES
    )
    if active_run is not None:
        return result(
            "run_in_progress",
            f"{day} 的 ETF 份额规模作业仍在途。",
            "等待作业结束。",
            day=day,
            blocked_by=ETF_SHARE_SIZE_JOB,
            run=active_run,
        )

    latest = latest_etf_share_size_run(instance, day)
    if latest or states[day] == "conflict":
        return result(
            "delivery_requires_review",
            f"{day} 的 ETF 份额规模运行或交付证据待核。",
            "核对该日作业、正式文件和两项检查，必要时完整重执行该日作业。",
            day=day,
            blocked_by=ETF_SHARE_SIZE_ASSET,
            run=latest,
        )

    return result(
        "request_run",
        f"提交 {day} 的 ETF 份额规模单日作业。",
        "等待作业产出与检查结果。",
        day=day,
        request=build_run_request(
            run_key=build_asset_update_run_key(
                subject=ETF_SHARE_SIZE_ASSET, unit_id=day
            ),
            partition_key=day,
        ),
    )


@dg.sensor(
    job=raw_tushare_etf_share_size_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=300,
    required_resource_keys={"lake_root", "duckdb"},
    description="按次日 08:35 的试运行时间，在最近十个到期交易日中提交最早待更新的 ETF 份额规模作业。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_etf_share_size_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_etf_share_size_update(context, datetime.now(CN_A_SENSOR_TIMEZONE))
