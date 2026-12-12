"""Day-scoped board membership, staging and lossless Raw/Silver checks."""

import fcntl
import json
from decimal import Decimal
from itertools import groupby
from operator import attrgetter
from pathlib import Path

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.ths_index import promote_snapshot
from orchestrator.defs.io.ths_member_download import (
    MemberDownload,
    require_snapshot_day,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    raw_ths_member_path,
    silver_ths_index_path,
    silver_ths_member_path,
)
from orchestrator.defs.run_contracts.ths_member import FIELDS, RAW_TYPES, SILVER_TYPES

ORDER = "ts_code,con_code"
PROJECTION = """ts_code,con_code,con_name,weight,
    strptime(in_date,'%Y%m%d')::DATE AS in_date,
    strptime(out_date,'%Y%m%d')::DATE AS out_date,is_new"""
SCHEMA = ", ".join(f"{k} {kind}" for k, kind in zip(FIELDS, RAW_TYPES, strict=True))


def read(db, path):
    return db.read_parquet(str(path), hive_partitioning=False)


def directory(db, path):
    read(db, path).project("ts_code,exchange").create_view(
        "ths_directory_source", replace=True
    )
    db.execute(
        "CREATE OR REPLACE TEMP TABLE ths_directory AS FROM ths_directory_source"
    )
    return {
        row[0]
        for row in db.sql(
            "SELECT ts_code FROM ths_directory WHERE exchange='A'"
        ).fetchall()
    }


def _bind_records(db, records):
    # Column binding only. DuckDB owns all filtering, key checks and conversion.
    db.execute(f"CREATE OR REPLACE TEMP TABLE ths_market ({SCHEMA})")
    for fields, group in groupby(records, attrgetter("fields")):
        columns = dict(zip(fields, zip(*map(attrgetter("values"), group)), strict=True))
        for name, values in columns.items():
            if name == "weight":
                for v in values:
                    if v is not None and (
                        type(v) not in (int, Decimal)
                        or abs(v) >= 1000000
                        or Decimal(v) != Decimal(v).quantize(Decimal("0.000001"))
                    ):
                        raise ValueError("同花顺板块成分权重无法无损写入 DECIMAL(12,6)")
            elif any(v is not None and not isinstance(v, str) for v in values):
                raise ValueError(f"同花顺板块成分字段类型错误 {name}")
        params = ", ".join(f"unnest(?::{kind}[])" for kind in RAW_TYPES)
        db.execute(
            f"INSERT INTO ths_market SELECT {params}",
            [columns[name] for name in FIELDS],
        )
    return db.table("ths_market")


def _keys(data, expected_count):
    size, keys, invalid = data.aggregate("""count(*),count(distinct (ts_code,con_code)),
        count(*) filter(ts_code is null or con_code is null or trim(ts_code)='' or trim(con_code)='')""").fetchone()
    if size != expected_count or invalid or keys != size:
        raise ValueError(
            f"同花顺板块成分行数或组合键异常 行数={size} 唯一键={keys} 空键={invalid}"
        )


def _equal(actual, expected):
    if (
        actual.except_(expected).limit(1).fetchone()
        or expected.except_(actual).limit(1).fetchone()
    ):
        raise ValueError("同花顺板块成分七列不一致")


def _capture(db, day, client, path, list_info):
    start = require_snapshot_day(day)
    result = client.market()
    market = _bind_records(db, result.records)
    _keys(market, len(result.records))
    market.write_parquet(str(path))
    _equal(read(db, path), market)
    db.execute("DROP TABLE ths_market")
    return {
        "as_of_trade_date": day,
        "started_at": start,
        "completed_at": require_snapshot_day(day),
        "list_sha256": list_info["file_sha256"],
        "list_version": list_info["audit_file_version"],
        "market_sha256": fingerprint(path),
        "market_rows": len(result.records),
        "market_pages": result.statistics.accepted_page_count,
        "request_count": result.statistics.request_count,
        "retry_count": result.statistics.retry_count,
        "empty_codes": [],
    }


def _selected(db, path):
    read(db, path).create_view("ths_market_source", replace=True)
    counts = db.sql("""SELECT count(*) filter(d.exchange='A'),
            count(*) filter(d.exchange<>'A'),
            count(*) filter(d.ts_code is not null and d.exchange is null),
            count(*) filter(d.ts_code is null)
        FROM ths_market_source m LEFT JOIN ths_directory d USING(ts_code)""").fetchone()
    data = db.sql("""SELECT m.* FROM ths_market_source m JOIN ths_directory d USING(ts_code)
                    WHERE d.exchange='A'""")
    return data, dict(
        zip(
            (
                "source_rows",
                "other_market_rows",
                "unknown_market_rows",
                "unlisted_rows",
            ),
            counts,
            strict=True,
        )
    )


def verify_list(info, list_info):
    if (
        info["list_sha256"] != list_info["file_sha256"]
        or info["list_version"] != list_info["audit_file_version"]
    ):
        raise ValueError("同花顺板块成分绑定的列表版本已变化")


