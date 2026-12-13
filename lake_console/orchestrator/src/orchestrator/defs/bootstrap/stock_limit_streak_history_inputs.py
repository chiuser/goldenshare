"""Bounded price lookback and the Silver evidence used for each historical file."""

import json
from datetime import datetime

from orchestrator.defs import paths
from orchestrator.defs.bootstrap.stock_daily_history_checks import verify_candidate
from orchestrator.defs.bootstrap.stock_daily_history_plan import digest
from orchestrator.defs.bootstrap.ths_daily_history import report
from orchestrator.defs.checks.stock_partition_checks import stock_partition_result
from orchestrator.defs.daily_data_audit.registry import SHANGHAI
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.io.limit_list_d import (
    fingerprint,
    replace_file,
    safe_path,
    save_record,
)
from orchestrator.defs.run_contracts import stock_limit_streak as c

START = "2024-01-02"
PREFIX = "2023-11-01"
LIFE = "silver_stock_lifecycle"


def check_stop(cancelled):
    if cancelled():
        raise InterruptedError("连板天梯历史初始化已取消")


def candidates(db, root):
    files = io.input_paths(root, START, START)
    db.execute(f"""CREATE OR REPLACE TEMP TABLE carry AS
        WITH quotes AS (FROM {read_parquet(files[c.DAILY[0]])}),
        stopped AS (
            SELECT DISTINCT s.ts_code
            FROM {read_parquet(files[c.DAILY[2]])} s
            ANTI JOIN quotes q USING(ts_code)
            WHERE suspend_type='S' AND suspend_timing IS NULL AND trade_date=DATE '{START}'
        ), wanted AS (
            SELECT q.ts_code, false halted FROM quotes q
            JOIN {read_parquet(files[c.DAILY[1]])} l USING(ts_code,trade_date)
            WHERE q.trade_date=DATE '{START}' AND l.asset_type='STK' AND q.close::DECIMAL(18,4)=l.up_limit
            UNION ALL SELECT ts_code,true FROM stopped
        )
        SELECT w.*,l.list_date,0::INTEGER n,false done FROM wanted w
        LEFT JOIN {read_parquet(files[c.IDENTITY])} m ON w.ts_code=m.source_ts_code
            AND m.valid_from<=DATE '{START}' AND (m.valid_to IS NULL OR m.valid_to>DATE '{START}')
        LEFT JOIN {read_parquet(paths.silver_stock_lifecycle_path(root))} l
            ON l.ts_code=coalesce(m.latest_ts_code,w.ts_code)
        WHERE NOT w.halted OR (l.list_date<=DATE '{START}' AND
            (l.delist_date IS NULL OR l.delist_date>DATE '{START}'))""")
    return db.execute("SELECT count(*),countif(halted) FROM carry").fetchone()


def _prices(db, day, path, keys, download, cancelled):
    if path.exists():
        saved = json.loads(safe_path(path).read_bytes())
        detail = saved["detail"]
        if saved["digest"] != digest(detail) or detail["day"] != day:
            raise ValueError(f"{day} 前序价格证据版本不符")
    else:
        if not download:
            raise ValueError(f"{day} 缺少前序价格证据")
        rows, excluded, stats = download(day, cancelled=cancelled)
        projected = db.execute(
            """
            SELECT p.ts_code, p.up_limit::VARCHAR FROM
            unnest(?::STRUCT(ts_code VARCHAR,up_limit DECIMAL(18,4))[]) AS s(p)
            SEMI JOIN prior_trade t ON t.ts_code=p.ts_code
            WHERE p.up_limit>0 ORDER BY p.ts_code""",
            [rows],
        ).fetchall()
        detail = {
            "day": day,
            "source": "stk_limit",
            "prices": dict(projected),
            "rows": len(rows),
            "excluded": excluded,
            "requests": stats.request_count,
            "retries": stats.retry_count,
        }
        saved = {"detail": detail, "digest": digest(detail)}
        if sorted(detail["prices"]) != keys:
            raise ValueError(
                f"{day} 缺少涨停价格 {set(keys) - detail['prices'].keys()}"
            )
        save_record(path, saved)
        report(
            stage="跨年取价",
            day=day,
            needed=len(keys),
            rows=len(rows),
            requests=stats.request_count,
            retries=stats.retry_count,
        )
    if sorted(detail["prices"]) != keys:
        raise ValueError(f"{day} 前序股票范围变化")
    db.execute(
        """UPDATE carry SET n=n+if(t.price=p.up_limit,1,0),
            done=t.price<>p.up_limit OR coalesce(carry.list_date=$day::DATE,false)
        FROM prior_trade t JOIN (
            SELECT unnest($codes::VARCHAR[]) ts_code,unnest($prices::DECIMAL(18,4)[]) up_limit
        ) p USING(ts_code)
        WHERE carry.ts_code=t.ts_code""",
        {"day": day, "codes": keys, "prices": [detail["prices"][k] for k in keys]},
    )
    return saved["digest"]


