"""Freeze and capture monthly references, then reconcile and publish by trading day."""

import json
from datetime import date
from itertools import groupby
from shutil import disk_usage
from time import monotonic

from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListPending,
    check_cancelled,
    download_day,
    fingerprint,
    read_partition,
    replace_file,
    safe_path,
    save_record,
    trade_day,
    write_source,
)
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.prod_db.limit_list_d import (
    PROD_FIELDS,
    PROD_TYPES,
    capture_prod_month,
)
from orchestrator.defs.run_contracts.limit_list_d import LAYERS


def plan_history(db, store, start, end, max_days):
    first, stop = trade_day(start), trade_day(end)
    if first >= stop or max_days <= 0:
        raise LimitListError("每日涨跌停名单历史范围或日期预算无效")
    calendar = silver_trade_calendar_path(store.root)
    calendar_sha = fingerprint(calendar)
    if calendar_sha is None:
        raise LimitListError("股票交易日历未就绪")
    result = db.execute(
        """SELECT DISTINCT trade_date::DATE FROM read_parquet(?, hive_partitioning=false)
        WHERE exchange = 'SSE' AND is_open
        AND trade_date >= ?::DATE AND trade_date < ?::DATE
        ORDER BY 1 LIMIT ?""",
        [str(calendar), first, stop, max_days + 1],
    ).fetchall()
    if not result or len(result) > max_days or fingerprint(calendar) != calendar_sha:
        raise LimitListError("交易日历为空、超出日期预算或在读取期间改变")
    days = [row[0].isoformat() for row in result]
    months = {}
    for month, grouped in groupby(days, key=lambda day: day[:7]):
        month_start = date.fromisoformat(f"{month}-01")
        next_month = date(
            month_start.year + (month_start.month == 12), month_start.month % 12 + 1, 1
        )
        months[month] = {
            "start": max(first, month_start).isoformat(),
            "end": min(stop, next_month).isoformat(),
            "days": list(grouped),
        }
    return {
        "days": days,
        "months": months,
        "calendar_sha": calendar_sha,
        "historical_last_day": days[-1],
        "expected_files": 2 * len(days),
        "max_events": 4 * len(days),
        "baseline": {
            day: {
                layer: fingerprint(store.target(day, layer)) for layer, _, _ in LAYERS
            }
            for day in days
        },
    }


def capture_month(
    db,
    store,
    operation,
    plan,
    month,
    resource,
    *,
    max_rows,
    max_bytes,
    timeout_ms,
    cancelled,
):
    monthly = plan["months"][month]
    work = safe_path(store.operation(operation) / "prod" / month)
    path, receipt = work / "part-000.parquet", work / "capture.json"
    if min(max_rows, max_bytes, timeout_ms) <= 0:
        raise LimitListError("Prod 月度捕获预算必须大于零")
    check_cancelled(cancelled)
    with store.lock(f"{operation}-{month}"):
        if receipt.exists():
            evidence = json.loads(receipt.read_text())
            if evidence["sha"] != fingerprint(path) or evidence["range"] != monthly:
                raise LimitListError(f"{month} Prod 封存与冻结范围或指纹不符")
            if evidence["rows"] > max_rows or path.stat().st_size > max_bytes:
                raise LimitListError(f"{month} 已封存 Prod 文件超出当前预算")
            return path, evidence
        work.mkdir(parents=True, exist_ok=True)
        if disk_usage(work).free < max_bytes:
            raise LimitListError(f"{month} Prod 封存的可用空间不足")
        pending = safe_path(work / "candidate.parquet")
        started = monotonic()
        evidence = capture_prod_month(
            db,
            resource,
            date.fromisoformat(monthly["start"]),
            date.fromisoformat(monthly["end"]),
            pending,
            max_rows=max_rows,
            timeout_ms=timeout_ms,
            cancelled=cancelled,
        )
        if {entry[0] for entry in evidence["counts"]} - set(monthly["days"]):
            raise LimitListError(f"{month} Prod 捕获含冻结交易日之外的记录")
        rel = read_partition(db, pending)
        if (
            tuple(rel.columns) != PROD_FIELDS
            or tuple(map(str, rel.types)) != PROD_TYPES
            or rel.aggregate("count(*)").fetchone()[0] != evidence["rows"]
        ):
            raise LimitListError(f"{month} Prod 月度候选字段或行数读回不符")
        size = pending.stat().st_size
        if size > max_bytes:
            raise LimitListError(f"{month} Prod 月度候选超出空间预算")
        check_cancelled(cancelled)
        replace_file(pending, path)
        evidence.update(
            sha=fingerprint(path),
            range=monthly,
            bytes=size,
            seconds=monotonic() - started,
        )
        save_record(receipt, evidence)
        return path, evidence


