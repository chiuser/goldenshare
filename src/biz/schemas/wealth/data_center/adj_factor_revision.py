"""Public part of the daily stock adjustment revision, LLD §23.3 and §23.6."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StrictBool, ValidationError

Count = Annotated[int, Field(strict=True, ge=0)]
Step = Literal["calendar", "prepare", "checks", "publish", "recheck", "review", "verify_progress", "interrupted", "not_run"]
Layer = Literal["not_started", "prepared", "replaced", "verified", "changed", "unchanged"]
FileStatus = Literal["not_requested", "incomplete", "blocked", "verified", "unchanged"]
SourceStatus = Literal["not_requested", "unverified", "same", "different", "missing"]


class Counts(BaseModel):
    different: Count | None
    corrected: Count | None
    review: Count | None
    repair_failed: Count | None
    recheck_pending: Count | None


class Attempt(BaseModel):
    processing_date: date
    planned_date: date | None
    status: Literal[
        "QUEUED", "NOT_STARTED", "MANAGED", "STARTING", "STARTED",
        "SUSPENDED", "SUCCESS", "FAILURE", "CANCELING", "CANCELED",
    ]
    failed_step: Step | None
    at: AwareDatetime


class FileResult(BaseModel):
    raw: Layer
    silver: Layer
    file_status: FileStatus
    latest_status: SourceStatus
    failed_step: Step | None


class Event(FileResult):
    processing_date: date
    planned_dates: list[date]
    processed_at: AwareDatetime
    confirmed: StrictBool
    manual: StrictBool


class CheckedDay(Counts, FileResult):
    trade_date: date
    planned_dates: list[date]
    processing_dates: list[date]
    last_processed_at: AwareDatetime
    history: list[Event]
    retained: Count
    reason: Step | Literal["unmerged"] | None


class UnverifiedDay(Counts):
    trade_date: date | None
    planned_dates: list[date]
    failed_step: Literal["calendar", "interrupted", "not_run", "verify_progress"]
    reason: Literal["calendar", "interrupted", "not_run", "unavailable"]


class PendingDay(BaseModel):
    trade_date: date | None
    planned_dates: list[date]
    first_seen: AwareDatetime
    last_processed_at: AwareDatetime
    count: Count | None
    reasons: list[Step | Literal[
        "value", "source_missing", "missing_raw", "missing_silver", "missing_both",
        "unknown_identity", "lifecycle_conflict", "catch_up_scope_or_quota_unconfirmed",
    ]]
    next_steps: list[Step | Literal["deferred"]]
    review: Count | None = None
    repair_failed: Count | None = None
    recheck_pending: Count | None = None
    retained: Count | None = None


class AdjFactorRevision(BaseModel):
    version: Literal[1]
    business_date: date
    observed_at: AwareDatetime
    status: Literal["not_enabled", "not_due", "not_run", "running", "complete", "incomplete", "unavailable"]
    last_attempt: Attempt | None
    current: list[CheckedDay | UnverifiedDay]
    pending: list[PendingDay]
    totals: Counts


def public_revision(value: object, day: date) -> dict:
    # Each nested model drops non-public fields, including attempt IDs.
    try:
        section = AdjFactorRevision.model_validate(value)
    except ValidationError:
        return {"status": "unavailable"}
    if section.business_date != day:
        return {"status": "unavailable"}
    return section.model_dump(mode="json", exclude_unset=True)
