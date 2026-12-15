"""Offline early Gold only. A preview never creates staging files or reports events."""

import argparse
import os
import signal
from contextlib import ExitStack
from pathlib import Path
from shutil import disk_usage
from types import SimpleNamespace

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_cli as daily_cli
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.bootstrap import wealth_market_turnover_early_history as history
from orchestrator.defs.duckdb_connection import connect_configured_duckdb


def execute(args, cancel, report=work.daily._print):
    if args.apply and (
        args.stage == "summary" or not args.confirm or not args.environment_reviewed
    ):
        raise ValueError("提交仅限已确认且已核实工作区的单一写入阶段")
    if not args.apply and args.confirm:
        raise ValueError("只读预览不接受提交摘要")
    root, staging = Path(paths.DEFAULT_LAKE_ROOT), Path(paths.DEFAULT_LAKE_STAGING_ROOT)
    for p in (root, staging):
        work.io._check_path(p)
        if not p.is_dir():
            raise FileNotFoundError(p)
    sid = storage._storage_identity(args.storage)
    if args.months:
        if args.stage != "summary" or args.dates or args.plan or args.operation:
            raise ValueError("月份清单仅用于只读汇总")
        results = []
        for part in work.read_json(args.months):
            cancel()
            _, batch, _ = history.open_month(
                root, staging, sid, part["dates"], part["plan"]
            )
            results.append(history.summary(batch, part["plan"]))
        return history.reconcile_months(results)
    if not args.plan or not args.dates:
        raise ValueError("缺少月计划或日期")
    parent, batch, items = history.open_month(root, staging, sid, args.dates, args.plan)
    if args.operation != batch.operation:
        raise ValueError(f"本月执行号必须为 {batch.operation}")
    if args.stage == "summary":
        return history.summary(batch, args.plan)
    with ExitStack() as stack:
        cancel()
        instance = stack.enter_context(
            storage.existing_event_instance(
                plan=SimpleNamespace(
                    instance_home=storage._INSTANCE_HOME,
                    storage_identity=dict.fromkeys(("event", "run", "schedule"), sid),
                )
            )
        )
        if args.apply:
            if root.stat().st_dev != staging.stat().st_dev or not os.access(
                staging, os.W_OK
            ):
                raise ValueError("暂存与正式目录的挂载或权限不符")
            if args.stage == "publish":
                for day in batch.dates:
                    if not os.access(
                        paths.gold_wealth_market_turnover_path(root, day).parent,
                        os.W_OK,
                    ):
                        raise ValueError(f"{day} 正式目录不可写")
            stack.enter_context(work.io._writer_lock(batch.directory))
            daily_cli.review_scope(
                args, batch, instance, stack, report, selected_assets={history.ASSET}
            )
            daily_cli._observe_stage(batch, args.stage, stack, report)
        db = None
        if args.stage == "candidate":
            db = stack.enter_context(
                connect_configured_duckdb(temp_policy="existing_no_spill")
            )
            db.execute("SET enable_external_file_cache=false")
        repair = history.EarlyHistory(
            db, instance, parent, batch, items, args.plan, cancel, report
        )
        result = repair.execute(args.stage, args.confirm if args.apply else None)
        if not args.apply:
            result["staging_free_bytes"] = disk_usage(staging).free
            result["operation"] = batch.operation
            result["active_runs"] = daily_cli.review_runs(
                batch,
                instance,
                {"gold_wealth_market_turnover_update_job"},
                {history.ASSET, history.turnover.SERVING, *history.SILVER},
            )
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=("candidate", "publish", "register", "summary")
    )
    parser.add_argument("--dates", nargs="+")
    parser.add_argument("--storage", required=True)
    parser.add_argument("--plan")
    parser.add_argument("--operation", help="单月执行号 early-turnover-YYYYMM")
    parser.add_argument(
        "--months", type=Path, help="只读总验收的月份列表，每项含 dates 和 plan"
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm")
    parser.add_argument("--environment-reviewed", type=Path)
    args = parser.parse_args(argv)
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    def cancel():
        if stopped:
            raise InterruptedError("取消后不再领取新工作")

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    work.daily._print(execute(args, cancel))


if __name__ == "__main__":
    main()
