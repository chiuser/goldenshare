"""Freeze the approved stock daily key list once, without opening Lake files."""

import hashlib
import io
import json
import os
import re
import zipfile
from datetime import date
from pathlib import Path

from orchestrator.defs.corrections.stock_daily_trading import VERSION
from orchestrator.defs.io.stock_silver_publication import (
    _check_path,
    _identity,
    _save_receipt,
    _writer_lock,
)

ARCHIVE = Path(
    "/private/tmp/dg-stock-daily-audit-20261212-slql06de/DG-stock-daily-review-20261212.zip"
)
ARCHIVE_SHA = "1e6d23918f8605054858ffcb060c0054edcbc1262f3f5de02ac1a607f4c37a0c"
KEYS_SHA = "7ee0490e3fd48dba8a6ad1274d5954afb9346c78e4b1772e7294f7ee3247a266"
ALGORITHM = "stock-daily-history-1"
PILOT = ("2025-04-03", "2025-04-07", "2025-04-08")
PRIORITY = "2023-11-01"
ASSET = "silver_stock_daily"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def work_directory(staging, operation):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", operation):
        raise ValueError("Invalid operation ID")
    directory = staging / "stock_daily_history_repair" / f"run_id={operation}"
    _check_path(directory)
    return directory


def read_json(path):
    _check_path(path)
    return json.loads(path.read_bytes())


def save(path, value):
    _check_path(path)
    _save_receipt(path, value)


def _group_keys(db, payload):
    if hashlib.sha256(payload).hexdigest() != ARCHIVE_SHA:
        raise ValueError("原始审计包摘要不符")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for name, table in (
            ("01_股票日线待恢复清单.csv", "planned_keys"),
            ("02_逐日核对.csv", "daily_totals"),
            ("03_逐股核对.csv", "stock_totals"),
        ):
            data = archive.read(name)
            if table == "planned_keys":
                header, _, body = data.partition(b"\n")
                if (
                    header.decode("utf-8-sig") != "交易日,股票代码"
                    or hashlib.sha256(body).hexdigest() != KEYS_SHA
                ):
                    raise ValueError("恢复清单摘要不符")
            db.read_csv(io.BytesIO(data), header=True, all_varchar=True).create(table)
    db.execute("""CREATE TEMP TABLE grouped_keys AS
        SELECT 交易日, list(股票代码 ORDER BY 股票代码) codes, count(*) n
        FROM planned_keys GROUP BY 交易日""")
    errors = db.execute("""
        SELECT
          (SELECT count(*) - count(DISTINCT (交易日,股票代码)) FROM planned_keys),
          (SELECT count(*) FROM planned_keys WHERE 股票代码 IS NULL OR 交易日 IS NULL
           OR NOT regexp_full_match(股票代码,'[0-9]{6}[.](SH|SZ|BJ)')
           OR CAST(交易日::DATE AS VARCHAR) <> 交易日),
          (SELECT count(*) - count(DISTINCT 交易日) FROM daily_totals),
          (SELECT count(*) FROM daily_totals FULL JOIN grouped_keys USING (交易日)
            WHERE 待增加::INT IS DISTINCT FROM coalesce(n,0)
              OR 待删除::INT IS DISTINCT FROM 0 OR 原值差异::INT IS DISTINCT FROM 0
              OR 正式Silver行数::INT + 待增加::INT IS DISTINCT FROM 重算行数::INT
              OR 交易状态核实后应有::INT IS DISTINCT FROM 重算行数::INT),
          (SELECT count(*) - count(DISTINCT 股票代码) FROM stock_totals),
          (SELECT count(*) FROM stock_totals FULL JOIN
            (SELECT 股票代码, count(*) n, min(交易日) lo, max(交易日) hi,
                    countif(交易日 >= '2023-11-01') recent
             FROM planned_keys GROUP BY 股票代码) USING (股票代码)
            WHERE 待恢复行数::INT IS DISTINCT FROM n OR 首次待恢复 IS DISTINCT FROM lo
               OR 末次待恢复 IS DISTINCT FROM hi OR "其中2023年11月1日以来"::INT IS DISTINCT FROM recent)
    """).fetchone()
    if any(errors):
        raise ValueError(f"恢复清单或逐日、逐股汇总不一致 {errors}")
    cursor = db.execute("""SELECT 交易日, Raw行数::INT, 正式Silver行数::INT, 重算行数::INT, codes
        FROM grouped_keys JOIN daily_totals USING (交易日) ORDER BY 交易日""")
    month = None
    part = {}
    while row := cursor.fetchone():
        day, raw, old, total, codes = row
        if month != day[:7]:
            if part:
                yield month, part
            month, part = day[:7], {}
        part[day] = {"raw": raw, "old": old, "total": total, "codes": codes}
    if part:
        yield month, part


def prepare(db, directory, storage_identity):
    with _writer_lock(directory):
        path = directory / "plan.json"
        if path.exists():
            plan = read_json(path)
            verify_plan(plan, directory, storage_identity)
            return digest(plan)
        payload = ARCHIVE.read_bytes()
        months = {}
        for month, part in _group_keys(db, payload):
            save(directory / f"{month}.json", part)
            months[month] = {
                "sha": digest(part),
                "dates": {d: len(v["codes"]) for d, v in part.items()},
            }
        # Preserve the only audit archive, including the status and counterexample evidence.
        archive = directory / ARCHIVE.name
        _check_path(archive)
        if not archive.exists():
            temporary = directory / f".{ARCHIVE.name}.{os.getpid()}.tmp"
            _check_path(temporary)
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, archive)
        elif hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
            raise ValueError("Unfinished archive copy")
        plan = {
            "operation": directory.name,
            "archive": ARCHIVE_SHA,
            "keys": KEYS_SHA,
            "algorithm": ALGORITHM,
            "facts": VERSION,
            "storage": storage_identity,
            "months": months,
        }
        save(path, plan)
        return digest(plan)


def verify_plan(plan, directory, storage_identity):
    if (
        plan["operation"],
        plan["archive"],
        plan["keys"],
        plan["algorithm"],
        plan["facts"],
        plan["storage"],
    ) != (directory.name, ARCHIVE_SHA, KEYS_SHA, ALGORITHM, VERSION, storage_identity):
        raise ValueError("计划、规则或实例不一致")


def read_batch(directory, plan, dates):
    if (
        not dates
        or len(set(dates)) != len(dates)
        or any(
            date.fromisoformat(d).isoformat() != d or d[:7] != dates[0][:7]
            for d in dates
        )
    ):
        raise ValueError("指定同一交易月内的独立日期")
    month = dates[0][:7]
    item = plan["months"].get(month)
    if not item or not set(dates) <= item["dates"].keys():
        raise ValueError("含清单外或无变化日期")
    path = directory / f"{month}.json"
    version = _identity(path)
    part = read_json(path)
    if digest(part) != item["sha"] or version != _identity(path):
        raise ValueError("清单片段已改变")
    return path, version, {d: part[d] for d in sorted(dates)}
