"""THS daily history. File generation is separate from Dagster event registration."""

import argparse
import json
import os
import signal
from contextlib import closing, nullcontext
from datetime import date, datetime
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from shutil import disk_usage
from threading import Event
from time import monotonic

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.ths_daily import publish, staging_dir, validate_pages
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    raw_ths_daily_path,
    silver_ths_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import ths_daily as contract

PATHS = {"raw": raw_ths_daily_path, "silver": silver_ths_daily_path}
HOME = Path("/Users/congming/.goldenshare/dagster_home")


def check_stop(cancelled):
    if cancelled():
        raise InterruptedError("同花顺板块日线行情历史初始化已取消")


def plan_history(db, root, end):
    start = contract.HISTORY_START
    if (
        end < start
        or end >= datetime.now(contract.SHANGHAI).date()
        or (contract.FIRST_DAY and end >= contract.FIRST_DAY)
    ):
        raise ValueError("历史截止日必须在历史起点之后或当天，且早于今天和日更首日")
    calendar = silver_trade_calendar_path(root)
    rows = db.execute(
        """select trade_date, is_open from read_parquet(?, hive_partitioning=false)
          where exchange='SSE' and trade_date between ? and ? order by trade_date""",
        [str(calendar), start, end],
    ).fetchall()
    if len(rows) != (end - start).days + 1 or any(
        (d - start).days != i or opened is None for i, (d, opened) in enumerate(rows)
    ):
        raise ValueError("上交所交易日历缺失、重复或开市状态不明")
    days = [d.isoformat() for d, opened in rows if opened]
    if not days or days[0] != start.isoformat():
        raise ValueError("上交所历史首个开市日与合同不符")
    operation = f"history-{start:%Y%m%d}-{end:%Y%m%d}"
    identity = sha256(json.dumps([operation, days]).encode()).hexdigest()
    return {
        "operation": operation,
        "end": end.isoformat(),
        "days": days,
        "plan_id": identity,
    }


def months(days):
    for _, group in groupby(days, key=lambda d: d[:7]):
        yield list(group)


def checkpoint(root, plan, day, layer):
    return safe_path(
        staging_dir(root) / plan["operation"] / day / layer / "checkpoint.json"
    )


def inventory(root, first, last):
    found = set()
    for path in PATHS.values():
        parent = path(root, first).parent.parent
        for folder in parent.glob("trade_date=*"):
            if first <= folder.name.removeprefix("trade_date=") <= last:
                found.update(folder.glob("*.parquet"))
    return found


def preview(root, plan):
    days = plan["days"]
    existing = inventory(root, days[0], plan["end"])
    expected = {path(root, d) for d in days for path in PATHS.values()}
    conflicts = existing - expected
    for path in existing & expected:
        layer, day = path.relative_to(root).parts[0], path.parent.name.split("=")[1]
        if not checkpoint(root, plan, day, layer).is_file():
            conflicts.add(path)
    staging = staging_dir(root).parent
    if root.stat().st_dev != staging.stat().st_dev:
        raise ValueError("暂存和正式湖不在同一设备")
    return {
        "plan_id": plan["plan_id"],
        "first": days[0],
        "end": plan["end"],
        "last": days[-1],
        "dates": len(days),
        "months": sum(1 for _ in months(days)),
        "expected_files": len(expected),
        "existing_files": len(existing),
        "missing_files": len(expected - existing),
        "conflicts": sorted(map(str, conflicts)),
        "free_bytes": disk_usage(root).free,
        "first_files": [str(path(root, days[0])) for path in PATHS.values()],
    }


