"""Read-only same-day comparisons after T+14 (LLD §30.11)."""

from datetime import datetime
from time import perf_counter

import duckdb

from orchestrator.defs.adj_factor_revision import classify_revision, observation
from orchestrator.defs.adj_factor_revision_decisions import (
    _suspensions,
    historical_items,
)
from orchestrator.defs.adj_factor_revision_tracking import (
    _read_json,
    _rows,
    _signed,
    _verify,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.io.adj_factor_silver_publication import (
    _check_path,
    _checkpoint,
    _sha256,
    file_identity,
)
from orchestrator.defs.paths import (
    silver_stock_lifecycle_path,
    silver_stock_suspend_daily_path,
)
from orchestrator.defs.stock_factor_price_checks import (
    adj_factor_partition_allowed_status,
)


def _retained_codes(db, tracking, day):
    ref = tracking.retained.get(day)
    if not ref:
        return set()
    if "operation_id" in ref:
        rows = historical_items(db, tracking.root.parent / "history_refresh", day, ref)
    else:
        rows = _rows(db, tracking._items_path(day, ref), ref["sha256"])
    return {row["ts_code"] for row in rows if row["state"] == "retained" and not row["next_step"]}


def _presence(db, held, source):
    # A previously absent stock can return at exactly the old value. Such a row
    # is absent from the difference file, but must still be reported.
    returned = {r["ts_code"]: r["adj_factor"] for r in source["rows"] if r["ts_code"] in held}
    missing = {row[0] for row in db.execute(
        "SELECT ts_code FROM differences WHERE source_value IS NULL"
    ).fetchall()}
    return {"retained_missing": sorted(held - returned.keys()), "returned": returned,
            "new_missing": sorted(missing - held)}


def _incomplete(step, reason, **facts):
    return {"status": "incomplete", "failed_step": step, "reason": reason, **facts}


class _PageError(RuntimeError):
    """The Tushare SDK also raises plain Exception. Keep just its type."""


def _provider_pages(pages, day):
    try:
        yield from pages(day)
    except Exception as error:
        raise _PageError(type(error).__name__) from error


def compare_older_day(tracking, day, directory, pages, is_registered):
    """Validate existing files first. Never enter a preparation or a publication."""
    lake = tracking.lake
    if not adj_factor_partition_allowed_status(
        partition_key=day, registered_keys={day} if is_registered(day) else set(),
        today=datetime.now(history.SHANGHAI).date().isoformat(),
    )["passed"]:
        return _incomplete("partition", "partition_not_allowed")
    targets = history._targets(lake, day)
    lifecycle = silver_stock_lifecycle_path(lake)
    paths = {**targets, "lifecycle": lifecycle}
    inputs = {}
    for name, path in paths.items():
        if not path.is_file():
            return _incomplete("inputs", "missing_" + name)
        inputs[name] = history._identity(path)

    with history._connect(directory) as db:
        for layer, path in targets.items():
            try:
                checks = history._check_file(db, path, day, layer, lifecycle, targets["raw"])
            except (ValueError, duckdb.Error) as error:
                return _incomplete("inputs", type(error).__name__, inputs=inputs, layer=layer)
            if not checks["rows"] or any(checks[k] for k in (
                "partition_mismatch", "duplicate_keys", "nonpositive_factor"
            )):
                return _incomplete("inputs", "invalid_old_partition", inputs=inputs, layer=layer, checks=checks)
        held = _retained_codes(db, tracking, day)
        try:
            source = history._read_day_source(day, lambda d: _provider_pages(pages, d), tracking.check_cancel)
        except _PageError as error:
            return _incomplete("source", str(error), inputs=inputs)
        except history.AdjFactorHistoryRefreshError as error:
            return _incomplete("source", type(error).__name__, inputs=inputs)
        tracking.check_cancel()
        result = {"inputs": inputs, "observation": observation(source)}
        suspension = silver_stock_suspend_daily_path(lake, day)
        try:
            history.compare_source(db, targets, lifecycle, source)
            presence = _presence(db, held, source)
            result["presence"] = presence
            missing = presence["retained_missing"] + presence["new_missing"]
            if missing:
                inputs["suspension"] = file_identity(suspension)
            counts = classify_revision(db, lake, day)
            result["counts"] = dict(db.execute("""
                SELECT revision_reason, count(*) FROM differences
                WHERE revision_reason IS NOT NULL GROUP BY revision_reason
            """).fetchall())
            if missing:
                result["suspension_events"] = _suspensions(db, lake, day, missing)
        except duckdb.Error as error:
            return _incomplete("compare", type(error).__name__, **result)
        if any(counts.values()):
            result["differences"] = history.write_differences(db, directory / "differences.parquet")

    for name, path in paths.items():
        if file_identity(path) != inputs[name]:
            return _incomplete("verify_inputs", "changed_" + name, **result)
    if "suspension" in inputs and file_identity(suspension) != inputs["suspension"]:
        return _incomplete("verify_inputs", "changed_suspension", **result)
    return {"status": "compared", **result}


def _record(tracking, directory, day, result):
    receipt = _signed({"run_id": tracking.run_id, "planned_date": tracking.planned, "day": day,
                       "attempt_sha256": tracking.attempt["sha256"], **result})
    path = directory / "receipt.json"
    tracking.check_cancel()
    _checkpoint(path, receipt)
    saved = _verify(_read_json(path), tracking.run_id)
    if saved != receipt:
        raise ValueError("Historical comparison receipt changed")
    if "differences" in saved:
        history._assert_artifact(directory / "differences.parquet", saved["differences"])
    ref = {"run_id": tracking.run_id, "sha256": _sha256(path), "requests": saved["requests"],
           "elapsed_seconds": saved["elapsed_seconds"]}
    older = tracking.older_review
    if saved["status"] == "compared":
        ref["counts"] = saved["counts"]
        ref["presence"] = {key: len(values) for key, values in saved["presence"].items()}
        older["days"][day] = ref
        older["incomplete"].pop(day, None)
    else:
        older["incomplete"][day] = {**ref, "failed_step": saved["failed_step"], "reason": saved["reason"]}


def review_older_dates(tracking, pages, is_registered, log):
    plan = tracking.attempt.get("older_review")
    if not plan:
        return
    if reason := plan.get("reason"):
        log.info("股票复权因子历史比较未安排，原因 %s", reason)
        return

    older = tracking.older_review
    older.setdefault("incomplete", {})
    start = perf_counter()
    initial = tracking.requests_remaining
    deferred = dict.fromkeys(plan["excluded"], "regular_pending")
    selected = list(plan["selected"])
    for day in tracking.older_review_dates():
        tracking.check_cancel()
        directory = tracking.directory / "older_review" / day
        _check_path(directory)
        directory.mkdir(parents=True)
        before = tracking.requests_remaining
        started = perf_counter()
        try:
            result = compare_older_day(tracking, day, directory, pages, is_registered)
        finally:
            tracking.sources.clear()
        result.update(requests=before - tracking.requests_remaining, elapsed_seconds=perf_counter() - started)
        _record(tracking, directory, day, result)
        selected.remove(day)
        log.info("股票复权因子历史比较 %s 状态 %s，源请求 %s 次，差异 %s，未完成原因 %s",
                 day, result["status"], result["requests"], result.get("counts"), result.get("reason"))

    if selected:
        reason = "request_limit" if not tracking.requests_remaining else "regular_incomplete"
        deferred.update(dict.fromkeys(selected, reason))
        log.info("股票复权因子历史比较未完成 %s，原因 %s", selected, reason)
    older["remaining"] = [day for day in older["dates"] if day not in older["days"]]
    older["last_run"] = {"run_id": tracking.run_id, "requests": initial - tracking.requests_remaining,
                         "elapsed_seconds": perf_counter() - start, "deferred": deferred}
