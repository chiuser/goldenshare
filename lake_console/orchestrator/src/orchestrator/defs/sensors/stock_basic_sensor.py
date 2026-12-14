"""Refresh current stock facts by date and stage, independently of the price job."""

from datetime import datetime

import dagster as dg

from orchestrator.defs.asset_guards.stk_limit_recovery import (
    MISSING_CODES,
    latest_price_run,
    pending_reason,
    source_failure,
    stock_snapshot_runs,
)
from orchestrator.defs.partitions import (
    cn_a_stock_current_trade_days,
    cn_a_stock_trade_days,
)
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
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
from orchestrator.defs.run_contracts.stock_basic import (
    AFTERNOON,
    CLOSE_REFRESH,
    MORNING,
    RAW,
    RECHECK,
    RECHECK_END,
    RECHECK_START,
    START,
    build_stock_basic_run_config,
)
from orchestrator.defs.sensors.readiness import (
    CN_A_SENSOR_TIMEZONE,
    stock_snapshot_complete,
    stock_snapshot_statuses,
)

_JOBS = ("raw_stock_basic_update_job", "silver_stock_basic_update_job")
_ACTIVE = [
    dg.DagsterRunStatus[name]
    for name in (
        "NOT_STARTED",
        "QUEUED",
        "STARTING",
        "STARTED",
        "CANCELING",
    )
]


def _evaluate(context, *, silver):
    now = datetime.now(CN_A_SENSOR_TIMEZONE)
    day = now.date().isoformat()
    instance = context.instance
    job = _JOBS[1 if silver else 0]
    stage = AFTERNOON if now.time() >= CLOSE_REFRESH else MORNING
    partitions = (
        cn_a_stock_trade_days if stage == AFTERNOON else cn_a_stock_current_trade_days
    )
    evidence = {"target_trade_date": day}

    def result(code, reason, request=None):
        cursor = build_sensor_cursor(
            evaluated_at=now,
            decision=SensorCursorDecision.REQUEST_RUNS
            if request
            else SensorCursorDecision.SKIP,
            target_date=day,
            selected_count=int(request is not None),
            blocked_count=int(code not in ("request_run", "all_ready")),
            sample_keys=(day,),
            details=build_cursor_details(
                sensor_name=job + "_sensor",
                job_name=job,
                asset_family="stock_basic",
                partition_set=partitions.name,
                reason_code=code,
                blocked_component="none"
                if code in ("request_run", "all_ready")
                else code,
                summary=reason,
                next_action="核对本次运行和绑定检查。" if request else reason,
                evidence={**evidence, "stage": stage},
            ),
        )
        if request:
            return dg.SensorResult(run_requests=[request], cursor=cursor)
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    if now.time() < START:
        return result("before_window", "等待开市日 08:30。")
    if day not in instance.get_dynamic_partitions(partitions.name):
        return result("no_registered_trade_day", "当天未登记对应时段的股票交易日分区。")

    stages = (AFTERNOON,) if stage == AFTERNOON else (MORNING, RECHECK)
    statuses = stock_snapshot_statuses(instance, day, stages, raw_only=not silver)
    raw = statuses[0]
    if raw.freshness_passed:
        stage = raw.snapshot_stage
        evidence["raw_sha256"] = raw.snapshot_source
        if not raw.ready:
            return result("raw_checks", "原始股票基础信息检查未通过或尚未完成。")
        if stage == MORNING and RECHECK_START <= now.time() < RECHECK_END:
            previous = latest_price_run(instance, day)
            if pending_reason(instance, previous, day) == MISSING_CODES:
                stage = RECHECK
                evidence["price_run"] = previous.dagster_run.run_id
        if raw.snapshot_stage == stage and stock_snapshot_complete(statuses):
            return result("all_ready", "本时段股票快照已更新并通过检查。")
    if silver:
        if not raw.ready or raw.snapshot_stage != stage:
            return result("raw_pending", "等待本时段原始股票基础信息及检查。")
        if any(
            s.snapshot_stage == stage and s.freshness_passed and not s.checks_passed
            for s in statuses[1:]
        ):
            return result("silver_checks", "股票基础信息或股票生命周期检查尚未通过。")

    for writer in _JOBS:
        if instance.get_runs(
            filters=dg.RunsFilter(job_name=writer, statuses=_ACTIVE), limit=1
        ):
            return result("active_run", "已有股票快照作业尚未结束。")

    attempts = 1 if stage == RECHECK else 3
    keys = [
        build_repair_attempt_run_key(
            subject=job.removesuffix("_job"),
            repair_scope_id=f"{day}:{stage}",
            attempt=n,
        )
        for n in range(1, attempts + 1)
    ]
    runs = stock_snapshot_runs(instance, job, keys)
    if runs:
        evidence["previous_run"] = runs[0].run_id
        if len(runs) == attempts:
            return result("attempts_exhausted", "本时段提交次数已用完，请核对运行。")
        if (
            silver
            or source_failure(instance, runs[0], RAW).get("reason_code")
            != "stock_basic_source_pending"
        ):
            return result(
                "review_required", "已有作业，未确认是发布前可重试的源端故障，请核对。"
            )
    evidence["attempt"] = len(runs) + 1
    request = build_run_request(
        run_key=build_repair_attempt_run_key(
            subject=job.removesuffix("_job"),
            repair_scope_id=f"{day}:{stage}",
            attempt=len(runs) + 1,
        ),
        run_config=build_stock_basic_run_config(
            day,
            stage,
            raw_sha256=raw.snapshot_source if silver else None,
        ),
    )
    return result("request_run", "提交本时段股票快照更新。", request)


@dg.sensor(
    job_name="raw_stock_basic_update_job",
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=300,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.BASIC_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="开市日早盘和盘后更新原始股票基础信息，价格缺项时复查一次。",
)
def raw_stock_basic_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return _evaluate(context, silver=False)


@dg.sensor(
    job_name="silver_stock_basic_update_job",
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=300,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.BASIC_DATA,
        target_layer=SensorTargetLayer.SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="按已通过检查的当次原始文件更新股票基础信息和股票生命周期。",
)
def silver_stock_basic_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return _evaluate(context, silver=True)
