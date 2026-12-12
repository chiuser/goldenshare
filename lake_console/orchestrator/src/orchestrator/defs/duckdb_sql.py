from collections.abc import Sequence
from pathlib import Path

from orchestrator.defs.corrections.suspend_timing import (
    suspend_timing_corrections_values_sql,
)
from orchestrator.defs.run_contracts.adj_factor import (
    ADJ_FACTOR_RETIRED_RETENTION_START_DATE,
)
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_INDEX_DAILY_SCHEMA,
    RAW_STK_MINS_SCHEMA,
    RAW_TUSHARE_ADJ_FACTOR_SCHEMA,
    RAW_TUSHARE_INDEX_BASIC_SCHEMA,
    RAW_TUSHARE_NAMECHANGE_SCHEMA,
    RAW_TUSHARE_STOCK_BASIC_SCHEMA,
    RAW_TUSHARE_STOCK_DAILY_SCHEMA,
    RAW_TUSHARE_STOCK_SUSPEND_DAILY_SCHEMA,
    RAW_TUSHARE_TRADE_CALENDAR_SCHEMA,
    SILVER_ADJ_FACTOR_SCHEMA,
    SILVER_INDEX_BASIC_SCHEMA,
    SILVER_INDEX_DAILY_SCHEMA,
    SILVER_NAMECHANGE_SCHEMA,
    SILVER_STK_MINS_SCHEMA,
    SILVER_STOCK_BASIC_SCHEMA,
    SILVER_STOCK_DAILY_SCHEMA,
    SILVER_STOCK_IDENTITY_MAP_SCHEMA,
    SILVER_STOCK_LIFECYCLE_SCHEMA,
    SILVER_STOCK_SUSPEND_DAILY_SCHEMA,
    SILVER_TRADE_CALENDAR_SCHEMA,
)
from orchestrator.defs.stock_suspend_confirmed_contract import (
    CONFIRMED_SAMPLE_LIMIT,
    suspend_relation_identifier,
)

STOCK_DAILY_MIN_TRADE_DATE = "2014-01-01"
BJ_MARKET_OPEN_DATE = "2021-11-15"
CNY_STOCK_CURR_TYPE = "CNY"

TRADE_CALENDAR_RAW_REQUIRED_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_TRADE_CALENDAR_SCHEMA
)

TRADE_CALENDAR_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_TRADE_CALENDAR_SCHEMA
)

STOCK_BASIC_RAW_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_STOCK_BASIC_SCHEMA
)

STOCK_BASIC_RAW_REQUIRED_COLUMNS = (
    "ts_code",
    "symbol",
    "name",
    "market",
    "exchange",
    "list_status",
    "list_date",
    "delist_date",
)

STOCK_BASIC_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STOCK_BASIC_SCHEMA
)

STOCK_LIFECYCLE_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STOCK_LIFECYCLE_SCHEMA
)

NAMECHANGE_RAW_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_NAMECHANGE_SCHEMA
)

NAMECHANGE_RAW_REQUIRED_COLUMNS = NAMECHANGE_RAW_COLUMNS

NAMECHANGE_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_NAMECHANGE_SCHEMA
)

STOCK_BASIC_KNOWN_LIST_STATUS_VALUES = ("L", "D", "P", "G")

STOCK_DAILY_RAW_REQUIRED_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_STOCK_DAILY_SCHEMA
)

STOCK_DAILY_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STOCK_DAILY_SCHEMA
)

STK_MINS_RAW_REQUIRED_COLUMNS = tuple(column.name for column in RAW_STK_MINS_SCHEMA)

STK_MINS_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STK_MINS_SCHEMA
)

SILVER_STOCK_IDENTITY_MAP_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STOCK_IDENTITY_MAP_SCHEMA
)

ADJ_FACTOR_RAW_REQUIRED_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_ADJ_FACTOR_SCHEMA
)

ADJ_FACTOR_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_ADJ_FACTOR_SCHEMA
)

SUSPEND_D_RAW_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_STOCK_SUSPEND_DAILY_SCHEMA
)

