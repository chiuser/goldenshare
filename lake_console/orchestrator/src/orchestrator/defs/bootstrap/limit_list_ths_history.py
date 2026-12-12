"""THS stock limit lists. File generation is separate from Dagster event registration."""

import argparse
import json
import signal
from contextlib import nullcontext
from datetime import date, datetime
from pathlib import Path
from shutil import disk_usage
from threading import Event
from time import monotonic

from orchestrator.defs.bootstrap.ths_daily_history import (
    _events_context,
    _selected,
    months,
    report,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.limit_list_ths import (
    CATEGORIES,
    SILVER_PROJECTION,
    publish,
    staging_dir,
    validate_pages,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.tushare_download.contract_registry import content_digest

PATHS = {"raw": raw_limit_list_ths_path, "silver": silver_limit_list_ths_path}


def check_stop(cancelled):
    if cancelled():
        raise InterruptedError("同花顺涨跌停榜单历史初始化已取消")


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
    digest = content_digest(
        (
            contract.LIMIT_LIST_THS_CONTRACT,
            contract.RAW_TYPES,
            contract.SILVER_TYPES,
            SILVER_PROJECTION,
        )
    )
    identity = content_digest((operation, days, digest))
    return {
        "operation": operation,
        "end": end.isoformat(),
        "days": days,
        "contract_digest": digest,
        "plan_id": identity,
    }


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
                and info["contract"]
                == (
                    contract.RAW_CONTRACT
                    if layer == "raw"
                    else contract.SILVER_CONTRACT
                )
                and info["as_of_trade_date"] == day
                and info["file_sha256"] == fingerprint(target)
            ):
                raise ValueError(f"{day} {layer} 文件版本与检查点不匹配")
            pair[layer] = {**info, "audit_file_version": version}
        raw, silver = pair["raw"], pair["silver"]
        validate_pages(raw)
        if (
            silver["raw_sha256"] != raw["file_sha256"]
            or silver["categories"] != raw["categories"]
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
            raise ValueError(f"{name} 榜单物理列或类型不符")


def audit_month(db, root, plan, days, cancelled):
    """Validate both files in bulk, including the complete category key and every numeric value."""
    records = _receipts(root, plan, days, cancelled)
    raw = [pair["raw"]["target"] for pair in records.values()]
    silver = [pair["silver"]["target"] for pair in records.values()]
    _schemas(db, raw, contract.RAW_TYPES)
    _schemas(db, silver, contract.SILVER_TYPES)
    changed = " OR ".join(
        f'r."{name}" IS DISTINCT FROM s."{name}"'
        for name in contract.FIELDS
        if name not in ("trade_date", "ts_code", "limit_type")
    )
    check_stop(cancelled)
    rows = db.execute(
        f"""
        with r as (select {SILVER_PROJECTION} from read_parquet(?, filename=true,hive_partitioning=false)),
             s as (select * from read_parquet(?, filename=true,hive_partitioning=false))
        select r.filename,s.filename,r.trade_date,r.limit_type,count(*),count(distinct r.ts_code),
            count(*) filter(where trim(r.ts_code)='' or {changed})
        from r full join s on r.ts_code=s.ts_code and r.trade_date=s.trade_date and r.limit_type=s.limit_type
        group by 1,2,3,4""",
        [raw, silver],
    ).fetchall()
    expected = {
        (
            pair["raw"]["target"],
            pair["silver"]["target"],
            date.fromisoformat(day),
            kind,
            pool["rows"],
            pool["rows"],
            0,
        )
        for day, pair in records.items()
        for kind, pool in pair["raw"]["categories"].items()
        if pool["rows"]
    }
    if set(rows) != expected:
        raise ValueError(
            f"{days[0][:7]} 榜单日期、唯一键、分类数量或字段不一致，差异样本 {list(expected ^ set(rows))[:1]}"
        )
    for pair in records.values():
        for info in pair.values():
            if stat_version(Path(info["target"])) != info["audit_file_version"]:
                raise ValueError(f"验收期间文件变化 {info['target']}")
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

        def page(event, day=day):
            progress(
                day=day,
                category=CATEGORIES[event.unit_ordinal - 1],
                offset=event.page_position.offset,
                requests=event.request_count,
                retries=event.retry_count,
                rows=event.unit_row_count,
            )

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
                progress=page,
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
            from orchestrator.defs.bootstrap.limit_list_ths_history_events import (
                event_batch,
            )

            if args.apply and not args.first:
                event_batch(
                    db,
                    root,
                    plan,
                    first,
                    storage,
                    cancelled,
                    verify=True,
                    first_only=True,
                )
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
                    first_only=args.first,
                    all_months=args.all_months,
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
