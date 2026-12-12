"""Explicit offline stages. Preview by default. No scheduler registration or automatic follow-up."""

import argparse
import os
import signal
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_downstream_clickhouse as ch
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minute_release as release
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_downstream_turnover as turnover
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.partitions import cn_a_stock_trade_days

STAGES = (
    "index",
    "gold",
    "publish",
    "register",
    "local",
    "prod",
    "minutes",
    "summary",
    *release.STAGES,
    *turnover.STAGES,
)


def _preview(data):
    return {"preview": data, "confirmation": work.digest(data)}


def _files(batch, items, stage, freqs, aggregate):
    result = {}
    for day, entry in items.items():
        if stage == "gold":
            targets = {a: str(fn(batch.lake, day)) for a, fn in gold.TARGET.items()}
        else:
            targets = {
                f"{layer}_stk_mins_{f}m": str(fn(batch.lake, f, day))
                for f in freqs
                for layer, fn in (
                    ("raw", paths.raw_stk_mins_path),
                    ("silver", paths.silver_stk_mins_path),
                )
            }
        result[day] = {
            "input": work.digest(entry),
            "targets": {
                a: {"path": p, "version": work.io._identity(Path(p))}
                for a, p in targets.items()
            },
            "daily_bytes": entry["version"][2],
            "daily_rows": entry["total"],
            "added": len(entry["impact"]["codes"]),
            "frozen": entry["frozen"],
            "checks": {a: list(names) for a, names in gold.CHECKS.items()}
            if stage == "gold"
            else list(minutes.SILVER_STK_MINS_CHECK_NAMES),
        }
    return {
        "stage": stage,
        "operation": batch.operation,
        "days": result,
        "source_requests": 0,
        "events": 0,
        "candidate_only": True,
        "aggregate": aggregate,
        "frequencies": list(freqs),
    }


def _summary(batch, items):
    output = {}
    for day, entry in items.items():
        states = {}
        for a in gold.CHECKS:
            directory = batch.directory / day / a
            if not (directory / "file.json").exists():
                states[a] = "pending"
                continue
            r = gold.receipt(batch, day, entry, a)
            path = directory / "events.json"
            event = work.read_json(path) if path.exists() else {}
            states[a] = (
                "verified"
                if event.get("verified") and event["receipt"] == work.digest(r)
                else r["status"]
            )
        for asset in ch.JOBS:
            path = batch.directory / day / asset / "sync.json"
            states[asset] = (
                work.read_json(path)["status"] if path.exists() else "pending"
            )
        for freq in minutes.recovery.FREQS:
            pointer = batch.directory / day / "minutes" / str(freq) / "latest.json"
            key = f"minutes_{freq}"
            if not pointer.exists():
                states[key] = "pending"
                continue
            item = work.read_json(pointer)
            r = work.read_json(pointer.parent / item["input"] / "result.json")
            work.require_confirmation(r, item["digest"])
            states[key] = {
                "status": release.summary(pointer.parent / item["input"], r),
                "remaining": r["pending"],
                "added": r["rows"],
                "frozen": r["frozen"],
            }
        output[day] = states
    return {"operation": batch.operation, "days": output}


def _serving(args, stack, instance, batch, items, cancel):
    asset = ch.LOCAL if args.stage == "local" else ch.PROD
    if args.apply and len(items) != 1:
        raise ValueError("ClickHouse 作业逐日提交或恢复")
    clients = {}
    for target in [ch.LOCAL, ch.PROD] if asset == ch.PROD else [ch.LOCAL]:
        prefix = "CLICKHOUSE_" if target == ch.LOCAL else "PROD_CLICKHOUSE_"
        config = {
            k: os.environ[prefix + k.upper()]
            for k in ("host", "port", "user", "password", "database")
        }
        config["port"] = int(config["port"])
        resource = ch.serving.ClickhouseResource(**config)
        clients[target] = stack.enter_context(resource.get_connection())
    view = ch.preview(instance, batch, items, clients, asset)
    if not args.apply:
        return {d: _preview(v) for d, v in view.items()}

    def submit(job, tags):
        from dagster_graphql import DagsterGraphQLClient

        client = DagsterGraphQLClient("127.0.0.1", port_number=args.port)
        return client.submit_job_execution(
            job,
            repository_location_name=args.location,
            repository_name=args.repository,
            tags=tags,
        )

    return ch.advance(
        instance, submit, batch, next(iter(view.values())), args.confirm, cancel
    )