SUSPEND_D_RAW_REQUIRED_COLUMNS = SUSPEND_D_RAW_COLUMNS

SUSPEND_D_SILVER_REQUIRED_COLUMNS = tuple(
    column.name for column in SILVER_STOCK_SUSPEND_DAILY_SCHEMA
)

SUSPEND_D_KNOWN_TYPE_VALUES = ("S", "R")

MARKET_BREADTH_DAILY_COLUMNS = (
    "trade_date",
    "up_count",
    "down_count",
    "flat_count",
    "total_count",
    "red_rate",
)

INDEX_BASIC_RAW_COLUMNS = tuple(
    column.name for column in RAW_TUSHARE_INDEX_BASIC_SCHEMA
)

INDEX_BASIC_SILVER_COLUMNS = tuple(column.name for column in SILVER_INDEX_BASIC_SCHEMA)

INDEX_DAILY_RAW_COLUMNS = tuple(
    column.name for column in RAW_INDEX_DAILY_SCHEMA
)

INDEX_DAILY_SILVER_COLUMNS = tuple(column.name for column in SILVER_INDEX_DAILY_SCHEMA)


def duckdb_string(value: str | Path) -> str:
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


def read_parquet(
    path: Path,
    *,
    hive_partitioning: bool = False,
    union_by_name: bool = False,
) -> str:
    hive = "true" if hive_partitioning else "false"
    union = ", union_by_name=true" if union_by_name else ""
    return f"read_parquet({duckdb_string(path)}, hive_partitioning={hive}{union})"


def describe_parquet_query(path: Path, *, hive_partitioning: bool = False) -> str:
    return f"DESCRIBE SELECT * FROM {read_parquet(path, hive_partitioning=hive_partitioning)}"


def count_parquet_query(path: Path, *, hive_partitioning: bool = False) -> str:
    return f"SELECT count(*) AS row_count FROM {read_parquet(path, hive_partitioning=hive_partitioning)}"


def silver_trade_calendar_select(raw_path: Path) -> str:
    return f"""
SELECT
  exchange,
  CAST(strptime(cal_date, '%Y%m%d') AS DATE) AS trade_date,
  CASE
    WHEN is_open = 1 THEN true
    WHEN is_open = 0 THEN false
    ELSE NULL
  END AS is_open,
  CASE
    WHEN pretrade_date IS NULL OR pretrade_date = '' THEN NULL
    ELSE CAST(strptime(pretrade_date, '%Y%m%d') AS DATE)
  END AS pretrade_date
FROM {read_parquet(raw_path, hive_partitioning=False)}
"""


def silver_stock_basic_select(raw_path: Path) -> str:
    return f"""
SELECT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(symbol AS VARCHAR) AS symbol,
  CAST(name AS VARCHAR) AS name,
  CAST(area AS VARCHAR) AS area,
  CAST(industry AS VARCHAR) AS industry,
  CAST(fullname AS VARCHAR) AS fullname,
  CAST(enname AS VARCHAR) AS enname,
  CAST(cnspell AS VARCHAR) AS cnspell,
  CAST(market AS VARCHAR) AS market,
  CAST(exchange AS VARCHAR) AS exchange,
  CAST(curr_type AS VARCHAR) AS curr_type,
  CAST(list_status AS VARCHAR) AS list_status,
  CASE
    WHEN list_date IS NULL OR trim(list_date) = '' THEN NULL
    ELSE CAST(strptime(list_date, '%Y%m%d') AS DATE)
  END AS list_date,
  CASE
    WHEN delist_date IS NULL OR trim(delist_date) = '' THEN NULL
    ELSE CAST(strptime(delist_date, '%Y%m%d') AS DATE)
  END AS delist_date,
  CAST(is_hs AS VARCHAR) AS is_hs,
  CAST(act_name AS VARCHAR) AS act_name,
  CAST(act_ent_type AS VARCHAR) AS act_ent_type
FROM {read_parquet(raw_path, hive_partitioning=False)}
WHERE list_status = 'L'
  AND curr_type = {duckdb_string(CNY_STOCK_CURR_TYPE)}
"""


