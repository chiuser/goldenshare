CREATE TEMP TABLE {{work}} AS
WITH inputs AS (
    SELECT b.seq, b.{{column}} AS absolute_input, b.{{column}} - s.origin_price AS x,
           b.seq - s.last_seq AS j, s.origin_price, s.offset_value AS seed,
           p.n, p.alpha, p.beta
    FROM {{input}} b CROSS JOIN {{state}} s CROSS JOIN {{parameters}} p
    WHERE b.seq > s.last_seq AND b.seq <= ?
), smoothed AS (
    SELECT *, CASE WHEN n = 1 THEN x ELSE
        power(beta, j) * seed + alpha * power(beta, j)
        * fsum(x * power(CASE WHEN n = 1 THEN 1.0 ELSE beta END, -j))
          OVER (ORDER BY j ROWS UNBOUNDED PRECEDING)
        END AS next_offset
    FROM inputs
)
SELECT seq, CASE WHEN n = 1 THEN absolute_input
                 WHEN origin_price = 0 THEN next_offset
                 ELSE origin_price + next_offset END::DOUBLE AS value,
       next_offset::DOUBLE AS offset_value
FROM smoothed;
