CREATE TEMP TABLE {{output}} AS
WITH windows AS (
    SELECT seq, max(high) OVER frame AS highest, min(low) OVER frame AS lowest,
           count(*) OVER frame AS window_rows
    FROM {{price}}
    WINDOW frame AS (ORDER BY seq ROWS BETWEEN {{window_preceding}} PRECEDING AND CURRENT ROW)
)
SELECT seq, highest, lowest, window_rows::DOUBLE AS window_rows
FROM windows WHERE seq BETWEEN ? AND ?;
