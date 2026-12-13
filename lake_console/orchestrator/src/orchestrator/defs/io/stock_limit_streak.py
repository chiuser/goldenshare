"""One trading day of closure evidence, consecutive prices and THS ladder candidates."""

import json
from datetime import date
from pathlib import Path

from orchestrator.defs import paths
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.io.ths_index import promote_snapshot
from orchestrator.defs.run_contracts import stock_limit_streak as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    GOLD_STOCK_LIMIT_STREAK_SCHEMA,
)


def input_paths(root, day, previous):
    return {
        "silver_stock_daily": paths.silver_stock_daily_path(root, day),
        "silver_stk_limit": paths.silver_stk_limit_path(root, day),
        "silver_stock_suspend_daily": paths.silver_stock_suspend_daily_path(root, day),
        "silver_limit_list_d": paths.silver_limit_list_d_path(root, day),
        "silver_limit_list_ths": paths.silver_limit_list_ths_path(root, day),
        contract.IDENTITY: paths.silver_stock_identity_map_path(root),
        contract.ASSET: paths.gold_stock_limit_streak_path(root, previous),
    }


def previous_open_day(db, root, day):
    previous, opened = db.execute(
        """SELECT max(trade_date) FILTER (trade_date < ?::DATE), bool_or(trade_date = ?::DATE)
        FROM read_parquet(?, hive_partitioning=false) WHERE is_open AND exchange='SSE'""",
        [day, day, str(paths.silver_trade_calendar_path(root))],
    ).fetchone()
    if not opened or not previous:
        raise ValueError(f"{day} 缺少当前或前一开市日")
    return previous.isoformat()


