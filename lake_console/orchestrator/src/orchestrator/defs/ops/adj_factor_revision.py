"""Run a pair of independent, recoverable same-day adjustment factor comparisons."""

from datetime import datetime
from pathlib import Path
from uuid import UUID

import dagster as dg
from pydantic import Field

from orchestrator.defs.adj_factor_revision import (
    INTERVALS,
    RevisionCalendarError,
    classify_revision,
    observation,
    revision_targets,
    source_pages,
)
from orchestrator.defs.adj_factor_revision_decisions import ManualDecision
from orchestrator.defs.adj_factor_revision_older import review_older_dates
from orchestrator.defs.adj_factor_revision_planning import FIRST_PLANNED_DATE
from orchestrator.defs.adj_factor_revision_recovery import (
    UnconfirmedPublication,
    reconcile_lifecycle,
)
from orchestrator.defs.adj_factor_revision_tracking import (
    RevisionTracking,
    layer_progress,
    read_preparation,
    read_progress,
    read_publications,
    revision_binding,
    save_progress,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.io.adj_factor_silver_publication import (
    _check_path,
    _check_roots,
    _checkpoint,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    silver_stock_lifecycle_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.stock_factor_price_checks import ADJ_FACTOR_PARTITION_SET


class RevisionConfig(dg.Config):
    planned_date: str
    first_planned_date: str | None = None
    manual_decision: ManualDecision | None = None
    intervals: list[int] = Field(default_factory=lambda: list(INTERVALS))
    target_date: str | None = None
    resume_run_id: str | None = None
    difference_sha256: str | None = None


def _scope(lake, root, config):
    planned = history._parse_day(config.planned_date)
    if planned > datetime.now(history.SHANGHAI).date() or tuple(config.intervals) != INTERVALS:
        raise ValueError("Expected a due plan date and the approved revision intervals")
    path = root / "scope.json"
    if config.target_date is not None:
        history._parse_day(config.target_date)
    if config.resume_run_id is not None and not config.target_date:
        raise ValueError("Recovery requires the original target date")
    if config.difference_sha256 is not None and not config.resume_run_id:
        raise ValueError("A recheck must reference the original run")
    if config.resume_run_id or path.exists():
        scope = history._json(path)
        if scope["planned_date"] != config.planned_date:
            raise ValueError("Recovery plan date differs from the original")
        targets = dict(sorted(scope["targets"].items(), key=lambda item: item[1]))
    else:
        if not silver_trade_calendar_path(lake).is_file():
            raise RevisionCalendarError(f"Missing SSE calendar for {planned}")
        with history._connect(lake) as connection:
            targets = revision_targets(connection, lake, planned)
        if config.target_date and config.target_date not in targets:
            raise ValueError("Target is not due on the requested plan date")
        if config.target_date:
            targets = {config.target_date: targets[config.target_date]}
        root.mkdir(parents=True, exist_ok=True)
        _checkpoint(path, {"planned_date": config.planned_date, "targets": targets})
    if config.target_date:
        if config.target_date not in targets:
            raise ValueError("Recovery target differs from the original")
        return {config.target_date: targets[config.target_date]}
    return targets


def _prepare(lake, staging, binding, pages, registered, cancel, replaces=None):
    day = binding["day"]
    inputs = {k: history._identity(p) for k, p in history._targets(lake, day).items()}
    revision = {**binding, "inputs": inputs,
                "calendar": history._identity(silver_trade_calendar_path(lake)),
                "lifecycle": history._identity(silver_stock_lifecycle_path(lake))}
    if replaces and any(revision[k] != replaces[k] for k in ("calendar", "inputs")):
        raise UnconfirmedPublication("changed_replacement_inputs")
    history.prepare_history_refresh(
        lake=lake, staging=staging, operation_id=binding["operation_id"], start=day, end=day,
        pages=pages, registered=registered, revision=revision, cancel=cancel,
    )


def _recheck(lake, folder, day, layers, pages, observed, cancel):
    """Compare a new complete response with the versions that passed readback. Never publish."""
    lifecycle = silver_stock_lifecycle_path(lake)
    identity = history._identity(lifecycle)
    source = history._read_day_source(day, pages, cancel)
    targets = history._targets(lake, day)
    for layer, path in targets.items():
        history._assert_identity(path, layers[layer]["target"])
    with history._connect(folder) as connection:
        history.compare_source(connection, targets, lifecycle, source)
        counts = classify_revision(connection, lake, day)
        latest = {**observation(source), "counts": counts, "status": "same"}
        latest["same_as_prepared"] = latest["values_sha256"] == observed["values_sha256"]
        if any(counts.values()):
            latest["status"] = "different" if counts["update"] or counts["review"] else "missing"
            details = folder / "latest_differences.parquet"
            latest["differences"] = history.write_differences(connection, details)
    for layer, path in targets.items():
        history._assert_identity(path, layers[layer]["target"])
    history._assert_identity(lifecycle, identity)
    return latest


def _audit_day(lake, staging, folder, binding, pages, registered, expected_digest, attempt_run_id, cancel,
               replaces=None):
    day, operation = binding["day"], binding["operation_id"]
    run = staging / "adj_factor" / "history_refresh" / operation
    _check_path(run)
    path = folder / "result.json"
    prior = read_progress(path, binding["run_id"]) if path.exists() else {}
    if prior and ("successor" in prior or any(prior[key] != value for key, value in binding.items())):
        raise ValueError("Prior revision belongs to another plan")
    if prior.get("file_status") == "verified" and prior["latest"]["status"] == "unverified" and not expected_digest:
        raise ValueError("Recheck requires the original difference digest")
    if expected_digest is not None and (
        not prior.get("difference_sha256") or prior["difference_sha256"] != expected_digest
        or prior["file_status"] != "verified"
    ):
        raise ValueError("Recheck requires a verified publication and its difference digest")
    result = {**binding, "attempt_run_id": attempt_run_id,
              "file_status": "incomplete", "latest": {"status": "not_requested"}}
    step = "prepare"
    try:
        if day not in registered:
            raise history.AdjFactorHistoryRefreshError(f"Missing registered partition: {day}")
        if not (run / "sealed.json").exists():
            if prior.get("file_status") in ("verified", "unchanged") or expected_digest is not None:
                raise ValueError("Missing sealed evidence for published revision")
            _prepare(lake, staging, binding, pages, registered, cancel, replaces)
        record, details = read_preparation(run, lake, binding)
        result.update(details)
        if expected_digest is not None and result["difference_sha256"] != expected_digest:
            raise ValueError("Sealed differences changed")
        if record["status"] != "ready":
            result.update(file_status="blocked", reason=record["reason"])
            if "layer" in record:
                result["failed_checks"] = {record["layer"]: record["checks"]}
            elif "attempt" in record or "counts" in record:
                result["failed_checks"] = {layer: state["checks"] for layer, state in record["layers"].items()
                                           if not history._passed(state["checks"])}
            save_progress(path, result)
            return result

        step = "publish"
        if not (run / "published.json").exists():
            if expected_digest is not None or prior.get("file_status") in ("verified", "unchanged"):
                raise ValueError("Missing publication evidence for recheck")
            history.publish_history_refresh(lake=lake, staging=staging, operation_id=operation,
                                            registered=registered, cancel=cancel)
        layers = read_publications(lake, run, record)
        changed = any(state["changed"] for state in layers.values())
        result.update(file_status="verified" if changed else "unchanged", layers=layers,
                      layer_progress={layer: state["phase"] for layer, state in layers.items()})
        if prior.get("file_status") == "unchanged" or prior.get("latest", {}).get("status") in (
            "same", "different", "missing"
        ):
            if prior["layers"] != layers or prior["difference_sha256"] != result["difference_sha256"]:
                raise ValueError("Published versions changed since recheck")
            if "differences" in prior["latest"]:
                history._assert_artifact(folder / "latest_differences.parquet", prior["latest"]["differences"])
            return prior
        if changed:
            step = "recheck"
            result["latest"] = {"status": "unverified"}
            save_progress(path, result)
            result["latest"] = _recheck(lake, folder, day, layers, pages, result["observation"], cancel)
    except UnconfirmedPublication:
        raise
    except Exception as error:
        # A provider or storage failure is scoped to one target. Never persist SDK credentials.
        if prior.get("file_status") in ("verified", "unchanged") and step != "recheck":
            raise
        result.update(failed_step=step, reason=type(error).__name__)
        if step == "publish":
            result["layer_progress"] = layer_progress(lake, run, record)
        if isinstance(error, (history.AdjFactorHistoryRefreshError, FileNotFoundError)):
            result["detail"] = str(error)
    save_progress(path, result)
    return result


def _check_recovery_scope(lake, root, day, task, work):
    planned = task["planned_date"]
    path = root / "scope.json"
    if task["action"] == "prepare" and not path.exists():
        group = {d: w["interval"] for d, w in work.items() if w["original"] == task["original"]}
        with history._connect(lake) as db:
            expected = revision_targets(db, lake, history._parse_day(planned))
        if any(expected.get(d) != interval for d, interval in group.items()):
            raise ValueError("Recovery dates differ from the original calendar")
        root.mkdir(exist_ok=True)
        _checkpoint(path, {"planned_date": planned, "targets": group})
    scope = history._json(path)
    if scope["planned_date"] != planned or scope["targets"].get(day) != task["interval"]:
        raise ValueError("Recovery target differs from the original plan")


def run_revision(*, lake: Path, staging: Path, run_id: str, config: RevisionConfig,
                 pages, is_registered, progress, tracking=None) -> list[dict]:
    _check_roots(lake, staging)
    if config.manual_decision is not None:
        if (not tracking or not config.target_date or tuple(config.intervals) != INTERVALS
                or any(x is not None for x in (config.resume_run_id, config.first_planned_date,
                                               config.difference_sha256))):
            raise ValueError("A manual decision requires its own original plan and target")
        day = config.target_date
        history._parse_day(day)
        history._parse_day(config.planned_date)
        tracking.load_previous()
        tracking.check_cancel()
        tracking.begin({day: None}, config, run_id)
        result = {**revision_binding(run_id, config.planned_date, day, None),
                  "file_status": "not_requested", "latest": {"status": "not_requested"}}
        tracking.record(result)
        progress(result)
        tracking.check_cancel()
        return [result]
    if config.first_planned_date is not None and (
        config.first_planned_date != FIRST_PLANNED_DATE or config.target_date or config.resume_run_id or not tracking
    ):
        raise ValueError("The approved handoff date applies only to a regular DG revision")
    original = config.resume_run_id if config.resume_run_id is not None else run_id
    if str(UUID(original)) != original:
        raise ValueError("Invalid revision run ID")
    if tracking:
        tracking.load_previous()
    if tracking and config.resume_run_id and config.target_date:
        original = tracking.resume_original(config.target_date)
    root = staging / "adj_factor" / "revision_audit" / original
    _check_path(root)
    calendar_error = None
    try:
        targets = _scope(lake, root, config)
    except RevisionCalendarError as error:
        if tracking is None:
            raise
        targets, calendar_error = {}, str(error)
    if tracking:
        work = tracking.begin(targets, config, original, calendar_error)
        if tracking.attempt["calendar_error"]:
            raise dg.Failure(description=tracking.attempt["calendar_error"], metadata={
                "planned_date": config.planned_date, "targets": dg.MetadataValue.json([]),
                "revision_summary": dg.MetadataValue.json(tracking.finish()),
            })
    else:
        work = {day: {"original": original, "planned_date": config.planned_date, "interval": interval,
                      "difference_sha256": config.difference_sha256} for day, interval in targets.items()}
    cancel = tracking.check_cancel if tracking else history._noop
    results = []
    for day, task in work.items():
        cancel()
        history._parse_day(day)
        binding = revision_binding(task["original"], task["planned_date"], day, task["interval"])
        operation_root = root.parent / task["original"]
        folder = operation_root / day
        _check_path(folder)
        try:
            if tracking:
                tracking.verify_pending(day)
                pending = tracking.pending.get(day, {})
                review = pending.get("problems", {}).get("review")
                if review and review["original"] != task["original"]:
                    raise UnconfirmedPublication(review["reason"])
                prior = pending.get("resume", {})
                if ("publish" in pending.get("next_steps", []) or "retry_replacement" in prior) and (
                    task["original"] != prior["original"]
                ):
                    raise ValueError("Resume the unfinished publication with its original run")
            if operation_root != root:
                _check_recovery_scope(lake, operation_root, day, task, work)
            registered = {day} if is_registered(day) else set()
            if tracking and registered and task["action"] in ("publish", "resume"):
                seal = staging / "adj_factor" / "history_refresh" / binding["operation_id"] / "sealed.json"
                sealed_before = "publish" in pending.get("next_steps", []) or (
                    review and "retry_replacement" not in task
                )
                if sealed_before and not seal.exists():
                    raise UnconfirmedPublication("missing_original_seal")
                replaced = reconcile_lifecycle(tracking.instance, lake, staging, binding, cancel)
                if replaced:
                    binding = tracking.replace_operation(day, replaced)
                    operation_root = root.parent / task["original"]
                    _check_recovery_scope(lake, operation_root, day, task, work)
                    folder = operation_root / day
                    _check_path(folder)
            folder.mkdir(exist_ok=True)
            evidence = tracking.replacement_evidence(day, task) if tracking else None
            result = _audit_day(lake, staging, folder, binding, pages, registered, task["difference_sha256"],
                                run_id, cancel, evidence)
        except UnconfirmedPublication as error:
            result = {**binding, "attempt_run_id": run_id, "file_status": "blocked",
                      "latest": {"status": "not_requested"}, "failed_step": "review", "reason": str(error)}
        except (ValueError, OSError) as error:
            if not tracking:
                raise
            result = {**binding, "file_status": "incomplete", "latest": {"status": "not_requested"},
                      "failed_step": "verify_progress", "reason": type(error).__name__}
        if tracking:
            tracking.record(result)
        results.append(result)
        progress(result)
        cancel()
    return results


@dg.op(required_resource_keys={"lake_root", "tushare"}, out=dg.Out(dg.Nothing))
def raw_adj_factor_revision_audit_op(context: dg.OpExecutionContext, config: RevisionConfig):
    lake = context.resources.lake_root.root()
    staging = lake.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name

    def report(result):
        context.log.info(
            "股票复权因子复查 %s 执行 %s，文件 %s，复验 %s，差异 %s，失败步骤 %s",
            result["day"], result["operation_id"], result["file_status"], result["latest"]["status"],
            result.get("counts"), result.get("failed_step"),
        )

    tracking = RevisionTracking(context, lake, staging, config.resume_run_id or context.run_id, config.planned_date)

    def pages(day):
        return tracking.pages(lambda d: source_pages(context.resources.tushare, d), day)

    def is_registered(day):
        return context.instance.has_dynamic_partition(ADJ_FACTOR_PARTITION_SET, day)

    results = run_revision(
        lake=lake, staging=staging, run_id=context.run_id, config=config,
        pages=pages, is_registered=is_registered,
        progress=report, tracking=tracking,
    )
    review_older_dates(tracking, pages, is_registered, context.log)
    metadata = {"planned_date": config.planned_date, "targets": dg.MetadataValue.json(results),
                "revision_summary": dg.MetadataValue.json(tracking.finish())}
    if any(row["file_status"] in ("blocked", "incomplete") or row.get("failed_step") for row in results):
        raise dg.Failure(description="股票复权因子复查有未完成日期，请按原日期续跑。", metadata=metadata)
    context.add_output_metadata(metadata)
