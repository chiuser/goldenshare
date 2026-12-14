"""Scheduled stock adjustment factor revisions after the 2026-12-14 handoff."""

from datetime import date
from pathlib import Path

import dagster as dg

from orchestrator.defs.adj_factor_revision import INTERVALS, revision_targets
from orchestrator.defs.adj_factor_revision_planning import SCHEDULE_START
from orchestrator.defs.bootstrap.adj_factor_history_refresh import SHANGHAI, _connect
from orchestrator.defs.jobs.adj_factor_revision import raw_adj_factor_revision_audit_job
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key


def build_revision_schedule(
    cron_schedule: str, *, lake: Path = Path(DEFAULT_LAKE_ROOT), start_date: date | None = None,
):
    @dg.schedule(
        job=raw_adj_factor_revision_audit_job,
        cron_schedule=cron_schedule,
        execution_timezone=SHANGHAI.key,
        default_status=dg.DefaultScheduleStatus.STOPPED,
    )
    def raw_adj_factor_revision_audit_schedule(context: dg.ScheduleEvaluationContext):
        planned = context.scheduled_execution_time.astimezone(SHANGHAI).date()
        if start_date and planned < start_date:
            return dg.SkipReason(f"{planned} 尚未开始定时复查")
        with _connect(lake) as connection:
            if not revision_targets(connection, lake, planned):
                return dg.SkipReason(f"{planned} 上交所休市")
        config = {"planned_date": planned.isoformat(), "intervals": list(INTERVALS)}
        return dg.RunRequest(
            run_key=build_asset_update_run_key(
                subject=raw_adj_factor_revision_audit_job.name, unit_id=planned.isoformat(),
            ),
            run_config={"ops": {"raw_adj_factor_revision_audit_op": {"config": config}}},
        )

    return raw_adj_factor_revision_audit_schedule


raw_adj_factor_revision_audit_schedule = build_revision_schedule(
    f"{SCHEDULE_START.minute} {SCHEDULE_START.hour} * * *", start_date=SCHEDULE_START.date(),
)
