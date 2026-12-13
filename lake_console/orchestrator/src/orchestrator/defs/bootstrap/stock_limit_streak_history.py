"""Manual stock ladder initialization. File and event writes are separate operations."""

import argparse
import json
import signal
from bisect import bisect_right
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage
from threading import Event
from time import monotonic

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_limit_streak_history_events as events
from orchestrator.defs.bootstrap import stock_limit_streak_history_inputs as inputs
from orchestrator.defs.bootstrap.stock_daily_history_plan import digest
from orchestrator.defs.bootstrap.stock_limit_streak_history_inputs import (
    PREFIX,
    START,
    check_stop,
)
from orchestrator.defs.bootstrap.ths_daily_history import (
    _events_context,
    _selected,
    months,
    report,
)
from orchestrator.defs.checks.stock_limit_streak_checks import reconcile
from orchestrator.defs.daily_data_audit.registry import SHANGHAI
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.stk_limit import download_day
from orchestrator.defs.run_contracts import stock_limit_streak as c

END = "2026-12-11"
LADDER_SHA = "ff3ce21aa058486a3eeaff2b078879aa2abde542d15addc78f44daac6c068ce0"


def directory(root, plan):
    return safe_path(
        root.parent
        / Path(paths.DEFAULT_LAKE_STAGING_ROOT).name
        / c.DATASET
        / plan["operation"]
    )


def calendar(db, root, end):
    if end < START or end > END or end >= datetime.now(SHANGHAI).date().isoformat():
        raise ValueError("连板天梯历史范围无效")
    path = paths.silver_trade_calendar_path(root)
    rows = db.execute(
        """SELECT trade_date,is_open FROM read_parquet(?,hive_partitioning=false)
        WHERE exchange='SSE' AND trade_date BETWEEN ?::DATE AND ?::DATE ORDER BY trade_date""",
        [str(path), PREFIX, end],
    ).fetchall()
    start = date.fromisoformat(PREFIX)
    if len(rows) != (date.fromisoformat(end) - start).days + 1 or any(
        d != start + timedelta(days=i) or opened is None
        for i, (d, opened) in enumerate(rows)
    ):
        raise ValueError("交易日历有缺失或重复")
    dates = [d.isoformat() for d, opened in rows if opened]
    boundary = dates.index(START)
    if dates[-1] != end:
        raise ValueError("历史末日不是开市日")
    return dates[:boundary], dates[boundary:]


def _snapshots(db, root, storage):
    files = inputs.load_snapshots(db, root)
    source = events.sources(storage, tuple(files), [])
    return {k: events.bind(source[k, None], path, k) for k, path in files.items()}


def _observe(db, root, storage, days, snapshots, cancelled):
    registered = events.registered_days(storage, days)
    sources = events.sources(storage, c.DAILY, days)
    for day in days:
        check_stop(cancelled)
        files = io.input_paths(root, day, day)
        yield (
            day,
            events.inputs_for_day(db, root, day, files, sources, registered, snapshots),
        )


def inventory(root, plan):
    folder = directory(root, plan)
    target = paths.gold_stock_limit_streak_path(root, START).parent.parent
    expected = {paths.gold_stock_limit_streak_path(root, d) for d in plan["days"]}
    present = {
        p
        for p in target.glob("trade_date=*/*.parquet")
        if START <= p.parent.name.removeprefix("trade_date=") <= plan["end"]
    }
    if present - expected or any(
        not (
            folder / p.parent.name.removeprefix("trade_date=") / "checkpoint.json"
        ).exists()
        for p in present
    ):
        raise ValueError("发现计划外或没有检查点的天梯文件")
    return expected, present


def _through(days, last):
    # Assign every intervening closed date to the preceding batch.
    following = bisect_right(days, last)
    if following == len(days):
        return last
    return (date.fromisoformat(days[following]) - timedelta(days=1)).isoformat()


