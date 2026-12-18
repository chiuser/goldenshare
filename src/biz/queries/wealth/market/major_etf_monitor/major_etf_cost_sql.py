"""Single-minute signals only. Keep the reference population of MINUTE_VOLUME_SQL."""

CLOSE_SQL = """
WITH files AS (SELECT unnest($1::VARCHAR[]) AS filename, unnest($2::DATE[]) AS file_day)
SELECT ts_code, file_day, min(close)
FROM read_parquet($1, filename=true, hive_partitioning=false)
JOIN files USING (filename)
WHERE ts_code IN (SELECT unnest($3::VARCHAR[]))
GROUP BY ts_code, file_day
HAVING count(*) = 1 AND min(trade_date) = file_day AND min(close) > 0 AND isfinite(min(close))
"""

BURST_SQL = """
WITH files AS (SELECT unnest($1::VARCHAR[]) AS filename, unnest($2::DATE[]) AS file_day),
calendar AS (
    SELECT file_day, pos FROM unnest($4::DATE[]) WITH ORDINALITY AS days(file_day, pos)
), watched AS MATERIALIZED (
    SELECT ts_code, filename, freq, trade_time, amount, vol
    FROM read_parquet($1, filename=true, hive_partitioning=false)
    WHERE ts_code IN (SELECT unnest($3::VARCHAR[]))
), slots AS (
    SELECT ts_code, pos, trade_time::TIME AS slot,
           CASE WHEN count(*) = 1 AND min(amount) >= 0 AND isfinite(min(amount))
                THEN min(amount) END AS amount,
           min(vol) AS volume
    FROM watched JOIN files USING (filename) JOIN calendar USING (file_day)
    WHERE freq = '1min' AND trade_time::DATE = file_day AND trade_time = date_trunc('minute', trade_time)
      AND (trade_time::TIME BETWEEN TIME '09:31' AND TIME '11:30'
        OR trade_time::TIME BETWEEN TIME '13:01' AND TIME '14:57')
    GROUP BY ts_code, pos, slot
), windows AS (
    -- RANGE on the open-day ordinal prevents an absent partition pulling in an older observation.
    SELECT *, list(amount) OVER (
        PARTITION BY ts_code, slot ORDER BY pos RANGE BETWEEN 20 PRECEDING AND 1 PRECEDING
    ) AS history FROM slots
), ref AS (
    SELECT *, list_median(history) AS baseline
    FROM windows WHERE pos >= $5
), signals AS (
    SELECT ts_code, pos,
           list_aggregate(flatten(list(list_transform(history, v -> v - baseline))), 'quantile_cont', 0.98) AS threshold,
           list(struct_pack(amountYuan := amount, volume := volume, excess := amount - baseline)
                ORDER BY slot) FILTER (WHERE baseline > 0 AND amount / baseline >= 4) AS candidates
    FROM ref
    GROUP BY ts_code, pos
    HAVING count(amount) = 237 AND min(coalesce(list_count(history), 0)) = 20
), hits AS (
    SELECT ts_code, pos, list_filter(coalesce(candidates, []), c -> c.excess >= threshold) AS bursts
    FROM signals
)
SELECT ts_code, file_day,
       list_transform(bursts, b -> struct_pack(amountYuan := b.amountYuan, volume := b.volume))
FROM hits JOIN calendar USING (pos)
WHERE len(list_filter(bursts, b -> b.volume IS NULL OR b.volume <= 0)) = 0
"""
