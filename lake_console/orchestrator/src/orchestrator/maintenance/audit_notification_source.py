"""Bounded read-only access to local DG reports and publication events."""

import json
import os
from dataclasses import dataclass, replace
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib import request

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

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


def read_overdue_publications(
    day: date, calendar: dict[date, bool], now: datetime, asset_keys: set[str],
) -> set[str] | None:
    """An empty set confirms no applicable publication. None leaves the batch pending."""
    targets = [target for target in targets_for_day(day, calendar) if target.asset_key in asset_keys]
    partitions = {
        target.asset_key: index_weight_audit_partitions(day) if target.asset_key == INDEX_WEIGHT_ASSET
        else (target.partition,)
        for target in targets
    }
    if partitions.keys() != asset_keys or not all(partitions.values()):
        return None
    requested = tuple(
        replace(target, partition=partition)
        for target in targets for partition in partitions[target.asset_key]
    )
    try:
        _, url = local_dagster_postgres_config(os.environ, Path.home())
        engine = create_engine(url, isolation_level="AUTOCOMMIT", connect_args={
            "connect_timeout": 3,
            "options": "-c default_transaction_read_only=on -c statement_timeout=3000",
        })
        try:
            with engine.connect() as connection:
                evidence = load_publication_evidence(connection, requested, day, now)
        finally:
            engine.dispose()
    except (StartupError, OSError, SQLAlchemyError):
        return None

    published = set()
    for target in requested:
        key = target.asset_key, target.partition
        if key not in evidence:
            return None
        record = evidence[key].materialization
        if record is None:
            continue
        if target.exact_as_of:
            actual = publication_business_date(target, record, metadata(record.asset_materialization))
            if target.expected_date is None or actual != target.expected_date.isoformat():
                return None
        published.add(key)
    return {
        asset for asset, expected in partitions.items()
        if all((asset, partition) in published for partition in expected)
    }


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