def record_differences(db, source, prod, day, target):
    key = 'ts_code, "limit"'
    comparisons = []
    for field in PROD_FIELDS[2:-1]:
        name = f'"{field}"'
        status = (
            "CASE WHEN s.limit_amount IS NULL AND p.limit_amount IS NOT NULL "
            "THEN 'accepted_source_null' ELSE 'unexplained_value' END"
            if field == "limit_amount"
            else "'unexplained_value'"
        )
        comparisons.append(
            f"SELECT {key}, '{field}', s.{name}::VARCHAR, p.{name}::VARCHAR, {status} "
            f"FROM source s JOIN prod p USING ({key}) WHERE s.{name} IS DISTINCT FROM p.{name}"
        )
    values = " UNION ALL ".join(comparisons)
    differences = db.sql(
        f"""
        WITH source AS (SELECT * FROM read_parquet(?, hive_partitioning=false)),
             prod AS (SELECT * FROM read_parquet(?, hive_partitioning=false) WHERE trade_date = ?::DATE),
             differences(ts_code, "limit", field, tushare_value, prod_value, status) AS (
                SELECT {key}, NULL::VARCHAR, 'present', NULL::VARCHAR, 'source_only'
                  FROM source ANTI JOIN prod USING ({key})
                UNION ALL
                SELECT {key}, NULL::VARCHAR, NULL::VARCHAR, 'present', 'prod_only'
                  FROM prod ANTI JOIN source USING ({key})
                UNION ALL {values}
             )
        SELECT ?::DATE AS trade_date, * FROM differences ORDER BY ts_code, "limit", field
        """,
        params=[str(source), str(prod), day, day],
    )
    pending = safe_path(target.with_name("differences.candidate.parquet"))
    differences.write_parquet(str(pending))
    replace_file(pending, target)
    return (
        read_partition(db, target)
        .aggregate("count(*), count(*) FILTER (WHERE status <> 'accepted_source_null')")
        .fetchone()
    )


def deliver_day(
    db,
    store,
    operation,
    plan,
    prod,
    capture,
    day,
    *,
    max_bytes,
    cancelled,
    downloader=download_day,
):
    if day not in plan["days"] or day not in capture["range"]["days"]:
        raise LimitListError(f"{day} 超出批准历史日期或当前封存月份")
    work = safe_path(store.operation(operation) / day)
    source, differences, receipt = (
        work / "source.parquet",
        work / "differences.parquet",
        work / "reconciliation.json",
    )
    started = monotonic()
    with store.lock(day):
        check_cancelled(cancelled)
        delivery = safe_path(work / "delivery.json")
        if delivery.is_file():
            return verified_day(db, store, operation, plan, day)
        if (
            not receipt.exists()
            or json.loads(receipt.read_text())["status"] == "pending"
        ):
            work.mkdir(parents=True, exist_ok=True)
            if disk_usage(work).free < max_bytes:
                raise LimitListError(f"{day} 每日涨跌停名单候选空间不足")
            try:
                rows, stats = downloader(day, cancelled=cancelled)
            except LimitListPending:
                save_record(
                    receipt,
                    {"status": "pending", "day": day, "up": 0, "down": 0, "broken": 0},
                )
                raise
            pending = safe_path(work / "source.candidate.parquet")
            write_source(db, rows, pending)
            store.audit(db, day, "raw", path=pending)
            if pending.stat().st_size > max_bytes:
                raise LimitListError(f"{day} 每日涨跌停名单源候选超出空间预算")
            replace_file(pending, source)
            changed, unexplained = record_differences(
                db, source, prod, day, differences
            )
            save_record(
                receipt,
                {
                    "status": "conflict" if unexplained else "verified",
                    "day": day,
                    "source_sha": fingerprint(source),
                    "prod_sha": capture["sha"],
                    "difference_sha": fingerprint(differences),
                    "differences": changed,
                    "unexplained": unexplained,
                    "notes": "Prod 不采集振幅 swing，振幅按 Tushare 源值验收",
                    "requests": stats.request_count,
                    "retries": stats.retry_count,
                },
            )
        evidence = json.loads(receipt.read_text())
        _check_reconciliation(evidence, day, source, differences, capture["sha"])
        remaining = (
            max_bytes
            - source.stat().st_size
            - differences.stat().st_size
            - receipt.stat().st_size
        )
        if remaining <= 0 or disk_usage(work).free < remaining:
            raise LimitListError(f"{day} 每日涨跌停名单对账或候选空间超出预算")
        for layer, _, _ in LAYERS:
            store.publish(
                db,
                operation,
                day,
                layer,
                baseline=plan["baseline"][day][layer],
                source=source,
                max_candidate_bytes=remaining,
                cancelled=cancelled,
                metadata={
                    "source": "tushare"
                    if layer == "raw"
                    else "raw_tushare_limit_list_d",
                    "tushare_capture_sha256": evidence["source_sha"],
                    "prod_capture_sha256": evidence["prod_sha"],
                    "difference_sha256": evidence["difference_sha"],
                    "prod_differences": evidence["differences"],
                },
            )
        result = verified_day(db, store, operation, plan, day)
        save_record(
            delivery,
            {"day": day, "seconds": monotonic() - started, "layers": result},
        )
        return result


