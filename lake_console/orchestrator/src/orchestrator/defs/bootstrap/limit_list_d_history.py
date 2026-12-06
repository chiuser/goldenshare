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

# Operator-approved values for these historical events. See LLD §12, §16 and §18.
PROD_VALUE_CORRECTIONS = {
    "2026-04-23": (
        "002448.SZ",
        "U",
        (
            ("float_mv", "7981015405.6800", "10170526580.1600"),
            ("turnover_ratio", "15.7600", "12.3600"),
        ),
    ),
    "2026-05-13": (
        "002034.SZ",
        "U",
        (
            ("float_mv", "10763125914.7000", "10872779323.6500"),
            ("turnover_ratio", "9.7700", "9.6700"),
        ),
    ),
    "2026-05-21": (
        "000050.SZ",
        "Z",
        (
            ("float_mv", "18678736873.6000", "18511749202.4000"),
            ("turnover_ratio", "3.9100", "3.9500"),
        ),
    ),
}
# The operator confirmed that this source-only event should be excluded. See LLD §13.
PROD_ABSENCE_DAY = "2026-04-27"
PROD_ABSENCE_KEY = ("603959.SH", "D")
PROD_ABSENCE_VALUES = ("0.0000", "-100.0000")
CORRECTED_DAYS = (*PROD_VALUE_CORRECTIONS, PROD_ABSENCE_DAY)
PROD_PREFERRED_OPERATION = "limit-list-d-history-20240103-20261204-v1"
SOURCE_FALLBACK_START = "2026-10-08"
SOURCE_VALUE_EXCEPTION_DAY = "2026-09-11"
SOURCE_VALUE_EXCEPTION_FIELDS = ("fd_amount", "last_time")
# The exception applies to the exact Tushare and Prod captures verified in LLD §20.
SOURCE_VALUE_EXCEPTION_HASHES = (
    "5f897221fe4b23f9b4f016d1236493be6780d4bef95bf7af95659dd02bcc75f1",
    "2bca63a56344b76860916b13e9d1c99cf808688fa84755ca127f6b598f15cd0c",
)
NONNEGATIVE_FIELDS = frozenset(
    (
        "amount",
        "limit_amount",
        "float_mv",
        "total_mv",
        "turnover_ratio",
        "fd_amount",
        "open_times",
        "limit_times",
    )
)


def uses_prod_values(operation, day):
    return operation == PROD_PREFERRED_OPERATION and "2026-05-22" <= day < "2026-12-05"


def allows_source_fallback(operation, day):
    return uses_prod_values(operation, day) and day >= SOURCE_FALLBACK_START


def retains_source_values(operation, day, source_sha, prod_sha):
    if operation != PROD_PREFERRED_OPERATION or day != SOURCE_VALUE_EXCEPTION_DAY:
        return False
    if (source_sha, prod_sha) != SOURCE_VALUE_EXCEPTION_HASHES:
        raise LimitListError(f"{day} Tushare 或 Prod 文件与批准保留源值的证据不符")
    return True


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


def _missing_value(alias, field):
    column = f'{alias}."{field}"'
    return f"({column} IS NULL OR trim({column}::VARCHAR) = '')"


def _valid_value(alias, field):
    column = f'{alias}."{field}"'
    if field == "close":
        return f"coalesce({column} > 0, false)"
    if field == "pct_chg":
        return f"coalesce({column} >= -100, false)"
    if field in NONNEGATIVE_FIELDS:
        return f"coalesce({column} >= 0, false)"
    return f"NOT {_missing_value(alias, field)}"


def _use_tushare_value(field):
    return (
        f"NOT ({_valid_value('p', field)}) AND ({_valid_value('s', field)} "
        f"OR ({_missing_value('p', field)} AND {_missing_value('s', field)}))"
    )