def stock_daily_normalized_select(raw_path: Path) -> str:
    return stock_daily_normalized_relation(read_parquet(raw_path, hive_partitioning=False))


def stock_daily_normalized_relation(relation: str) -> str:
    return f"""
SELECT
  ts_code,
  CAST(strptime(trade_date, '%Y%m%d') AS DATE) AS trade_date,
  CAST(open AS DOUBLE) AS open,
  CAST(high AS DOUBLE) AS high,
  CAST(low AS DOUBLE) AS low,
  CAST(close AS DOUBLE) AS close,
  CAST(pre_close AS DOUBLE) AS pre_close,
  CAST(change AS DOUBLE) AS change_amount,
  CAST(pct_chg AS DOUBLE) AS pct_chg,
  CAST(vol AS DOUBLE) AS vol,
  CAST(amount AS DOUBLE) AS amount
FROM {relation}
"""


def current_cny_stock_basic_select(silver_stock_basic_path: Path) -> str:
    return f"""
SELECT DISTINCT
  ts_code,
  list_date
FROM {read_parquet(silver_stock_basic_path, hive_partitioning=False)}
WHERE list_status = 'L'
  AND curr_type = {duckdb_string(CNY_STOCK_CURR_TYPE)}
"""


def silver_stock_lifecycle_select(raw_stock_basic_path: Path) -> str:
    return f"""
SELECT DISTINCT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(symbol AS VARCHAR) AS symbol,
  CAST(name AS VARCHAR) AS name,
  CAST(exchange AS VARCHAR) AS exchange,
  CAST(market AS VARCHAR) AS market,
  CAST(curr_type AS VARCHAR) AS curr_type,
  CAST(curr_type AS VARCHAR) = {duckdb_string(CNY_STOCK_CURR_TYPE)} AS is_cny_stock,
  CAST(list_status AS VARCHAR) AS list_status,
  CASE
    WHEN list_date IS NULL OR trim(CAST(list_date AS VARCHAR)) = '' THEN NULL
    ELSE CAST(try_strptime(CAST(list_date AS VARCHAR), '%Y%m%d') AS DATE)
  END AS list_date,
  CASE
    WHEN delist_date IS NULL OR trim(CAST(delist_date AS VARCHAR)) = '' THEN NULL
    ELSE CAST(try_strptime(CAST(delist_date AS VARCHAR), '%Y%m%d') AS DATE)
  END AS delist_date
FROM {read_parquet(raw_stock_basic_path, hive_partitioning=False)}
WHERE curr_type = {duckdb_string(CNY_STOCK_CURR_TYPE)}
"""


def historical_cny_stock_lifecycle_select(raw_stock_basic_path: Path) -> str:
    return f"""
SELECT DISTINCT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CASE
    WHEN list_date IS NULL OR trim(CAST(list_date AS VARCHAR)) = '' THEN NULL
    ELSE CAST(strptime(CAST(list_date AS VARCHAR), '%Y%m%d') AS DATE)
  END AS list_date,
  CASE
    WHEN delist_date IS NULL OR trim(CAST(delist_date AS VARCHAR)) = '' THEN NULL
    ELSE CAST(strptime(CAST(delist_date AS VARCHAR), '%Y%m%d') AS DATE)
  END AS delist_date
FROM {read_parquet(raw_stock_basic_path, hive_partitioning=False)}
WHERE curr_type = {duckdb_string(CNY_STOCK_CURR_TYPE)}
  AND ts_code IS NOT NULL
  AND trim(CAST(ts_code AS VARCHAR)) != ''
  AND list_date IS NOT NULL
  AND trim(CAST(list_date AS VARCHAR)) != ''
"""


