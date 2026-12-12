"""Manual stock daily repair. No scheduled entry point and no implicit follow-up actions."""

import argparse
import json
import signal
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.bootstrap import stock_daily_history_files as files
from orchestrator.defs.bootstrap import stock_daily_history_plan as plan
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.checks.stock_partition_checks import stock_partition_result
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io.stock_silver_publication import _check_path, _writer_lock
from orchestrator.defs.partitions import cn_a_stock_trade_days

SAMPLES = (*plan.PILOT, "2025-04-30", "2025-06-10", "2014-01-02", "2018-08-28")


def now():
    return datetime.now(events.SHANGHAI)


def _print(value):
    print(json.dumps(value, sort_keys=True, ensure_ascii=False), flush=True)


def file_preview(root, staging, operation, sha, items, batch):
    actions = {}
    pending = []
    for day in items:
        inputs = files.files(root, day)
        receipt = files.read_receipt(staging, inputs["old"], operation, sha, day)
        status = receipt["status"] if receipt else "new"
        action = actions[day] = {
            "status": status,
            "target": str(inputs["old"]),
            "expected": len(items[day]["codes"]),
        }
        if status in ("promoted", "equivalent"):
            action["version"] = files.verify_target(receipt)
            continue
        if (
            status == "promoting"
            and files.required_version(inputs["old"])[:4]
            == receipt["candidate_identity"][:4]
        ):
            action["status"] = "recover"
            action["previous"] = receipt["history"]["previous"]
            continue
        pending.append(day)
        action["versions"] = {
            str(path): files.required_version(path) for path in inputs.values()
        }
        batch.load("basic", inputs["basic"], action["versions"][str(inputs["basic"])])
    prior = events.prior_events(batch.instance, pending)
    for day in pending:
        actions[day]["previous"] = prior[day]
    return {"plan": sha, "dates": actions}


def publish_batch(
    root,
    directory,
    operation,
    preview,
    fragment,
    version,
    items,
    batch,
    registered,
    cancel,
):
    for index, (day, action) in enumerate(preview["dates"].items()):
        cancel()
        started = monotonic()
        status = action["status"]
        repair = None
        progress = {
            "day": day,
            "stage": "files",
            "remaining": len(items) - index - 1,
            "added": 0,
        }
        try:
            if status in ("promoted", "equivalent"):
                progress.update(status="skipped", existing=status)
                path = directory / f"progress-{day}.json"
                if not path.exists() or plan.read_json(path)["status"] in (
                    "cancelled",
                    "failed",
                ):
                    receipt = files.read_receipt(
                        directory.parents[1],
                        Path(action["target"]),
                        operation,
                        preview["plan"],
                        day,
                    )
                    if (
                        receipt is None
                        or files.verify_target(receipt) != action["version"]
                    ):
                        raise ValueError(f"{day} 已完成文件或回执已变化")
                    result = receipt["result"]
                    plan.save(
                        path,
                        dict(
                            progress,
                            status=status,
                            recovered=True,
                            updated=now().isoformat(),
                            failures=result["failures"],
                            added=len(result["codes"]),
                            impact=result.get("downstream"),
                            decodes=0,
                        ),
                    )
                continue
            repair = files.RepairDay(
                root,
                day,
                items[day],
                preview["plan"],
                fragment,
                version,
                batch,
                registered,
                now().date().isoformat(),
                action["previous"],
                cancel,
                action.get("versions"),
            )
            result = repair.publish(operation)
            progress.update(
                status="equivalent" if result["equivalent"] else "promoted",
                added=len(result["codes"]),
                failures=result["failures"],
            )
            if not result["equivalent"]:
                progress["impact"] = result["downstream"]
        except (Exception, KeyboardInterrupt) as exc:
            progress.update(
                status="cancelled"
                if isinstance(exc, (InterruptedError, KeyboardInterrupt))
                else "failed",
                reason=str(exc),
                remaining=len(items) - index,
            )
            raise
        finally:
            progress.update(updated=now().isoformat(), seconds=monotonic() - started)
            if repair is not None:
                progress.update(
                    decodes=len(repair.reads),
                    sizes=repair.reads,
                    snapshots=dict(batch.reads),
                )
            if progress.get("status") != "skipped":
                plan.save(directory / f"progress-{day}.json", progress)
            _print({k: v for k, v in progress.items() if k != "impact"})
        cancel()


def confirmed_receipts(root, staging, operation, sha, items):
    result = {}
    for day, item in items.items():
        receipt = files.read_receipt(
            staging, paths.silver_stock_daily_path(root, day), operation, sha, day
        )
        if not receipt or receipt["status"] != "promoted":
            raise ValueError(f"{day} 未发布或等价文件来源待确认")
        output = receipt["result"]
        if (
            output["codes"] != item["codes"]
            or output["total"] != item["total"]
            or output["downstream"]["codes"] != item["codes"]
        ):
            raise ValueError(f"{day} 发布结果与批准清单不一致")
        result[day] = receipt
    return result


def verified_dates(directory, sha):
    path = directory / "verified.json"
    if not path.exists():
        return {}
    value = plan.read_json(path)
    if value["plan"] != sha:
        raise ValueError("验收进度与计划不一致")
    return value["days"]


def enforce_order(days, frozen, verified):
    if not set(days) <= set(plan.PILOT) and set(plan.PILOT) - verified.keys():
        raise ValueError("先完成三日试点并验收")
    if min(days) < plan.PRIORITY and any(
        day >= plan.PRIORITY and day not in verified
        for month in frozen["months"].values()
        for day in month["dates"]
    ):
        raise ValueError("先完成优先批次并验收")