def review_scope(args, batch, instance):
    """Use the reviewed workspace inventory, never evaluate sensors in a preview."""
    review = work.read_json(Path(args.environment_reviewed))
    if (
        review["operation"] != batch.operation
        or review["storage"] != batch.storage_id
        or review["stage"] != args.stage
        or review["dates"] != list(batch.dates)
        or review["confirmation"] != args.confirm
        or review["conflicts"]
    ):
        raise ValueError("工作区核实记录不适用于本次执行或存在冲突")
    if args.stage == "index":
        selected = set()
    elif args.stage in turnover.STAGES:
        selected = {turnover.ASSET, turnover.SERVING}
    elif args.stage == "minutes" or args.stage in release.STAGES:
        selected = {
            f"{layer}_stk_mins_{f}m" for f in args.freq for layer in ("raw", "silver")
        }
    elif args.stage in ("local", "prod"):
        selected = {ch.LOCAL if args.stage == "local" else ch.PROD}
    else:
        selected = set(gold.CHECKS)
    producers = review["producers"]
    if selected - set(work.eligible_assets(producers, review["active_jobs"])):
        raise ValueError("包含无运行中生产入口的数据集")
    jobs = {job for a in selected for job in producers[a]}
    if args.stage in ("local", "prod"):
        if ch.JOBS[next(iter(selected))] not in jobs:
            raise ValueError("原生作业与工作区不一致")
        jobs.update(ch.JOBS.values())
    if instance is not None:
        import dagster as dg

        active = [
            dg.DagsterRunStatus.QUEUED,
            dg.DagsterRunStatus.STARTING,
            dg.DagsterRunStatus.STARTED,
            dg.DagsterRunStatus.CANCELING,
        ]
        for run in instance.get_runs(filters=dg.RunsFilter(statuses=active)):
            if run.job_name not in jobs and not any(
                k.to_user_string() in selected for k in run.asset_selection or ()
            ):
                continue
            day = run.tags.get("dagster/partition")
            if day and day not in batch.dates:
                continue
            if (
                args.stage in ("local", "prod")
                and run.tags.get("repair/operation") == batch.operation
                and day
            ):
                path = batch.directory / day / next(iter(selected)) / "sync.json"
                if (
                    run.job_name == ch.JOBS[next(iter(selected))]
                    and path.exists()
                    and work.read_json(path).get("tags")
                    and work.read_json(path)["tags"].items() <= run.tags.items()
                ):
                    continue
            raise ValueError(f"相关运行或排队任务尚未结束 {run.run_id}")
    record = batch.directory / "reviews" / args.stage / (work.digest(review) + ".json")
    if not record.exists():
        work.checkpoint(record, review)
    return review