def silver_cny_stock_lifecycle_select(silver_stock_lifecycle_path: Path) -> str:
    return f"""
SELECT DISTINCT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(list_date AS DATE) AS list_date,
  CAST(delist_date AS DATE) AS delist_date
FROM {read_parquet(silver_stock_lifecycle_path, hive_partitioning=False)}
WHERE is_cny_stock
  AND ts_code IS NOT NULL
  AND trim(CAST(ts_code AS VARCHAR)) != ''
  AND list_date IS NOT NULL
"""


def silver_stock_daily_select(raw_path: Path, stock_lifecycle_path: Path) -> str:
    return stock_daily_from_relations(
        stock_daily_normalized_select(raw_path), silver_cny_stock_lifecycle_select(stock_lifecycle_path)
    )


def stock_daily_from_relations(normalized_sql: str, lifecycle_sql: str) -> str:
    return f"""
WITH normalized AS (
  {normalized_sql}
),
deduped AS (
  SELECT DISTINCT *
  FROM normalized
),
stock_lifecycle AS (
  {lifecycle_sql}
)
SELECT deduped.*
FROM deduped
INNER JOIN stock_lifecycle USING (ts_code)
WHERE deduped.trade_date >= DATE {duckdb_string(STOCK_DAILY_MIN_TRADE_DATE)}
  AND deduped.trade_date >= stock_lifecycle.list_date
  AND (
    stock_lifecycle.delist_date IS NULL
    OR deduped.trade_date < stock_lifecycle.delist_date
  )
  AND (
    NOT ends_with(deduped.ts_code, '.BJ')
    OR deduped.trade_date >= DATE {duckdb_string(BJ_MARKET_OPEN_DATE)}
  )
"""


def adj_factor_normalized_select(raw_path: Path) -> str:
    return f"""
SELECT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(strptime(trade_date, '%Y%m%d') AS DATE) AS trade_date,
  CAST(adj_factor AS DOUBLE) AS adj_factor
FROM {read_parquet(raw_path, hive_partitioning=False)}
"""


def adj_factor_retained_stock_select(stock_lifecycle_path: Path) -> str:
    """Known CNY L/D identities whose real source factors may be retained."""
    return f"""
SELECT DISTINCT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(list_status AS VARCHAR) AS list_status,
  CAST(list_date AS DATE) AS list_date,
  CAST(delist_date AS DATE) AS delist_date
FROM {read_parquet(stock_lifecycle_path, hive_partitioning=False)}
WHERE is_cny_stock
  AND list_status IN ('L', 'D')
  AND ts_code IS NOT NULL
  AND trim(CAST(ts_code AS VARCHAR)) != ''
  AND list_date IS NOT NULL
"""


def adj_factor_required_stock_select(stock_lifecycle_path: Path, partition_key: str) -> str:
    """Required in-market factors, preserving newly retired stocks' history."""
    day = f"DATE {duckdb_string(partition_key)}"
    return f"""
SELECT * FROM ({adj_factor_retained_stock_select(stock_lifecycle_path)}) lifecycle
WHERE {adj_factor_required_stock_predicate_sql(day)}
"""


def adj_factor_retained_record_predicate_sql(
    trade_date_expression: str, *, lifecycle_alias: str = "lifecycle",
) -> str:
    """Compile trusted internal date expressions against the retained identity relation."""
    return (f"{lifecycle_alias}.ts_code IS NOT NULL "
            f"AND {lifecycle_alias}.list_date <= {trade_date_expression}")


def adj_factor_required_stock_predicate_sql(
    trade_date_expression: str, *, lifecycle_alias: str = "lifecycle",
) -> str:
    """One required-factor rule shared by single-partition and batch checks."""
    day = trade_date_expression
    life = lifecycle_alias
    boundary = f"DATE {duckdb_string(ADJ_FACTOR_RETIRED_RETENTION_START_DATE)}"
    return f"""
({adj_factor_retained_record_predicate_sql(day, lifecycle_alias=life)})
  AND ({life}.delist_date IS NULL OR {day} < {life}.delist_date)
  AND (
    {life}.list_status = 'L'
    OR ({life}.list_status = 'D' AND {life}.delist_date IS NOT NULL
        AND {life}.delist_date >= {boundary})
  )
"""


