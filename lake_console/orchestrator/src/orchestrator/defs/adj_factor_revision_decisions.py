"""Single-stock decisions for the existing adjustment factor audit (LLD §30.7.10)."""

import json
from datetime import datetime
from uuid import UUID

import dagster as dg

from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.bootstrap.adj_factor_history_refresh_events import (
    _verified_files,
)
from orchestrator.defs.duckdb_sql import adj_factor_retained_stock_select, read_parquet
from orchestrator.defs.io.adj_factor_silver_publication import _check_path, _sha256
from orchestrator.defs.paths import (
    silver_stock_lifecycle_path,
    silver_stock_suspend_daily_path,
)


class ManualDecision(dg.Config):
    issue_id: str
    evidence_sha256: str
    ts_code: str
    reason: str
    decision: str
    rationale: str
    approved_by: str
    approved_at: str
    record_ref: str
    acceptance_sha256: str | None = None


def _retired(row, day):
    return row["delist_date"] is not None and str(row["delist_date"]) <= day


def _suspensions(db, lake, day, codes):
    """Compare the actual events. S with no timing alone does not rule out a same-day R."""
    path = silver_stock_suspend_daily_path(lake, day)
    if not codes or not path.is_file():
        return {}
    facts = {code: [] for code in codes}
    rows = db.execute(f"""SELECT ts_code, suspend_type, suspend_timing
        FROM {read_parquet(path, hive_partitioning=False)}
        WHERE trade_date = ?::DATE AND ts_code IN (SELECT unnest(?))
        ORDER BY ts_code, suspend_type, suspend_timing""", [day, sorted(codes)])
    for code, kind, timing in rows.fetchall():
        facts[code].append([kind, timing])
    return facts


def _facts(row):
    return (row["old_raw_value"], row["old_silver_value"], row["list_status"],
            str(row["list_date"]), str(row["delist_date"]))


def _stock(db, lake, day, code):
    raw, silver = (read_parquet(p, hive_partitioning=False) for p in history._targets(lake, day).values())
    lifecycle = adj_factor_retained_stock_select(silver_stock_lifecycle_path(lake))
    # Scalar subqueries distinguish a missing key from a zero value.
    values, = db.execute(f"""
        SELECT (SELECT adj_factor FROM {raw} WHERE ts_code=? AND trade_date=?),
               (SELECT adj_factor FROM {silver} WHERE ts_code=? AND trade_date=?::DATE),
               l.list_status, l.list_date, l.delist_date
        FROM (SELECT ? AS ts_code) t LEFT JOIN ({lifecycle}) l USING (ts_code)
    """, [code, day.replace("-", ""), code, day, code]).fetchall()
    return (*values[:3], str(values[3]), str(values[4]))


def _verify_correction(db, lake, root, day, item, decision):
    """Use the §29.5 acceptance file, the actual layer receipts and the particular corrected key."""
    operation = str(UUID(decision["record_ref"]))
    run = root / operation
    path = run / "acceptance.json"
    _check_path(path)
    if _sha256(path) != decision.get("acceptance_sha256"):
        raise ValueError("Unconfirmed acceptance digest")
    report = history._json(path)
    result, = [row for row in report["days"] if row["day"] == day]
    latest = result["latest_source"]
    if (report["operation_id"] != operation or report["lake_root"] != str(lake) or result["status"] != "通过"
            or latest["day"] != day or not latest["same_as_sealed"]
            or datetime.fromisoformat(latest["requested_at"]) < datetime.fromisoformat(item["last_seen"])):
        raise ValueError("Acceptance does not verify the requested correction")
    _verified_files(run, lake, day)
    for layer, target in history._targets(lake, day).items():
        evidence = result["layers"][layer]
        publication = run / day / f"{layer}-publication.json"
        checked = latest["layers"][layer]
        if (evidence["receipt"] != str(publication.relative_to(run))
                or _sha256(publication) != evidence["receipt_sha256"]
                or checked["file_sha256"] != evidence["published_sha256"]
                or _sha256(target) != checked["file_sha256"] or checked["changed"]):
            raise ValueError("Published adjustment factor differs from acceptance")
    differences = run / result["differences"]
    _check_path(differences)
    if _sha256(differences) != result["differences_sha256"]:
        raise ValueError("Unconfirmed corrected keys")
    value, = db.execute(f"""SELECT source_value FROM {read_parquet(differences, hive_partitioning=False)}
        WHERE trade_date = ?::DATE AND ts_code = ? AND source_value IS NOT NULL AND
              (raw_action='update' OR silver_action IN ('update','restore'))""", [day, item["ts_code"]]).fetchall()
    if _stock(db, lake, day, item["ts_code"])[:2] != (value[0], value[0]):
        raise ValueError("The requested stock was not corrected")


