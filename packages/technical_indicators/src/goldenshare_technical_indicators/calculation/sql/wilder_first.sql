CREATE TEMP TABLE {{state}} AS
SELECT 0::BIGINT AS last_seq, 0::BIGINT AS seed_count, 0.0::DOUBLE AS seed_total,
       NULL::DOUBLE AS smooth_value;
