"""Ordinary stock quotes only. Resolve trading status independently of quote presence."""

from datetime import date

from orchestrator.defs.corrections.stock_daily_trading import (
    SUSPENSIONS,
    TRADING_EXCEPTIONS,
    VERSION,
)
from orchestrator.defs.duckdb_sql import BJ_MARKET_OPEN_DATE, STOCK_DAILY_MIN_TRADE_DATE
from orchestrator.defs.stock_trading_universe import trading_universe_from_relation


def stock_daily_universe(
    connection, day, lifecycle_sql, suspensions, identity_sql, *, diagnostics=None
):
    """Return the production and repair CTEs. Only resolve aliases observed on this date."""
    target = date.fromisoformat(day)
    inactive = [r.code for r in SUSPENSIONS if r.start <= target < r.until]
    pauses = (
        "SELECT unnest(["
        + ",".join(f"'{code}'" for code in inactive)
        + "]::VARCHAR[]) ts_code"
    )
    source = f"(SELECT * FROM {suspensions} WHERE trade_date = DATE '{day}')"
    if diagnostics is not None:
        diagnostics.update(
            trading_facts=VERSION, listing_pauses=inactive, original_suspensions=[]
        )
    if (
        day >= BJ_MARKET_OPEN_DATE
        and connection.execute(
            f"SELECT EXISTS (SELECT 1 FROM {source} WHERE ts_code='839680.BJ' AND suspend_type='S' AND suspend_timing IS NULL)"
        ).fetchone()[0]
    ):
        # A retired alias outside the target lifecycle is immaterial to the daily universe.
        active, direct = connection.execute(f"""
            SELECT countif(ts_code='920680.BJ'), countif(ts_code='839680.BJ')
            FROM ({lifecycle_sql}) l WHERE list_date<=DATE '{day}'
              AND (delist_date IS NULL OR DATE '{day}'<delist_date)
        """).fetchone()
        if active and not direct:
            if diagnostics is not None:
                diagnostics["original_suspensions"].append(["839680.BJ", "S", None])
            matches = connection.execute(f"""
                SELECT latest_ts_code FROM ({identity_sql()}) i
                WHERE source_ts_code='839680.BJ' AND valid_from<=DATE '{day}'
                  AND (valid_to IS NULL OR DATE '{day}'<valid_to) LIMIT 2
            """).fetchmany(2)
            if matches != [("920680.BJ",)]:
                raise ValueError(
                    f"{day} 839680.BJ 股票身份映射缺失、冲突或超出有效期 {matches} {VERSION}"
                )
            source = f"""(SELECT * REPLACE (
                CASE WHEN ts_code='839680.BJ' THEN '920680.BJ' ELSE ts_code END AS ts_code
                ) FROM {source})"""

    for fact in TRADING_EXCEPTIONS:
        if not fact.start <= target < fact.until:
            continue
        stops = f"ts_code='{fact.code}' AND suspend_type='S'"
        original = connection.execute(f"""
            SELECT ts_code,suspend_type,suspend_timing FROM {source}
            WHERE ts_code='{fact.code}' ORDER BY suspend_type,suspend_timing
        """).fetchall()
        if diagnostics is not None:
            diagnostics["original_suspensions"].extend([list(row) for row in original])
        if fact.timing:
            if any(
                kind == "S" and timing not in (None, fact.timing)
                for _, kind, timing in original
            ):
                raise ValueError(
                    f"{day} {fact.code} 盘中停牌时段与核准事实冲突 {original} {VERSION}"
                )
            source = f"""(SELECT * REPLACE (
                CASE WHEN {stops} THEN '{fact.timing}' ELSE suspend_timing END AS suspend_timing
                ) FROM {source})"""
        else:
            full_stop = (fact.code, "S", None) in original
            resumed = any(kind == "R" for _, kind, _ in original)
            if full_stop and not resumed:
                raise ValueError(
                    f"{day} {fact.code} 缺少核准的复牌依据 {original} {VERSION}"
                )
            if full_stop:
                source = f"(SELECT * FROM {source} WHERE NOT ({stops} AND suspend_timing IS NULL))"

    return trading_universe_from_relation(
        trade_date=day,
        lifecycle_sql=lifecycle_sql,
        suspensions=source,
        listing_pauses=pauses,
        listed_filter=f"DATE '{day}' >= DATE '{STOCK_DAILY_MIN_TRADE_DATE}' "
        f"AND (NOT ends_with(ts_code,'.BJ') OR DATE '{day}' >= DATE '{BJ_MARKET_OPEN_DATE}')",
    )
