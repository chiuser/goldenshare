"""Per-date delivery checks. Each relation below is a materialized, local temporary table."""

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs.checks.stock_daily_checks import (
    DAILY_NULL_ERROR,
    DAILY_PRICE_ERROR,
    universe_metadata,
)
from orchestrator.defs.checks.stock_partition_checks import stock_partition_result
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_TUSHARE_STOCK_DAILY_SCHEMA,
    SILVER_STOCK_DAILY_SCHEMA,
)
from orchestrator.defs.sensors.readiness import SILVER_STOCK_DAILY_BLOCKING_CHECKS
from orchestrator.defs.stock_daily_universe import stock_daily_universe

LIFE = "SELECT * FROM repair_life"


def _schema(db, table, columns):
    fields = [(row[0], row[1]) for row in db.execute(f"DESCRIBE {table}").fetchall()]
    if fields != [(column.name, column.type) for column in columns]:
        raise ValueError(f"{table} schema 不匹配 {fields}")


def _difference(db, left, right):
    return db.execute(f"""SELECT ts_code FROM
        (SELECT * FROM {left} EXCEPT ALL SELECT * FROM {right})
        ORDER BY ts_code LIMIT 20""").fetchmany(20)


def reconstruct(db, day, item):
    _schema(db, "repair_raw", RAW_TUSHARE_STOCK_DAILY_SCHEMA)
    _schema(db, "repair_old", SILVER_STOCK_DAILY_SCHEMA)
    n, invalid, invalid_stops = db.execute(
        """
        SELECT count(*), countif(trade_date IS DISTINCT FROM ? OR coalesce(trim(ts_code),'')=''),
         (SELECT count(*) FROM daily_stops WHERE trade_date IS DISTINCT FROM ?::DATE)
        FROM repair_raw""",
        [day.replace("-", ""), day],
    ).fetchone()
    if not n or n != item["raw"] or invalid or invalid_stops:
        raise ValueError(
            f"{day} Raw 数量、日期、股票代码或停复牌日期错误 {n} {invalid} {invalid_stops}"
        )
    db.execute(
        f"CREATE TEMP TABLE repair_norm AS {sql.stock_daily_normalized_relation('repair_raw')}"
    )
    conflict = db.execute("""
        SELECT ts_code FROM (SELECT DISTINCT * FROM repair_norm)
        GROUP BY ts_code,trade_date HAVING count(*)>1 LIMIT 1""").fetchone()
    if conflict:
        raise ValueError(f"{day} Raw 主键冲突 {conflict}")
    query = sql.stock_daily_from_relations("SELECT * FROM repair_norm", LIFE)
    db.execute(f"CREATE TEMP TABLE repair_new AS {query}")
    db.execute(
        "CREATE TEMP TABLE repair_keys AS SELECT unnest(?::VARCHAR[]) ts_code",
        [item["codes"]],
    )
    old, total = db.execute(
        "SELECT (SELECT count(*) FROM repair_old), count(*) FROM repair_new"
    ).fetchone()
    lost = _difference(db, "repair_old", "repair_new")
    if lost or total != item["total"]:
        raise ValueError(f"{day} 原值、旧键或重算行数变化 {lost} {old} {total}")
    if old == total:
        absent = _difference(db, "repair_keys", "(SELECT ts_code FROM repair_new)")
        if absent:
            raise ValueError(f"{day} 已等价文件缺清单股票 {absent}")
        return True
    db.execute("""CREATE TEMP TABLE repair_added AS
        SELECT * FROM repair_new EXCEPT ALL SELECT * FROM repair_old""")
    added_keys = "(SELECT ts_code FROM repair_added)"
    extra = _difference(db, added_keys, "repair_keys")
    missing = _difference(db, "repair_keys", added_keys)
    if extra or missing or old != item["old"]:
        raise ValueError(
            f"{day} 新增键与清单不一致 多出 {extra} 缺少 {missing} 旧行数 {old}"
        )
    return False


def downstream(db, day):
    distribution = db.execute(
        sql.stock_return_distribution_relation("repair_added", day)
    )
    buckets = dict(
        zip(
            [col[0] for col in distribution.description][1:],
            distribution.fetchone()[1:],
            strict=True,
        )
    )
    up, down, flat, codes, bj, zero = db.execute("""
        SELECT countif(pct_chg>0), countif(pct_chg<0), countif(pct_chg=0),
            list(ts_code ORDER BY ts_code),
            list(ts_code ORDER BY ts_code) FILTER(ends_with(ts_code,'.BJ')),
            list(ts_code ORDER BY ts_code) FILTER(vol=0)
        FROM repair_added""").fetchone()
    # codes + day also locate QFQ predecessor/successor lookups and minute coverage.
    return {
        "codes": codes,
        "up": up,
        "down": down,
        "flat": flat,
        "buckets": buckets,
        "bse_auction": bj or [],
        "zero_volume": zero or [],
    }


def verify_candidate(
    db, day, target, life, stops, identity_sql, registered, today, *, equivalent
):
    table = "repair_old" if equivalent else "repair_candidate"
    _schema(db, table, SILVER_STOCK_DAILY_SCHEMA)
    if not equivalent:
        excess = _difference(db, table, "repair_new")
        absent = _difference(db, "repair_new", table)
        if excess or absent:
            raise ValueError(f"{day} 候选实际内容不同 {excess} {absent}")
    total, invalid, duplicates, price, outside = db.execute(f"""
        SELECT count(*), countif(({DAILY_NULL_ERROR}) OR trade_date!=DATE '{day}'),
          count(*)-count(DISTINCT (ts_code,trade_date)),
          countif(({DAILY_PRICE_ERROR}) OR
              (ends_with(ts_code,'.BJ') AND trade_date<DATE '{sql.BJ_MARKET_OPEN_DATE}')),
          countif(NOT EXISTS (SELECT 1 FROM repair_life l WHERE l.ts_code=d.ts_code
            AND l.list_date<=d.trade_date AND (l.delist_date IS NULL OR d.trade_date<l.delist_date)))
        FROM {table} d""").fetchone()
    diagnostics = {}
    universe = stock_daily_universe(
        db, day, LIFE, "daily_stops", identity_sql, diagnostics=diagnostics
    )
    coverage = diagnostics | universe_metadata(
        db, day, target, life, stops, f"SELECT DISTINCT ts_code FROM {table}", universe
    )
    failures = {
        "contract": invalid + int(not total),
        "key_integrity": duplicates,
        "value_domain": price,
        "lifecycle_coverage": outside,
        "tradable_universe": coverage["unexplained_missing_count"]
        + coverage["unexplained_extra_count"],
        "partition_allowed": int(
            not stock_partition_result(day, registered, today).passed
        ),
    }
    checks = {
        f"silver_stock_daily_{key}_check": count for key, count in failures.items()
    }
    if checks.keys() != set(SILVER_STOCK_DAILY_BLOCKING_CHECKS) or any(checks.values()):
        raise ValueError(f"{day} 股票日线检查未通过 {checks} {coverage}")
    return {"failures": checks, "coverage": coverage, "total": total}
