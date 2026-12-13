"""Explicit one-day offline DC member repair. Default inspect never creates work files."""

import argparse
import json
import signal
from contextlib import nullcontext
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from shutil import disk_usage
from time import monotonic
from types import SimpleNamespace

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import dc_member_history_repair as repair
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io.dc_board_candidate import dc_board_staging_root
from orchestrator.tushare_download.download_api import TushareDownloader


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        nargs="?",
        default="inspect",
        choices=(
            "inspect",
            "prepare",
            "publish",
            "preview-events",
            "register",
            "verify",
        ),
    )
    parser.add_argument("--day", required=True, choices=tuple(repair.DAYS))
    parser.add_argument("--operation", help="Single repair ID under DC staging")
    parser.add_argument(
        "--storage", required=True, help="Expected local Postgres URL without password"
    )
    parser.add_argument("--confirm", help="Exact file or event preview digest")
    args = parser.parse_args(argv)
    if args.stage != "inspect" and (
        not args.operation
        or not args.operation.replace("-", "").replace("_", "").isalnum()
    ):
        parser.error("缺少或无效的操作编号")
    if args.stage in ("publish", "register") and not args.confirm:
        parser.error("必须确认对应步骤的预览摘要")
    return args


def execute(
    args, root, staging, db, instance, cancel, report, factory=TushareDownloader.load
):
    base = staging / "dc_member_history_repair"
    directory = base / f"run_id={args.operation}" / f"trade_date={args.day}"
    task = repair.Repair(root, directory, args.day, db, instance)
    if args.stage == "inspect":
        return task.inspect()
    repair.work.io._check_path(directory)
    writing = args.stage in ("prepare", "publish", "register")
    lock = (
        repair.work.io._writer_lock(base / "locks" / args.day)
        if writing
        else nullcontext()
    )
    with lock:
        if args.stage == "prepare":
            return task.prepare(factory, report, cancel)
        if args.stage == "publish":
            return task.publish(args.confirm, cancel)
        return task.events(args.stage, args.confirm, cancel, report)


def main():
    args = parse()
    started = monotonic()
    root = Path(paths.DEFAULT_LAKE_ROOT)
    staging = dc_board_staging_root(root)
    plan = SimpleNamespace(
        instance_home=storage._INSTANCE_HOME,
        storage_identity=dict.fromkeys(
            ("event", "run", "schedule"), storage._storage_identity(args.storage)
        ),
    )
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    def cancel():
        if stopped:
            raise InterruptedError("已停止，按原操作编号核对进度")

    def report(data):
        print(json.dumps(data, ensure_ascii=False, default=str), flush=True)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        with (
            storage.existing_event_instance(plan=plan) as instance,
            connect_configured_duckdb(temp_policy="existing_no_spill") as db,
        ):
            report(execute(args, root, staging, db, instance, cancel, report))
    finally:
        report(
            {
                "day": args.day,
                "stage": args.stage,
                "elapsed_s": monotonic() - started,
                "available_bytes": disk_usage(staging).free,
                "ru_maxrss": getrusage(RUSAGE_SELF).ru_maxrss,
            }
        )


if __name__ == "__main__":
    main()