def summarize(root, staging, directory, operation, sha, frozen):
    """Check compact receipts, not millions of quotes or unbounded event history."""
    verified = verified_dates(directory, sha)
    totals = {
        "added": 0,
        "verified": 0,
        "equivalent_pending": 0,
        "pending": 0,
        "files": 0,
    }
    expected = set()
    for month in frozen["months"].values():
        _, _, items = plan.read_batch(directory, frozen, list(month["dates"]))
        expected.update(items)
        for day, item in items.items():
            target = paths.silver_stock_daily_path(root, day)
            value = files.read_receipt(staging, target, operation, sha, day)
            if not value or value["status"] not in ("promoted", "equivalent"):
                if day in verified:
                    raise ValueError(f"{day} 发布回执丢失")
                totals["pending"] += 1
                continue
            files.verify_target(value)
            if value["status"] == "equivalent":
                totals["equivalent_pending"] += len(item["codes"])
                continue
            output = value["result"]
            if (
                output["codes"] != item["codes"]
                or output["total"] != item["total"]
                or output["downstream"]["codes"] != item["codes"]
            ):
                raise ValueError(f"{day} 实际新增键与清单不一致")
            totals["files"] += 1
            totals["added"] += len(output["codes"])
            if day in verified:
                event = plan.read_json(directory / f"events-{day}.json")
                if (
                    not event["verified"]
                    or event["receipt"] != plan.digest(value)
                    or event["current"] != verified[day]
                    or set(event["checks"]) != set(events.CHECKS)
                ):
                    raise ValueError(f"{day} 事件回执不一致")
                totals["verified"] += 1
    if verified.keys() - expected:
        raise ValueError("清单外验收记录")
    return dict(
        totals,
        expected_dates=len(expected),
        complete=totals["verified"] == len(expected),
    )


def execute(args, cancel):
    root, staging = Path(paths.DEFAULT_LAKE_ROOT), Path(paths.DEFAULT_LAKE_STAGING_ROOT)
    for path in (root, staging):
        _check_path(path)
        if not path.is_dir():
            raise FileNotFoundError(path)
    directory = plan.work_directory(staging, args.operation)
    storage_id = storage._storage_identity(args.storage)
    instance_plan = SimpleNamespace(
        instance_home=storage._INSTANCE_HOME,
        storage_identity=dict.fromkeys(("event", "run", "schedule"), storage_id),
    )
    if args.action == "prepare":
        if args.confirm != plan.ARCHIVE_SHA:
            raise ValueError("准备计划必须确认原始审计包摘要")
        storage._instance_configuration(instance_plan)
        with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
            return {"plan": plan.prepare(db, directory, storage_id)}
    frozen = plan.read_json(directory / "plan.json")
    plan.verify_plan(frozen, directory, storage_id)
    if args.plan != plan.digest(frozen):
        raise ValueError("必须指定并确认计划摘要")
    if args.action == "summary":
        return summarize(root, staging, directory, args.operation, args.plan, frozen)
    fragment, version, items = plan.read_batch(directory, frozen, args.dates)
    mutate = args.action in ("publish", "register")
    if mutate and (not args.confirm or not args.environment_reviewed):
        raise ValueError(
            "提交前须核实实例、代码版本、同日写者与下游自动化，并确认预览摘要"
        )
    with (
        _writer_lock(directory) if mutate else nullcontext(),
        storage.existing_event_instance(plan=instance_plan) as instance,
    ):
        verified = verified_dates(directory, args.plan)
        if mutate:
            enforce_order(items, frozen, verified)
        registered = set(instance.get_dynamic_partitions(cn_a_stock_trade_days.name))
        for day in items:
            if not stock_partition_result(
                day, registered, now().date().isoformat()
            ).passed:
                raise ValueError(f"{day} 分区未登记或不符合日期要求")
        cancel()
        if args.action in ("preview", "publish"):
            with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
                batch = files.Snapshots(db, instance, max(items))
                preview = file_preview(
                    root, staging, args.operation, args.plan, items, batch
                )
                if not mutate:
                    return dict(preview, confirmation=plan.digest(preview))
                if args.confirm != plan.digest(preview):
                    raise ValueError("文件预览已变化")
                publish_batch(
                    root,
                    directory,
                    args.operation,
                    preview,
                    fragment,
                    version,
                    items,
                    batch,
                    registered,
                    cancel,
                )
                return {"processed": list(items), "snapshot_reads": batch.reads}
        receipts = confirmed_receipts(root, staging, args.operation, args.plan, items)
        if not mutate:
            pending, _ = events.inspect_events(instance, directory, receipts)
            return {"pending": pending, "confirmation": plan.digest(pending)}
        confirmed = events.register(
            instance, directory, receipts, args.confirm, cancel, samples=SAMPLES
        )
        verified.update({d: item["current"] for d, item in confirmed.items()})
        plan.save(directory / "verified.json", {"plan": args.plan, "days": verified})
        return {"confirmed": confirmed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="preview",
        choices=(
            "prepare",
            "preview",
            "publish",
            "preview-events",
            "register",
            "summary",
        ),
    )
    parser.add_argument("--operation", required=True)
    parser.add_argument(
        "--storage",
        required=True,
        help="Approved local PostgreSQL identity, without credentials",
    )
    parser.add_argument("--plan")
    parser.add_argument("--dates", nargs="+", default=[])
    parser.add_argument("--confirm")
    parser.add_argument("--environment-reviewed", action="store_true")
    args = parser.parse_args()
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    def cancel():
        if stopped:
            raise InterruptedError("已取消，不领取下一项")

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    _print(execute(args, cancel))


if __name__ == "__main__":
    main()