def plan_history(db, root, storage, end, cancelled):
    prefix, days = calendar(db, root, end)
    snapshots = _snapshots(db, root, storage)
    plan = {
        "operation": f"history-{START}-{end}",
        "prefix": prefix,
        "days": days,
        "end": end,
        "snapshots": snapshots,
        "source_ids": {},
        "algorithm": "stock_limit_streak/v1",
        "calendar_sha": fingerprint(paths.silver_trade_calendar_path(root)),
    }
    expected, present = inventory(root, plan)
    stage = root.parent / Path(paths.DEFAULT_LAKE_STAGING_ROOT).name
    if root.stat().st_dev != stage.stat().st_dev:
        raise ValueError("暂存和目标目录必须位于同一文件系统")
    count = 0
    for batch in months(days):
        mats, checks = events.gold_events(
            storage, batch, through=_through(days, batch[-1])
        )
        if any(
            paths.gold_stock_limit_streak_path(root, d) not in present for d in mats
        ):
            raise ValueError("已有物化缺少对应文件")
        for day, observed in _observe(db, root, storage, batch, snapshots, cancelled):
            plan["source_ids"][day] = digest(observed)
            count += int(observed[c.DAILY[0]]["rechecked"])
        report(
            stage="预演",
            day=batch[-1],
            done=len(plan["source_ids"]),
            total=len(days),
            existing_materializations=len(mats),
            existing_checks=len(checks),
        )
    plan["plan_id"] = digest(plan)
    report(
        plan_id=plan["plan_id"],
        days=len(days),
        files=len(present),
        missing=len(expected - present),
        free=disk_usage(root).free,
        daily_rechecked=count,
        initial_candidates=inputs.candidates(db, root),
    )
    return plan


def _plan(db, root, storage, args, cancelled):
    end = args.end.isoformat()
    file = directory(root, {"operation": f"history-{START}-{end}"}) / "plan.json"
    fresh = args.command == "plan" or (
        args.command == "publish" and args.first and not file.exists()
    )
    if fresh:
        plan = plan_history(db, root, storage, end, cancelled)
    else:
        plan = json.loads(safe_path(file).read_bytes())
        unsigned = {k: v for k, v in plan.items() if k != "plan_id"}
        if (
            digest(unsigned) != plan["plan_id"]
            or plan["end"] != end
            or (plan["prefix"], plan["days"]) != calendar(db, root, end)
            or plan["calendar_sha"]
            != fingerprint(paths.silver_trade_calendar_path(root))
            or plan["snapshots"] != _snapshots(db, root, storage)
        ):
            raise ValueError("历史计划、日历或股票快照版本变化")
    if args.apply and (
        args.command not in ("publish", "events") or args.apply != plan["plan_id"]
    ):
        raise ValueError("操作或计划摘要不符")
    if fresh and file.exists() and json.loads(file.read_bytes()) != plan:
        raise ValueError("已冻结的连板天梯范围有变")
    if args.apply and args.command == "publish" and args.first and not file.exists():
        save_record(file, plan)
    return plan


def _file(db, root, plan, day, previous, observed, seed, cancelled, *, publish):
    if digest(observed) != plan["source_ids"][day]:
        raise ValueError(f"{day} 上游版本变化")
    files = io.input_paths(root, day, previous)
    initial = None
    if day == START:
        initial = files[c.ASSET] = seed[0]
    path = paths.gold_stock_limit_streak_path(root, day)
    folder = directory(root, plan)
    checkpoint = folder / day / "checkpoint.json"
    previous_sha = fingerprint(files[c.ASSET])
    if day != START:
        prior = json.loads(
            safe_path(folder / previous / "checkpoint.json").read_bytes()
        )
        if (
            not prior["published"]
            or prior["file_sha256"] != previous_sha
            or prior["history"]["plan_id"] != plan["plan_id"]
        ):
            raise ValueError(f"{day} 前日结果未完成或已变化")
    history = {
        "plan_id": plan["plan_id"],
        "previous_sha": previous_sha,
        "inputs": observed,
    }
    if initial:
        history["initial_evidence"] = seed[1]
    pub = {k: observed[k]["publication"] for k in c.INPUTS}
    versions = {k: observed[k]["version"] for k in c.INPUTS}
    if publish:
        io.publish(
            db,
            root,
            day,
            previous,
            plan["operation"],
            pub,
            cancelled,
            published_versions=versions,
            initial=initial,
            history=history,
        )
    info = json.loads(safe_path(checkpoint).read_bytes())
    if (
        not info["published"]
        or info["target"] != str(path)
        or info["previous_trade_date"] != previous
        or info["as_of_trade_date"] != day
        or info["input_publications"] != pub
        or info["history"] != history
        or info["input_versions"] != io.file_versions(files)
        or info["file_sha256"] != fingerprint(path)
        or any(info["input_versions"][k] != v for k, v in versions.items())
    ):
        raise ValueError(f"{day} 历史文件、版本或检查点不一致")
    check = reconcile(db, files, path, day, previous, info)
    return path, info, check


