"""Prefer today's boards, then recover bounded automatic download failures."""

import dagster as dg

from orchestrator.defs.asset_guards import ths_member_recovery as recovery
from orchestrator.defs.asset_guards.ths_snapshot import index_ready
from orchestrator.defs.io.ths_index import now
from orchestrator.defs.jobs.ths_member import raw_ths_member_update_job
from orchestrator.defs.partitions import cn_a_ths_member_trade_days
from orchestrator.defs.paths import (
    raw_ths_member_path,
    silver_ths_member_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.run_contracts.configs import build_ths_member_resume_config
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_repair_attempt_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.ths_index_sensor import evaluate_snapshot


def evaluate_ths_member(context, at, *, register=False):
    if not register and recovery.active(context.instance):
        return dg.SensorResult(skip_reason="同花顺板块成分正在运行")
    today = evaluate_snapshot(
        context,
        at,
        register=register,
        contract=contract,
        label="同花顺板块成分",
        partitions=cn_a_ths_member_trade_days,
        job=raw_ths_member_update_job,
        raw_path=raw_ths_member_path,
        silver_path=silver_ths_member_path,
        upstream_ready=index_ready,
    )

    if (
        register
        or today.run_requests
        or contract.FIRST_DAY is None
        or at.date() < contract.FIRST_DAY
    ):
        return today

    instance = context.instance
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    root = lake.root()
    with context.resources.duckdb.connect() as db:
        days = [
            r[0]
            for r in db.execute(
                """
            SELECT DISTINCT trade_date::VARCHAR AS day FROM read_parquet(?)
            WHERE exchange='SSE' AND is_open AND trade_date BETWEEN ? AND ?
            ORDER BY day DESC LIMIT ?
        """,
                [
                    str(silver_trade_calendar_path(root)),
                    contract.FIRST_DAY,
                    at.date(),
                    recovery.WINDOW,
                ],
            ).fetchall()
        ]
    if not days:
        return today
    history = recovery.recent_history(instance, days)
    if history is None:
        return dg.SensorResult(skip_reason="同花顺板块成分运行历史超过自动恢复范围")
    for day, runs in history.items():
        if not runs or (
            day == at.date().isoformat() and at.time() < contract.RELEASE_TIME
        ):
            continue
        if not recovery.recoverable(instance, day, runs, at.timestamp()):
            continue
        if not instance.has_dynamic_partition(cn_a_ths_member_trade_days.name, day):
            continue
        if not recovery.undelivered(
            instance, root, day, runs[0].dagster_run.run_id
        ) or not index_ready(instance, root, day):
            continue
        attempt = len(runs) + 1
        return dg.SensorResult(
            run_requests=[
                build_run_request(
                    run_key=build_repair_attempt_run_key(
                        subject=recovery.SUBJECT, repair_scope_id=day, attempt=attempt
                    ),
                    partition_key=day,
                    run_config=build_ths_member_resume_config(
                        runs[0].dagster_run.run_id
                    ),
                )
            ],
            cursor=build_sensor_cursor(
                evaluated_at=at,
                decision=SensorCursorDecision.REQUEST_RUNS,
                target_date=day,
                selected_count=1,
                details={
                    "summary": f"同花顺板块成分第 {attempt} 次采集",
                    "next_action": "等待两层交付",
                },
            ),
        )
    return today


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
    description="仅登记同花顺板块成分当天的上交所开市日分区。",
)
def ths_member_trade_day_partition_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_member(context, now(), register=True)


@dg.sensor(
    job=raw_ths_member_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="同日列表通过检查后采集 A 股板块成分，优先当天，再恢复近期临时下载失败。",
)
def raw_ths_member_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_member(context, now())
