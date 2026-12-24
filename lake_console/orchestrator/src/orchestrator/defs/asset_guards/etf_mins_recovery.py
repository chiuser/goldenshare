"""Decide whether the first missing ETF minute partition can be requested."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG, SENSOR_NAME_TAG

from orchestrator.defs import paths
from orchestrator.defs.run_contracts.etf_mins import ETF_MINS_ASSET_FREQS
from orchestrator.defs.run_contracts.run_keys import (
    build_asset_update_run_key,
    build_repair_attempt_run_key,
)

_COOLDOWNS = (600, 1800)
_MAX_ATTEMPTS = len(_COOLDOWNS) + 1


@dataclass(frozen=True, slots=True)
class EtfMinsAttempt:
    attempt: int | None
    reason_code: str
    message: str = ""


def _failed_before_start(instance: dg.DagsterInstance, run_id: str) -> bool:
    # Planned assets and checks exist even when Dagster cannot import the job.
    if instance.get_records_for_run(
        run_id,
        of_type={
            dg.DagsterEventType.RUN_START,
            dg.DagsterEventType.STEP_START,
            dg.DagsterEventType.ASSET_MATERIALIZATION,
            dg.DagsterEventType.ASSET_CHECK_EVALUATION,
        },
        limit=1,
    ).records:
        return False
    # dagster/_grpc/impl.py emits this between worker start and exit.
    events = instance.get_records_for_run(
        run_id, of_type=dg.DagsterEventType.ENGINE_EVENT, ascending=False, limit=3
    )
    for record in events.records:
        event = record.event_log_entry.dagster_event
        if (
            event is not None
            and event.message == "Could not load job definition."
            and event.event_specific_data.error is not None
        ):
            return True
    return False


def select_etf_mins_attempt(
    *,
    instance: dg.DagsterInstance,
    lake_root: Path,
    layer: Literal["raw", "silver"],
    trade_date: str,
    now: datetime,
) -> EtfMinsAttempt:
    """Check just one selected partition, before doing any source work."""
    target = paths.raw_etf_mins_path if layer == "raw" else paths.silver_etf_mins_path
    if any(
        target(lake_root, freq, trade_date).exists() for freq in ETF_MINS_ASSET_FREQS
    ):
        return EtfMinsAttempt(
            None,
            "etf_mins_partial_files",
            "ETF 分钟线已有文件，请先核对五个频率的交付。",
        )

    subject = f"{layer}_etf_mins_update"
    job_name = subject + "_job"
    history = instance.get_run_records(
        filters=dg.RunsFilter(job_name=job_name, tags={PARTITION_NAME_TAG: trade_date}),
        limit=_MAX_ATTEMPTS + 1,
    )
    count = len(history)
    if not count:
        return EtfMinsAttempt(1, "request_run")
    if count > _MAX_ATTEMPTS:
        return EtfMinsAttempt(
            None,
            "etf_mins_history_conflict",
            "ETF 分钟线当日运行记录超出自动申请范围，请核对。",
        )
    for attempt, record in enumerate(reversed(history), 1):
        run = record.dagster_run
        if not run.is_finished:
            return EtfMinsAttempt(
                None, "etf_mins_run_active", "ETF 分钟线当日作业尚未结束。"
            )
        expected = (
            build_asset_update_run_key(subject=subject, unit_id=trade_date)
            if attempt == 1
            else build_repair_attempt_run_key(
                subject=subject, repair_scope_id=trade_date, attempt=attempt
            )
        )
        if (
            run.status != dg.DagsterRunStatus.FAILURE
            or record.end_time is None
            or run.job_name != job_name
            or run.parent_run_id
            or run.root_run_id
            or run.tags.get(PARTITION_NAME_TAG) != trade_date
            or run.tags.get(SENSOR_NAME_TAG) != job_name + "_sensor"
            or run.tags.get(RUN_KEY_TAG) != expected
        ):
            return EtfMinsAttempt(
                None,
                "etf_mins_history_conflict",
                "ETF 分钟线当日运行不符合自动恢复条件，请核对。",
            )
        if any(
            paths.etf_mins_staging_path(
                Path(paths.DEFAULT_LAKE_STAGING_ROOT),
                run.run_id,
                layer,
                freq,
                trade_date,
            ).exists()
            for freq in ETF_MINS_ASSET_FREQS
        ):
            return EtfMinsAttempt(
                None,
                "etf_mins_candidate_exists",
                "ETF 分钟线原作业已有候选文件，请先核对。",
            )
    if count == _MAX_ATTEMPTS:
        return EtfMinsAttempt(
            None, "etf_mins_attempts_exhausted", "ETF 分钟线已尝试三次，请人工核对。"
        )
    latest = history[0]
    if not _failed_before_start(instance, latest.dagster_run.run_id):
        return EtfMinsAttempt(
            None,
            "etf_mins_failure_requires_review",
            "无法确认仅在加载作业定义时失败，请人工核对。",
        )
    if now.timestamp() - latest.end_time < _COOLDOWNS[count - 1]:
        return EtfMinsAttempt(
            None,
            "etf_mins_retry_cooldown",
            "ETF 分钟线作业定义加载失败，等待下次重试时间。",
        )
    return EtfMinsAttempt(count + 1, "retry_load_failure")