def decide(db, lake, history_root, day, planned, decision, ref, records, run_id):
    """Change just one row. Operator approvals are references, never source observations."""
    item, = [r for r in records if r["issue_id"] == decision["issue_id"]]
    if (item["day"] != day or item["planned_date"] != planned or item["ts_code"] != decision["ts_code"]
            or item["reason"] != decision["reason"] or not all(v.strip() for v in decision.values())
            or datetime.fromisoformat(decision["approved_at"]).tzinfo is None):
        raise ValueError("Decision does not match the original item")
    if item["decision"] and json.loads(item["decision"]) == decision:
        return False
    if item["state"] != "open" or item["next_step"] != "review" or decision["evidence_sha256"] != ref["sha256"]:
        raise ValueError("Not a current manual review item")
    action = decision["decision"]
    if action == "corrected":
        _verify_correction(db, lake, history_root, day, item, decision)
    else:
        if ("acceptance_sha256" in decision or action not in ("retain", "close_without_change")
                or (action == "retain") != (item["reason"] == "source_missing") or item["reason"] == "value"):
            raise ValueError("Inapplicable manual decision")
        if _stock(db, lake, day, item["ts_code"]) != _facts(item):
            raise ValueError("Stock facts changed since the review")
        if action == "retain" and not _retired(item, day):
            events = _suspensions(db, lake, day, [item["ts_code"]]).get(item["ts_code"])
            if (events is None or json.dumps(events) != item["suspension_events"]
                    or (["S", None] in events) != item["full_day_suspension_record"]):
                raise ValueError("Missing or changed suspension evidence")
    item.update(state="retained" if action == "retain" else "resolved", next_step=None,
                resolved_by=run_id, decision=json.dumps(decision, sort_keys=True, ensure_ascii=False))
    return True


def historical_path(root, ref):
    path = root / ref["operation_id"] / ref["differences"]
    _check_path(path)
    if _sha256(path) != ref["sha256"]:
        raise ValueError("Historical retention evidence changed")
    return path


def historical_items(db, root, day, ref):
    """Read the approved original rows only for the day being compared."""
    path = historical_path(root, ref)
    rows = db.execute(f"""SELECT ts_code, old_raw_value, old_silver_value, list_status, list_date, delist_date
        FROM {read_parquet(path, hive_partitioning=False)} WHERE trade_date=?::DATE AND raw_action='retain'
        AND silver_action='retain' ORDER BY ts_code""", [day]).fetchall()
    held = []
    for code, raw, silver, status, listed, ended in rows:
        retired = ended is not None and str(ended) <= day
        held.append({
            "issue_id": f"{ref['operation_id']}/{day}/{code}", "day": day, "planned_date": None,
            "ts_code": code, "reason": "source_missing", "state": "retained", "next_step": None,
            "old_raw_value": raw, "old_silver_value": silver, "source_value": None, "list_status": status,
            "list_date": str(listed), "delist_date": str(ended) if ended else None, "raw_action": "retain",
            "silver_action": "retain", "raw_status": "verified", "silver_status": "verified",
            "operation_id": ref["operation_id"], "first_receipt": ref["operation_id"], "resolved_by": ref["operation_id"],
            "first_seen": None, "last_seen": None, "full_day_suspension_record": None if retired else True,
            "suspension_events": None if retired else json.dumps([["S", None]]),
            "decision": json.dumps({"decision": "retain", "record_ref": ref}, sort_keys=True),
        })
    return held


def _absent_keys(db, lake, codes):
    # The three-way union in _build_differences cannot include an approved
    # stock if it has disappeared from both files and the complete response.
    lifecycle = adj_factor_retained_stock_select(silver_stock_lifecycle_path(lake))
    rows = db.execute(f"""SELECT ts_code, list_status, list_date, delist_date
        FROM (SELECT unnest(?) AS ts_code) t LEFT JOIN ({lifecycle}) l USING (ts_code)
        ORDER BY ts_code""", [sorted(codes)]).fetchall()
    for code, status, listed, ended in rows:
        yield {"ts_code": code, "revision_reason": "missing_both", "list_status": status,
               "list_date": listed, "delist_date": ended, "source_value": None,
               "old_raw_value": None, "old_silver_value": None, "raw_action": "review", "silver_action": "review"}


def apply_retention(db, lake, day, held, comparisons):
    """Consume first comparison and recheck in order. Once revoked, a decision never comes back."""
    for phase, observed, differences, covered in comparisons:
        for code in held.keys() & covered:
            del held[code]
        if held:
            absent = held.keys() - {r["ts_code"] for r in differences}
            if absent:
                differences.extend(_absent_keys(db, lake, absent))
        codes = [r["ts_code"] for r in differences
                 if r["revision_reason"] == "source_missing" and not _retired(r, day)]
        events = _suspensions(db, lake, day, codes)
        remaining = []
        for row in differences:
            code = row["ts_code"]
            if code in events:
                row["suspension_events"] = json.dumps(events[code])
            item = held.get(code)
            if item is None or row["revision_reason"] != "source_missing" or _facts(row) != _facts(item):
                held.pop(code, None)
                remaining.append(row)
                continue
            if not _retired(item, day):
                if code not in events or row.get("full_day_suspension_record") is None:
                    held[code] = {**item, "next_step": "review", "first_seen": item["first_seen"] or observed,
                                  "last_seen": observed}
                    continue
                if (json.loads(item["suspension_events"]) != events[code]
                        or (["S", None] in events[code]) != row["full_day_suspension_record"]):
                    del held[code]
                    remaining.append(row)
                    continue
            if item["next_step"]:
                held[code] = {**item, "next_step": None}
        yield phase, observed, remaining, covered
