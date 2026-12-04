"""Freeze, deliver and reconcile one explicitly bounded history batch."""

import json
from datetime import date
from shutil import disk_usage

from orchestrator.defs.io.stk_limit import (
    StkLimitInvalid,
    audit_file,
    download_day,
    file_hash,
    save_receipt,
    sync,
    verify_not_cancelled,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.prod_db.stk_limit import capture_prod_stk_limit
from orchestrator.defs.resources import ProdPostgresResource
from orchestrator.defs.run_contracts.stk_limit import FIRST_DAY


def plan_history(db, store, instance, start, end, *, max_days):
    if max_days <= 0 or not date.fromisoformat(FIRST_DAY) <= date.fromisoformat(
        start
    ) < date.fromisoformat(end):
        raise StkLimitInvalid("历史区间须从已批准的 2024 年及以后开始")
    calendar = silver_trade_calendar_path(store.root)
    days = [
        str(row[0])
        for row in db.execute(
            """
        SELECT DISTINCT trade_date FROM read_parquet(?, hive_partitioning=false)
        WHERE exchange = 'SSE' AND is_open
        AND trade_date >= ?::DATE AND trade_date < ?::DATE ORDER BY trade_date LIMIT ?
        """,
            [str(calendar), start, end, max_days + 1],
        ).fetchall()
    ]
    if not days:
        raise StkLimitInvalid("批准日期范围内没有交易日")
    if len(days) > max_days:
        raise StkLimitInvalid("历史范围超过 --max-days")
    keys = set(instance.get_dynamic_partitions("cn_a_stock_current_trade_days"))
    return {
        "start": start,
        "end_exclusive": end,
        "days": days,
        "calendar_sha256": file_hash(calendar),
        "unregistered": sorted(set(days) - keys),
        "expected_files": len(days) * 2,
        "max_events": len(days) * 4,
        "base": {
            day: {
                layer: file_hash(store.target(day, layer))
                for layer in ("raw", "silver")
            }
            for day in days
        },
    }


def capture_batch(
    db,
    store,
    operation,
    plan,
    *,
    fetch_size,
    max_rows,
    max_capture_bytes,
    timeout_ms,
    cancelled,
):
    work = store.work(operation, plan["days"][0], "raw").parent
    work.mkdir(parents=True, exist_ok=True)
    path, receipt = work / "prod.parquet", work / "prod.json"
    if max_capture_bytes <= 0:
        raise StkLimitInvalid("历史捕获文件预算必须大于零")
    if receipt.exists():
        meta = json.loads(receipt.read_text())
        if meta["sha"] != file_hash(path):
            raise StkLimitInvalid("Prod 封存文件与回执指纹不同")
        if meta["rows"] > max_rows or path.stat().st_size > max_capture_bytes:
            raise StkLimitInvalid("已封存的 Prod 批次超过当前批准预算")
        return path
    if disk_usage(work).free < max_capture_bytes:
        raise StkLimitInvalid("历史捕获空间不足")
    pending = work / "prod.candidate.parquet"
    count = capture_prod_stk_limit(
        db,
        ProdPostgresResource(),
        plan["start"],
        plan["end_exclusive"],
        pending,
        fetch_size=fetch_size,
        max_rows=max_rows,
        timeout_ms=timeout_ms,
        cancelled=cancelled,
    )
    verify_not_cancelled(cancelled)
    if pending.stat().st_size > max_capture_bytes:
        raise StkLimitInvalid("历史捕获候选文件超出批准预算")
    sync(pending)
    pending.replace(path)
    sync(work)
    save_receipt(receipt, {"sha": file_hash(path), "rows": count})
    return path


def compare_prod(db, prod_file, day):
    return db.execute(
        """
        WITH prod AS (
            SELECT * FROM read_parquet(?, hive_partitioning=false) WHERE trade_date = ?::DATE
        )
        SELECT
            (SELECT count(*) FROM prod ANTI JOIN stk_limit_capture USING (ts_code)),
            (SELECT count(*) FROM stk_limit_capture ANTI JOIN prod USING (ts_code)),
            (SELECT count(*) FROM prod p JOIN stk_limit_capture s USING (ts_code)
                WHERE p.pre_close IS DISTINCT FROM s.pre_close
                   OR p.up_limit IS DISTINCT FROM s.up_limit
                   OR p.down_limit IS DISTINCT FROM s.down_limit)
        """,
        [str(prod_file), day],
    ).fetchone()


def deliver_day(db, store, operation, plan, prod_file, day, *, cancelled):
    if day not in plan["days"]:
        raise StkLimitInvalid("指定日期在历史冻结范围外")
    with store.lock(day):
        for layer in ("raw", "silver"):
            verify_not_cancelled(cancelled)
            expected = plan["base"][day][layer]
            existing_receipt = store.work(operation, day, layer) / "checkpoint.json"
            metadata = {}
            if not existing_receipt.exists():
                if file_hash(store.target(day, layer)) != expected:
                    raise StkLimitInvalid(f"{day} {layer} 目标与冻结基线不一致")
                if layer == "raw":
                    rows, excluded, statistics = download_day(day, cancelled=cancelled)
                    _, metadata = store.build(db, operation, day, "raw", rows=rows)
                    prod_only, source_only, changed = compare_prod(db, prod_file, day)
                    metadata.update(
                        source="tushare",
                        excluded_rows=excluded,
                        pages=statistics.accepted_page_count,
                        requests=statistics.request_count,
                        retries=statistics.retry_count,
                        prod_only=prod_only,
                        source_only=source_only,
                        prod_diff_prices=changed,
                    )
                else:
                    _, metadata = store.build(db, operation, day, "silver")
                    metadata.update(source="raw")
            store.commit(
                db,
                operation,
                day,
                layer,
                base=expected,
                metadata=metadata,
                cancelled=cancelled,
            )
    return day


def audit_history(db, store, operation, plan):
    verified = {}
    for day in plan["days"]:
        verified[day] = {}
        for layer in ("raw", "silver"):
            verified[day][layer] = verified_delivery(store, operation, day, layer)
    for layer in ("raw", "silver"):
        paths = [str(store.target(day, layer)) for day in verified]
        rel = db.read_parquet(paths, hive_partitioning=False)
        observed = dict(
            rel.aggregate("CAST(trade_date AS VARCHAR), count(*)").fetchall()
        )
        expected = {
            (day.replace("-", "") if layer == "raw" else day): layers[layer]["rows"]
            for day, layers in verified.items()
        }
        if observed != expected:
            raise StkLimitInvalid("历史文件整体日期与行数对账失败")
        for day in (plan["days"][0], plan["days"][-1]):
            audit_file(db, store.target(day, layer), day, layer)
    return verified


def verified_delivery(store, operation, day, layer):
    record = json.loads(
        (store.work(operation, day, layer) / "checkpoint.json").read_text()
    )
    if (record["day"], record["layer"], record["state"]) != (day, layer, "committed"):
        raise StkLimitInvalid(f"{day} {layer} 尚未完成文件交付")
    if file_hash(store.target(day, layer)) != record["sha"]:
        raise StkLimitInvalid(f"{day} {layer} 文件与交付回执不符")
    if (
        layer == "silver"
        and file_hash(store.target(day, "raw")) != record["raw_sha256"]
    ):
        raise StkLimitInvalid(f"{day} Silver 对应的 Raw 已变更")
    return record
