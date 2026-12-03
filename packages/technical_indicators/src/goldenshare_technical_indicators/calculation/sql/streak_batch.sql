CREATE TEMP TABLE {{output}} AS
WITH adjacent AS (
    SELECT p.seq, p.close, coalesce(lag(p.close) OVER (ORDER BY p.seq), s.last_close) AS previous,
           s.last_non_up, s.last_non_down
    FROM {{price}} p CROSS JOIN {{state}} s WHERE p.seq BETWEEN ? AND ?
), directions AS (
    SELECT *, CASE WHEN previous IS NULL THEN NULL WHEN close > previous THEN 1
                   WHEN close < previous THEN -1 ELSE 0 END AS direction
    FROM adjacent
), stops AS (
    SELECT seq, direction,
           greatest(last_non_up, max(seq) FILTER (WHERE direction <> 1) OVER w) AS non_up,
           greatest(last_non_down, max(seq) FILTER (WHERE direction <> -1) OVER w) AS non_down
    FROM directions WINDOW w AS (ORDER BY seq ROWS UNBOUNDED PRECEDING)
), counts AS (
    SELECT seq,
           CASE WHEN direction IS NULL THEN NULL WHEN direction = 1 THEN seq - coalesce(non_up, bounds.first)
                ELSE 0 END::DOUBLE AS updays,
           CASE WHEN direction IS NULL THEN NULL WHEN direction = -1 THEN seq - coalesce(non_down, bounds.first)
                ELSE 0 END::DOUBLE AS downdays,
           CASE WHEN direction IS NOT NULL THEN (direction <> 1 OR non_up IS NOT NULL)::DOUBLE END AS updays_exact,
           CASE WHEN direction IS NOT NULL THEN (direction <> -1 OR non_down IS NOT NULL)::DOUBLE END AS downdays_exact
    FROM stops CROSS JOIN (SELECT ?::BIGINT AS first) bounds
)
SELECT p.seq, c.updays, c.downdays, c.updays_exact, c.downdays_exact
FROM {{price}} p LEFT JOIN counts c USING (seq) WHERE p.seq BETWEEN ? AND ?;
