"""Validate the originating automatic run before resuming board downloads."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG, SENSOR_NAME_TAG

from orchestrator.defs.paths import raw_ths_member_path, silver_ths_member_path
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.run_contracts.run_keys import (
    build_asset_update_run_key,
    build_repair_attempt_run_key,
)
from orchestrator.tushare_download.contracts.ths_member import THS_MEMBER_CONTRACT

JOB = "raw_ths_member_update_job"
SUBJECT = JOB.removesuffix("_update_job")
COOLDOWNS = (600, 1800)
ATTEMPTS = len(COOLDOWNS) + 1
WINDOW = 10
_ACTIVE = [
    s
    for s in dg.DagsterRunStatus
    if s
    not in (
        dg.DagsterRunStatus.SUCCESS,
        dg.DagsterRunStatus.FAILURE,
        dg.DagsterRunStatus.CANCELED,
    )
]


def active(instance):
    return bool(
        instance.get_run_records(
            filters=dg.RunsFilter(job_name=JOB, statuses=_ACTIVE), limit=1
        )
    )


def recent_history(instance, days):
    limit = WINDOW * ATTEMPTS
    records = instance.get_run_records(
        filters=dg.RunsFilter(job_name=JOB, tags={PARTITION_NAME_TAG: days}),
        limit=limit + 1,
    )
    if len(records) > limit:
        return None
    history = {day: [] for day in days}
    for record in records:
        history[record.dagster_run.tags[PARTITION_NAME_TAG]].append(record)
    return history


def attempt_key(day, attempt):
    if attempt == 1:
        return build_asset_update_run_key(subject=SUBJECT, unit_id=day)
    return build_repair_attempt_run_key(
        subject=SUBJECT, repair_scope_id=day, attempt=attempt
    )


def automatic(run, day, attempt):
    return (
        run.job_name == JOB
        and run.tags.get(PARTITION_NAME_TAG) == day
        and run.tags.get(SENSOR_NAME_TAG) == JOB + "_sensor"
        and run.tags.get(RUN_KEY_TAG) == attempt_key(day, attempt)
        and not run.parent_run_id
        and not run.root_run_id
    )


def recoverable(instance, day, records, now):
    """Newest first. Require a contiguous same-day automatic failure history."""
    count = len(records)
    if not 1 <= count < ATTEMPTS:
        return False
    last = records[0]
    if not last.end_time or now - last.end_time < COOLDOWNS[count - 1]:
        return False
    previous = None
    for attempt, record in enumerate(reversed(records), 1):
        run = record.dagster_run
        cfg = (
            run.run_config.get("ops", {}).get(contract.RAW_ASSET, {}).get("config", {})
        )
        if (
            run.status != dg.DagsterRunStatus.FAILURE
            or not automatic(run, day, attempt)
            or cfg.get("resume_run_id") != previous
        ):
            return False
        previous = run.run_id
    failures = instance.get_records_for_run(
        last.dagster_run.run_id, of_type=dg.DagsterEventType.STEP_FAILURE, limit=2
    )
    if failures.has_more or len(failures.records) != 1:
        return False
    event = failures.records[0].event_log_entry.dagster_event
    if not event or event.step_key != contract.RAW_ASSET:
        return False
    failure = event.step_failure_data.user_failure_data
    if not failure:
        return False
    facts = {key: value.value for key, value in failure.metadata.items()}
    return (
        facts.get("retryable_download") is True
        and facts.get("source_contract") == THS_MEMBER_CONTRACT.version
        and facts.get("trade_date") == day
        and facts.get("attempt") == count
        and facts.get("operation") == records[-1].dagster_run.run_id
    )


def undelivered(instance, root, day, failed_run_id):
    # Dagster plans both checks before it starts Raw, even if no file is written.
    if (
        raw_ths_member_path(root, day).exists()
        or silver_ths_member_path(root, day).exists()
    ):
        return False
    checks = [
        dg.AssetCheckKey(dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK),
        dg.AssetCheckKey(dg.AssetKey(contract.SILVER_ASSET), contract.SILVER_CHECK),
    ]
    planned = instance.event_log_storage.get_asset_check_partition_info(
        checks, partition_keys=[day]
    )
    if any(
        item.latest_execution_status.value != "PLANNED"
        or item.latest_planned_run_id != failed_run_id
        or item.latest_target_materialization_storage_id is not None
        for item in planned
    ):
        return False
    return not any(
        instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=key.asset_key, asset_partitions=[day]),
            limit=1,
        ).records
        for key in checks
    )


def resume_operation(context, day, previous, now):
    records = context.instance.get_run_records(
        filters=dg.RunsFilter(job_name=JOB, tags={PARTITION_NAME_TAG: day}),
        limit=ATTEMPTS + 1,
    )
    if (
        len(records) < 2
        or records[0].dagster_run.run_id != context.run_id
        or records[1].dagster_run.run_id != previous
        or not automatic(context.run, day, len(records))
        or not recoverable(context.instance, day, records[1:], now)
    ):
        raise ValueError(f"{day} 同花顺板块成分前序运行或自动恢复依据不符")
    return records[-1].dagster_run.run_id, len(records)
