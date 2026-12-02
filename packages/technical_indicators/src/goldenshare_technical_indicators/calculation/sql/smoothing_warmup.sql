CREATE TEMP TABLE {{warmup}} AS
WITH limits AS (
    SELECT CAST(? AS BIGINT) AS seed_history, CAST(? AS DOUBLE) AS tolerance,
           CAST(? AS DOUBLE) AS initial_difference, CAST(? AS BIGINT) AS capacity
), required AS (
    SELECT seed_history + CASE WHEN beta = 0 THEN 0.0
           ELSE greatest(0.0, ceil((ln(tolerance) - ln(initial_difference)) / ln(beta))) END AS rows,
           capacity
    FROM {{parameters}} CROSS JOIN limits
)
SELECT CASE WHEN rows <= capacity THEN rows::BIGINT END AS warmup_rows,
       rows > capacity AS requires_source_origin
FROM required;
