"""Only typed failures from the selected source step can trigger a retry."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG, SENSOR_NAME_TAG

from orchestrator.defs.checks.daily_audit_coverage import stat_version, version_string
from orchestrator.defs.run_contracts.run_keys import build_repair_attempt_run_key
from orchestrator.defs.run_contracts.stk_limit import RAW_ASSET, UPDATE_INTERVAL
from orchestrator.defs.run_contracts.stock_basic import (
    AFTERNOON,
    CLOSE_REFRESH,
    MORNING,
    RECHECK,
    RECHECK_END,
)
from orchestrator.defs.sensors.readiness import (
    stock_snapshot_complete,
    stock_snapshot_statuses,
)

NO_STOCKS = "stk_limit_no_stocks"
MISSING_CODES = "stk_limit_missing_codes"
PRICE_JOB = "raw_stk_limit_update_job"


def source_failure(instance, run, asset):
    if run.status != dg.DagsterRunStatus.FAILURE:
        return {}
    events = instance.get_records_for_run(
        run.run_id,
        of_type=dg.DagsterEventType.STEP_FAILURE,
        limit=2,
    )
    if len(events.records) != 1 or events.has_more:
        return {}
    event = events.records[0].event_log_entry.dagster_event
    if event.step_key != asset:
        return {}
    failure = event.step_failure_data.user_failure_data
    if failure is None:
        return {}
    return {key: value.value for key, value in failure.metadata.items()}


def latest_price_run(instance, day):
    records = instance.get_run_records(
        filters=dg.RunsFilter(job_name=PRICE_JOB, tags={PARTITION_NAME_TAG: day}),
        limit=1,
    )
    return records[0] if records else None


def pending_reason(instance, record, day):
    if (
        not record
        or record.dagster_run.tags.get(SENSOR_NAME_TAG) != PRICE_JOB + "_sensor"
    ):
        return None
    detail = source_failure(instance, record.dagster_run, RAW_ASSET)
    if detail.get("trade_date") == day and detail.get("reason_code") in (
        MISSING_CODES,
        NO_STOCKS,
    ):
        return detail["reason_code"]
    return None


def ready_for_price(instance, day, now, recheck, *, lifecycle_path=None):
    if now.time() >= CLOSE_REFRESH:
        stages = (AFTERNOON,)
    elif recheck:
        stages = (RECHECK,)
    else:
        stages = (MORNING, RECHECK)
    statuses = stock_snapshot_statuses(instance, day, stages)
    if not stock_snapshot_complete(statuses):
        return False
    if lifecycle_path is None:
        return True
    return statuses[-1].snapshot_version == version_string(stat_version(lifecycle_path))


def price_attempt(instance, day, now):
    """Return the attempt number and whether the updated stock list is required."""
    record = latest_price_run(instance, day)
    if not record:
        return 0, False
    if day != now.date().isoformat() or now.time() >= RECHECK_END:
        return dg.SkipReason(f"{day} 已有运行，早盘自动重试窗口已结束。")
    reason = pending_reason(instance, record, day)
    if not reason or record.end_time is None:
        return dg.SkipReason(
            f"{day} 已有作业记录，状态 {record.dagster_run.status.value}。"
        )
    if now.timestamp() < record.end_time + UPDATE_INTERVAL:
        return dg.SkipReason(
            f"{day} 价格未齐，下次请求距上次结束至少 {UPDATE_INTERVAL} 秒。"
        )
    keys = [
        build_repair_attempt_run_key(
            subject="raw_stk_limit", repair_scope_id=day, attempt=i
        )
        for i in range(1, 3600 // UPDATE_INTERVAL)
    ]
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=PRICE_JOB, tags={RUN_KEY_TAG: keys, PARTITION_NAME_TAG: day}
        ),
        limit=len(keys),
    )
    used = {run.tags[RUN_KEY_TAG] for run in runs}
    if len(used) == len(keys):
        return dg.SkipReason(f"{day} 价格自动重试次数已用完。")
    return next(
        i for i, key in enumerate(keys, 1) if key not in used
    ), reason == MISSING_CODES


def stock_snapshot_runs(instance, job, keys):
    return instance.get_runs(
        filters=dg.RunsFilter(job_name=job, tags={RUN_KEY_TAG: keys}),
        limit=len(keys),
    )
