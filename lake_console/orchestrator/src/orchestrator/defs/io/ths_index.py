"""Collect only today's board list and publish a recoverable file per layer."""

import fcntl
import json
from datetime import datetime
from pathlib import Path

from orchestrator.defs.io.limit_list_d import (
    fingerprint,
    replace_file,
    safe_path,
    save_record,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    raw_ths_index_path,
    silver_ths_index_path,
)
from orchestrator.defs.run_contracts import ths_index as contract
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
)
from orchestrator.tushare_download.source_contract import scalar_matches

RAW_SCHEMA = ", ".join(
    f'"{name}" {kind}'
    for name, kind in zip(contract.FIELDS, contract.RAW_TYPES, strict=True)
)
SILVER_PROJECTION = """ts_code, name, "count", exchange,
    strptime(list_date, '%Y%m%d')::DATE AS list_date, "type" """


def now():
    return datetime.now(contract.SHANGHAI)


def download_snapshot(day, cancelled, progress):
    start = now()
    if start.date().isoformat() != day or start.time() < contract.RELEASE_TIME:
        raise ValueError(f"{day} 同花顺板块列表只可在当日更新窗口内采集")
    task = DownloadTask("ths_index", DownloadMode.SNAPSHOT)
    with TushareDownloader.load().download(
        task, control=DownloadControl(is_cancelled=cancelled), on_progress=progress
    ) as stream:
        result = next(iter(stream))
        end = now()
        if end.date() != start.date():
            raise ValueError(f"{day} 同花顺板块列表请求跨日")
        if not result.termination.all_scopes_complete or not result.records:
            raise ValueError(f"{day} 同花顺板块列表为空或不完整")
        if not result.observed_field_sets or any(
            sorted(names) != sorted(contract.FIELDS)
            for names in result.observed_field_sets
        ):
            raise ValueError(f"{day} 同花顺板块列表返回字段不符")
        rows = [record.as_mapping() for record in result.records]
        for field in contract.THS_INDEX_CONTRACT.fields:
            if any(
                not scalar_matches(row[field.name], field.source_kind, field.nullable)
                for row in rows
            ):
                raise ValueError(f"{day} 同花顺板块列表字段类型不符 {field.name}")
        return rows, {
            "as_of_trade_date": start.date().isoformat(),
            "started_at": start.isoformat(),
            "completed_at": end.isoformat(),
            "request_count": result.statistics.request_count,
            "retry_count": result.statistics.retry_count,
            "source_rows": len(rows),
        }


def projected_raw(db, raw):
    return db.read_parquet(str(raw), hive_partitioning=False).project(SILVER_PROJECTION)


def validate_file(db, path, source_rows, *, raw=None):
    """Shared candidate and blocking checks. A source count may legitimately be NULL."""
    data = db.read_parquet(str(path), hive_partitioning=False)
    types = contract.RAW_TYPES if raw is None else contract.SILVER_TYPES
    if tuple(data.columns) != contract.FIELDS or tuple(map(str, data.types)) != types:
        raise ValueError(f"同花顺板块列表列或类型不符 {path}")
    rows, unique, empty, missing = data.aggregate(
        """count(*), count(distinct ts_code), count(*) filter (trim(ts_code) = ''),
           count(*) filter ("count" is null)"""
    ).fetchone()
    if not rows or rows != source_rows or unique != rows or empty:
        raise ValueError(f"同花顺板块列表行数或唯一板块代码不符 {path}")
    if raw is not None:
        expected = projected_raw(db, raw)
        if (
            expected.aggregate("count(*)").fetchone()[0] != rows
            or data.except_(expected).limit(1).fetchone()
        ):
            raise ValueError(f"同花顺板块列表 Silver 与 Raw 不一致 {path}")
    groups = (
        data.aggregate('exchange, "type", count(*)')
        .order('exchange, "type"')
        .fetchall()
    )
    return {
        "unique_codes": unique,
        "null_member_counts": missing,
        "market_types": [{"exchange": m, "type": t, "rows": n} for m, t, n in groups],
    }


def publish(db, root, operation, day, *, raw_info, cancelled, progress):
    silver = raw_info is not None
    raw = raw_ths_index_path(root, day)
    target = silver_ths_index_path(root, day) if silver else raw
    staging = safe_path(
        root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "ths_index"
    )
    staging.mkdir(parents=True, exist_ok=True)
    folder = safe_path(staging / operation / day / ("silver" if silver else "raw"))
    checkpoint = folder / "checkpoint.json"
    candidate = folder / "part-000.parquet"
    with (staging / f"{day}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if checkpoint.is_file():
            info = json.loads(checkpoint.read_text())
            if info["target"] != str(target) or info["as_of_trade_date"] != day:
                raise ValueError(f"{day} 同花顺板块列表检查点不匹配")
            if silver and info["raw_sha256"] != raw_info["file_sha256"]:
                raise ValueError(f"{day} 同花顺板块列表输入版本变化")
        else:
            if target.exists():
                raise ValueError(f"{day} 同花顺板块列表已有文件，请从原运行恢复")
            folder.mkdir(parents=True, exist_ok=True)
            if silver:
                info = {
                    k: raw_info[k]
                    for k in (
                        "as_of_trade_date",
                        "source_rows",
                        "started_at",
                        "completed_at",
                    )
                }
                info["raw_sha256"] = raw_info["file_sha256"]
                relation = projected_raw(db, raw)
            else:
                rows, info = download_snapshot(day, cancelled, progress)
                relation = db.sql(
                    f"SELECT r.* FROM (SELECT unnest(?::STRUCT({RAW_SCHEMA})[]) AS r)",
                    params=[rows],
                )
            relation.order("ts_code").write_parquet(str(candidate))
            info.update(
                target=str(target), file_sha256=fingerprint(candidate), published=False
            )
            validate_file(
                db, candidate, info["source_rows"], raw=raw if silver else None
            )
            save_record(checkpoint, info)

        return promote_snapshot(
            checkpoint,
            info,
            candidate,
            target,
            cancelled,
            f"{day} 同花顺板块列表",
            lambda: validate_file(
                db, target, info["source_rows"], raw=raw if silver else None
            ),
        )


def promote_snapshot(
    checkpoint, info, candidate, target, cancelled, label, validate_existing
):
    """Finish a checked THS snapshot, including a rename interrupted before accounting."""
    if target.exists():
        if fingerprint(target) != info["file_sha256"]:
            raise ValueError(f"{label}目标文件版本冲突")
        validate_existing()
    else:
        if info["published"] or fingerprint(candidate) != info["file_sha256"]:
            raise ValueError(f"{label}候选文件与记录不一致")
        if cancelled():
            raise InterruptedError(f"{label}发布已取消")
        replace_file(candidate, target)
        if fingerprint(target) != info["file_sha256"]:
            raise ValueError(f"{label}发布后摘要不符")
    if not info["published"]:
        info["published"] = True
        save_record(checkpoint, info)
    return target, info
