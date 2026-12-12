"""One bounded query per candidate day, returning at most four top-ten lists."""

SECTOR_MARGIN_SQL = r"""
WITH options AS (
    SELECT ?::DATE AS day, ?::VARCHAR[] AS concept_codes
),
detail AS MATERIALIZED (
    SELECT trade_date, ts_code, rzmre, rqmcl,
           nullif(regexp_replace(name, '^[\s\p{Z}]+|[\s\p{Z}]+$', '', 'g'), '') AS stock_name
    FROM read_parquet(?, hive_partitioning=false)
),
board_index AS MATERIALIZED (
    SELECT trade_date, ts_code AS board_code, name AS board_name, idx_type, level
    FROM read_parquet(?, hive_partitioning=false)
),
member AS MATERIALIZED (
    SELECT trade_date, ts_code AS board_code, con_code,
           nullif(regexp_replace(name, '^[\s\p{Z}]+|[\s\p{Z}]+$', '', 'g'), '') AS member_name
    FROM read_parquet(?, hive_partitioning=false)
),
lifecycle AS MATERIALIZED (
    SELECT ts_code, exchange
    FROM read_parquet(?, hive_partitioning=false), options
    WHERE is_cny_stock AND exchange IN ('SSE', 'SZSE') AND right(ts_code, 3) IN ('.SH', '.SZ')
      AND list_date <= day AND day < coalesce(delist_date, DATE 'infinity')
),
identity AS (
    SELECT source_ts_code, latest_ts_code
    FROM read_parquet(?, hive_partitioning=false), options
    WHERE valid_from <= day AND day < coalesce(valid_to, DATE 'infinity')
      AND ((identity_source = 'stock_lifecycle' AND confidence = 'confirmed')
        OR (identity_source = 'namechange' AND confidence = 'inferred'))
),
boards AS MATERIALIZED (
    SELECT board_code, board_name,
           CASE WHEN idx_type = '行业板块' THEN 'industry' ELSE 'concept' END AS board_class
    FROM board_index, options
    WHERE (idx_type = '行业板块' AND level = '东财二级行业')
       OR (idx_type = '概念板块' AND list_contains(concept_codes, board_code))
),
selected_members AS MATERIALIZED (
    SELECT m.board_code, m.con_code, m.member_name
    FROM member m JOIN boards USING (board_code)
),
codes AS (
    SELECT ts_code AS source_code FROM detail WHERE right(ts_code, 3) IN ('.SH', '.SZ')
    UNION
    SELECT con_code FROM selected_members WHERE right(con_code, 3) IN ('.SH', '.SZ')
),
resolution AS MATERIALIZED (
    SELECT c.source_code, l.ts_code AS stock_code, l.exchange
    FROM codes c JOIN lifecycle l ON l.ts_code = c.source_code
    UNION ALL
    SELECT c.source_code, l.ts_code, l.exchange
    FROM codes c JOIN identity i ON i.source_ts_code = c.source_code
    JOIN lifecycle l ON l.ts_code = i.latest_ts_code
    WHERE NOT EXISTS (SELECT 1 FROM lifecycle direct WHERE direct.ts_code = c.source_code)
),
resolved AS MATERIALIZED (
    SELECT *, count(*) OVER (PARTITION BY source_code) AS matches
    FROM resolution
),
resolved_members AS MATERIALIZED (
    SELECT m.*, r.stock_code, r.matches
    FROM selected_members m JOIN resolved r ON r.source_code = m.con_code
),
members_by_stock AS MATERIALIZED (
    SELECT board_code, stock_code,
           first(member_name ORDER BY (con_code = stock_code) DESC, con_code)
               FILTER (WHERE member_name IS NOT NULL) AS member_name
    FROM resolved_members WHERE matches = 1
    GROUP BY board_code, stock_code
),
selected_stocks AS (
    SELECT DISTINCT stock_code FROM resolved_members
),
resolved_detail AS MATERIALIZED (
    SELECT d.ts_code, r.stock_code, r.exchange, r.matches, d.stock_name,
           CASE WHEN isfinite(d.rzmre) AND d.rzmre >= 0
               THEN try_cast(d.rzmre AS DECIMAL(28,2)) END AS amount,
           CASE WHEN isfinite(d.rqmcl) AND d.rqmcl >= 0 THEN d.rqmcl END AS shares
    FROM detail d JOIN resolved r ON r.source_code = d.ts_code
),
contributions AS MATERIALIZED (
    SELECT m.board_code, b.board_class, m.stock_code,
           coalesce(d.stock_name, m.member_name) AS stock_name, d.amount, d.shares
    FROM members_by_stock m JOIN resolved_detail d USING (stock_code)
    JOIN boards b USING (board_code)
    WHERE d.matches = 1
),
checks AS (
    SELECT CASE
        WHEN typeof((SELECT trade_date FROM detail LIMIT 1)) <> 'VARCHAR'
          OR typeof((SELECT trade_date FROM board_index LIMIT 1)) <> 'DATE'
          OR typeof((SELECT trade_date FROM member LIMIT 1)) <> 'DATE'
          OR typeof((SELECT rzmre FROM detail LIMIT 1)) <> 'DOUBLE'
          OR typeof((SELECT rqmcl FROM detail LIMIT 1)) <> 'DOUBLE'
          THEN error('板块两融输入列类型不符合合同')
        WHEN EXISTS (SELECT 1 FROM detail, options WHERE trade_date IS DISTINCT FROM strftime(day, '%Y%m%d'))
          OR EXISTS (SELECT 1 FROM board_index, options WHERE trade_date IS DISTINCT FROM day)
          OR EXISTS (SELECT 1 FROM member, options WHERE trade_date IS DISTINCT FROM day)
          THEN 'date_mismatch'
        WHEN (SELECT count(*) <> count(DISTINCT nullif(trim(ts_code), '')) FROM detail)
          OR (SELECT count(*) <> count(DISTINCT nullif(trim(board_code), '')) FROM board_index)
          OR (SELECT count(*) <> count(DISTINCT (board_code, con_code))
                OR count(nullif(trim(board_code), '')) <> count(*)
                OR count(nullif(trim(con_code), '')) <> count(*) FROM member)
          THEN 'invalid_source_keys'
        WHEN EXISTS (SELECT 1 FROM member m ANTI JOIN board_index b USING (board_code))
          THEN 'member_outside_index'
        WHEN EXISTS (SELECT 1 FROM boards WHERE NOT coalesce(regexp_matches(board_name, '\S'), false))
          THEN 'missing_board_name'
        WHEN EXISTS (SELECT 1 FROM resolved_members WHERE matches > 1)
          OR EXISTS (
              SELECT 1 FROM resolved_detail d JOIN selected_stocks USING (stock_code)
              GROUP BY stock_code HAVING count(*) > 1 OR max(d.matches) > 1
          ) THEN 'ambiguous_or_duplicate_stock'
        WHEN (SELECT count(DISTINCT exchange) FROM resolved_detail WHERE matches = 1) <> 2
          THEN 'missing_market'
        WHEN (SELECT count(DISTINCT board_class) FROM contributions) <> 2 THEN 'missing_board_class'
        WHEN EXISTS (SELECT 1 FROM contributions WHERE amount IS NULL OR shares IS NULL)
          THEN 'invalid_metric'
        ELSE 'ready' END AS reason,
        (SELECT count(*) FROM boards WHERE board_class = 'industry') AS industry_candidates,
        (SELECT count(*) FROM boards WHERE board_class = 'concept') AS concept_candidates,
        (SELECT count(DISTINCT stock_code) FROM resolved_detail WHERE matches = 1) AS valid_stocks,
        (SELECT count(*) FROM detail d WHERE NOT EXISTS (
            SELECT 1 FROM resolved r WHERE r.source_code = d.ts_code AND r.matches = 1
        )) AS unresolved_detail_rows,
        (SELECT count(*) FROM selected_members m WHERE NOT EXISTS (
            SELECT 1 FROM resolved r WHERE r.source_code = m.con_code AND r.matches = 1
        )) AS unresolved_member_rows,
        (SELECT count(DISTINCT stock_code) FROM contributions) AS contributing_stocks,
        (SELECT count(DISTINCT stock_code) FROM contributions WHERE amount IS NULL OR shares IS NULL) AS invalid_stocks
),
totals AS (
    SELECT board_code, board_class, sum(amount) AS amount, sum(shares ORDER BY stock_code) AS shares,
           first(stock_code ORDER BY amount DESC, stock_code)
               FILTER (WHERE board_class = 'concept' AND amount > 0) AS buy_code,
           first(stock_name ORDER BY amount DESC, stock_code)
               FILTER (WHERE board_class = 'concept' AND amount > 0) AS buy_name,
           first(stock_code ORDER BY shares DESC, stock_code)
               FILTER (WHERE board_class = 'concept' AND shares > 0) AS sell_code,
           first(stock_name ORDER BY shares DESC, stock_code)
               FILTER (WHERE board_class = 'concept' AND shares > 0) AS sell_name
    FROM contributions, checks WHERE reason = 'ready'
    GROUP BY board_code, board_class
),
buy AS (
    SELECT board_class, 'financingBuy' AS metric, board_code,
           row_number() OVER (PARTITION BY board_class ORDER BY amount DESC, board_code) AS rank,
           amount::DOUBLE AS value, buy_code AS stock_code, buy_name AS stock_name
    FROM totals WHERE amount > 0 QUALIFY rank <= 10
),
sell AS (
    SELECT board_class, 'securitiesLendingSell' AS metric, board_code,
           row_number() OVER (PARTITION BY board_class ORDER BY shares DESC, board_code) AS rank,
           shares AS value, sell_code AS stock_code, sell_name AS stock_name
    FROM totals WHERE shares > 0 QUALIFY rank <= 10
),
rankings AS (
    SELECT * FROM buy UNION ALL SELECT * FROM sell
)
SELECT checks.*, r.board_class, r.metric, r.rank, r.board_code, b.board_name,
       r.value, r.stock_code, r.stock_name
FROM checks LEFT JOIN rankings r ON true LEFT JOIN boards b ON b.board_code = r.board_code
ORDER BY r.board_class, r.metric, r.rank
"""
