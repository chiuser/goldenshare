"""Compute the published minute curve and its tooltip details in one bounded read."""

MINUTE_VOLUME_SQL = """
WITH watch AS (
    SELECT ts_code, ordinal, group_id
    FROM unnest($1::VARCHAR[]) WITH ORDINALITY AS codes(ts_code, ordinal)
    JOIN unnest($2::INTEGER[]) WITH ORDINALITY AS groups(group_id, ordinal) USING (ordinal)
), calendar AS (
    SELECT trade_date, position
    FROM unnest($3::DATE[]) WITH ORDINALITY AS days(trade_date, position)
), display_days AS (
    SELECT trade_date, position FROM calendar WHERE trade_date IN (SELECT unnest($4::DATE[]))
), history AS (
    SELECT d.trade_date, h.trade_date AS history_date
    FROM display_days d JOIN calendar h ON h.position BETWEEN d.position - 20 AND d.position - 1
), slots AS (
    SELECT slot, CASE WHEN slot <= 120 THEN 570 + slot ELSE 660 + slot END AS clock_minute
    FROM range(241) AS grid(slot)
), files AS (
    SELECT unnest($7::DATE[]) AS trade_date, unnest($8::VARCHAR[]) AS filename
), raw AS MATERIALIZED (
    SELECT f.trade_date, p.trade_time, p.freq, w.ordinal, p.amount,
           hour(p.trade_time) * 60 + minute(p.trade_time) AS clock_minute
    FROM read_parquet($8, filename=true, hive_partitioning=false) p
    JOIN files f USING (filename)
    JOIN watch w USING (ts_code)
), partition_check AS (
    SELECT CASE WHEN count(*) FILTER (WHERE r.freq IS DISTINCT FROM '1min'
        OR r.trade_time::DATE IS DISTINCT FROM r.trade_date
        OR r.trade_time IS DISTINCT FROM date_trunc('minute', r.trade_time)
        OR s.slot IS NULL) > 0
        THEN error('DG ETF 分钟分区包含不符合日期、频率或分钟格的记录') ELSE true END AS valid
    FROM raw r LEFT JOIN slots s USING (clock_minute)
), valid_amount AS (
    SELECT trade_date, s.slot, ordinal,
           CASE WHEN count(*) = 1 AND min(amount) >= 0 AND isfinite(min(amount))
                THEN min(amount) END AS amount
    FROM raw JOIN slots s USING (clock_minute)
    GROUP BY trade_date, s.slot, ordinal
), minute_sums AS (
    -- $5 is the last ETF, $6 the last index group. The next ID is the whole basket.
    SELECT d.trade_date, s.slot, coalesce(w.ordinal, w.group_id, $6 + 1) AS object_id,
           CASE WHEN count(a.amount) = count(*) AND isfinite(sum(a.amount))
                THEN sum(a.amount) END AS amount
    FROM calendar d CROSS JOIN slots s CROSS JOIN watch w
    LEFT JOIN valid_amount a USING (trade_date, slot, ordinal)
    GROUP BY GROUPING SETS ((d.trade_date, s.slot, w.ordinal),
                            (d.trade_date, s.slot, w.group_id), (d.trade_date, s.slot))
), minute_and_rolling AS (
    SELECT *,
           CASE WHEN slot BETWEEN 3 AND 120 OR slot BETWEEN 123 AND 237 THEN
               CASE WHEN count(amount) OVER recent = 3 AND isfinite(sum(amount) OVER recent)
                    THEN sum(amount) OVER recent END
           END AS rolling_amount
    FROM minute_sums
    WINDOW recent AS (PARTITION BY trade_date, object_id, slot > 120
                      ORDER BY slot ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
), reference AS MATERIALIZED (
    SELECT h.trade_date, a.slot, a.object_id,
           CASE WHEN count(a.amount) = 20 THEN median(a.amount) END AS baseline,
           CASE WHEN count(a.amount) = 20 THEN quantile_cont(a.amount, 0.90) END AS minute_p90,
           CASE WHEN count(a.rolling_amount) = 20 THEN median(a.rolling_amount) END AS rolling_baseline
    FROM history h JOIN minute_and_rolling a ON a.trade_date = h.history_date
    GROUP BY h.trade_date, a.slot, a.object_id
), limits AS (
    SELECT h.trade_date, a.object_id,
           CASE WHEN count(a.amount - r.baseline) = 20 * 237 THEN CASE
                WHEN a.object_id <= $5 THEN quantile_cont(a.amount - r.baseline, 0.98)
                WHEN a.object_id <= $6 THEN quantile_cont(a.amount - r.baseline, 0.90)
                ELSE quantile_cont(a.amount - r.baseline, 0.95) END END AS minute_limit,
           CASE WHEN count(a.rolling_amount - r.rolling_baseline) = 20 * 233
                THEN quantile_cont(a.rolling_amount - r.rolling_baseline, 0.98) END AS rolling_limit
    FROM history h JOIN minute_and_rolling a ON a.trade_date = h.history_date
    JOIN reference r ON r.trade_date = h.trade_date AND r.slot = a.slot AND r.object_id = a.object_id
    WHERE a.slot BETWEEN 1 AND 237
    GROUP BY h.trade_date, a.object_id
), current_amounts AS (
    SELECT a.*, a.amount - r.baseline AS excess,
           a.amount / nullif(r.baseline, 0) AS multiple,
           a.rolling_amount - r.rolling_baseline AS rolling_excess,
           a.rolling_amount / nullif(r.rolling_baseline, 0) AS rolling_multiple,
           sum((a.amount > r.minute_p90)::INTEGER) OVER recent AS above_p90
    FROM minute_and_rolling a JOIN display_days d USING (trade_date)
    LEFT JOIN reference r USING (trade_date, slot, object_id)
    WINDOW recent AS (PARTITION BY a.trade_date, a.object_id, a.slot > 120
                      ORDER BY a.slot ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
), signals AS (
    SELECT a.*,
           CASE WHEN NOT isfinite(a.multiple) THEN NULL ELSE a.multiple END AS plotted_multiple,
           CASE WHEN a.object_id <= $5 THEN a.multiple >= 4 AND a.excess >= l.minute_limit
                WHEN a.object_id <= $6 THEN a.multiple >= 2 AND a.excess >= l.minute_limit
                ELSE a.multiple >= 3 AND a.excess >= l.minute_limit END AS minute_hit,
           CASE WHEN a.slot IN (1, 2, 121, 122) THEN false
                WHEN a.rolling_amount IS NOT NULL THEN a.rolling_multiple >= 2
                     AND a.rolling_excess >= l.rolling_limit AND a.above_p90 >= 2
           END AS rolling_hit
    FROM current_amounts a LEFT JOIN limits l USING (trade_date, object_id)
), point_inputs AS (
    SELECT s.*, s.minute_hit OR s.rolling_hit AS single_hit, w.ts_code
    FROM signals s LEFT JOIN watch w ON w.ordinal = s.object_id
), point_summary AS (
    SELECT trade_date, slot,
           max(amount) FILTER (WHERE object_id = $6 + 1) AS amount,
           max(plotted_multiple) FILTER (WHERE object_id = $6 + 1) AS multiple,
           bool_or(minute_hit) FILTER (WHERE object_id = $6 + 1) AS total_hit,
           count(*) FILTER (WHERE object_id BETWEEN $5 + 1 AND $6 AND minute_hit) AS group_hits,
           count(*) FILTER (WHERE object_id BETWEEN $5 + 1 AND $6 AND minute_hit IS NULL) AS group_unknown,
           count(*) FILTER (WHERE object_id <= $5 AND single_hit IS FALSE) AS singles_false,
           list(struct_pack(tsCode := ts_code, amountYuan := amount,
                            rollingOnly := rolling_hit IS TRUE AND minute_hit IS NOT TRUE)
                ORDER BY excess DESC NULLS LAST, object_id) FILTER (WHERE object_id <= $5 AND single_hit)
                AS single_details,
           list(struct_pack(tsCode := ts_code, amountYuan := amount, rollingOnly := false)
                ORDER BY excess DESC, object_id) FILTER (WHERE object_id <= $5 AND excess > 0)
                AS contribution_details
    FROM point_inputs GROUP BY trade_date, slot
), classified AS (
    SELECT *, total_hit AND CASE WHEN group_hits >= 2 THEN true
                                 WHEN group_hits + group_unknown < 2 THEN false END AS basket_hit
    FROM point_summary
), points AS (
    SELECT trade_date, slot, amount, multiple,
           CASE WHEN slot NOT BETWEEN 1 AND 237 THEN 'notEvaluated'
                WHEN single_details IS NOT NULL THEN 'single'
                WHEN singles_false = $5 AND basket_hit IS TRUE THEN 'contribution'
                WHEN singles_false = $5 AND basket_hit IS FALSE THEN 'none'
                ELSE 'notEvaluated' END AS detail_kind,
           single_details, contribution_details
    FROM classified
)
SELECT trade_date, slot, amount, multiple, detail_kind,
       CASE detail_kind WHEN 'single' THEN single_details
                        WHEN 'contribution' THEN contribution_details END AS details
FROM points CROSS JOIN partition_check WHERE partition_check.valid
ORDER BY trade_date, slot
"""
