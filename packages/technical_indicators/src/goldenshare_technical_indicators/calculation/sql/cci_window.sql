CREATE TEMP TABLE {{output}} AS
WITH stats AS (
    SELECT seq, value, avg(value) OVER w AS center, count(*) OVER w AS samples,
           min(value) OVER w AS lowest, max(value) OVER w AS highest
    FROM {{window}}
    WINDOW w AS (ORDER BY seq ROWS BETWEEN {{preceding}} PRECEDING AND CURRENT ROW)
), current_rows AS (
    SELECT * FROM stats WHERE seq BETWEEN ? AND ?
), deviations AS (
    SELECT c.seq, avg(abs(s.value - c.center)) AS mean_deviation
    FROM current_rows c JOIN {{window}} s ON s.seq BETWEEN c.seq - {{preceding}} AND c.seq
    WHERE c.samples = {{preceding}} + 1 AND c.lowest <> c.highest
    GROUP BY c.seq
)
SELECT c.seq, CASE WHEN c.samples < {{preceding}} + 1 THEN NULL
                   WHEN c.lowest = c.highest THEN 0.0
                   ELSE (c.value - c.center) / (0.015 * d.mean_deviation)
              END::DOUBLE AS value
FROM current_rows c LEFT JOIN deviations d USING (seq);
