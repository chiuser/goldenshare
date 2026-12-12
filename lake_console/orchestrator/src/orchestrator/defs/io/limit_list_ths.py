"""Collect five independent THS lists and publish one partition per trading day."""

import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from time import monotonic, sleep

from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.ths_index import promote_snapshot
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.tushare_download import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
    TushareDownloader,
)
from orchestrator.tushare_download.contracts.limit_list_ths import CATEGORIES, PAGE_SIZE
from orchestrator.tushare_download.download_models import DownloadProgressEvent
from orchestrator.tushare_download.source_contract import scalar_matches

RAW_SELECT = "SELECT " + ", ".join(
    f'unnest(?::{kind}[]) AS "{name}"'
    for name, kind in zip(contract.FIELDS, contract.RAW_TYPES, strict=True)
)
SILVER_PROJECTION = (
    "* REPLACE("
    + ", ".join(
        (
            "strptime(trade_date,'%Y%m%d')::DATE AS trade_date",
            *(
                f"strptime({field},'%Y-%m-%d %H:%M:%S') AS {field}"
                for field in contract.TIME_FIELDS
            ),
        )
    )
    + ")"
)
ORDER = "limit_type, ts_code"
# Tushare 0355 allows 500 requests per minute, including retries.
INTERVAL = 60 / 500


def validate_pages(info):
    pools = info.get("categories", {})
    if set(pools) != set(CATEGORIES):
        raise ValueError(f"同花顺涨跌停榜单未齐备，已收到 {list(pools)}")
    for kind, unit in pools.items():
        full_pages = unit["rows"] // PAGE_SIZE
        if (
            not unit["pages_complete"]
            or unit["page_count"] != full_pages + 1
            or unit["last_offset"] != full_pages * PAGE_SIZE
            or unit["request_count"] != unit["page_count"] + unit["retry_count"]
        ):
            raise ValueError(f"{kind} 分页未完整结束")
    if (
        sum(p["rows"] for p in pools.values()) != info["source_rows"]
        or not info["source_rows"]
    ):
        raise ValueError("同花顺涨跌停榜单整日为空或合计不符")


def _unit_rows(result, day, kind):
    stamp = day.replace("-", "")
    if (
        result.unit.enum_values != (("limit_type", (kind,)),)
        or len(result.request_inputs) != 1
        or dict(result.request_inputs[0]) != {"trade_date": stamp, "limit_type": kind}
    ):
        raise ValueError(f"{day} {kind} 请求类别或日期不符")
    if not result.observed_field_sets or any(
        sorted(fields) != sorted(contract.FIELDS)
        for fields in result.observed_field_sets
    ):
        raise ValueError(f"{day} {kind} 返回字段不符")
    for record in result.records:
        values = record.as_mapping()
        if values["trade_date"] != stamp or values["limit_type"] != kind:
            raise ValueError(f"{day} {kind} 日期或类别不符 {values['ts_code']}")
        for f in contract.LIMIT_LIST_THS_CONTRACT.fields:
            if not scalar_matches(values[f.name], f.source_kind, f.nullable):
                raise ValueError(f"{day} {kind} 字段类型不符 {f.name}")
        for field in contract.TIME_FIELDS:
            value = values[field]
            if value is not None:
                try:
                    parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(
                        tzinfo=contract.SHANGHAI
                    )
                except ValueError as exc:
                    raise ValueError(
                        f"{day} {kind} {values['ts_code']} {field} 时刻无效"
                    ) from exc
                if parsed.strftime("%Y-%m-%d %H:%M:%S") != value:
                    raise ValueError(
                        f"{day} {kind} {values['ts_code']} {field} 格式不符"
                    )
        yield tuple(values[name] for name in contract.FIELDS)


def download_day(day, cancelled, progress):
    task = DownloadTask(
        "limit_list_ths",
        DownloadMode.BY_POINT,
        points=(day,),
        enum_values={"limit_type": CATEGORIES},
    )
    client = TushareDownloader.load()
    start = datetime.now(contract.SHANGHAI)
    last_start = monotonic()

    def observe(event):
        nonlocal last_start
        if event.event == DownloadProgressEvent.UNIT_COMPLETED:
            return
        observed = monotonic()
        try:
            if progress is not None:
                progress(event)
        finally:
            if event.event == DownloadProgressEvent.RETRY_SCHEDULED:
                last_start = observed + event.retry_delay_seconds
            else:
                delay = last_start + INTERVAL - monotonic()
                if delay > 0:
                    sleep(delay)
                last_start = monotonic()

    pools, rows = {}, []
    with client.download(
        task, control=DownloadControl(is_cancelled=cancelled), on_progress=observe
    ) as stream:
        for kind, result in zip(CATEGORIES, stream, strict=True):
            rows.extend(_unit_rows(result, day, kind))
            stats = result.statistics
            pools[kind] = {
                "rows": len(result.records),
                "request_count": stats.request_count,
                "retry_count": stats.retry_count,
                "pages_complete": result.termination.all_scopes_complete,
                "page_count": stats.accepted_page_count,
                "last_offset": result.termination.last_position.offset,
            }
    info = {
        "as_of_trade_date": day,
        "started_at": start.isoformat(),
        "completed_at": datetime.now(contract.SHANGHAI).isoformat(),
        "source_rows": len(rows),
        "categories": pools,
        "request_count": sum(p["request_count"] for p in pools.values()),
        "retry_count": sum(p["retry_count"] for p in pools.values()),
    }
    validate_pages(info)
    return rows, info


