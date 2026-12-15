"""Explicit offline stages. Preview by default. No scheduler registration or automatic follow-up."""

import argparse
import os
import signal
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from shutil import disk_usage
from sys import platform
from time import monotonic
from types import SimpleNamespace

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_downstream_clickhouse as ch
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minute_release as release
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_downstream_moneyflow as flow
from orchestrator.defs.bootstrap import stock_daily_downstream_turnover as turnover
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.run_contracts.moneyflow import (
    MONEYFLOW_DUCKDB_MEMORY_LIMIT,
    MONEYFLOW_DUCKDB_THREADS,
)

STAGES = (
    "index",
    "gold",
    "publish",
    "register",
    "local",
    "prod",
    "minutes",
    "summary",
    "moneyflow",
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


def _candidate_preview(batch, view, items):
    result = _preview(view)
    if batch.monthly:
        sizes = (
            {
                str(paths.silver_stock_daily_path(batch.lake, d)): v["version"][2]
                for d, v in items.items()
            }
            if view["stage"] == "gold"
            else {}
        )
        for d, row in view["days"].items():
            for value in row["targets"].values():
                if value["version"]:
                    sizes[value["path"]] = value["version"][2]
            if view["stage"] == "minutes":
                for path in (
                    batch.directory / d / "projection.parquet",
                    paths.silver_stock_lifecycle_path(batch.lake),
                    paths.silver_stock_identity_map_path(batch.lake),
                    paths.silver_stock_suspend_daily_path(batch.lake, d),
                ):
                    if path.exists():
                        sizes[str(path)] = path.stat().st_size
        for day, freqs in view.get("source_pages", {}).items():
            if day not in items:
                continue
            for pages in freqs.values():
                for page in pages:
                    if page["path"] not in sizes:
                        sizes[page["path"]] = Path(page["path"]).stat().st_size
        result["files"] = {
            "distinct": len(sizes),
            "source_bytes": sum(sizes.values()),
            "staging_free_bytes": disk_usage(batch.staging).free,
        }
    return result


def _observe_stage(batch, stage, stack, report):
    started = monotonic()
    start = datetime.now(work.daily.events.SHANGHAI).isoformat()

    def finish():
        peak = getrusage(RUSAGE_SELF).ru_maxrss
        record = {
            "stage": stage,
            "start": start,
            "dates": list(batch.dates),
            "elapsed_seconds": monotonic() - started,
            "process_peak_bytes": peak if platform == "darwin" else peak * 1024,
        }
        work.checkpoint(
            batch.directory / "timings" / (work.digest(record) + ".json"), record
        )
        report(record)

    stack.callback(finish)


def _month_summary(batch, day, entry, states, receipts):
    base = batch.directory / day
    folder = base / turnover.ASSET
    if (folder / "file.json").exists():
        file = work.read_json(folder / "file.json")
        status = file["status"]
        if status in ("promoted", "equivalent"):
            work.files.verify_target(file)
        saved = folder / "events.json"
        if saved.exists():
            proof = work.read_json(saved)
            if proof.get("verified") and proof["receipt"] == work.digest(file):
                status = "verified"
        states[turnover.ASSET] = status
        prod = folder / "prod.json"
        states[turnover.SERVING] = "unaffected" if status == "equivalent" else "pending"
        if prod.exists():
            commit = work.read_json(prod)
            if commit["receipt"] == work.digest(file):
                states[turnover.SERVING] = commit["status"]
    else:
        decision = turnover.month_impact(batch, day, entry, receipts)[0]
        states[turnover.ASSET] = states[turnover.SERVING] = (
            "pending" if decision == "rebuild" else decision
        )
    target = flow.receipt(batch, day)
    proof = work.read_json(target) if target.exists() else {}
    result = proof.get("result", {})
    for a in flow.CHECKS:
        states[a] = result.get(a, result.get("status", "pending"))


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
        receipts = {}
        for freq in minutes.recovery.FREQS:
            pointer = batch.directory / day / "minutes" / str(freq) / "latest.json"
            key = f"minutes_{freq}"
            if not pointer.exists():
                states[key] = "pending"
                continue
            item = work.read_json(pointer)
            r = work.read_json(pointer.parent / item["input"] / "result.json")
            work.require_confirmation(r, item["digest"])
            layers = {}
            coverage = {}
            states[key] = {
                "status": release.summary(
                    pointer.parent / item["input"], r, layers, coverage
                ),
                "remaining": r["pending"],
                "added": r["rows"],
                "frozen": r["frozen"],
            }
            if batch.monthly:
                for layer in release.TARGETS:
                    if layer in r["candidates"]:
                        layers.setdefault(layer, r["status"])
                    elif r["status"] in ("covered", "candidate"):
                        layers[layer] = "unchanged"
                    else:
                        layers[layer] = r["status"]
                if "raw" in r["candidates"] and "silver" not in r["candidates"]:
                    layers["silver"] = "input_evidence_pending"
                receipts[freq] = (r, layers)
                states[key].update(
                    layers=layers,
                    coverage=coverage,
                    candidate_added=states[key].pop("added"),
                    verified_added=r["rows"] if layers["silver"] == "verified" else 0,
                    verified_excluded=r.get("excluded_post_close", 0)
                    if layers["silver"] == "verified"
                    else 0,
                )
        if batch.monthly:
            _month_summary(batch, day, entry, states, receipts)
        output[day] = states
    result = {"operation": batch.operation, "days": output}
    if batch.monthly:
        counts = {}
        for states in output.values():
            for key, value in states.items():
                status = value["status"] if isinstance(value, dict) else value
                counts.setdefault(key, Counter())[status] += 1
                if key.startswith("minutes_"):
                    for layer in release.TARGETS:
                        label = layer + "_stk_mins_" + key.split("_")[1] + "m"
                        state = (
                            value["layers"][layer]
                            if isinstance(value, dict)
                            else status
                        )
                        counts.setdefault(label, Counter())[state] += 1
        result["counts"] = counts
        result["timings"] = sorted(
            (
                row
                for path in (batch.directory / "timings").glob("*.json")
                if set((row := work.read_json(path))["dates"]) <= items.keys()
            ),
            key=lambda row: row["start"],
        )
    return result


def _job_instance(stack, sid):
    import dagster as dg

    if os.environ.get("DAGSTER_HOME") != str(storage._INSTANCE_HOME):
        raise ValueError("正式作业实例目录不一致")
    plan = SimpleNamespace(
        instance_home=storage._INSTANCE_HOME,
        storage_identity=dict.fromkeys(("event", "run", "schedule"), sid),
    )
    _, root, proof = storage._instance_configuration(plan)
    instance = stack.enter_context(dg.DagsterInstance.get())
    if (
        not instance.is_persistent
        or instance.root_directory != str(root)
        or any(
            storage._storage_identity(store.postgres_url) != sid
            for store in (
                instance.event_log_storage,
                instance.run_storage,
                instance.schedule_storage,
            )
        )
    ):
        raise ValueError("原生作业存储身份不一致")
    storage.publication._verify_evidence(proof)
    return instance


def _serving(args, stack, instance, batch, items, cancel, report):
    asset = ch.LOCAL if args.stage == "local" else ch.PROD
    if args.apply and not batch.monthly and len(items) != 1:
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
    if getattr(args, "batch_serving", False):
        from orchestrator.defs.bootstrap import (
            stock_daily_downstream_serving as serving,
        )

        view = serving.preview(instance, batch, items, clients, asset)
        if not args.apply:
            return _preview(view)
        return serving.advance(
            instance, batch, clients, asset, view, args.confirm, cancel, report
        )
    preview = ch.month_view if batch.monthly else ch.preview
    view = preview(instance, batch, items, clients, asset)
    if not args.apply and batch.monthly:
        return _preview(view)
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

    if batch.monthly:
        return ch.advance_month(
            instance,
            ch.partition_submitter(instance, asset)
            if getattr(args, "in_process", False)
            else submit,
            batch,
            items,
            clients,
            asset,
            view,
            args.confirm,
            cancel,
            report,
        )
    return ch.advance(
        instance, submit, batch, next(iter(view.values())), args.confirm, cancel
    )


def _own_run(batch, run):
    day = run.tags.get("dagster/partition")
    if run.tags.get("repair/operation") != batch.operation or day not in batch.dates:
        return False
    for asset, job in ch.JOBS.items():
        path = batch.directory / day / asset / "sync.json"
        if path.exists():
            state = work.read_json(path)
            if (
                run.job_name == state.get("job", job)
                and state.get("tags")
                and state["tags"].items() <= run.tags.items()
            ):
                return True
    return False


def review_runs(batch, instance, jobs, selected, *, since=None):
    import dagster as dg

    filters = (
        dg.RunsFilter(created_after=since.astimezone(timezone.utc))
        if since
        else dg.RunsFilter(
            statuses=[
                dg.DagsterRunStatus.QUEUED,
                dg.DagsterRunStatus.STARTING,
                dg.DagsterRunStatus.STARTED,
                dg.DagsterRunStatus.CANCELING,
            ]
        )
    )
    conflicts = []
    for run in instance.get_runs(filters=filters):
        if run.job_name not in jobs and not any(
            k.to_user_string() in selected for k in run.asset_selection or ()
        ):
            continue
        day = run.tags.get("dagster/partition")
        if day and day not in batch.dates:
            continue
        if not _own_run(batch, run):
            conflicts.append([run.run_id, run.job_name, day])
    return conflicts


def review_scope(args, batch, instance, stack=None, report=None, *, selected_assets=None):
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
    if selected_assets is not None:
        selected = set(selected_assets)
    elif args.stage == "index":
        selected = set()
    elif args.stage == "moneyflow":
        selected = set(flow.CHECKS)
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
        jobs.update(ch.REFRESH.values())
    if instance is not None:
        if batch.monthly:
            # Do not evaluate a live sensor. Use the reviewed selections for this stage.
            if not review.get("reviewed_at") or not review.get("windows"):
                raise ValueError("缺工作区选日窗口与核实时间")
            jobs.update(review["consumer_jobs"])
            if set(review["automatic_dates"] + review["backfill_dates"]) & set(
                batch.dates
            ):
                raise ValueError("目标日期有自动触发或回补，移出后重新预览")
        conflicts = review_runs(batch, instance, jobs, selected)
        if conflicts:
            raise ValueError(f"相关运行或排队任务尚未结束 {conflicts}")
        if (
            batch.monthly
            and stack is not None
            and args.stage not in ("gold", "turnover")
        ):
            since = datetime.now(work.daily.events.SHANGHAI)

            def after():
                extra = review_runs(batch, instance, jobs, selected, since=since)
                record = {
                    "stage": args.stage,
                    "start": since.isoformat(),
                    "unexpected": extra,
                    "end": datetime.now(since.tzinfo).isoformat(),
                }
                work.checkpoint(
                    batch.directory
                    / "reviews"
                    / args.stage
                    / ("runs-" + work.digest(record) + ".json"),
                    record,
                )
                report(record)
                if extra:
                    raise ValueError(f"发现计划外运行，暂停后续交付 {extra}")

            stack.callback(after)
    record = batch.directory / "reviews" / args.stage / (work.digest(review) + ".json")
    if not record.exists():
        work.checkpoint(record, review)
    return review


def execute(args, cancel, report=work.daily._print):
    correct_open = getattr(args, "correct_open", False)
    correct_zero = getattr(args, "correct_zero", False)
    if correct_zero and (
        args.stage != "minutes" or args.aggregate or correct_open or 1 in args.freq
    ):
        raise ValueError("零价修正仅用于单独的粗频分钟候选，不允许聚合填缺")
    if correct_open and (args.stage != "minutes" or args.aggregate or 1 in args.freq):
        raise ValueError("开盘修正仅用于分钟候选中的粗频，不允许聚合填缺")
    batch_serving = getattr(args, "batch_serving", False)
    if batch_serving and (
        args.stage not in ("local", "prod") or getattr(args, "in_process", False)
    ):
        raise ValueError("批量同步仅用于两端市场宽度，不与逐日作业混用")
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
    monthly = getattr(args, "monthly", False)
    in_process = getattr(args, "in_process", False)
    if in_process and args.stage not in ("local", "prod"):
        raise ValueError("进程内执行仅用于市场宽度同步")
    if monthly and args.stage != "index":
        raise ValueError("--monthly 仅用于冻结月计划")
    sid = storage._storage_identity(args.storage)
    batch = work.Batch(root, staging, args.operation, sid, tuple(args.dates), monthly)
    if args.stage == "index":
        if not args.apply:
            return _preview(batch.index())
        review_scope(args, batch, None)
        return {"plan": batch.prepare(args.confirm)}
    if not args.plan:
        raise ValueError("缺少已冻结计划摘要")
    batch, items = batch.open_inputs(args.plan)
    supplements = {}
    if getattr(args, "supplement", None):
        manifest = work.read_json(args.supplement)
        if (
            not batch.monthly
            or args.stage != "minutes"
            or args.aggregate
            or correct_open
            or correct_zero
            or pilot_pages
            or manifest["plan"] != args.plan
        ):
            raise ValueError("补充名单仅接受原月计划和原生分钟行情")
        for unit in manifest["units"]:
            key = unit["day"], unit["freq"]
            if key in supplements or key[0] not in items or key[1] not in args.freq:
                raise ValueError("重复或范围外的分钟补充名单")
            minutes.bse_supplement(*key, (), unit)
            supplements[key] = unit
    if correct_zero and not batch.monthly:
        raise ValueError("零价修正仅接受已冻结的单月清单")
    if correct_open and not batch.monthly:
        raise ValueError("开盘修正仅接受已冻结的单月清单")
    if batch_serving and not batch.monthly:
        raise ValueError("批量同步仅接受已冻结的单月清单")
    if in_process and not batch.monthly:
        raise ValueError("进程内执行仅用于月计划的两端市场宽度同步")
    if args.stage == "moneyflow" and not batch.monthly:
        raise ValueError("资金流复核只接受月计划")
    if batch.monthly and pilot_pages:
        raise ValueError("月计划不能使用试点清单")
    if args.stage == "summary":
        return _summary(batch, items)
    with ExitStack() as stack:
        if args.apply:
            stack.enter_context(work.io._writer_lock(batch.directory))
            if batch.monthly:
                _observe_stage(batch, args.stage, stack, report)
        cancel()
        if in_process and args.apply:
            instance = _job_instance(stack, sid)
        elif args.stage != "minutes":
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
        if args.stage != "minutes":
            registered = set(
                instance.get_dynamic_partitions(cn_a_stock_trade_days.name)
            )
            if not set(items) <= registered:
                raise ValueError("未登记的股票交易日")
        review = {}
        if args.apply:
            review = review_scope(
                args,
                batch,
                None if args.stage == "minutes" else instance,
                stack,
                report,
            )
        if args.stage == "moneyflow":
            view = flow.preview(instance, batch, items)
            if not args.apply:
                return _preview(view)
            db = stack.enter_context(
                connect_configured_duckdb(
                    DuckDBConnectionSettings(
                        memory_limit=MONEYFLOW_DUCKDB_MEMORY_LIMIT,
                        threads=MONEYFLOW_DUCKDB_THREADS,
                    ),
                    temp_policy="existing_no_spill",
                )
            )
            return flow.execute(db, batch, view, args.confirm, cancel, report)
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
            return _serving(args, stack, instance, batch, items, cancel, report)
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
        if supplements:
            view["supplements"] = list(supplements.values())
        if correct_open:
            view["correct_open"] = True
        if correct_zero:
            view["correct_zero"] = True
            for day, row in view["days"].items():
                for freq in freqs:
                    row.update(minutes.zero_rule(day, freq))
        pages = ()
        pilot = None
        if pilot_pages:
            manifest = work.read_json(pilot_pages)
            pilot = minutes.PilotPages(batch, view, manifest)
            view["pilot_pages_sha256"] = work.digest(manifest)
        cache = None
        if batch.monthly and getattr(args, "pages", None):
            if args.stage != "minutes":
                raise ValueError("来源清单只用于分钟候选")
            view["source_pages"] = work.read_json(args.pages)
            cache = minutes.MonthPages(batch, view["source_pages"], freqs)
        elif getattr(args, "pages", None):
            if args.stage != "minutes" or len(items) != 1 or len(freqs) != 1:
                raise ValueError("复用来源需明确单日单频率")
            pages = work.read_json(args.pages)
            for page in pages:
                minutes.recovery.bounded_path(page["path"], batch.staging)
            view["source_pages"] = pages
        if not args.apply:
            return _candidate_preview(batch, view, items)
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
                current = minutes.MinuteDay(
                    db, batch, day, items[day], pilot=pilot, cache=cache
                )
            selected = cache.units.get((day, freq), []) if cache else pages
            result = current.build(
                freq,
                cancel,
                aggregate=args.aggregate,
                pages=selected,
                correct_open=correct_open,
                correct_zero=correct_zero,
                supplement=supplements.get(key),
            )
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
    parser.add_argument(
        "--monthly", action="store_true", help="仅在 index 按月冻结明确选定的非试点日期"
    )
    parser.add_argument("--confirm")
    parser.add_argument(
        "--environment-reviewed",
        type=Path,
        help="Verified workspace review JSON for this exact stage and preview",
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--batch-serving",
        action="store_true",
        help="离线月计划批量写入市场宽度，逐日核实并登记",
    )
    parser.add_argument(
        "--in-process",
        action="store_true",
        help="月计划市场宽度同步在本进程逐日执行原生作业",
    )
    parser.add_argument(
        "--freq",
        type=int,
        nargs="+",
        choices=minutes.recovery.FREQS,
        default=minutes.recovery.FREQS,
    )
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument(
        "--correct-zero",
        action="store_true",
        help="用同股同日完整一分钟记录修正已有零价时点，成交量和成交额必须一致",
    )
    parser.add_argument(
        "--correct-open",
        action="store_true",
        help="用同股完整一分钟行情核实并修正新增粗频开盘价格，不推算缺失记录",
    )
    parser.add_argument(
        "--pilot-pages", type=Path, help="三日试点已核实的分钟来源和原文件版本清单"
    )
    parser.add_argument(
        "--pages",
        type=Path,
        help="已核实的 Raw 缓存清单。月计划按日期和频率索引，原入口限单日单频率",
    )
    parser.add_argument(
        "--supplement", type=Path, help="按原月计划确认的北交所分钟补充名单"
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