def crosscheck(db, root, path, prior, day, hasher):
    """Compare against an independent recurrence on the verified rows and raw candidates."""
    from orchestrator.defs.duckdb_sql import read_parquet

    source = paths.silver_limit_list_ths_path(root, day)
    bad = db.execute(f"""WITH candidates AS (
        SELECT DISTINCT ts_code FROM {read_parquet(source)}
        WHERE limit_type='涨停池' OR (limit_type='连扳池' AND (name LIKE 'ST%' OR name LIKE '*ST%'))
    ), facts AS (
        SELECT d.*, b.ts_code IS NOT NULL AS candidate,p.price_limit_days old_price,
          p.sealed_days old_sealed,p.sealed_days_is_lower_bound old_lower,
          coalesce(m.effective_list_date=d.trade_date,false) listed
        FROM {read_parquet(path)} d LEFT JOIN {read_parquet(prior)} p USING(ts_code)
        LEFT JOIN candidates b USING(ts_code)
        LEFT JOIN streak_map m ON d.ts_code=m.source_ts_code
    ), amounts AS (
        SELECT *,
        CASE WHEN is_suspended THEN old_price
             WHEN close IS NULL OR up_limit IS NULL OR up_limit<=0 THEN NULL
             WHEN close<>up_limit THEN 0 WHEN listed THEN 1 ELSE old_price+1 END price_count,
        CASE WHEN is_suspended THEN old_sealed
             WHEN seal_status<>'封板' THEN 0 ELSE coalesce(old_sealed+1,1) END strict_count,
        CASE WHEN is_suspended THEN old_lower
             WHEN seal_status='封板' THEN coalesce(old_lower,NOT listed)
             ELSE seal_status IN ('未知','证据冲突') END lower_bound
        FROM facts
    ) SELECT ts_code FROM amounts WHERE sealed_days IS DISTINCT FROM strict_count
      OR sealed_days_is_lower_bound IS DISTINCT FROM lower_bound
      OR price_limit_days IS DISTINCT FROM price_count
      OR ladder_days IS DISTINCT FROM (CASE WHEN NOT is_suspended AND candidate AND price_count>1 THEN price_count END)
    LIMIT 1""").fetchone()
    if bad:
        raise ValueError(f"{day} 连板天梯独立复核差异 {bad}")
    lines = db.execute(f"""SELECT string_agg(strftime(trade_date,'%Y%m%d')||'|'||ts_code||'|'||
        name||'|'||ladder_days::VARCHAR||chr(10),'' ORDER BY ts_code)
        FROM {read_parquet(path)} WHERE ladder_days IS NOT NULL""").fetchone()[0]
    hasher.update((lines or "").encode())