def daily_select(files, day):
    """Read the entire prior state, including known zeroes and unknown streaks."""
    daily, limits, suspension, daily_list, ths = (
        read_parquet(files[k]) for k in contract.DAILY
    )
    today = f"DATE '{date.fromisoformat(day)}'"
    return f"""
    WITH price AS (
        SELECT ts_code, close::DECIMAL(18,4) AS close FROM {daily} WHERE trade_date={today}
    ), halted AS (
        SELECT DISTINCT ts_code FROM {suspension}
        SEMI JOIN streak_prior USING(ts_code) ANTI JOIN price USING(ts_code)
        WHERE trade_date={today} AND suspend_type='S' AND suspend_timing IS NULL
    ), universe AS (
        SELECT ts_code, close, false AS is_suspended FROM price
        UNION ALL SELECT ts_code, NULL, true FROM halted
    ), lists AS (
        SELECT ts_code AS src, name, "limit" AS kind, NULL::VARCHAR AS tag
        FROM {daily_list} WHERE trade_date={today} AND "limit" IN ('U','Z')
        UNION ALL
        SELECT ts_code, name, limit_type, tag FROM {ths}
        WHERE trade_date={today} AND limit_type IN ('涨停池','连扳池','炸板池')
    ), matched AS (
        SELECT coalesce(direct.ts_code,m.latest_ts_code) AS ts_code, l.*,
            CASE kind WHEN '涨停池' THEN 1 WHEN '连扳池' THEN 2
                      WHEN '炸板池' THEN 3 WHEN 'U' THEN 4 ELSE 5 END AS priority
        FROM lists l LEFT JOIN universe direct ON direct.ts_code=l.src
        LEFT JOIN streak_map m ON direct.ts_code IS NULL AND m.source_ts_code=l.src
    ), evidence AS (
        SELECT ts_code, first(name ORDER BY priority,src) AS name,
            first(src ORDER BY priority,src) AS source_ts_code,
            first(tag ORDER BY priority,src) FILTER(kind IN ('涨停池','连扳池')) AS ths_tag,
            bool_or(kind='U') AS du, bool_or(kind='Z') AS dz,
            bool_or(kind='涨停池') AS tu, bool_or(kind='炸板池') AS tz,
            bool_or(kind='连扳池') AS tb,
            bool_or(src=ts_code AND (kind='涨停池' OR
                (kind='连扳池' AND regexp_matches(name,'^[*]?ST')))) AS candidate
        FROM matched GROUP BY ts_code
    ), inputs AS (
        SELECT u.*, e.name,e.source_ts_code,e.ths_tag,e.candidate,
            l.up_limit::DECIMAL(18,4) AS up_limit,
            coalesce(du,false) AS in_daily_up, coalesce(dz,false) AS in_daily_open,
            coalesce(tu,false) AS in_ths_up, coalesce(tz,false) AS in_ths_open,
            coalesce(tb,false) AS in_ths_streak,
            p.sealed_days AS prev_sealed, p.price_limit_days AS prev_price,
            p.sealed_days_is_lower_bound AS prev_unknown,
            coalesce(m.effective_list_date={today},false) AS first_day
        FROM universe u
        LEFT JOIN (SELECT ts_code,up_limit FROM {limits}
                   WHERE trade_date={today} AND asset_type='STK') l USING(ts_code)
        LEFT JOIN streak_prior p USING(ts_code)
        LEFT JOIN evidence e USING(ts_code)
        LEFT JOIN streak_map m ON m.source_ts_code=u.ts_code
    ), flags AS (
        SELECT *, in_daily_up OR in_ths_up AS positive,
            in_daily_open OR in_ths_open AS negative,
            close=up_limit AND up_limit>0 AS hit
        FROM inputs
    ), state AS (
        SELECT *,
            CASE WHEN is_suspended THEN '全日停牌'
                 WHEN positive AND (negative OR hit IS NOT TRUE) THEN '证据冲突'
                 WHEN negative THEN '炸板'
                 WHEN positive AND hit THEN '封板'
                 WHEN close<up_limit AND up_limit<>99999.999 THEN '未封板'
                 ELSE '未知' END AS seal_status,
            CASE WHEN is_suspended THEN prev_price
                 WHEN hit AND first_day THEN 1
                 WHEN hit THEN prev_price+1
                 WHEN up_limit>0 AND close IS NOT NULL THEN 0 END::INTEGER AS price_limit_days,
            regexp_full_match(ths_tag,'[0-9]+天[0-9]+板') AS multi
        FROM flags
    )
    SELECT {today} AS trade_date,ts_code,is_suspended,name,source_ts_code,close,up_limit,
        in_daily_up,in_daily_open,in_ths_up,in_ths_open,in_ths_streak,seal_status,
        CASE WHEN is_suspended THEN prev_sealed WHEN seal_status='封板'
             THEN coalesce(prev_sealed,0)+1 ELSE 0 END::INTEGER AS sealed_days,
        CASE WHEN is_suspended THEN prev_unknown WHEN seal_status='封板'
             THEN coalesce(prev_unknown,NOT first_day)
             ELSE seal_status IN ('未知','证据冲突') END AS sealed_days_is_lower_bound,
        price_limit_days,
        CASE WHEN candidate AND hit AND price_limit_days>=2 THEN price_limit_days END AS ladder_days,
        ths_tag,
        CASE WHEN ths_tag='首板' THEN 1 WHEN multi
             THEN try_cast(split_part(ths_tag,'天',1) AS INTEGER) END AS ths_days,
        CASE WHEN ths_tag='首板' THEN 1 WHEN multi
             THEN try_cast(rtrim(split_part(ths_tag,'天',2),'板') AS INTEGER) END AS ths_boards
    FROM state"""