def adj_factor_repair_scope_select(stock_lifecycle_path: Path, trade_date: str) -> str:
    """One lifecycle read supplies eligible identities and unresolved D diagnostics."""
    day = f"DATE {duckdb_string(trade_date)}"
    return f"""
SELECT lifecycle.*,
  (list_date <= {day}
  AND (
    (list_status = 'L' AND (delist_date IS NULL OR {day} < delist_date))
    OR (list_status = 'D' AND delist_date IS NOT NULL AND {day} < delist_date)
  )) AS repair_eligible,
  (list_status = 'D' AND delist_date IS NULL) AS unresolved_delist_date
FROM ({adj_factor_retained_stock_select(stock_lifecycle_path)}) lifecycle
"""


def adj_factor_repair_stock_select(stock_lifecycle_path: Path, trade_date: str) -> str:
    """Target-date calculation identities; a D without delist date is unknown."""
    return f"""SELECT ts_code,list_status,list_date,delist_date
      FROM ({adj_factor_repair_scope_select(stock_lifecycle_path, trade_date)})
      WHERE repair_eligible"""


def silver_adj_factor_select(
    raw_path: Path | Sequence[Path], stock_lifecycle_path: Path,
) -> str:
    raw_paths = (raw_path,) if isinstance(raw_path, Path) else tuple(raw_path)
    if not raw_paths:
        raise ValueError("At least one Raw factor partition is required")
    normalized = "\nUNION ALL\n".join(adj_factor_normalized_select(path) for path in raw_paths)
    return silver_adj_factor_select_from_relations(
        normalized,
        adj_factor_retained_stock_select(stock_lifecycle_path),
    )


def silver_adj_factor_select_from_relations(
    normalized_relation_sql: str, stock_lifecycle_relation_sql: str,
) -> str:
    """Reuse the retention join for file writers and materialized readiness batches."""
    return f"""
WITH normalized AS (
  {normalized_relation_sql}
),
stock_lifecycle AS (
  {stock_lifecycle_relation_sql}
)
SELECT normalized.*
FROM normalized
INNER JOIN stock_lifecycle USING (ts_code)
WHERE {adj_factor_retained_record_predicate_sql('normalized.trade_date', lifecycle_alias='stock_lifecycle')}
"""


def suspend_d_normalized_select(raw_path: Path) -> str:
    return _suspend_d_normalized_from_sql(read_parquet(raw_path, hive_partitioning=False))


def suspend_d_normalized_relation_select(relation_name: str) -> str:
    """The same Raw normalization for a caller's validated, batch-loaded relation."""
    return _suspend_d_normalized_from_sql(suspend_relation_identifier(relation_name))


def _suspend_d_normalized_from_sql(source_sql: str) -> str:
    return f"""
SELECT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(strptime(trade_date, '%Y%m%d') AS DATE) AS trade_date,
  CASE
    WHEN suspend_timing IS NULL OR trim(CAST(suspend_timing AS VARCHAR)) = '' THEN NULL
    ELSE CAST(suspend_timing AS VARCHAR)
  END AS suspend_timing,
  CAST(suspend_type AS VARCHAR) AS suspend_type
FROM {source_sql}
"""


