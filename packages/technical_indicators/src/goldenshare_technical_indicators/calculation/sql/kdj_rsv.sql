CREATE TEMP TABLE {{output}} AS
SELECT w.seq, CASE WHEN w.highest = w.lowest THEN 50.0
                   ELSE (p.close - w.lowest) / (w.highest - w.lowest) * 100.0 END::DOUBLE AS rsv
FROM {{extrema}} w JOIN {{price}} p USING (seq);