def _check_reconciliation(evidence, day, source, differences, prod_sha):
    if (
        evidence["status"] != "verified"
        or evidence["day"] != day
        or evidence["source_sha"] != fingerprint(source)
        or evidence["difference_sha"] != fingerprint(differences)
        or evidence["prod_sha"] != prod_sha
    ):
        raise LimitListError(f"{day} 对账尚未通过或证据已变化")


def verified_month(store, operation, plan, month):
    work = store.operation(operation) / "prod" / month
    capture = json.loads(safe_path(work / "capture.json").read_text())
    if capture["range"] != plan["months"][month] or capture["sha"] != fingerprint(
        work / "part-000.parquet"
    ):
        raise LimitListError(f"{month} 历史封存范围或文件指纹与回执不符")
    return capture


def verified_day(db, store, operation, plan, day):
    if day not in plan["days"]:
        raise LimitListError(f"{day} 超出批准历史日期")
    work = store.operation(operation)
    month = work / "prod" / day[:7]
    capture = json.loads((month / "capture.json").read_text())
    evidence = json.loads((work / day / "reconciliation.json").read_text())
    source, differences = (
        work / day / "source.parquet",
        work / day / "differences.parquet",
    )
    _check_reconciliation(evidence, day, source, differences, capture["sha"])
    delivered = {}
    for layer, _, _ in LAYERS:
        record = json.loads(store.checkpoint(operation, day, layer).read_text())
        counts = store.audit(db, day, layer)
        if (
            record["state"] != "committed"
            or record["day"] != day
            or record["layer"] != layer
            or record["sha"] != fingerprint(store.target(day, layer))
            or record["metadata"]["tushare_capture_sha256"] != evidence["source_sha"]
            or record["metadata"]["difference_sha256"] != evidence["difference_sha"]
            or record["metadata"]["prod_capture_sha256"] != capture["sha"]
            or any(record[name] != count for name, count in counts.items())
        ):
            raise LimitListError(f"{day} {layer} 交付事实与检查点不一致")
        delivered[layer] = record
    original = read_partition(db, source)
    raw = read_partition(db, store.target(day, "raw"))
    if (
        raw.except_(original).limit(1).fetchone()
        or original.except_(raw).limit(1).fetchone()
    ):
        raise LimitListError(f"{day} Raw 字段值与已验收的 Tushare 捕获不一致")
    return delivered


def audit_history(db, store, operation, plan):
    work = store.operation(operation)
    missing = [
        day
        for day in plan["days"]
        if not safe_path(work / day / "delivery.json").is_file()
    ]
    if missing:
        return {"ready": False, "missing_days": missing}
    captures = {
        month: verified_month(store, operation, plan, month) for month in plan["months"]
    }
    reconciliations = {}
    for day in plan["days"]:
        directory = work / day
        evidence = json.loads(safe_path(directory / "reconciliation.json").read_text())
        _check_reconciliation(
            evidence,
            day,
            directory / "source.parquet",
            directory / "differences.parquet",
            captures[day[:7]]["sha"],
        )
        reconciliations[day] = evidence
    totals = {}
    for layer, _, _ in LAYERS:
        expected = {}
        paths = []
        for day in plan["days"]:
            record = json.loads(store.checkpoint(operation, day, layer).read_text())
            target = store.target(day, layer)
            evidence = reconciliations[day]
            if (
                record["state"] != "committed"
                or record["day"] != day
                or record["layer"] != layer
                or record["sha"] != fingerprint(target)
                or record["metadata"]["tushare_capture_sha256"]
                != evidence["source_sha"]
                or record["metadata"]["difference_sha256"] != evidence["difference_sha"]
                or record["metadata"]["prod_capture_sha256"] != evidence["prod_sha"]
            ):
                raise LimitListError(f"{day} {layer} 目标文件与已验收指纹不符")
            expected[day] = (
                record["rows"],
                record["up"],
                record["down"],
                record["broken"],
            )
            paths.append(str(target))
        rel = db.read_parquet(paths, hive_partitioning=False)
        projection = (
            "strptime(trade_date, '%Y%m%d')::DATE" if layer == "raw" else "trade_date"
        )
        observed = {
            day.isoformat(): (rows, up, down, broken)
            for day, rows, up, down, broken in rel.aggregate(
                f"""{projection} AS day, count(*),
                count(*) FILTER (WHERE "limit"='U'), count(*) FILTER (WHERE "limit"='D'),
                count(*) FILTER (WHERE "limit"='Z')""",
                group_expr=projection,
            ).fetchall()
        }
        if observed != expected:
            raise LimitListError(f"{layer} 批量读回的日期、行数或类别与回执不符")
        totals[layer] = sum(count[0] for count in observed.values())
    for day in {plan["days"][0], plan["days"][-1]}:
        verified_day(db, store, operation, plan, day)
    return {"ready": True, "days": len(plan["days"]), "rows": totals}