def _stock_suspend_confirmed_ctes(
    *, normalized_relation: str, confirmed_relation: str, dates_relation: str
) -> str:
    """Build merge relations only; the caller validates inputs and rejects conflicts.

    Input relations belong to one connection. Confirmed facts must already pass
    the full-file contract; dates are a set. Never filter misplaced Raw rows here.
    """
    normalized = suspend_relation_identifier(normalized_relation)
    confirmed = suspend_relation_identifier(confirmed_relation)
    dates = suspend_relation_identifier(dates_relation)
    return f"""
WITH suspend_selected_confirmed AS (
  SELECT f.ts_code, f.trade_date, f.suspend_timing, f.suspend_type, f.merge_mode
  FROM {confirmed} f JOIN {dates} d USING (trade_date)
), suspend_conflicts AS (
  SELECT n.ts_code, n.trade_date, n.suspend_type, n.suspend_timing
  FROM {normalized} n
  JOIN suspend_selected_confirmed f USING (ts_code, trade_date)
  WHERE f.merge_mode = 'add_missing'
    AND NOT (n.suspend_type = 'S' AND n.suspend_timing IS NULL)
), suspend_timing_corrections(ts_code, trade_date, corrected_suspend_timing) AS (
  {suspend_timing_corrections_values_sql()}
), suspend_timing_corrected AS (
  SELECT n.ts_code, n.trade_date,
         COALESCE(c.corrected_suspend_timing, n.suspend_timing) AS suspend_timing,
         n.suspend_type
  FROM {normalized} n
  LEFT JOIN suspend_timing_corrections c USING (ts_code, trade_date)
), suspend_retained AS (
  SELECT n.ts_code, n.trade_date, n.suspend_timing, n.suspend_type
  FROM suspend_timing_corrected n
  WHERE NOT EXISTS (
    SELECT 1 FROM suspend_selected_confirmed f
    WHERE f.merge_mode = 'replace_confirmed'
      AND f.ts_code = n.ts_code AND f.trade_date = n.trade_date
  )
), suspend_additions AS (
  SELECT f.ts_code, f.trade_date, f.suspend_timing, f.suspend_type, f.merge_mode
  FROM suspend_selected_confirmed f
  WHERE f.merge_mode = 'replace_confirmed'
     OR (f.merge_mode = 'add_missing' AND NOT EXISTS (
       SELECT 1 FROM suspend_retained n
       WHERE n.ts_code = f.ts_code AND n.trade_date = f.trade_date
         AND n.suspend_type = 'S' AND n.suspend_timing IS NULL
     ))
), suspend_merged AS (
  SELECT ts_code, trade_date, suspend_timing, suspend_type FROM suspend_retained
  UNION ALL
  SELECT ts_code, trade_date, suspend_timing, suspend_type FROM suspend_additions
)
"""


def stock_suspend_confirmed_conflicts_select(
    *, normalized_relation: str, confirmed_relation: str, dates_relation: str
) -> str:
    """Return all conflicts; aggregate the total before taking bounded samples."""
    return f"""
{_stock_suspend_confirmed_ctes(normalized_relation=normalized_relation,
                             confirmed_relation=confirmed_relation,
                             dates_relation=dates_relation)}
SELECT ts_code, trade_date, suspend_type, suspend_timing FROM suspend_conflicts
"""


def stock_suspend_confirmed_stats_select(
    *, normalized_relation: str, confirmed_relation: str, dates_relation: str
) -> str:
    """Return one count row and bounded key samples, not a write-success claim."""
    normalized = suspend_relation_identifier(normalized_relation)
    return f"""
{_stock_suspend_confirmed_ctes(normalized_relation=normalized_relation,
                             confirmed_relation=confirmed_relation,
                             dates_relation=dates_relation)}
, suspend_classified_keys AS (
  SELECT f.ts_code, f.trade_date,
    CASE
      WHEN f.merge_mode = 'replace_confirmed' THEN 'replace_confirmed'
      WHEN EXISTS (
        SELECT 1 FROM suspend_additions a
        WHERE a.ts_code = f.ts_code AND a.trade_date = f.trade_date
      ) THEN 'add_missing_inserted'
      ELSE 'add_missing_reused'
    END AS category
  FROM suspend_selected_confirmed f
), suspend_key_samples AS (
  SELECT category, ts_code, trade_date FROM suspend_classified_keys
  ORDER BY category, ts_code, trade_date
  LIMIT {CONFIRMED_SAMPLE_LIMIT}
)
SELECT
  (SELECT count(*) FROM suspend_selected_confirmed) AS selected_fact_keys,
  (SELECT count(*) FROM suspend_classified_keys
   WHERE category = 'add_missing_inserted') AS add_missing_inserted_keys,
  (SELECT count(*) FROM suspend_classified_keys
   WHERE category = 'add_missing_reused') AS add_missing_reused_keys,
  (SELECT count(*) FROM suspend_selected_confirmed
   WHERE merge_mode = 'replace_confirmed') AS replace_confirmed_keys,
  (SELECT count(*) FROM suspend_selected_confirmed f
   WHERE f.merge_mode = 'replace_confirmed' AND EXISTS (
     SELECT 1 FROM {normalized} n
     WHERE n.ts_code = f.ts_code AND n.trade_date = f.trade_date
   )) AS replace_confirmed_matched_raw_keys,
  (SELECT count(*) FROM {normalized} n WHERE EXISTS (
    SELECT 1 FROM suspend_selected_confirmed f
    WHERE f.merge_mode = 'replace_confirmed'
      AND f.ts_code = n.ts_code AND f.trade_date = n.trade_date
  )) AS removed_raw_rows,
  (SELECT count(*) FROM suspend_conflicts) AS conflict_rows,
  (SELECT count(*) FROM suspend_merged) AS output_rows,
  (SELECT COALESCE(list(struct_pack(category := category, ts_code := ts_code,
                                  trade_date := trade_date)
                        ORDER BY category, ts_code, trade_date), [])
   FROM suspend_key_samples) AS samples
"""


