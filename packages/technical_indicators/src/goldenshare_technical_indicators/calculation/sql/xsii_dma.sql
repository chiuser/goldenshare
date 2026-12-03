CREATE TEMP TABLE {{centers}} AS
WITH RECURSIVE dma(seq, middle) AS (
    SELECT w.seq, CASE WHEN w.weight IS NULL THEN s.middle
                       WHEN s.seq IS NULL THEN w.close
                       ELSE w.weight*w.close + (1.0-w.weight)*s.middle END::DOUBLE
    FROM {{weights}} w CROSS JOIN {{state}} s WHERE w.seq = coalesce(s.seq+1, ?)
    UNION ALL
    SELECT w.seq, CASE WHEN w.weight IS NULL THEN previous.middle
                       ELSE w.weight*w.close + (1.0-w.weight)*previous.middle END::DOUBLE
    FROM dma previous JOIN {{weights}} w ON w.seq = previous.seq+1
)
SELECT d.seq, d.middle, CASE WHEN w.weight IS NOT NULL THEN d.middle END AS value
FROM dma d JOIN {{weights}} w USING (seq);