def _receipts(root, plan, days, cancelled):
    records = {}
    for day in days:
        check_stop(cancelled)
        pair = {}
        for layer, path in PATHS.items():
            target = path(root, day)
            info = json.loads(checkpoint(root, plan, day, layer).read_text())
            version = stat_version(target)
            if not (
                version
                and info["published"]
                and info["target"] == str(target)
                and info["as_of_trade_date"] == day
                and info["file_sha256"] == fingerprint(target)
            ):
                raise ValueError(f"{day} {layer} 文件版本与检查点不匹配")
            pair[layer] = {**info, "audit_file_version": version}
        raw, silver = pair["raw"], pair["silver"]
        validate_pages(raw)
        if (
            silver["raw_sha256"] != raw["file_sha256"]
            or silver["source_rows"] != raw["source_rows"]
        ):
            raise ValueError(f"{day} Silver 的 Raw 输入版本或行数不符")
        records[day] = pair
    return records


def _schemas(db, files, types):
    # parquet_schema emits one root followed by the physical fields of each file.
    rows = db.execute(
        """select file_name,name,duckdb_type from parquet_schema(?)
                       where num_children is null""",
        [files],
    ).fetchall()
    columns = {f: [] for f in files}
    for name, col, kind in rows:
        columns[name].append((col, kind))
    expected = list(zip(contract.FIELDS, types, strict=True))
    for name, fields in columns.items():
        if fields != expected:
            raise ValueError(f"{name} 行情物理列或类型不符")


def audit_month(db, root, plan, days, cancelled):
    records = _receipts(root, plan, days, cancelled)
    raw = [pair["raw"]["target"] for pair in records.values()]
    silver = [pair["silver"]["target"] for pair in records.values()]
    _schemas(db, raw, contract.RAW_TYPES)
    _schemas(db, silver, contract.SILVER_TYPES)
    changed = " OR ".join(
        f'r."{name}" IS DISTINCT FROM s."{name}"' for name in contract.FIELDS[2:]
    )
    rows = db.execute(
        f"""
        with r as (select * from read_parquet(?, filename=true,hive_partitioning=false)),
             s as (select * from read_parquet(?, filename=true,hive_partitioning=false))
        select r.filename,s.filename,r.trade_date,s.trade_date,count(*),count(distinct r.ts_code),
            count(*) filter(where trim(r.ts_code)='' or {changed})
        from r full join s on r.ts_code=s.ts_code and r.trade_date=strftime(s.trade_date,'%Y%m%d')
        group by 1,2,3,4""",
        [raw, silver],
    ).fetchall()
    expected = {
        (
            r,
            s,
            day.replace("-", ""),
            date.fromisoformat(day),
            info["raw"]["source_rows"],
            info["raw"]["source_rows"],
            0,
        )
        for (day, info), r, s in zip(records.items(), raw, silver, strict=True)
    }
    if set(rows) != expected:
        raise ValueError(
            f"{days[0][:7]} 行情日期、唯一键、数量或字段不一致，差异样本 {list(expected - set(rows))[:1]}"
        )
    for pair in records.values():
        for info in pair.values():
            if stat_version(Path(info["target"])) != info["audit_file_version"]:
                raise ValueError(f"行情验收期间文件变化 {info['target']}")
    return records


def freeze(root, plan, first):
    path = staging_dir(root) / plan["operation"] / "plan.json"
    if path.is_file():
        if json.loads(path.read_text()) != plan:
            raise ValueError("历史交易日清单已变化")
    elif first:
        save_record(path, plan)
    else:
        raise ValueError("须先批准并执行首日试写")