def silver_stock_suspend_daily_select(
    *, normalized_relation: str, confirmed_relation: str, dates_relation: str
) -> str:
    """Four-column output from validated relations; caller must reject conflicts."""
    return _stock_suspend_confirmed_ctes(
        normalized_relation=normalized_relation, confirmed_relation=confirmed_relation,
        dates_relation=dates_relation,
    ) + "SELECT ts_code, trade_date, suspend_timing, suspend_type FROM suspend_merged"


def market_breadth_daily_select(silver_stock_daily_path: Path, partition_key: str) -> str:
    return market_breadth_daily_relation(
        read_parquet(silver_stock_daily_path, hive_partitioning=False), partition_key
    )


def market_breadth_daily_relation(relation: str, partition_key: str) -> str:
    partition_date = f"DATE {duckdb_string(partition_key)}"
    up_count = "COALESCE(SUM(CASE WHEN pct_chg > 0 THEN 1 ELSE 0 END), 0)"
    down_count = "COALESCE(SUM(CASE WHEN pct_chg < 0 THEN 1 ELSE 0 END), 0)"
    flat_count = "COALESCE(SUM(CASE WHEN pct_chg = 0 THEN 1 ELSE 0 END), 0)"
    total_count = "COUNT(*)"
    return f"""
SELECT
  {partition_date} AS trade_date,
  CAST({up_count} AS BIGINT) AS up_count,
  CAST({down_count} AS BIGINT) AS down_count,
  CAST({flat_count} AS BIGINT) AS flat_count,
  CAST({total_count} AS BIGINT) AS total_count,
  CASE
    WHEN {total_count} = 0 THEN 0.0
    ELSE ROUND(({up_count}) * 100.0 / {total_count}, 2)
  END AS red_rate
FROM {relation}
WHERE trade_date = {partition_date}
"""


def stock_return_distribution_select(silver_stock_daily_path: Path, partition_key: str) -> str:
    return stock_return_distribution_relation(
        read_parquet(silver_stock_daily_path, hive_partitioning=False), partition_key
    )


