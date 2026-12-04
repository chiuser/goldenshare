"""Explicit plan, file and independently authorized event commands."""

import argparse
import json
import signal
from threading import Event

import dagster as dg
import duckdb

from orchestrator.defs.bootstrap.stk_limit_history import (
    audit_history,
    capture_batch,
    deliver_day,
    plan_history,
)
from orchestrator.defs.bootstrap.stk_limit_history_events import reconcile_events
from orchestrator.defs.io.stk_limit import (
    StkLimitInvalid,
    StkLimitStore,
    file_hash,
    save_receipt,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.stk_limit import FIRST_DAY


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--start", required=True)
    plan.add_argument("--end-exclusive", required=True)
    plan.add_argument("--max-days", required=True, type=int)
    plan.add_argument("--freeze", action="store_true")
    publish = commands.add_parser("publish")
    publish.add_argument("--day", action="append", required=True)
    publish.add_argument("--fetch-size", type=int, required=True)
    publish.add_argument("--max-rows", type=int, required=True)
    publish.add_argument("--max-capture-bytes", type=int, required=True)
    publish.add_argument("--spill-bytes", type=int, required=True)
    publish.add_argument("--statement-timeout-ms", type=int, required=True)
    commands.add_parser("audit")
    events = commands.add_parser("events")
    events.add_argument("--day", action="append", required=True)
    events.add_argument("--apply", action="store_true")
    return parser


def main():
    args = cli().parse_args()
    stopped = Event()

    def cancel(_number, _frame):
        stopped.set()

    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    lake_root = LakeRootResource()
    lake_root.ensure_available_for_run()
    store = StkLimitStore(lake_root.root())
    directory = store.work(args.operation, FIRST_DAY, "raw").parents[1]
    path = directory / "plan.json"
    audit_path = directory / "audit.json"
    connection = (
        store.connect(args.operation, FIRST_DAY, "raw", spill_bytes=args.spill_bytes)
        if args.command == "publish"
        else duckdb.connect(
            ":memory:",
            config={
                "max_temp_directory_size": "0B",
                "autoload_known_extensions": "false",
                "autoinstall_known_extensions": "false",
            },
        )
    )
    with dg.DagsterInstance.get() as instance, connection as db:
        if args.command == "plan":
            result = plan_history(
                db,
                store,
                instance,
                args.start,
                args.end_exclusive,
                max_days=args.max_days,
            )
            if args.freeze:
                directory.mkdir(parents=True, exist_ok=False)
                save_receipt(path, result)
        else:
            plan = json.loads(path.read_text())
            if (
                file_hash(silver_trade_calendar_path(store.root))
                != plan["calendar_sha256"]
            ):
                raise StkLimitInvalid("交易日历已变化，请核对历史冻结范围")
            if args.command == "publish":
                if not set(args.day) <= set(plan["days"]):
                    raise StkLimitInvalid("选择的日期超出批准历史范围")
                # A batch lock keeps capture seals consistent even for separate date invocations.
                with store.lock(plan["days"][0]):
                    prod = capture_batch(
                        db,
                        store,
                        args.operation,
                        plan,
                        fetch_size=args.fetch_size,
                        max_rows=args.max_rows,
                        max_capture_bytes=args.max_capture_bytes,
                        timeout_ms=args.statement_timeout_ms,
                        cancelled=stopped.is_set,
                    )
                result = [
                    deliver_day(
                        db,
                        store,
                        args.operation,
                        plan,
                        prod,
                        day,
                        cancelled=stopped.is_set,
                    )
                    for day in sorted(set(args.day))
                ]
            elif args.command == "audit":
                result = audit_history(db, store, args.operation, plan)
                save_receipt(
                    audit_path, {"plan_sha": file_hash(path), "days": list(result)}
                )
            else:
                audited = json.loads(audit_path.read_text())
                if audited["plan_sha"] != file_hash(path) or not set(args.day) <= set(
                    audited["days"]
                ):
                    raise StkLimitInvalid("事件范围未通过对应文件验收")
                result = reconcile_events(
                    instance,
                    store,
                    args.operation,
                    plan,
                    args.day,
                    apply=args.apply,
                    cancelled=stopped.is_set,
                )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