def report(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def write_month(db, root, plan, days, cancelled, progress=report):
    start = monotonic()
    done = []
    for day in days:
        check_stop(cancelled)
        receipt = checkpoint(root, plan, day, "silver")
        if receipt.is_file() and json.loads(receipt.read_text())["published"]:
            done.append(day)
    if done:
        prior = audit_month(db, root, plan, done, cancelled)
        if len(done) == len(days):
            return prior
    for i, day in enumerate(days, 1):
        if day in done:
            continue
        check_stop(cancelled)
        progress(day=day, index=i, total=len(days), stage="开始")
        raw = None
        for layer in PATHS:
            check_stop(cancelled)
            _, info = publish(
                db,
                root,
                plan["operation"],
                day,
                raw_info=raw,
                cancelled=cancelled,
                progress=None,
            )
            if layer == "raw":
                raw = info
        progress(
            day=day,
            index=i,
            total=len(days),
            stage="两层已交付",
            rows=raw["source_rows"],
            source_requests=raw["request_count"],
            source_retries=raw["retry_count"],
            elapsed=round(monotonic() - start, 3),
        )
    return audit_month(db, root, plan, days, cancelled)


def _selected(plan, args):
    days = plan["days"]
    if args.first:
        return days[:1]
    if args.month:
        selected = [d for d in days if d[:7] == args.month]
        if not selected:
            raise ValueError("月份不在历史范围")
        return selected
    if args.all_months:
        return days
    raise ValueError("请选择首日、单月或全部月份")


def _events_context(apply):
    if Path(os.environ.get("DAGSTER_HOME", "")) != HOME:
        raise ValueError("必须指定正式 DAGSTER_HOME")
    if apply:
        import dagster as dg

        return dg.DagsterInstance.get()
    from orchestrator.defs.bootstrap.etf_adj_factor_history_completion import (
        ReadonlyCompletionStorage,
    )

    return closing(ReadonlyCompletionStorage(HOME))


def execute(db, root, args, cancelled):
    plan = plan_history(db, root, args.end)
    state = preview(root, plan)
    report(**state)
    if args.command == "plan":
        return
    selected = _selected(plan, args)
    if args.apply and (
        args.command not in ("publish", "events") or args.apply != plan["plan_id"]
    ):
        raise ValueError("操作与预演的交易日清单不匹配")
    if state["conflicts"]:
        raise ValueError("存在清单外文件或没有检查点的文件")
    if args.command == "publish" and not args.apply:
        report(
            selected=len(selected), first=selected[0], last=selected[-1], mode="预演"
        )
        return
    writer = args.command == "publish"
    check_stop(cancelled)
    freeze(root, plan, writer and args.first)
    first = plan["days"][:1]
    if not args.first and writer:
        audit_month(db, root, plan, first, cancelled)
    events = args.command in ("events", "verify")
    if events and state["missing_files"]:
        raise ValueError("尚未完成全范围历史文件，不能登记事件")
    count = 0
    with _events_context(args.apply) if events else nullcontext() as storage:
        if events:
            from orchestrator.defs.bootstrap.ths_daily_history_events import event_batch

            if args.apply and not args.first:
                event_batch(db, root, plan, first, storage, cancelled, verify=True)
        for days in months(selected):
            check_stop(cancelled)
            started = monotonic()
            actions = {}
            if writer:
                records = write_month(db, root, plan, days, cancelled)
            elif events:
                records, actions = event_batch(
                    db,
                    root,
                    plan,
                    days,
                    storage,
                    cancelled,
                    apply=bool(args.apply),
                    verify=args.command == "verify",
                )
            else:
                records = audit_month(db, root, plan, days, cancelled)
            rows = sum(pair["raw"]["source_rows"] for pair in records.values())
            count += rows
            report(
                month=days[0][:7],
                days=len(days),
                rows_per_layer=rows,
                events=actions,
                seconds=round(monotonic() - started, 3),
            )
    report(
        command=args.command,
        dates=len(selected),
        rows_per_layer=count,
        files=len(selected) * 2,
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
    parser.add_argument("--apply", metavar="PLAN_ID", help="按预演清单执行已批准的范围")
    args = parser.parse_args()
    stop = Event()

    def interrupt(signum, frame):
        stop.set()

    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    with connect_configured_duckdb(temp_policy="existing_no_spill") as db:
        execute(db, Path(DEFAULT_LAKE_ROOT), args, stop.is_set)


if __name__ == "__main__":
    main()
