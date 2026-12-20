"""Select asset alerts from a validated single-day audit report."""

from datetime import date, datetime
from typing import Literal

from orchestrator.defs.daily_data_audit.board_summary import mapping_resolved
from orchestrator.defs.daily_data_audit.registry import targets_for_day

AuditAlertKind = Literal["overdue", "gap", "manual_review"]


def select_daily_audit_alerts(report: dict, calendar: dict[date, bool]) -> dict[str, AuditAlertKind]:
    day = date.fromisoformat(report["business_date"])
    if calendar.get(day) is not True:
        return {}

    targets = {target.asset_key: target for target in targets_for_day(day, calendar)}
    alerts: dict[str, AuditAlertKind] = {}
    for row in report["rows"]:
        key = row["scope"]["asset_key"]
        target = targets.get(key)
        if target is None:
            continue

        update = row["update"]
        deadline = update["deadline_at"]
        if (
            target.requires_update is True
            and update["status"] == "overdue"
            and deadline is not None
            and datetime.fromisoformat(row["observed_at"]) >= datetime.fromisoformat(deadline)
        ):
            alerts[key] = "overdue"
            continue
        if target.excluded_reason or mapping_resolved(row):
            continue

        completeness = row["completeness"]
        if completeness["status"] == "gap":
            alerts[key] = "gap"
        elif completeness["status"] == "pending" and (
            completeness["reason"]["code"] == "manual_review"
            or any(
                component["status"] == "pending" and component["reason"]["code"] == "manual_review"
                for component in completeness["components"]
            )
        ):
            alerts[key] = "manual_review"

    return alerts
