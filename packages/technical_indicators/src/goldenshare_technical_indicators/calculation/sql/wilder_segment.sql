CREATE TEMP TABLE {{work}} AS
WITH input AS (
    SELECT b.seq, b.{{column}} AS input_value, s.*, p.n, p.alpha, p.beta
    FROM {{input}} b CROSS JOIN {{state}} s CROSS JOIN {{parameters}} p
    WHERE b.seq > s.last_seq AND b.seq <= ?
), observed AS (
    SELECT *, seed_count + count(input_value) OVER w AS observations,
           seed_total + coalesce(fsum(input_value) OVER w, 0.0) AS total
    FROM input
    WINDOW w AS (ORDER BY seq ROWS UNBOUNDED PRECEDING)
), seeded AS (
    SELECT *, coalesce(smooth_value, max(CASE WHEN observations = n THEN total / n END) OVER ()) AS initial,
           CASE WHEN smooth_value IS NOT NULL THEN last_seq
                ELSE min(CASE WHEN observations = n THEN seq END) OVER () END AS start_seq
    FROM observed
), weighted AS (
    SELECT *, seq - start_seq AS distance,
           fsum(CASE WHEN seq > start_seq THEN input_value * power(beta, start_seq - seq) END)
               OVER (ORDER BY seq ROWS UNBOUNDED PRECEDING) AS weighted_sum
    FROM seeded
)
SELECT seq, least(observations, n)::BIGINT AS seed_count,
       CASE WHEN initial IS NULL THEN total ELSE 0.0 END AS seed_total,
       CASE WHEN seq >= start_seq THEN
            power(beta, distance) * (initial + alpha * coalesce(weighted_sum, 0.0))
       END::DOUBLE AS value
FROM weighted;
