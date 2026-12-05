"""Plan and publish bounded history, or separately preview and register Dagster events."""

import argparse
import json
import signal
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import dagster as dg

from orchestrator.defs.bootstrap.limit_list_d_history import (
    audit_history,
    capture_month,
    deliver_day,
    plan_history,
)
from orchestrator.defs.bootstrap.limit_list_d_history_events import reconcile_events
from orchestrator.defs.duckdb_connection import (
    DEFAULT_DUCKDB_CONNECTION_SETTINGS,
    connect_configured_duckdb,
)
from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListStore,
    save_record,
)
from orchestrator.defs.resources import LakeRootResource, ProdPostgresResource


def positive(value):
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("预算必须为正整数")
    return parsed


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--operation", required=True)
    commands = cli.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--start", required=True)
    plan.add_argument("--end-exclusive", required=True)
    plan.add_argument("--max-days", type=positive, required=True)
    plan.add_argument("--freeze", action="store_true")
    publish = commands.add_parser("publish")
    publish.add_argument("--day", action="append", required=True)
    publish.add_argument("--max-month-rows", type=positive, required=True)
    publish.add_argument("--max-month-bytes", type=positive, required=True)
    publish.add_argument("--max-day-bytes", type=positive, required=True)
    publish.add_argument("--statement-timeout-ms", type=positive, required=True)
    publish.add_argument("--spill-bytes", type=positive, required=True)
    commands.add_parser("audit")
    events = commands.add_parser("events")
    events.add_argument("--day", action="append", required=True)
    event_action = events.add_mutually_exclusive_group()
    event_action.add_argument("--freeze", action="store_true")
    event_action.add_argument("--apply", action="store_true")
    return cli


def _publish(db, store, args, plan, cancelled):
    days = sorted(set(args.day))
    if not set(days) <= set(plan["days"]):
        raise LimitListError("选择的发布日期超出历史冻结范围")
    resource = ProdPostgresResource()
    selected_month = None
    result = {}
    for day in days:
        month = day[:7]
        if month != selected_month:
            prod, capture = capture_month(
                db,
                store,
                args.operation,
                plan,
                month,
                resource,
                max_rows=args.max_month_rows,
                max_bytes=args.max_month_bytes,
                timeout_ms=args.statement_timeout_ms,
                cancelled=cancelled,
            )
            selected_month = month
        result[day] = deliver_day(
            db,
            store,
            args.operation,
            plan,
            prod,
            capture,
            day,
            max_bytes=args.max_day_bytes,
            cancelled=cancelled,
        )
    return result


def main():
    args = parser().parse_args()
    stopped = Event()

    def cancel(_signal, _frame):
        stopped.set()

    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    lake_root = LakeRootResource()
    lake_root.ensure_available_for_run()
    store = LimitListStore(lake_root.root())
    path = store.operation(args.operation) / "plan.json"
    with TemporaryDirectory(prefix="dg-limit-list-d-", dir="/private/tmp") as scratch:
        settings = replace(
            DEFAULT_DUCKDB_CONNECTION_SETTINGS, temp_directory=Path(scratch)
        )
        connection = (
            store.connect(args.operation, spill_bytes=args.spill_bytes)
            if args.command == "publish"
            else connect_configured_duckdb(settings, temp_policy="existing_no_spill")
        )
        with connection as db:
            if args.command == "plan":
                result = plan_history(
                    db, store, args.start, args.end_exclusive, args.max_days
                )
                if args.freeze:
                    with store.lock(f"plan-{args.operation}"):
                        if path.exists():
                            raise LimitListError("历史操作已冻结，须使用原计划续跑")
                        save_record(path, result)
            else:
                plan = json.loads(path.read_text())
                if args.command == "publish":
                    result = _publish(db, store, args, plan, stopped.is_set)
                elif args.command == "audit":
                    result = audit_history(db, store, args.operation, plan)
                else:
                    result = _events(db, store, args, plan, stopped.is_set)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == "audit" and not result["ready"]:
        raise SystemExit(1)


def _events(db, store, args, plan, cancelled):
    days = sorted(set(args.day))
    batch = sha256(",".join(days).encode()).hexdigest()
    manifest = store.operation(args.operation) / "events" / f"{batch}.json"
    approved = None
    if args.apply:
        if not manifest.is_file():
            raise LimitListError("请先 dry-run 并冻结该批事件清单")
        record = json.loads(manifest.read_text())
        if record["days"] != days:
            raise LimitListError("事件日期与冻结清单不符")
        approved = record["pending"]
    with dg.DagsterInstance.get() as instance:
        result = reconcile_events(
            db,
            instance,
            store,
            args.operation,
            plan,
            days,
            apply=args.apply,
            approved=approved,
            cancelled=cancelled,
        )
    if args.freeze:
        with store.lock(f"events-{batch}"):
            if manifest.exists():
                raise LimitListError("该批已冻结，请按原清单续跑")
            save_record(manifest, {"days": days, "pending": result})
    return result


if __name__ == "__main__":
    main()
