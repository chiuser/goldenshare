CREATE TEMP TABLE {{output}} AS
WITH limits AS (
    -- Scaling by 2^72 preserves the original binary significand.
    SELECT ?::BIGINT AS period, 4722366482869645213696::DOUBLE AS scale, {{term_limit}}::HUGEINT AS term_limit
), scaled AS (
    SELECT seq, close * scale AS scaled_close, term_limit
    FROM {{price}} CROSS JOIN limits
), integers AS (
    SELECT seq, scaled_close, term_limit, try_cast(scaled_close AS HUGEINT) AS candidate
    FROM scaled
), terms AS (
    SELECT seq, CASE WHEN candidate BETWEEN -term_limit AND term_limit
                          AND candidate::DOUBLE = scaled_close THEN candidate END AS term
    FROM integers
), windows AS (
    SELECT seq, count(*) OVER z AS observations, count(term) OVER z AS exact_terms, sum(term) OVER z AS total
    FROM terms
    WINDOW z AS (ORDER BY seq ROWS BETWEEN {{window_preceding}} PRECEDING AND CURRENT ROW)
), ready AS (
    SELECT w.*, l.period, l.scale
    FROM windows w CROSS JOIN limits l
    WHERE seq BETWEEN ? AND ?
), ordered AS (
    SELECT p.seq, favg(p.close ORDER BY p.seq DESC) OVER z AS mean
    FROM {{price}} p
    WHERE EXISTS (
        SELECT 1 FROM ready WHERE observations = period AND exact_terms < period
    )
    WINDOW z AS (ORDER BY p.seq ROWS BETWEEN {{window_preceding}} PRECEDING AND CURRENT ROW)
)
SELECT r.seq,
       CASE WHEN r.observations = r.period THEN
           CASE WHEN r.exact_terms = r.period THEN (r.total::DOUBLE / r.scale) / r.period ELSE o.mean END
       END::DOUBLE AS value
FROM ready r LEFT JOIN ordered o USING (seq);