def prepare(db, files, day, previous):
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE streak_map AS
        SELECT source_ts_code,latest_ts_code,effective_list_date,identity_source,confidence
        FROM {read_parquet(files[contract.IDENTITY])}
        WHERE valid_from <= ?::DATE AND (valid_to IS NULL OR valid_to > ?::DATE)""",
        [day, day],
    )
    db.execute(f"""CREATE OR REPLACE TEMP TABLE streak_prior AS
        SELECT trade_date,ts_code,sealed_days,sealed_days_is_lower_bound,price_limit_days
        FROM {read_parquet(files[contract.ASSET])}""")
    if not db.execute(
        """SELECT count(*)>0 AND count(*)=count(DISTINCT ts_code)
            AND count(*) FILTER (trade_date IS DISTINCT FROM ?::DATE)=0 FROM streak_prior""",
        [previous],
    ).fetchone()[0]:
        raise ValueError(f"{day} 前一开市日 {previous} 状态缺失、错日或重复")
    db.execute(
        "CREATE OR REPLACE TEMP TABLE expected_streak AS " + daily_select(files, day)
    )
    if not db.execute(
        "SELECT count(*) FROM expected_streak WHERE NOT is_suspended"
    ).fetchone()[0]:
        raise ValueError(f"{day} 股票日线为空")
    return db.execute("""
        SELECT count(*) AS total, count(ladder_days) AS ladder,
            count(*) FILTER (seal_status='证据冲突') AS conflicts,
            count(*) FILTER (seal_status='未知') AS unknowns
        FROM expected_streak
    """).fetchone()


def mapped_evidence(db):
    return [
        {"source": source, "confidence": confidence, "count": count}
        for source, confidence, count in db.execute("""
            SELECT identity_source,confidence,count(*) FROM expected_streak
            JOIN streak_map USING(source_ts_code)
            WHERE source_ts_code<>ts_code GROUP BY ALL ORDER BY 1,2
        """).fetchall()
    ]


def validate(db, path, day):
    actual = read_parquet(path)
    schema = db.execute(f"DESCRIBE SELECT * FROM {actual}").fetchall()
    if [(r[0], r[1]) for r in schema] != [
        (c.name, c.type) for c in GOLD_STOCK_LIMIT_STREAK_SCHEMA
    ]:
        raise ValueError(f"{day} 连板天梯列名或类型错误")
    bad = db.execute(
        f"""
        WITH actual AS (FROM {actual}),
        delta AS (
            (FROM expected_streak EXCEPT ALL FROM actual)
            UNION ALL (FROM actual EXCEPT ALL FROM expected_streak)
        )
        SELECT count(*)<>count(DISTINCT ts_code)
            OR count(*) FILTER (trade_date IS DISTINCT FROM ?::DATE)>0
            OR EXISTS (FROM delta)
        FROM actual
    """,
        [day],
    ).fetchone()[0]
    if bad:
        raise ValueError(f"{day} 连板天梯日期、股票覆盖或计算结果不符")


def file_versions(files):
    versions = {key: stat_version(path) for key, path in files.items()}
    for key, version in versions.items():
        if version is None:
            raise FileNotFoundError(files[key])
    return versions


def publish(
    db,
    root,
    day,
    previous,
    operation,
    publications,
    cancelled,
    *,
    published_versions,
    initial=None,
    history=None,
):
    files = input_paths(root, day, previous)
    if initial is not None:
        files[contract.ASSET] = initial
    target = paths.gold_stock_limit_streak_path(root, day)
    staging = root.parent / Path(paths.DEFAULT_LAKE_STAGING_ROOT).name
    folder = safe_path(staging / contract.DATASET / operation / day)
    checkpoint = folder / "checkpoint.json"
    candidate = folder / target.name
    identity = {
        "target": str(target),
        "as_of_trade_date": day,
        "previous_trade_date": previous,
        "input_versions": file_versions(files),
        "input_publications": publications,
    }
    if history is not None:
        identity["history"] = history
    for key, version in published_versions.items():
        if identity["input_versions"][key] != version:
            raise ValueError(f"{day} {key} 文件与已发布版本不符")
    if checkpoint.is_file():
        info = json.loads(checkpoint.read_text())
        if any(info[k] != value for k, value in identity.items()):
            raise ValueError(f"{day} 连板天梯检查点输入版本冲突")
    elif target.exists():
        raise ValueError(f"{day} 连板天梯已有文件，请从原运行恢复")
    else:
        folder.mkdir(parents=True, exist_ok=True)
        count, ladder, conflicts, unknowns = prepare(db, files, day, previous)
        db.execute(
            copy_query_to_parquet("FROM expected_streak ORDER BY ts_code", candidate)
        )
        validate(db, candidate, day)
        info = dict(
            **identity,
            file_sha256=fingerprint(candidate),
            published=False,
            output_rows=count,
            ladder_rows=ladder,
            conflicts=conflicts,
            unknowns=unknowns,
            mapped_evidence=mapped_evidence(db),
        )
        save_record(checkpoint, info)
    if identity["input_versions"] != file_versions(files):
        raise ValueError(f"{day} 连板天梯输入文件发生变化")

    def verify_existing():
        prepare(db, files, day, previous)
        validate(db, target, day)

    return promote_snapshot(
        checkpoint,
        info,
        candidate,
        target,
        cancelled,
        f"{day} 连板天梯",
        verify_existing,
    )
