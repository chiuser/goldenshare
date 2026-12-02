CREATE TEMP TABLE {{state}} AS
SELECT seq AS last_seq, CASE WHEN ? THEN {{column}} ELSE 0.0 END::DOUBLE AS origin_price,
       CASE WHEN ? THEN 0.0 ELSE {{column}} END::DOUBLE AS offset_value
FROM {{input}}
WHERE seq = ?;
