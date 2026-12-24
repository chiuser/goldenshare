"""Schedule one step of the day's fund exchange evidence workflow."""

from datetime import datetime

import dagster as dg

from orchestrator.defs.asset_guards.fund_daily_trade import next_step
from orchestrator.defs.confirmed_business_facts import SHANGHAI
from orchestrator.defs.jobs.fund_daily_trade import (
    silver_etf_daily_coverage_job,
    silver_etf_daily_trade_evidence_job,
    silver_etf_daily_trade_register_job,
)
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
)
from orchestrator.defs.run_contracts.fund_daily_trade import (
    SENSOR,
    build_fund_trade_run_config,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_repair_attempt_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)


@dg.sensor(
    name=SENSOR,
    jobs=[
        silver_etf_daily_trade_evidence_job, silver_etf_daily_trade_register_job,
        silver_etf_daily_coverage_job,
    ],
    minimum_interval_seconds=600,
    default_status=dg.DefaultSensorStatus.STOPPED,
    description="每日 19:00 起对当日共同缺码取证、首次登记和复查，失败后最多续跑两次。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.AUTOMATION_CONDITION,
    ),
)
def silver_etf_daily_trade_evidence_job_sensor(context: dg.SensorEvaluationContext):
    now = datetime.now(SHANGHAI)
    day = now.date().isoformat()
    step = next_step(context.instance, now)
    if isinstance(step, str):
        context.update_cursor(build_sensor_cursor(
            evaluated_at=now, decision=SensorCursorDecision.SKIP, target_date=day,
            details={"summary": step, "next_action": "按当日窗口和运行状态继续评估。"},
        ))
        return dg.SkipReason(step)
    context.update_cursor(build_sensor_cursor(
        evaluated_at=now, decision=SensorCursorDecision.REQUEST_RUNS, target_date=day,
        selected_count=1, details={
            "summary": f"提交 {step.job} 第 {step.attempt} 次运行。",
            "next_action": "等待本步完成后再判断后续步骤。",
        },
    ))
    return build_run_request(
        job_name=step.job, partition_key=day,
        run_config=build_fund_trade_run_config(step.job, step.version, step.attempt),
        run_key=build_repair_attempt_run_key(
            subject=step.job, repair_scope_id=f"{day}:{step.version}", attempt=step.attempt,
        ),
    )
