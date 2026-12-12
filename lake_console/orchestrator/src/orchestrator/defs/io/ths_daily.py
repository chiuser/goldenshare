"""Single-trade-day download, validation and restartable publication for THS quotes."""

import fcntl
import json
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.ths_index import promote_snapshot
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    raw_ths_daily_path,
    silver_ths_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import ths_daily as contract
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.tushare_download import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
    TushareDownloader,
)
from orchestrator.tushare_download.contracts.ths_daily import PAGE_SIZE
from orchestrator.tushare_download.source_contract import scalar_matches

RAW_SELECT = "SELECT " + ", ".join(
    f'unnest(?::{kind}[]) AS "{name}"'
    for name, kind in zip(contract.FIELDS, contract.RAW_TYPES, strict=True)
)
SILVER_PROJECTION = "* REPLACE(strptime(trade_date,'%Y%m%d')::DATE AS trade_date)"


def validate_pages(info):
    # A full last page needs a subsequent empty page (no total in this contract).
    rows = info["source_rows"]
    if (
        not info["pages_complete"]
        or info["page_count"] != rows // PAGE_SIZE + 1
        or info["last_offset"] != rows - rows % PAGE_SIZE
    ):
        raise ValueError("同花顺板块日线行情分页未完整结束")


def download_day(day, cancelled, progress):
    task = DownloadTask("ths_daily", DownloadMode.BY_POINT, points=(day,))
    start = datetime.now(contract.SHANGHAI)
    with TushareDownloader.load().download(
        task, control=DownloadControl(is_cancelled=cancelled), on_progress=progress
    ) as stream:
        result = next(iter(stream))
        stats = result.statistics
        if not result.records:
            raise ValueError(f"{day} 同花顺板块日线行情整日为空，待发布")
        if not result.observed_field_sets or any(
            sorted(names) != sorted(contract.FIELDS)
            for names in result.observed_field_sets
        ):
            raise ValueError(f"{day} 同花顺板块日线行情返回字段不符")
        info = {
            "as_of_trade_date": day,
            "started_at": start.isoformat(),
            "completed_at": datetime.now(contract.SHANGHAI).isoformat(),
            "source_rows": len(result.records),
            "request_count": stats.request_count,
            "retry_count": stats.retry_count,
            "pages_complete": result.termination.all_scopes_complete,
            "page_count": stats.accepted_page_count,
            "last_offset": result.termination.last_position.offset,
        }
        validate_pages(info)
        rows = []
        for record in result.records:
            values = record.as_mapping()
            for field in contract.THS_DAILY_CONTRACT.fields:
                if not scalar_matches(
                    values[field.name], field.source_kind, field.nullable
                ):
                    raise ValueError(
                        f"{day} 同花顺板块日线行情字段类型不符 {field.name}"
                    )
            rows.append(tuple(values[name] for name in contract.FIELDS))
        return rows, info


def projected_raw(db, path):
    return db.read_parquet(str(path), hive_partitioning=False).project(
        SILVER_PROJECTION
    )


def validate_file(db, path, day, source_rows, *, raw=None, original=None):
    data = db.read_parquet(str(path), hive_partitioning=False)
    types = contract.RAW_TYPES if raw is None else contract.SILVER_TYPES
    if tuple(data.columns) != contract.FIELDS or tuple(map(str, data.types)) != types:
        raise ValueError(f"{day} 同花顺板块日线行情列或类型不符")
    expected_date = f"'{day.replace('-', '')}'" if raw is None else f"DATE '{day}'"
    count, keys, invalid = data.aggregate(
        f"""count(*), count(distinct ts_code),
        count(*) filter(where trade_date is distinct from {expected_date} or trim(ts_code)='')"""
    ).fetchone()
    if not count or count != source_rows or keys != count or invalid:
        raise ValueError(f"{day} 同花顺板块日线行情日期、行数或唯一键不符")
    # Compare before publishing: DECIMAL casts can silently round the source.
    if original is not None and data.order("ts_code").fetchall() != sorted(original):
        raise ValueError(f"{day} 同花顺板块日线行情数值未无损写入")
    if raw is not None:
        expected = projected_raw(db, raw)
        if (
            data.except_(expected).limit(1).fetchone()
            or expected.except_(data).limit(1).fetchone()
        ):
            raise ValueError(f"{day} 同花顺板块日线行情 Silver 与 Raw 不一致")
    return keys


def staging_dir(root):
    return safe_path(root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "ths_daily")


@contextmanager
def locked_day(root, day):
    staging = staging_dir(root)
    staging.mkdir(parents=True, exist_ok=True)
    with (staging / f"{day}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def publish(db, root, operation, day, *, raw_info, cancelled, progress):
    parsed = date.fromisoformat(day)
    if (
        parsed.isoformat() != day
        or parsed < contract.HISTORY_START
        or not is_sse_open_day(db, silver_trade_calendar_path(root), day)
    ):
        raise ValueError(f"{day} 同花顺板块日线行情超出范围或非开市日")
    silver = raw_info is not None
    raw = raw_ths_daily_path(root, day)
    target = silver_ths_daily_path(root, day) if silver else raw
    staging = staging_dir(root)
    folder = safe_path(staging / operation / day / ("silver" if silver else "raw"))
    checkpoint = folder / "checkpoint.json"
    candidate = folder / "part-000.parquet"
    with locked_day(root, day):
        if checkpoint.is_file():
            info = json.loads(checkpoint.read_text())
            if info["target"] != str(target) or info["as_of_trade_date"] != day:
                raise ValueError(f"{day} 同花顺板块日线行情检查点不匹配")
            if silver and info["raw_sha256"] != raw_info["file_sha256"]:
                raise ValueError(f"{day} 同花顺板块日线行情 Raw 版本变化")
        else:
            if target.exists():
                raise ValueError(f"{day} 同花顺板块日线行情已有文件，请从原运行恢复")
            folder.mkdir(parents=True, exist_ok=True)
            rows = None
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
                rows, info = download_day(day, cancelled, progress)
                relation = db.sql(
                    RAW_SELECT, params=[list(col) for col in zip(*rows, strict=True)]
                )
            relation.order("ts_code").write_parquet(str(candidate))
            validate_file(
                db,
                candidate,
                day,
                info["source_rows"],
                raw=raw if silver else None,
                original=rows,
            )
            info.update(
                target=str(target), file_sha256=fingerprint(candidate), published=False
            )
            save_record(checkpoint, info)
        return promote_snapshot(
            checkpoint,
            info,
            candidate,
            target,
            cancelled,
            f"{day} 同花顺板块日线行情",
            lambda: validate_file(
                db, target, day, info["source_rows"], raw=raw if silver else None
            ),
        )