def stock_return_distribution_relation(relation: str, partition_key: str) -> str:
    partition_date = f"DATE {duckdb_string(partition_key)}"
    down_gt_10 = "COALESCE(SUM(CASE WHEN pct_chg < -10 THEN 1 ELSE 0 END), 0)"
    down_7_10 = "COALESCE(SUM(CASE WHEN pct_chg >= -10 AND pct_chg < -7 THEN 1 ELSE 0 END), 0)"
    down_5_7 = "COALESCE(SUM(CASE WHEN pct_chg >= -7 AND pct_chg < -5 THEN 1 ELSE 0 END), 0)"
    down_3_5 = "COALESCE(SUM(CASE WHEN pct_chg >= -5 AND pct_chg < -3 THEN 1 ELSE 0 END), 0)"
    down_0_3 = "COALESCE(SUM(CASE WHEN pct_chg >= -3 AND pct_chg < 0 THEN 1 ELSE 0 END), 0)"
    flat = "COALESCE(SUM(CASE WHEN pct_chg = 0 THEN 1 ELSE 0 END), 0)"
    up_0_3 = "COALESCE(SUM(CASE WHEN pct_chg > 0 AND pct_chg <= 3 THEN 1 ELSE 0 END), 0)"
    up_3_5 = "COALESCE(SUM(CASE WHEN pct_chg > 3 AND pct_chg <= 5 THEN 1 ELSE 0 END), 0)"
    up_5_7 = "COALESCE(SUM(CASE WHEN pct_chg > 5 AND pct_chg <= 7 THEN 1 ELSE 0 END), 0)"
    up_7_10 = "COALESCE(SUM(CASE WHEN pct_chg > 7 AND pct_chg <= 10 THEN 1 ELSE 0 END), 0)"
    up_gt_10 = "COALESCE(SUM(CASE WHEN pct_chg > 10 THEN 1 ELSE 0 END), 0)"
    total_count = "COUNT(*)"
    return f"""
SELECT
  {partition_date} AS trade_date,
  CAST({down_gt_10} AS BIGINT) AS down_gt_10_count,
  CAST({down_7_10} AS BIGINT) AS down_7_10_count,
  CAST({down_5_7} AS BIGINT) AS down_5_7_count,
  CAST({down_3_5} AS BIGINT) AS down_3_5_count,
  CAST({down_0_3} AS BIGINT) AS down_0_3_count,
  CAST({flat} AS BIGINT) AS flat_count,
  CAST({up_0_3} AS BIGINT) AS up_0_3_count,
  CAST({up_3_5} AS BIGINT) AS up_3_5_count,
  CAST({up_5_7} AS BIGINT) AS up_5_7_count,
  CAST({up_7_10} AS BIGINT) AS up_7_10_count,
  CAST({up_gt_10} AS BIGINT) AS up_gt_10_count,
  CAST({total_count} AS BIGINT) AS total_count
FROM {relation}
WHERE trade_date = {partition_date}
"""


def _index_basic_date_expression(column_name: str) -> str:
    return f"""
CASE
  WHEN {column_name} IS NULL OR trim(CAST({column_name} AS VARCHAR)) = '' THEN NULL
  ELSE CAST(try_strptime(trim(CAST({column_name} AS VARCHAR)), '%Y%m%d') AS DATE)
END
"""


def silver_index_basic_select(raw_path: Path, ready_for_trade_date: str) -> str:
    ready_date = f"DATE {duckdb_string(ready_for_trade_date)}"
    return f"""
WITH normalized AS (
  SELECT
    CAST(ts_code AS VARCHAR) AS ts_code,
    CAST(name AS VARCHAR) AS name,
    CAST(fullname AS VARCHAR) AS fullname,
    CAST(market AS VARCHAR) AS market,
    CAST(publisher AS VARCHAR) AS publisher,
    CAST(index_type AS VARCHAR) AS index_type,
    CAST(category AS VARCHAR) AS category,
    {_index_basic_date_expression("base_date")} AS base_date,
    CAST(base_point AS DOUBLE) AS base_point,
    {_index_basic_date_expression("list_date")} AS list_date,
    CAST(weight_rule AS VARCHAR) AS weight_rule,
    CAST("desc" AS VARCHAR) AS "desc",
    {_index_basic_date_expression("exp_date")} AS exp_date
  FROM {read_parquet(raw_path, hive_partitioning=False)}
)
SELECT *
FROM normalized
WHERE exp_date IS NULL OR exp_date > {ready_date}
"""


def copy_query_to_parquet(select_sql: str, target_path: Path) -> str:
    return f"COPY ({select_sql}) TO {duckdb_string(target_path)} (FORMAT PARQUET)"
