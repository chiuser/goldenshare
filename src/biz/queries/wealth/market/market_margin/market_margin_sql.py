"""The four daily aggregations. All openings use bound DG Parquet path lists."""

from collections.abc import Sequence


def _source(columns: str) -> str:
    return f"""
        SELECT regexp_extract(filename, '/trade_date=([0-9-]+)/part-000[.]parquet$', 1)::DATE AS day,
               {columns}
        FROM read_parquet(?, hive_partitioning=false, filename=true)
    """


def _valid_partition(keys: Sequence[str], date_format: str = "%Y%m%d") -> str:
    present_keys = " AND ".join(f"count({key}) = count(*)" for key in keys)
    distinct_key = keys[0] if len(keys) == 1 else f"({', '.join(keys)})"
    return f"""
        count(*) FILTER (WHERE trade_date IS DISTINCT FROM strftime(day, '{date_format}')) = 0
        AND {present_keys} AND count(*) = count(DISTINCT {distinct_key})
    """


def _money(column: str, *, positive: bool = False) -> str:
    comparison = ">" if positive else ">="
    return f"CASE WHEN isfinite({column}) AND {column} {comparison} 0 THEN try_cast({column} AS DECIMAL(28,2)) END"


def _sum_two(column: str, selection: str, *, positive: bool = False) -> str:
    money = _money(column, positive=positive)
    return f"""
        CASE WHEN count({money}) FILTER (WHERE {selection}) = 2
             THEN sum({money}) FILTER (WHERE {selection}) END
    """


_EXCHANGES = "exchange_id IN ('SSE', 'SZSE')"
SUMMARY_SQL = f"""
    SELECT day, count(*), {_sum_two('rzye', _EXCHANGES)} AS financing,
           {_sum_two('rqye', _EXCHANGES)} AS lending,
           {_sum_two('rzrqye', _EXCHANGES)} AS margin
    FROM ({_source('trade_date, exchange_id, rzye, rqye, rzrqye')})
    GROUP BY day HAVING {_valid_partition(('exchange_id',))}
"""

_SHANGHAI_A = "exchange = 'SH' AND ts_code IN ('SH_A', 'SH_STAR')"
SHANGHAI_SQL = f"""
    SELECT day, count(*), ({_sum_two('float_mv', _SHANGHAI_A)}) * 100000000 AS market_cap,
           ({_sum_two('amount', _SHANGHAI_A)}) * 100000000 AS turnover
    FROM ({_source('trade_date, exchange, ts_code, float_mv, amount')})
    GROUP BY day HAVING {_valid_partition(('exchange', 'ts_code'))}
"""

_SHENZHEN_A = "ts_code = '主板A股' OR ts_code = chinext_category"
SHENZHEN_SQL = f"""
    WITH raw_statistics AS ({_source('trade_date, ts_code, float_mv, amount')}),
    categories AS (
        SELECT *, CASE WHEN bool_or(ts_code = '创业板A股') OVER (PARTITION BY day)
                       THEN '创业板A股' ELSE '创业板' END AS chinext_category
        FROM raw_statistics
    )
    SELECT day, count(*), {_sum_two('float_mv', _SHENZHEN_A, positive=True)} AS market_cap,
           {_sum_two('amount', _SHENZHEN_A, positive=True)} AS turnover
    FROM categories GROUP BY day HAVING {_valid_partition(('ts_code',))}
"""

_SZSE_A = "security_category IN ('主板A股', '创业板A股')"
SZSE_STATISTICS_SQL = f"""
    SELECT day, count(*),
           {_sum_two('float_market_cap_yuan', _SZSE_A, positive=True)} AS market_cap,
           {_sum_two('amount_yuan', _SZSE_A, positive=True)} AS turnover
    FROM ({_source('trade_date, security_category, float_market_cap_yuan, amount_yuan')})
    GROUP BY day HAVING {_valid_partition(('security_category',), '%Y-%m-%d')}
"""

DETAIL_SQL = f"""
    WITH raw_detail AS MATERIALIZED ({_source('trade_date, ts_code, rzmre')}),
    valid_days AS (
        SELECT day, count(*) AS input_rows FROM raw_detail
        GROUP BY day HAVING {_valid_partition(('ts_code',))}
    ),
    stock_lifecycle AS MATERIALIZED (
        SELECT ts_code, list_date, coalesce(delist_date, DATE 'infinity') AS end_date
        FROM read_parquet(?, hive_partitioning=false)
        WHERE is_cny_stock AND exchange IN ('SSE', 'SZSE')
    ),
    stock_identity AS (
        SELECT source_ts_code, latest_ts_code, valid_from, coalesce(valid_to, DATE 'infinity') AS end_date
        FROM read_parquet(?, hive_partitioning=false)
        WHERE (identity_source = 'stock_lifecycle' AND confidence = 'confirmed')
           OR (identity_source = 'namechange' AND confidence = 'inferred')
    ),
    direct_resolution AS MATERIALIZED (
        SELECT d.day, d.ts_code, direct.ts_code AS stock_code,
               {_money('d.rzmre')} AS financing_buy
        FROM raw_detail d INNER JOIN valid_days valid USING (day)
        LEFT JOIN stock_lifecycle direct ON direct.ts_code = d.ts_code
            AND direct.list_date <= d.day AND d.day < direct.end_date
        WHERE right(d.ts_code, 3) IN ('.SH', '.SZ')
    ),
    resolved AS (
        SELECT day, ts_code, stock_code, financing_buy FROM direct_resolution WHERE stock_code IS NOT NULL
        UNION ALL
        SELECT d.day, d.ts_code, historical.ts_code, d.financing_buy
        FROM direct_resolution d
        LEFT JOIN stock_identity i ON i.source_ts_code = d.ts_code
            AND i.valid_from <= d.day AND d.day < i.end_date
        LEFT JOIN stock_lifecycle historical ON historical.ts_code = i.latest_ts_code
            AND historical.list_date <= d.day AND d.day < historical.end_date
        WHERE d.stock_code IS NULL
    ),
    daily_buy AS (
        SELECT day, count(DISTINCT ts_code) FILTER (WHERE stock_code IS NULL) AS excluded_rows,
            CASE WHEN count(*) = count(DISTINCT ts_code)
                   AND count(stock_code) = count(DISTINCT stock_code)
                   AND count(stock_code) = count(financing_buy) FILTER (WHERE stock_code IS NOT NULL)
                 THEN sum(financing_buy) FILTER (WHERE stock_code IS NOT NULL) END AS amount
        FROM resolved GROUP BY day
    )
    SELECT valid.day, valid.input_rows, coalesce(buy.excluded_rows, 0), buy.amount
    FROM valid_days valid LEFT JOIN daily_buy buy USING (day)
"""
