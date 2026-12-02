CREATE TEMP TABLE {{output}} AS
WITH prices AS (
    SELECT seq, high, low, lag(close) OVER (ORDER BY seq) AS previous_close
    FROM {{price}}
)
SELECT seq, CASE WHEN previous_close IS NOT NULL
       THEN greatest(high - low, abs(high - previous_close), abs(low - previous_close))
       END::DOUBLE AS value
FROM prices
WHERE seq BETWEEN ? AND ?;