def initial_state(db, root, folder, prefix, cancelled, *, download=None):
    """Rebuild the state from evidence on resume. No network or writes in audit mode."""
    size, stopped = candidates(db, root)
    evidence = {}
    for day in reversed(prefix):
        if not db.execute("SELECT count(*) FROM carry WHERE NOT done").fetchone()[0]:
            break
        check_stop(cancelled)
        daily = paths.silver_stock_daily_path(root, day)
        stops = paths.silver_stock_suspend_daily_path(root, day)
        evidence[day] = {"daily": fingerprint(daily), "stops": fingerprint(stops)}
        db.execute(f"""CREATE OR REPLACE TEMP TABLE prior_trade AS
            SELECT ts_code,close::DECIMAL(18,4) price FROM {read_parquet(daily)}
            SEMI JOIN (FROM carry WHERE NOT done) USING(ts_code)
            WHERE trade_date=DATE '{day}' AND close IS NOT NULL""")
        gaps = db.execute(f"""SELECT ts_code FROM carry ANTI JOIN prior_trade USING(ts_code)
            ANTI JOIN (SELECT ts_code FROM {read_parquet(stops)}
                WHERE trade_date=DATE '{day}' AND suspend_type='S' AND suspend_timing IS NULL)
            USING(ts_code) WHERE NOT done""").fetchall()
        if gaps:
            raise ValueError(f"{day} 无交易且缺停牌依据 {gaps}")
        keys = [
            r[0]
            for r in db.execute(
                "SELECT ts_code FROM prior_trade ORDER BY ts_code"
            ).fetchall()
        ]
        if keys:
            evidence[day]["prices"] = _prices(
                db, day, folder / f"{day}.json", keys, download, cancelled
            )
    remaining = db.execute("SELECT ts_code FROM carry WHERE NOT done").fetchall()
    if remaining:
        raise ValueError(f"跨年价格承接未确定 {remaining}")
    prior = prefix[-1]
    sql = f"""SELECT DATE '{prior}' trade_date,ts_code,0::INTEGER sealed_days,
        true sealed_days_is_lower_bound,n price_limit_days FROM carry ORDER BY ts_code"""
    output = safe_path(folder / "initial.parquet")
    receipt = folder / "initial.json"
    check_stop(cancelled)
    if download and not output.exists() and not receipt.exists():
        folder.mkdir(parents=True, exist_ok=True)
        candidate = safe_path(folder / "initial.pending")
        db.execute(copy_query_to_parquet(sql, candidate))
        _check_initial(db, sql, candidate)
        replace_file(candidate, output)
    _check_initial(db, sql, output)
    info = {
        "previous": prior,
        "candidates": size,
        "halted": stopped,
        "inputs": evidence,
        "sha256": fingerprint(output),
    }
    if download and not receipt.exists():
        save_record(receipt, info)
    if json.loads(safe_path(receipt).read_bytes()) != info:
        raise ValueError("跨年输入或前态文件版本变化")
    return output, digest(info)


def _check_initial(db, sql, path):
    if db.execute(f"""WITH wanted AS ({sql}), actual AS (FROM {read_parquet(path)})
        SELECT EXISTS ((FROM actual EXCEPT ALL FROM wanted) UNION ALL
                       (FROM wanted EXCEPT ALL FROM actual))""").fetchone()[0]:
        raise ValueError("跨年初始次数不符")


def load_snapshots(db, root):
    life = paths.silver_stock_lifecycle_path(root)
    mapping = paths.silver_stock_identity_map_path(root)
    for name, path in (("repair_life", life), ("repair_identity", mapping)):
        db.execute(f"CREATE OR REPLACE TEMP TABLE {name} AS FROM {read_parquet(path)}")
    return {LIFE: life, c.IDENTITY: mapping}


def verify_silver(db, root, day, registered, *, recheck_daily):
    """An update-only suspension report does not prove the Silver file is usable."""
    stops = paths.silver_stock_suspend_daily_path(root, day)
    db.execute(
        f"CREATE OR REPLACE TEMP TABLE daily_stops AS FROM {read_parquet(stops)}"
    )
    invalid = db.execute(
        """SELECT count(*) FILTER (WHERE trade_date IS DISTINCT FROM ?::DATE
            OR suspend_type IS NULL OR suspend_type NOT IN ('S','R')),
        count(*)-count(DISTINCT (ts_code,trade_date,suspend_type,coalesce(suspend_timing,'')))
        FROM daily_stops""",
        [day],
    ).fetchone()
    today = datetime.now(SHANGHAI).date().isoformat()
    if any(invalid) or not stock_partition_result(day, registered, today).passed:
        raise ValueError(f"{day} 停复牌文件或分区不符 {invalid}")
    if recheck_daily:
        daily = paths.silver_stock_daily_path(root, day)
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE repair_old AS FROM {read_parquet(daily)}"
        )
        verify_candidate(
            db,
            day,
            daily,
            paths.silver_stock_lifecycle_path(root),
            stops,
            lambda: "SELECT * FROM repair_identity",
            registered,
            today,
            equivalent=True,
        )