def record_differences(
    db,
    source,
    prod,
    day,
    target,
    *,
    prefer_prod=False,
    retain_source=False,
    fallback_invalid_prod=False,
):
    key = 'ts_code, "limit"'
    code, kind, corrections = PROD_VALUE_CORRECTIONS.get(day, (None, None, ()))
    approved_values = [
        {
            "code": code,
            "kind": kind,
            "field": field,
            "tushare_value": tushare_value,
            "prod_value": prod_value,
        }
        for field, tushare_value, prod_value in corrections
    ]
    comparisons = []
    for field in PROD_FIELDS[2:-1]:
        name = f'"{field}"'
        status = "'unexplained_value'"
        if fallback_invalid_prod:
            accept_prod = _valid_value("p", field)
            if field in ("close", "pct_chg"):
                accept_prod += f" AND NOT ({_valid_value('s', field)})"
            status = (
                f"CASE WHEN {_use_tushare_value(field)} THEN 'accepted_source_value' "
                f"WHEN {accept_prod} THEN 'accepted_prod_value' ELSE 'unexplained_value' END"
            )
        elif prefer_prod and field not in ("close", "pct_chg"):
            valid = (
                f"p.{name} >= 0"
                if field in NONNEGATIVE_FIELDS
                else f"trim(p.{name}::VARCHAR) <> ''"
            )
            preserve = (
                f"WHEN s.\"limit\" = 'D' AND s.{name} IS NOT NULL AND p.{name} IS NULL "
                "THEN 'accepted_source_value' "
                if retain_source and field in SOURCE_VALUE_EXCEPTION_FIELDS
                else ""
            )
            status = (
                f"CASE {preserve}WHEN {valid} THEN 'accepted_prod_value' "
                "ELSE 'unexplained_value' END"
            )
        elif field == "limit_amount":
            status = (
                "CASE WHEN s.limit_amount IS NULL AND p.limit_amount IS NOT NULL "
                "THEN 'accepted_source_null' ELSE 'unexplained_value' END"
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
                SELECT {key}, NULL::VARCHAR, 'present', NULL::VARCHAR,
                  CASE WHEN ? AND ts_code = ? AND "limit" = ?
                            AND close::VARCHAR = ? AND pct_chg::VARCHAR = ?
                       THEN 'accepted_prod_absence' ELSE 'source_only' END
                  FROM source ANTI JOIN prod USING ({key})
                UNION ALL
                SELECT {key}, NULL::VARCHAR, NULL::VARCHAR, 'present', 'prod_only'
                  FROM prod ANTI JOIN source USING ({key})
                UNION ALL {values}
             )
        SELECT ?::DATE AS trade_date, d.* REPLACE (
            CASE WHEN approved.field IS NOT NULL THEN 'accepted_prod_value'
                 ELSE d.status END AS status)
        FROM differences d
        LEFT JOIN (SELECT unnest(?::STRUCT(
             code VARCHAR, kind VARCHAR, field VARCHAR, tushare_value VARCHAR, prod_value VARCHAR
        )[], recursive := true)) approved
          ON d.ts_code = approved.code AND d."limit" = approved.kind AND d.status = 'unexplained_value'
          AND d.field = approved.field AND d.tushare_value = approved.tushare_value
          AND d.prod_value = approved.prod_value
        ORDER BY d.ts_code, d."limit", d.field
        """,
        params=[
            str(source),
            str(prod),
            day,
            day == PROD_ABSENCE_DAY,
            *PROD_ABSENCE_KEY,
            *PROD_ABSENCE_VALUES,
            day,
            approved_values,
        ],
    )
    pending = safe_path(target.with_name("differences.candidate.parquet"))
    differences.write_parquet(str(pending))
    replace_file(pending, target)
    return (
        read_partition(db, target)
        .aggregate(
            "count(*), count(*) FILTER (WHERE status NOT IN "
            "('accepted_source_null', 'accepted_prod_value', 'accepted_prod_absence', 'accepted_source_value'))"
        )
        .fetchone()
    )


def publication_rows(
    db,
    day,
    source,
    differences,
    *,
    prod=None,
    retain_source=False,
    fallback_invalid_prod=False,
):
    if prod is not None:
        prod_columns = []
        for field in PROD_FIELDS[1:]:
            expr = f'p."{field}"'
            if fallback_invalid_prod and field in PROD_FIELDS[2:-1]:
                expr = (
                    f'CASE WHEN {_use_tushare_value(field)} THEN s."{field}" '
                    f'ELSE {expr} END AS "{field}"'
                )
            elif retain_source and field in SOURCE_VALUE_EXCEPTION_FIELDS:
                expr = (
                    f"""CASE WHEN p."limit" = 'D' THEN coalesce({expr}, s."{field}") """
                    f'ELSE {expr} END AS "{field}"'
                )
            prod_columns.append(expr)
        return db.sql(
            f"""SELECT s.trade_date, {", ".join(prod_columns)}, s.swing
            FROM read_parquet(?, hive_partitioning=false) s
            JOIN read_parquet(?, hive_partitioning=false) p USING (ts_code, "limit")
            WHERE p.trade_date = ?::DATE ORDER BY p.ts_code, p."limit"
            """,
            params=[str(source), str(prod), day],
        )
    if day == PROD_ABSENCE_DAY:
        approved = db.execute(
            """SELECT ts_code, "limit", field, tushare_value, prod_value
            FROM read_parquet(?, hive_partitioning=false)
            WHERE status = 'accepted_prod_absence' AND trade_date = ?::DATE""",
            [str(differences), day],
        ).fetchall()
        original_values = db.execute(
            """SELECT close::VARCHAR, pct_chg::VARCHAR
            FROM read_parquet(?, hive_partitioning=false)
            WHERE ts_code = ? AND "limit" = ?""",
            [str(source), *PROD_ABSENCE_KEY],
        ).fetchall()
        if approved != [(*PROD_ABSENCE_KEY, None, "present", None)] or (
            original_values != [PROD_ABSENCE_VALUES]
        ):
            raise LimitListError(f"{day} 百利科技的排除记录与已批准证据不一致")
        return db.sql(
            """SELECT * FROM read_parquet(?, hive_partitioning=false)
            WHERE NOT (ts_code = ? AND "limit" = ?)""",
            params=[str(source), *PROD_ABSENCE_KEY],
        )
    correction = PROD_VALUE_CORRECTIONS.get(day)
    if correction is None:
        return read_partition(db, source)
    code, kind, values = correction
    approved = db.execute(
        """SELECT field, tushare_value, prod_value
        FROM read_parquet(?, hive_partitioning=false)
        WHERE status = 'accepted_prod_value' AND trade_date = ?::DATE
          AND ts_code = ? AND "limit" = ? ORDER BY field""",
        [str(differences), day, code, kind],
    ).fetchall()
    original_values = db.execute(
        """SELECT float_mv::VARCHAR, turnover_ratio::VARCHAR
        FROM read_parquet(?, hive_partitioning=false)
        WHERE ts_code = ? AND "limit" = ?""",
        [str(source), code, kind],
    ).fetchall()
    if approved != list(values) or original_values != [
        tuple(value[1] for value in values)
    ]:
        raise LimitListError(f"{day} {code} 的两项批准差异与原值不一致")
    return db.sql(
        """SELECT * REPLACE (
              CASE WHEN ts_code = ? AND "limit" = ? THEN ?::DECIMAL(20,4)
                   ELSE float_mv END AS float_mv,
              CASE WHEN ts_code = ? AND "limit" = ? THEN ?::DECIMAL(12,4)
                   ELSE turnover_ratio END AS turnover_ratio)
        FROM read_parquet(?, hive_partitioning=false)""",
        params=[
            code,
            kind,
            approved[0][2],
            code,
            kind,
            approved[1][2],
            str(source),
        ],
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
    prefer_prod = uses_prod_values(operation, day)
    fallback_invalid_prod = allows_source_fallback(operation, day)
    policy = {"value_policy": "prod"} if prefer_prod else {}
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
            source_sha = fingerprint(source)
            retain_source = retains_source_values(
                operation, day, source_sha, capture["sha"]
            )
            if retain_source and fingerprint(prod) != capture["sha"]:
                raise LimitListError(f"{day} Prod 月封存文件与回执不符")
            changed, unexplained = record_differences(
                db,
                source,
                prod,
                day,
                differences,
                prefer_prod=prefer_prod,
                retain_source=retain_source,
                fallback_invalid_prod=fallback_invalid_prod,
            )
            save_record(
                receipt,
                {
                    "status": "conflict" if unexplained else "verified",
                    "day": day,
                    "source_sha": source_sha,
                    "prod_sha": capture["sha"],
                    "difference_sha": fingerprint(differences),
                    "differences": changed,
                    "unexplained": unexplained,
                    "notes": "Prod 不采集振幅 swing，振幅按 Tushare 源值验收",
                    "requests": stats.request_count,
                    "retries": stats.retry_count,
                    **policy,
                },
            )
        evidence = json.loads(receipt.read_text())
        _check_reconciliation(
            evidence, day, source, differences, capture["sha"], prefer_prod=prefer_prod
        )
        retain_source = retains_source_values(
            operation, day, evidence["source_sha"], capture["sha"]
        )
        remaining = (
            max_bytes
            - source.stat().st_size
            - differences.stat().st_size
            - receipt.stat().st_size
        )
        if remaining <= 0 or disk_usage(work).free < remaining:
            raise LimitListError(f"{day} 每日涨跌停名单对账或候选空间超出预算")
        publication = source
        if day in CORRECTED_DAYS or (prefer_prod and evidence["differences"]):
            publication = safe_path(work / "publication.parquet")
            expected = publication_rows(
                db,
                day,
                source,
                differences,
                prod=prod if prefer_prod else None,
                retain_source=retain_source,
                fallback_invalid_prod=fallback_invalid_prod,
            )
            if not publication.exists():
                pending = safe_path(work / "publication.candidate.parquet")
                expected.write_parquet(str(pending))
                if pending.stat().st_size >= remaining:
                    raise LimitListError(f"{day} 修正后的候选超出空间预算")
                replace_file(pending, publication)
            candidate = read_partition(db, publication)
            if (
                candidate.except_(expected).limit(1).fetchone()
                or expected.except_(candidate).limit(1).fetchone()
            ):
                raise LimitListError(f"{day} 修正后的候选与已批准的值不一致")
            remaining -= publication.stat().st_size
            if remaining <= 0:
                raise LimitListError(f"{day} 每日涨跌停名单候选空间超出预算")
        for layer, _, _ in LAYERS:
            store.publish(
                db,
                operation,
                day,
                layer,
                baseline=plan["baseline"][day][layer],
                source=publication,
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
                    **policy,
                },
            )
        result = verified_day(db, store, operation, plan, day)
        save_record(
            delivery,
            {"day": day, "seconds": monotonic() - started, "layers": result},
        )
        return result


def _check_reconciliation(
    evidence, day, source, differences, prod_sha, *, prefer_prod=False
):
    if (
        evidence["status"] != "verified"
        or evidence.get("unexplained") != 0
        or prefer_prod != (evidence.get("value_policy") == "prod")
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
    prefer_prod = uses_prod_values(operation, day)
    capture = (
        verified_month(store, operation, plan, day[:7])
        if prefer_prod
        else json.loads((month / "capture.json").read_text())
    )
    evidence = json.loads((work / day / "reconciliation.json").read_text())
    source, differences = (
        work / day / "source.parquet",
        work / day / "differences.parquet",
    )
    _check_reconciliation(
        evidence, day, source, differences, capture["sha"], prefer_prod=prefer_prod
    )
    retain_source = retains_source_values(
        operation, day, evidence["source_sha"], capture["sha"]
    )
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
            or prefer_prod != (record["metadata"].get("value_policy") == "prod")
            or any(record[name] != count for name, count in counts.items())
        ):
            raise LimitListError(f"{day} {layer} 交付事实与检查点不一致")
        delivered[layer] = record
    expected = publication_rows(
        db,
        day,
        source,
        differences,
        prod=month / "part-000.parquet" if prefer_prod else None,
        retain_source=retain_source,
        fallback_invalid_prod=allows_source_fallback(operation, day),
    )
    raw = read_partition(db, store.target(day, "raw"))
    if (
        raw.except_(expected).limit(1).fetchone()
        or expected.except_(raw).limit(1).fetchone()
    ):
        raise LimitListError(f"{day} Raw 字段值与已验收的发布内容不一致")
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
            prefer_prod=uses_prod_values(operation, day),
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
                or record["metadata"].get("value_policy")
                != evidence.get("value_policy")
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
    sampled = {plan["days"][0], plan["days"][-1]}
    sampled.update(set(CORRECTED_DAYS).intersection(plan["days"]))
    if operation == PROD_PREFERRED_OPERATION:
        sampled.update(
            {SOURCE_VALUE_EXCEPTION_DAY, SOURCE_FALLBACK_START}.intersection(
                plan["days"]
            )
        )
    for day in sampled:
        verified_day(db, store, operation, plan, day)
    return {"ready": True, "days": len(plan["days"]), "rows": totals}
