CREATE TEMP TABLE {{output}} AS
WITH sums AS (
    SELECT seq, CASE WHEN count(value) OVER w = {{preceding}} + 1
                     THEN sum(value) OVER w END::DOUBLE AS value
    FROM {{window}}
    WINDOW w AS (ORDER BY seq ROWS BETWEEN {{preceding}} PRECEDING AND CURRENT ROW)
)
SELECT seq,value FROM sums WHERE seq BETWEEN ? AND ?;
