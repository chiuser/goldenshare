"""Merge one version of the DC membership review into the daily audit."""

from datetime import date

import dagster as dg

from orchestrator.defs.daily_data_audit import dc_member_review as review
from orchestrator.defs.daily_data_audit.adj_factor_revision import READ_ERRORS
from orchestrator.defs.daily_data_audit.dc_index_review import REVIEW_VERSION_TAG
from orchestrator.defs.daily_data_audit.evidence import (
    BUSINESS_DATE_TAG,
    find_audit_changes,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key

# Set only after both adjacent trading days have versioned membership checks.
FIRST_DAY: date | None = date(2026, 12, 15)
JOB = review.silver_dc_member_review_job.name
TERMINAL = {"checked", "review", "incomplete"}


def enabled(day):
    return FIRST_DAY is not None and day >= FIRST_DAY


def _inputs_changed(instance, day, previous, observed_at, cutoff):
    d, p = day.isoformat(), previous.isoformat()
    partitions = {
        review.RAW: (d,), review.MEMBER: (d, p), review.INDEX: (d,),
        review.QUOTES: (d,), review.STREAK: (p,),
    }
    targets = tuple(t for t in targets_for_day(day, {}) if t.asset_key in partitions)
    rows = {
        key: {
            "observed_at": cutoff,
            "scope": {"partition_key": dates[0]},
            "update": {"expected_date": dates[0]},
        }
        for key, dates in partitions.items()
    }
    return find_audit_changes(
        instance, targets, rows, day, observed_at, partitions_by_asset=partitions
    )


def _latest(instance, day, version):
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=JOB,
            tags={BUSINESS_DATE_TAG: day, REVIEW_VERSION_TAG: version},
        ),
        limit=1,
    )
    return runs[0] if runs else None


def _output(instance, run_id, section):
    entries = instance.get_records_for_run(
        run_id, of_type=dg.DagsterEventType.STEP_OUTPUT, limit=1
    ).records
    if entries:
        event = entries[0].event_log_entry.dagster_event
        entry = event.step_output_data.metadata.get(review.META)
        result = entry.value if entry else None
        identity = ("business_date", "previous_trade_date", "review_version", "review_run_id")
        if (
            isinstance(result, dict) and result.get("status") in TERMINAL
            and all(result.get(key) == section[key] for key in identity)
            and result.get("counts") is not None
        ):
            return {**result, "observed_at": section["observed_at"]}
    return {**section, "status": "incomplete", "reason": "未取得与本次复查对应的结果"}


def _dispatch(section):
    day = section["business_date"]
    version = section["review_version"]
    return dg.RunRequest(
        job_name=JOB,
        run_key=build_asset_update_run_key(subject=JOB, unit_id=f"{day}:{version}"),
        tags={BUSINESS_DATE_TAG: day, REVIEW_VERSION_TAG: version},
        run_config=dg.RunConfig(ops={
            "review_dc_member": review.DcMemberReviewConfig(
                business_date=day,
                previous_trade_date=section["previous_trade_date"],
                review_version=version,
            )
        }),
    )


def _resolve(instance, day, calendar, now, *, prior=None):
    """Sensor passes prior and only decides what to request. Only the summary reads output."""
    previous = max((d for d in calendar if d < day and calendar[d]), default=None)
    section = {
        "business_date": day.isoformat(),
        "previous_trade_date": previous.isoformat() if previous else None,
        "observed_at": now.isoformat(),
        "status": "waiting",
    }
    if previous is None:
        return {**section, "reason": "交易日历缺少前一开市日"}
    if (
        prior and prior["status"] in TERMINAL
        and prior["previous_trade_date"] == previous.isoformat()
        and prior["rule_version"] == review.RULE_VERSION
        and not _inputs_changed(instance, day, previous, now, prior["observed_at"])
    ):
        run = _latest(instance, day.isoformat(), prior["review_version"])
        if run and run.is_finished and run.run_id == prior["review_run_id"]:
            return None
        version = prior["review_version"]
    else:
        try:
            version, _ = review.review_inputs(instance, day, previous, now)
        except ValueError as error:
            return {**section, "reason": str(error)}
        run = _latest(instance, day.isoformat(), version)
    section.update(review_version=version, rule_version=review.RULE_VERSION)
    if not run:
        if prior is not None and prior.get("status") not in TERMINAL:
            return _dispatch(section)
        return {**section, "reason": "等待派发东方财富板块成分复查"}
    section["review_run_id"] = run.run_id
    if not run.is_finished:
        return {**section, "reason": "复查已提交，等待运行结束"}
    if run.status != dg.DagsterRunStatus.SUCCESS:
        reason = "复查已取消" if run.status == dg.DagsterRunStatus.CANCELED else "复查运行失败"
        return {**section, "status": "incomplete", "reason": reason}
    if prior is not None:
        # A newly completed run needs a summary refresh, regardless of its outcome.
        # The sensor never interprets success as a business conclusion.
        return section
    return _output(instance, run.run_id, section)


def merge(instance, day, calendar, now, report):
    if not enabled(day):
        return report
    try:
        section = _resolve(instance, day, calendar, now)
    except READ_ERRORS:
        section = {
            "business_date": day.isoformat(), "observed_at": now.isoformat(),
            "status": "waiting", "reason": "暂时无法读取复查证据",
        }
    return {**report, review.META: section}


def next_action(instance, day, calendar, now, report):
    """Return the review request, a summary refresh unit, or nothing on unchanged evidence."""
    prior = report.get(review.META, {})
    current = _resolve(instance, day, calendar, now, prior=prior)
    if current is None or isinstance(current, dg.RunRequest):
        return current
    run_id = current.get("review_run_id")
    if current["status"] == "waiting" and current.get("reason") and all(
        prior.get(key) == current.get(key)
        for key in ("status", "reason", "previous_trade_date", "review_version", "review_run_id")
    ):
        return None
    target = run_id or current["reason"]
    return f"dc-member:{day}:{current.get('review_version', '')}:{target}:{report['generated_at']}"