def execute(args, cancel, report=work.daily._print):
    pilot_pages = getattr(args, "pilot_pages", None)
    if args.stage in turnover.STAGES and (
        tuple(args.freq) != turnover.FREQS
        or args.aggregate
        or getattr(args, "pages", None)
    ):
        raise ValueError("成交额只使用已发布的五频分钟输入")
    if args.stage in release.STAGES and (
        tuple(args.freq) != minutes.recovery.FREQS
        or args.aggregate
        or getattr(args, "pages", None)
    ):
        raise ValueError("发布只接受已验证的全部五频分钟候选")
    if pilot_pages and (
        args.stage != "minutes" or args.aggregate or getattr(args, "pages", None)
    ):
        raise ValueError("三日试点缓存只允许单独用于分钟候选")
    root, staging = Path(paths.DEFAULT_LAKE_ROOT), Path(paths.DEFAULT_LAKE_STAGING_ROOT)
    for p in (root, staging):
        work.io._check_path(p)
        if not p.is_dir():
            raise FileNotFoundError(p)
    if args.apply and not (args.environment_reviewed and args.confirm):
        raise ValueError("写入前必须核实工作区、生产入口、并发与外发风险并确认预览")
    sid = storage._storage_identity(args.storage)
    batch = work.Batch(root, staging, args.operation, sid, tuple(args.dates))
    if args.stage == "index":
        if not args.apply:
            return _preview(batch.index())
        review_scope(args, batch, None)
        return {"plan": batch.prepare(args.confirm)}
    if not args.plan:
        raise ValueError("缺少已冻结计划摘要")
    items = batch.inputs(args.plan)
    if args.stage == "summary":
        return _summary(batch, items)
    with ExitStack() as stack:
        if args.apply:
            stack.enter_context(work.io._writer_lock(batch.directory))
        cancel()
        if args.stage != "minutes":
            instance = stack.enter_context(
                storage.existing_event_instance(
                    plan=SimpleNamespace(
                        instance_home=storage._INSTANCE_HOME,
                        storage_identity=dict.fromkeys(
                            ("event", "run", "schedule"), sid
                        ),
                    )
                )
            )
            registered = set(
                instance.get_dynamic_partitions(cn_a_stock_trade_days.name)
            )
            if not set(items) <= registered:
                raise ValueError("未登记的股票交易日")
        review = {}
        if args.apply:
            review = review_scope(
                args, batch, None if args.stage == "minutes" else instance
            )
        if args.stage in turnover.STAGES:
            db = stack.enter_context(
                connect_configured_duckdb(temp_policy="existing_no_spill")
            )
            pilot = turnover.Pilot(instance, batch, items, db, cancel, report)
            return pilot.execute(
                args.stage,
                args.apply,
                args.confirm,
                reviewed=review.get("prod_preview"),
            )
        if args.stage in release.STAGES:
            db = stack.enter_context(
                connect_configured_duckdb(temp_policy="existing_no_spill")
            )
            pilot = release.Release(instance, batch, items, db, cancel)
            if args.stage == "publish-minutes":
                view = pilot.publication()
                if not args.apply:
                    return _preview(view)
                work.require_confirmation(view, args.confirm)
                return pilot.publish(view, report)
            if not args.apply:
                return _preview(pilot.inspect()[0])
            return pilot.register(args.confirm, report)
        if args.stage in ("local", "prod"):
            return _serving(args, stack, instance, batch, items, cancel)
        if args.stage == "publish":
            if not args.apply:
                return _preview(delivery.publication_view(instance, batch, items))
            return delivery.publish(
                instance, batch, items, args.confirm, cancel, report
            )
        if args.stage == "register":
            if not args.apply:
                return _preview(delivery.inspect(instance, batch, items)[0])
            return delivery.register(
                instance, batch, items, args.confirm, cancel, report
            )
        freqs = tuple(sorted(set(args.freq))) if args.stage == "minutes" else ()
        view = _files(batch, items, args.stage, freqs, args.aggregate)
        pages = ()
        pilot = None
        if pilot_pages:
            manifest = work.read_json(pilot_pages)
            pilot = minutes.PilotPages(batch, view, manifest)
            view["pilot_pages_sha256"] = work.digest(manifest)
        if getattr(args, "pages", None):
            if args.stage != "minutes" or len(items) != 1 or len(freqs) != 1:
                raise ValueError("复用来源需明确单日单频率")
            pages = work.read_json(args.pages)
            for page in pages:
                minutes.recovery.bounded_path(page["path"], batch.staging)
            view["source_pages"] = pages
        if not args.apply:
            return _preview(view)
        work.require_confirmation(view, args.confirm)
        if pilot:
            saved = (
                batch.directory
                / "reviews"
                / "minutes"
                / ("pilot-" + view["pilot_pages_sha256"] + ".json")
            )
            if not saved.exists():
                work.checkpoint(saved, manifest)
            else:
                work.require_confirmation(
                    work.read_json(saved), view["pilot_pages_sha256"]
                )
        db = stack.enter_context(
            connect_configured_duckdb(temp_policy="existing_no_spill")
        )

        def check(day):
            work.unchanged(
                {p["path"]: p["version"] for p in view["days"][day]["targets"].values()}
            )

        if args.stage == "gold":

            def prepare(day):
                check(day)
                return gold.prepare(db, batch, day, items[day], registered, cancel)

            return work.run_units("gold", items, prepare, cancel, report)
        current = None

        def build(key):
            nonlocal current
            day, freq = key
            if current is None or current.day != day:
                check(day)
                current = minutes.MinuteDay(db, batch, day, items[day], pilot=pilot)
            result = current.build(freq, cancel, aggregate=args.aggregate, pages=pages)
            pointer = current.directory / str(freq) / "latest.json"
            value = {
                "input": result["input"],
                "digest": work.digest(
                    {k: v for k, v in result.items() if k != "skipped"}
                ),
            }
            if not pointer.exists() or work.read_json(pointer) != value:
                work.checkpoint(pointer, value)
            return result

        return work.run_units(
            "minutes", [(d, f) for d in items for f in freqs], build, cancel, report
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES, nargs="?", default="index")
    parser.add_argument("--operation", required=True)
    parser.add_argument("--storage", required=True)
    parser.add_argument("--dates", nargs="+", required=True)
    parser.add_argument("--plan")
    parser.add_argument("--confirm")
    parser.add_argument(
        "--environment-reviewed",
        type=Path,
        help="Verified workspace review JSON for this exact stage and preview",
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--freq",
        type=int,
        nargs="+",
        choices=minutes.recovery.FREQS,
        default=minutes.recovery.FREQS,
    )
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument(
        "--pilot-pages", type=Path, help="三日试点已核实的分钟来源和原文件版本清单"
    )
    parser.add_argument(
        "--pages",
        type=Path,
        help="Reviewed cached Raw page manifests for one date/frequency",
    )
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--location", default="orchestrator")
    parser.add_argument("--repository", default="__repository__")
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