def _codes(data):
    return {r[0] for r in data.project("ts_code").distinct().fetchall()}


def validate_file(db, path, info, targets, *, raw=None, expected=None):
    data = read(db, path)
    types = RAW_TYPES if raw is None else SILVER_TYPES
    if tuple(data.columns) != FIELDS or tuple(map(str, data.types)) != types:
        raise ValueError("同花顺板块成分字段或类型不符")
    _keys(data, info["source_rows"])
    present = _codes(data)
    empty = set(info["empty_codes"])
    if (
        present & empty
        or present | empty != targets
        or len(empty) != len(info["empty_codes"])
    ):
        raise ValueError("同花顺板块成分缺少空板块确认或板块范围不符")
    if raw is not None:
        expected = read(db, raw).project(PROJECTION)
    if expected is not None:
        _equal(data, expected)
    return {
        "target_boards": len(targets),
        "nonempty_boards": len(present),
        "empty_boards": len(empty),
        "unfinished_boards": 0,
    }


def prepare_raw(db, folder, day, targets, list_info, cancelled, log):
    path = folder / "market.parquet"
    receipt = folder / "collection.json"
    client = None
    if receipt.exists():
        info = json.loads(receipt.read_text())
        verify_list(info, list_info)
        if (
            info["as_of_trade_date"] != day
            or fingerprint(path) != info["market_sha256"]
        ):
            raise ValueError("同花顺板块成分暂存源版本冲突")
    else:
        require_snapshot_day(day)
        client = MemberDownload(day, cancelled, log)
        info = _capture(db, day, client, path, list_info)
        save_record(receipt, info)
    data, counts = _selected(db, path)
    if sum(counts.values()) != info["market_rows"]:
        raise ValueError("同花顺板块成分市场归属计数不符")
    info.update(counts)
    present = _codes(data)
    remaining = sorted(targets - present - set(info["empty_codes"]))
    log(
        f"{day} 同花顺板块成分 全市场={info['market_rows']} 保留={info['source_rows']} 有行={len(present)} 待单查={len(remaining)}"
    )
    if remaining:
        require_snapshot_day(day)
        client = client or MemberDownload(day, cancelled, log)
        for code, stats in client.confirm(remaining):
            info["empty_codes"].append(code)
            info["request_count"] += stats.request_count
            info["retry_count"] += stats.retry_count
            info["completed_at"] = require_snapshot_day(day)
            save_record(receipt, info)
    return data, info


def publish(db, root, operation, day, list_info, *, raw_info, cancelled, log):
    silver = raw_info is not None
    raw = raw_ths_member_path(root, day)
    listing = silver_ths_index_path(root, day)
    target = silver_ths_member_path(root, day) if silver else raw
    stage = safe_path(root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "ths_member")
    folder = safe_path(stage / operation / day / ("silver" if silver else "raw"))
    folder.mkdir(parents=True, exist_ok=True)
    checkpoint = folder / "checkpoint.json"
    candidate = folder / "part-000.parquet"
    with (stage / f"{day}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        targets = directory(db, listing)
        if silver:
            verify_list(raw_info, list_info)
        if checkpoint.exists():
            info = json.loads(checkpoint.read_text())
            verify_list(info, list_info)
            if info["target"] != str(target) or info["as_of_trade_date"] != day:
                raise ValueError("同花顺板块成分检查点不匹配")
            if silver and info["raw_sha256"] != raw_info["file_sha256"]:
                raise ValueError("同花顺板块成分 Raw 版本已变化")
        else:
            if target.exists():
                raise ValueError(f"{day} 同花顺板块成分已有文件，请从原运行恢复")
            if silver:
                info = {
                    k: raw_info[k]
                    for k in (
                        "as_of_trade_date",
                        "started_at",
                        "completed_at",
                        "source_rows",
                        "empty_codes",
                        "list_sha256",
                        "list_version",
                    )
                }
                info["raw_sha256"] = raw_info["file_sha256"]
                data = read(db, raw).project(PROJECTION)
            else:
                data, info = prepare_raw(
                    db, folder, day, targets, list_info, cancelled, log
                )
            data.order(ORDER).write_parquet(str(candidate))
            info.update(
                validate_file(
                    db,
                    candidate,
                    info,
                    targets,
                    raw=raw if silver else None,
                    expected=data,
                )
            )
            info.update(
                target=str(target), file_sha256=fingerprint(candidate), published=False
            )
            save_record(checkpoint, info)
        if stat_version(listing) != info["list_version"]:
            raise ValueError("同花顺板块成分发布前列表版本已变化")
        return promote_snapshot(
            checkpoint,
            info,
            candidate,
            target,
            cancelled,
            f"{day} 同花顺板块成分",
            lambda: validate_file(
                db, target, info, targets, raw=raw if silver else None
            ),
        )