def _history(db, root, storage, args, cancelled, *, writer=None, download=None):
    plan = _plan(db, root, storage, args, cancelled)
    if args.command == "plan":
        return plan
    selected = _selected(plan, args)
    writing = args.command == "publish" and bool(args.apply)
    registering = args.command in ("events", "verify")
    if args.command == "publish" and not writing:
        report(stage="文件预演", days=len(selected), plan_id=plan["plan_id"])
        return
    folder = directory(root, plan)
    expected, present = inventory(root, plan)
    if registering and expected - present:
        raise ValueError("历史文件未齐，不能登记")
    seed = inputs.initial_state(
        db,
        root,
        folder / "seed",
        plan["prefix"],
        cancelled,
        download=download if writing and args.first else None,
    )
    index = plan["days"].index(selected[0])
    previous = plan["days"][index - 1] if index else plan["prefix"][-1]
    prior = None
    if index and registering:
        mats, checks = events.gold_events(storage, [previous])
        if (
            previous not in checks
            or fingerprint(paths.gold_stock_limit_streak_path(root, previous))
            != mats[previous][1].metadata["goldenshare/file_sha256"].value
        ):
            raise ValueError(f"{previous} 上月末登记未通过或文件变化")
        prior = mats[previous][0].storage_id
    hasher = sha256()
    count = ladder = done = 0
    for batch in months(selected):
        start = monotonic()
        records = {}
        if writing:
            report(stage="月初空间", day=batch[0], free=disk_usage(root).free)
        for day, obs in _observe(
            db, root, storage, batch, plan["snapshots"], cancelled
        ):
            if (
                day == START
                and not args.first
                and writing
                and not (folder / day / "checkpoint.json").exists()
            ):
                raise ValueError("必须先验收首日文件")
            path, info, check = _file(
                db,
                root,
                plan,
                day,
                previous,
                obs,
                seed,
                cancelled,
                publish=writing and (day != START or args.first),
            )
            if not writing:
                prev_path = (
                    seed[0]
                    if day == START
                    else paths.gold_stock_limit_streak_path(root, previous)
                )
                crosscheck(db, root, path, prev_path, day, hasher)
            previous = day
            records[day] = (path, info, check)
            count += info["output_rows"]
            ladder += info["ladder_rows"]
            done += 1
            if writing:
                report(
                    stage="文件发布及复核",
                    day=day,
                    done=done,
                    total=len(selected),
                    rows=info["output_rows"],
                )
        if registering:
            if writer and not args.first and START in records:
                prior = events.register(
                    storage, {START: records.pop(START)}, prior, cancelled, verify=True
                )
            if records:
                prior = events.register(
                    storage,
                    records,
                    prior,
                    cancelled,
                    writer=writer,
                    verify=args.command == "verify",
                    through=_through(plan["days"], batch[-1])
                    if not args.first
                    else batch[-1],
                )
        report(
            stage=args.command,
            day=batch[-1],
            done=done,
            total=len(selected),
            rows=count,
            ladder=ladder,
            seconds=round(monotonic() - start, 3),
        )
    if not writing:
        report(rows=count, ladder=ladder, sha256=hasher.hexdigest())
        if (
            args.all_months
            and plan["end"] == END
            and (ladder != 14247 or hasher.hexdigest() != LADDER_SHA)
        ):
            raise ValueError("天梯与 M10.2 明细摘要不一致，请复核来源及日期编码")
    return count, ladder


def execute(db, root, args, cancelled):
    applying = args.command == "events" and bool(args.apply)
    if args.apply and args.command not in ("publish", "events"):
        raise ValueError("只读操作不允许 --apply")
    with _events_context(applying) as backend:
        return _history(
            db,
            root,
            backend.event_log_storage if applying else backend,
            args,
            cancelled,
            writer=backend if applying else None,
            download=download_day,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("plan", "publish", "audit", "events", "verify"),
        nargs="?",
        default="plan",
    )
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--first", action="store_true")
    group.add_argument("--month")
    group.add_argument("--all-months", action="store_true")
    parser.add_argument("--apply", metavar="PLAN_ID")
    args = parser.parse_args()
    stop = Event()

    def interrupt(signum, frame):
        stop.set()

    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        execute(db, Path(paths.DEFAULT_LAKE_ROOT), args, stop.is_set)


if __name__ == "__main__":
    main()
