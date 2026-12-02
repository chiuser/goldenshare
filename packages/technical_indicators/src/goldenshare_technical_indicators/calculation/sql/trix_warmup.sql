-- Find the first update count whose three-layer EMA seed error fits the budget.
CREATE TEMP TABLE {{warmup}} AS
WITH RECURSIVE parameters AS ({{smoothing}}), limits AS (
    SELECT CAST(? AS BIGINT) AS capacity, ln(CAST(? AS DOUBLE)) - ln(CAST(? AS DOUBLE)) AS target,
           alpha, ln(beta) AS log_beta
    FROM parameters
), search(lo, hi) AS (
    -- capacity + 1 is a sentinel when every available update count fails.
    SELECT 0::BIGINT, capacity + 1 FROM limits
    UNION ALL
    SELECT CASE WHEN passed THEN lo ELSE mid + 1 END, CASE WHEN passed THEN mid ELSE hi END
    FROM search CROSS JOIN limits
    CROSS JOIN LATERAL (SELECT lo + (hi-lo) // 2 AS mid) candidate
    CROSS JOIN LATERAL (
        SELECT mid * log_beta + ln(1.0 + alpha * mid + (alpha * mid) * (alpha * (mid + 1)) / 2.0)
               <= target AS passed
    ) evaluated
    WHERE lo < hi
)
SELECT CASE WHEN lo <= capacity THEN lo END::BIGINT AS warmup_rows,
       (lo > capacity)::BOOLEAN AS requires_source_origin
FROM search CROSS JOIN limits WHERE lo = hi;