def projected_raw(db, path):
    return db.read_parquet(str(path), hive_partitioning=False).project(
        SILVER_PROJECTION
    )


def validate_file(db, path, day, info, *, raw=None, original=None):
    validate_pages(info)
    data = db.read_parquet(str(path), hive_partitioning=False)
    types = contract.RAW_TYPES if raw is None else contract.SILVER_TYPES
    if tuple(data.columns) != contract.FIELDS or tuple(map(str, data.types)) != types:
        raise ValueError(f"{day} 同花顺涨跌停榜单列或类型不符")
    expected_date = day.replace("-", "") if raw is None else date.fromisoformat(day)
    actual = data.order(ORDER).fetchall()
    counts = Counter()
    previous = None
    for row in actual:
        kind, code = row[7], row[1]
        if (
            row[0] != expected_date
            or not code
            or not code.strip()
            or kind not in CATEGORIES
        ):
            raise ValueError(f"{day} 日期或业务键不符 {kind} {code}")
        if (kind, code) == previous:
            raise ValueError(f"{day} {kind} 股票重复 {code}")
        previous = kind, code
        counts[kind] += 1
    for kind, pool in info["categories"].items():
        if counts[kind] != pool["rows"]:
            raise ValueError(
                f"{day} {kind} 实际 {counts[kind]} 行，源端 {pool['rows']} 行"
            )

    # Equal lengths and ordered, unique keys make this a lossless two-way comparison.
    expected = projected_raw(db, raw).order(ORDER).fetchall() if raw else original
    if expected is not None:
        if original is not None:
            expected = sorted(original, key=lambda r: (r[7], r[1]))
        for a, b in zip(actual, expected, strict=True):
            if a != b:
                diff = [
                    name
                    for name, x, y in zip(contract.FIELDS, a, b, strict=True)
                    if x != y
                ]
                raise ValueError(f"{day} {a[7]} {a[1]} 写入值不符 {diff}")
    return len(actual)


def staging_dir(root):
    return safe_path(
        root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "limit_list_ths"
    )


def publish(db, root, operation, day, *, raw_info, cancelled, progress):
    parsed = date.fromisoformat(day)
    if (
        parsed.isoformat() != day
        or parsed < contract.HISTORY_START
        or not is_sse_open_day(db, silver_trade_calendar_path(root), day)
    ):
        raise ValueError(f"{day} 同花顺涨跌停榜单超出范围或非开市日")
    silver = raw_info is not None
    raw = raw_limit_list_ths_path(root, day)
    target = silver_limit_list_ths_path(root, day) if silver else raw
    staging = staging_dir(root)
    folder = safe_path(staging / operation / day / ("silver" if silver else "raw"))
    checkpoint = folder / "checkpoint.json"
    candidate = folder / "part-000.parquet"
    layer_contract = contract.SILVER_CONTRACT if silver else contract.RAW_CONTRACT
    if silver and fingerprint(raw) != raw_info["file_sha256"]:
        raise ValueError(f"{day} 同花顺涨跌停榜单 Raw 版本变化")
    if checkpoint.is_file():
        info = json.loads(checkpoint.read_text())
        if (info["target"], info["as_of_trade_date"], info["contract"]) != (
            str(target),
            day,
            layer_contract,
        ):
            raise ValueError(f"{day} 同花顺涨跌停榜单检查点不匹配")
        validate_pages(info)
        if silver and info["raw_sha256"] != raw_info["file_sha256"]:
            raise ValueError(f"{day} 同花顺涨跌停榜单 Raw 版本变化")
    else:
        if target.exists():
            raise ValueError(f"{day} 同花顺涨跌停榜单已有文件，请从原运行恢复")
        folder.mkdir(parents=True, exist_ok=True)
        rows = None
        if silver:
            info = {
                k: raw_info[k]
                for k in (
                    "as_of_trade_date",
                    "started_at",
                    "completed_at",
                    "categories",
                    "source_rows",
                    "request_count",
                    "retry_count",
                )
            }
            info["raw_sha256"] = raw_info["file_sha256"]
            relation = projected_raw(db, raw)
        else:
            rows, info = download_day(day, cancelled, progress)
            relation = db.sql(
                RAW_SELECT, params=[list(col) for col in zip(*rows, strict=True)]
            )
        relation.order(ORDER).write_parquet(str(candidate))
        validate_file(
            db, candidate, day, info, raw=raw if silver else None, original=rows
        )
        info.update(
            contract=layer_contract,
            target=str(target),
            file_sha256=fingerprint(candidate),
            published=False,
        )
        save_record(checkpoint, info)
    return promote_snapshot(
        checkpoint,
        info,
        candidate,
        target,
        cancelled,
        f"{day} 同花顺涨跌停榜单",
        lambda: validate_file(db, target, day, info, raw=raw if silver else None),
    )
