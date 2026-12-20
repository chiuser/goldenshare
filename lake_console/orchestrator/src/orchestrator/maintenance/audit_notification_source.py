"""Bounded read-only access to local DG reports and publication events."""

import json
import os
import re
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib import request
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.adj_factor_revision import INTERVALS
from orchestrator.defs.daily_data_audit.board_summary import mapping_follow_up
from orchestrator.defs.daily_data_audit.evidence import (
    BUSINESS_DATE_TAG,
    SUMMARY_JOB,
    SUMMARY_META,
    load_publication_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import (
    index_weight_audit_partitions,
    targets_for_day,
)
from orchestrator.defs.daily_data_audit.summary import publication_business_date
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_ASSET
from orchestrator.local_startup import StartupError, local_dagster_postgres_config

DAGSTER_URL = "http://127.0.0.1:3000/graphql"
READ_SECONDS = 4
_RUNS = """
query AuditRuns($filter: RunsFilter!) {
  runsOrError(filter: $filter, limit: 1) {
    __typename ... on Runs { results { runId status } }
  }
}
"""
_OUTPUT = """
query AuditOutput($id: ID!) {
  logsForRun(runId: $id, limit: 32) {
    __typename ... on EventConnection { events { ... on ExecutionStepOutputEvent {
      stepKey metadataEntries { label ... on JsonMetadataEntry { jsonString } }
    } } }
  }
}
"""


@dataclass(frozen=True)
class ReportRead:
    state: Literal["ready", "not_generated", "unavailable", "unchanged"]
    run_id: str | None = None
    report: dict | None = None
    diagnosis: str = ""


def outdated_report(snapshot: ReportRead, generated_at: str | None, run_id: str | None) -> bool:
    """Compare two versions of the same business date, never different processing days."""
    if not generated_at:
        return False
    previous = datetime.fromisoformat(generated_at)
    current = datetime.fromisoformat(snapshot.report["generated_at"])
    return current < previous or (current == previous and snapshot.run_id != run_id)


@contextmanager
def _evidence_connection():
    _, url = local_dagster_postgres_config(os.environ, Path.home())
    engine = create_engine(url, isolation_level="AUTOCOMMIT", connect_args={
        "connect_timeout": 3,
        "options": "-c default_transaction_read_only=on -c statement_timeout=3000",
    })
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


def verify_mapping(row, now):
    """A stale report may still have a pending notification after a newer release."""
    try:
        return mapping_follow_up(row, now, _evidence_connection)
    except (StartupError, OSError, SQLAlchemyError):
        return None


def read_overdue_publications(
    day: date, calendar: dict[date, bool], now: datetime, asset_keys: set[str],
) -> dict[str, Literal["published", "unpublished", "unverified"]]:
    """A missing result is inconclusive. A returned row with no event confirms absence."""
    states = dict.fromkeys(asset_keys, "unverified")
    requested = []
    for target in targets_for_day(day, calendar):
        if target.asset_key not in asset_keys or (target.exact_as_of and target.expected_date is None):
            continue
        if target.asset_key == INDEX_WEIGHT_ASSET:
            requested.extend(replace(target, partition=p) for p in index_weight_audit_partitions(day))
        else:
            requested.append(target)
    if not requested:
        return states
    try:
        with _evidence_connection() as connection:
            evidence = load_publication_evidence(connection, requested, day, now)
    except (StartupError, OSError, SQLAlchemyError):
        return states

    by_asset = defaultdict(set)
    for target in requested:
        key = target.asset_key, target.partition
        parts = by_asset[target.asset_key]
        if key not in evidence:
            parts.add("unverified")
            continue
        record = evidence[key].materialization
        if record is None:
            parts.add("unpublished")
            continue
        if target.exact_as_of:
            actual = publication_business_date(target, record, metadata(record.asset_materialization))
            if actual != target.expected_date.isoformat():
                parts.add("unverified")
                continue
        parts.add("published")
    for asset, parts in by_asset.items():
        if "unverified" not in parts:
            states[asset] = "unpublished" if "unpublished" in parts else "published"
    return states


def _timestamp(value):
    if datetime.fromisoformat(value).utcoffset() is None:
        raise ValueError("Audit timestamp has no timezone")


def validate_report(report: dict, day: date) -> None:
    day_label = day.isoformat()
    if report["schema_version"] != 1 or report["business_date"] != day_label:
        raise ValueError("Audit report version or business date mismatch")
    _timestamp(report["generated_at"])
    _timestamp(report["observed_at"])
    if not isinstance(report["rows"], list) or not report["rows"]:
        raise ValueError("Missing audit rows")
    seen = set()
    for row in report["rows"]:
        key = row["scope"]["asset_key"]
        if not isinstance(key, str) or not key or key in seen or row["scope"]["business_date"] != day_label:
            raise ValueError("Invalid audit row identity")
        seen.add(key)
        _timestamp(row["observed_at"])
        update = row["update"]
        if update["status"] not in {"updated", "overdue", "not_due", "not_required", "unknown"}:
            raise ValueError("Unknown audit update status")
        if update["deadline_at"] is not None:
            _timestamp(update["deadline_at"])
        completeness = row["completeness"]
        if completeness["status"] not in {"complete", "gap", "pending", "not_applicable"}:
            raise ValueError("Unknown audit completeness status")
        for reason in (update["reason"], completeness["reason"]):
            if not isinstance(reason["code"], str) or not isinstance(reason["message"], str):
                raise TypeError("Invalid audit reason")
        if not isinstance(row["dataset_name"], str) or not isinstance(completeness["components"], list):
            raise TypeError("Invalid audit row")
        for component in completeness["components"]:
            if any(not isinstance(component["reason"][key], str) for key in ("code", "message")):
                raise TypeError("Invalid audit component reason")
            if component["status"] not in {"complete", "gap", "pending", "not_applicable"}:
                raise ValueError("Unknown audit component status")


def _valid_ref(ref):
    return (isinstance(ref, dict) and str(UUID(ref["run_id"])) == ref["run_id"]
            and re.fullmatch("[0-9a-f]{64}", ref["sha256"]))


def _count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("Invalid revision count")


def _validate_revision(section, day):
    if (type(section["version"]) is not int or section["version"] != 1 or section["business_date"] != day
            or section["status"] not in {"not_enabled", "not_due", "not_run", "running", "complete", "incomplete"}):
        raise ValueError("Unverified revision report")
    _timestamp(section["observed_at"])
    evidence = section["evidence"]
    confirmed = evidence["confirmed"]
    if confirmed is not None and not _valid_ref(confirmed):
        raise ValueError("Invalid revision reference")
    if not all(isinstance(section[key], list) for key in ("current", "pending", "notifications")):
        raise TypeError("Invalid revision groups")
    counts = ("different", "corrected", "review", "repair_failed", "recheck_pending")
    for key in counts:
        _count(section["totals"][key])
    for row in section["current"]:
        for key in counts:
            _count(row[key])
        if "retained" in row:
            _count(row["retained"])
            _timestamp(row["last_processed_at"])
    for row in section["current"] + section["pending"]:
        if row["trade_date"] is not None:
            date.fromisoformat(row["trade_date"])
        if not isinstance(row["planned_dates"], list):
            raise TypeError("Missing planned dates")
        for plan in row["planned_dates"]:
            date.fromisoformat(plan)
        for event in row.get("history", []):
            if type(event["confirmed"]) is not bool or type(event["manual"]) is not bool:
                raise ValueError("Invalid processing evidence")
            for plan in event["planned_dates"]:
                date.fromisoformat(plan)
        for layer in ("raw", "silver"):
            if layer in row and not isinstance(row[layer], str):
                raise TypeError("Invalid layer progress")
    pending = {row["trade_date"] for row in section["pending"]}
    for row in section["pending"]:
        _count(row["count"])
    if (not isinstance(evidence["receipts"], dict) or not isinstance(evidence["runs"], list)
            or not all(isinstance(r, str) for r in evidence["runs"])):
        raise TypeError("Invalid revision references")
    for target, refs in evidence["receipts"].items():
        date.fromisoformat(target)
        if not isinstance(refs, list) or not all(_valid_ref(ref) for ref in refs):
            raise ValueError("Invalid target receipts")
    attempts = {attempt["run_id"]: attempt for attempt in evidence["attempts"]}
    for attempt in attempts.values():
        _timestamp(attempt["at"])
        if attempt["planned_date"] is not None:
            date.fromisoformat(attempt["planned_date"])
        if not isinstance(attempt["status"], str):
            raise TypeError("Invalid revision attempt")
    _validate_groups(section, attempts, pending)


def _validate_groups(section, attempts, pending):
    evidence = section["evidence"]
    confirmed = evidence["confirmed"]
    for notice in section["notifications"]:
        scope, target, kind = notice["scope"], notice["date"], notice["kind"]
        date.fromisoformat(target)
        state, count, step, ref = notice["state"], notice["count"], notice["step"], notice["evidence"]
        _count(count)
        if (scope not in {"plan", "target"} or kind not in {"manual_review", "repair_failed", "audit_failed"}
                or step not in {None, "prepare", "recheck", "publish", "checks", "calendar", "interrupted",
                                "verify_progress", "review", "not_run"}
                or (scope == "plan" and step not in {"calendar", "interrupted", "not_run"})
                or state not in {"open", "unverified", "resolved"}
                or (state == "resolved" and count != 0) or (state == "open" and count == 0)
                or not isinstance(notice["reasons"], list) or not isinstance(notice["next_steps"], list)
                or not all(isinstance(k, str) for k in notice["reasons"] + notice["next_steps"])
                or type(notice.get("retained", False)) is not bool):
            raise ValueError("Invalid revision notice")
        for key in ("first_seen", "last_processed_at"):
            _timestamp(notice[key])
        if datetime.fromisoformat(notice["first_seen"]) > datetime.fromisoformat(notice["last_processed_at"]):
            raise ValueError("Invalid revision chronology")
        if state == "unverified":
            continue
        if scope == "target":
            receipts = evidence["receipts"].get(target, [])
            # Carried issues retain their original receipt, outside today's work.
            carried = state == "open" and target in pending and confirmed and not receipts
            if not _valid_ref(ref) or not (ref in receipts or carried):
                raise ValueError("Missing stock date evidence")
            if state == "resolved" and not confirmed:
                raise ValueError("Unconfirmed resolution")
            if state == "open" and not confirmed and step != "interrupted":
                raise ValueError("Unconfirmed alert")
        elif scope == "plan" and kind == "audit_failed" and step in {"calendar", "not_run", "interrupted"}:
            if step == "not_run" and state == "open":
                if section["status"] != "not_run" or target != section["business_date"]:
                    raise ValueError("Missing regular obligation")
            elif step == "interrupted" and state == "open":
                if attempts[ref["run_id"]]["failed_step"] != step:
                    raise ValueError("Missing interrupted attempt")
            elif not _valid_ref(ref) or (state == "resolved" and ref != confirmed):
                raise ValueError("Missing plan confirmation")
        else:
            raise ValueError("Unknown revision scope")


def read_plan_checks(section):
    """A damaged optional list cannot clear a plan or hide unrelated alerts."""
    evidence = section["evidence"]
    checks = evidence.get("plan_checks")
    if not checks or not evidence["confirmed"]:
        return {}
    by_plan = defaultdict(list)
    refs = {
        (target, ref["run_id"], ref["sha256"])
        for target, receipts in evidence["receipts"].items() for ref in receipts
    }
    try:
        for check in checks:
            plan, day, interval = check["planned_date"], check["trade_date"], check["interval"]
            date.fromisoformat(plan)
            date.fromisoformat(day)
            _timestamp(check["observed_at"])
            ref = check["receipt"]
            if (type(interval) is not int or interval not in INTERVALS
                    or (day, ref["run_id"], ref["sha256"]) not in refs):
                return {}
            by_plan[plan].append(check)
    except (KeyError, TypeError, ValueError):
        return {}
    return by_plan


def read_revision(report):
    """A broken optional section cannot suppress ordinary delivery findings."""
    section = report.get("adj_factor_revision")
    if section is None:
        return None
    try:
        _validate_revision(section, report["business_date"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return section


def _query(query: str, variables: dict, deadline: float) -> dict:
    timeout = deadline - monotonic()
    if timeout <= 0:
        raise TimeoutError
    call = request.Request(
        DAGSTER_URL,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Content-Type": "application/json"},
    )
    # DG is reached directly on loopback, even on a machine with a configured HTTP proxy.
    with request.build_opener(request.ProxyHandler({})).open(call, timeout=timeout) as response:
        body = json.load(response)
    if not isinstance(body, dict) or body.get("errors"):
        raise ValueError("DG query failed")
    return body["data"]


def _runs(filters: dict, deadline: float) -> list[dict]:
    result = _query(_RUNS, {"filter": filters}, deadline)["runsOrError"]
    if result["__typename"] != "Runs" or not isinstance(result["results"], list):
        raise ValueError("DG run query unavailable")
    return result["results"]


def _latest_status(filters: dict, deadline: float) -> str:
    try:
        runs = _runs(filters, deadline)
        if not runs:
            return "未提交"
        return {
            "NOT_STARTED": "排队中", "QUEUED": "排队中", "STARTING": "启动中",
            "STARTED": "运行中", "FAILURE": "运行失败", "CANCELED": "已取消",
            "CANCELING": "取消中", "SUCCESS": "刚完成，等待复查",
        }.get(runs[0]["status"], "运行状态暂不可读")
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return "运行详情暂不可读"


def read_report(day: date, known_run_id: str | None) -> ReportRead:
    deadline = monotonic() + READ_SECONDS
    filters = {"pipelineName": SUMMARY_JOB, "tags": [{"key": BUSINESS_DATE_TAG, "value": day.isoformat()}]}
    try:
        runs = _runs({**filters, "statuses": ["SUCCESS"]}, deadline)
        if not runs:
            status = _latest_status(filters, deadline)
            if status == "刚完成，等待复查":
                return ReportRead("unavailable", diagnosis=status)
            return ReportRead("not_generated", diagnosis=status)
        run_id = runs[0]["runId"]
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("DG run ID unavailable")
        if known_run_id and run_id == known_run_id:
            return ReportRead("unchanged", run_id)
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return ReportRead("unavailable", diagnosis="本机 DG 查询失败")
    try:
        events = _query(_OUTPUT, {"id": run_id}, deadline)["logsForRun"]
        entries = [
            entry["jsonString"] for event in events["events"]
            if event.get("stepKey") == "generate_data_audit_summary"
            for entry in event["metadataEntries"] if entry["label"] == SUMMARY_META
        ]
        raw, = entries
        report = json.loads(raw)
        validate_report(report, day)
        return ReportRead("ready", run_id, report)
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return ReportRead("unavailable", run_id, diagnosis="成功运行的日报结果不可读")
