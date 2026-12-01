"""Relational transforms for one quarterly Raw and Silver file."""

from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
)
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
)

RAW_FIELDS = TOP10_FLOAT_HOLDERS_CONTRACT.field_names
SILVER_FIELDS = tuple(column.name for column in SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA)
RAW_VALUES = (
    "hold_amount",
    "hold_ratio",
    "hold_float_ratio",
    "hold_change",
    "holder_type",
)
BUSINESS_FIELDS = ("holder_name_key", *RAW_VALUES)
COMPARISON_FIELDS = ("comparison_name", *RAW_VALUES)
_WIDE_ASCII = "".join(chr(codepoint) for codepoint in range(0xFF01, 0xFF5F))
_ASCII = "".join(chr(codepoint) for codepoint in range(0x21, 0x7F))
_DASHES = "‐‑–—﹣−"


def _columns(columns, prefix=""):
    return ", ".join(f"{prefix}{name}" for name in columns)


def _row_digest(columns):
    values = ", ".join(f"{name}::VARCHAR" for name in columns)
    return f"sha256(to_json(list_value({values})))"


def _group_digest(row_id):
    return f"sha256(to_json(list({row_id} ORDER BY {row_id})))"


def _comparison_name(column):
    source = _WIDE_ASCII + _DASHES
    target = (_ASCII + "-" * len(_DASHES)).replace("'", "''")
    return rf"""regexp_replace(regexp_replace(
        translate({column}, '{source}', '{target}'), '[\s\p{{Z}}]+', '', 'g'
    ), '-+', '-', 'g')"""


def _number(column, scale):
    if scale == 0:
        return f"""CASE WHEN regexp_full_match({column}, '[+-]?[0-9]+([.]0+)?')
                     THEN try_cast(split_part({column}, '.', 1) AS BIGINT) END"""
    return f"""CASE WHEN regexp_full_match({column}, '[+-]?[0-9]+([.][0-9]+)?')
                 AND length(rtrim(split_part({column}, '.', 2), '0')) <= {scale}
                 THEN try_cast({column} AS DECIMAL(10,{scale})) END"""


def prepare_holder_rows(connection, raw, previous, codes):
    old_projection = ", ".join(
        f"NULL::{column.type} AS {column.name}"
        for column in SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA
    )
    old = (
        f"SELECT {_columns(SILVER_FIELDS)} FROM {previous}"
        if previous
        else (f"SELECT {old_projection} WHERE false")
    )
    connection.execute(f"CREATE TEMP TABLE previous_holders AS {old}")
    restricted = "WHERE raw.ts_code IN (SELECT unnest(?::VARCHAR[]))" if codes else ""
    connection.execute(
        f"""
        CREATE TEMP TABLE scoped_raw AS
        SELECT {_columns(RAW_FIELDS, "raw.")},
               replace(raw.holder_name, '－', '-') AS holder_name_key
        FROM {raw} raw {restricted}
    """,
        [codes] if codes else [],
    )
    scope = (
        "SELECT DISTINCT unnest(?::VARCHAR[]) AS ts_code"
        if codes
        else "SELECT ts_code FROM scoped_raw UNION SELECT ts_code FROM previous_holders"
    )
    connection.execute(
        f"CREATE TEMP TABLE holder_scope AS {scope}", [codes] if codes else []
    )
    connection.execute(f"""
        CREATE TEMP TABLE raw_holder_rows AS
        WITH deduplicated AS (
            SELECT ts_code, end_date, ann_date, holder_name_key,
                   coalesce(min(holder_name) FILTER (WHERE holder_name = holder_name_key),
                            min(holder_name)) AS holder_name,
                   {_columns(RAW_VALUES)}
            FROM scoped_raw GROUP BY ALL
        ), normalized AS (
            SELECT *, {_comparison_name("holder_name_key")} AS comparison_name
            FROM deduplicated
        )
        SELECT *,
               {_row_digest(("ts_code", "ann_date", "end_date", *BUSINESS_FIELDS))}
                   AS raw_row_sha,
               {_row_digest(COMPARISON_FIELDS)} AS disclosure_row_sha
        FROM normalized
    """)
    connection.execute(f"""
        CREATE TEMP TABLE holder_source_groups AS
        WITH disclosure_rows AS (
            SELECT DISTINCT ts_code, ann_date, disclosure_row_sha FROM raw_holder_rows
        ), disclosures AS (
            SELECT ts_code, ann_date, {_group_digest("disclosure_row_sha")} AS fingerprint
            FROM disclosure_rows GROUP BY ts_code, ann_date
        ), versions AS (
            SELECT ts_code, min(ann_date) AS first_ann_date,
                   max(ann_date) AS last_ann_date,
                   count(*) FILTER (
                       WHERE regexp_full_match(ann_date, '[0-9]{{8}}')
                         AND try_strptime(ann_date, '%Y%m%d') IS NOT NULL
                   ) = count(*) AS dates_orderable,
                   list(ann_date ORDER BY ann_date NULLS LAST) AS source_announcement_dates,
                   count(DISTINCT fingerprint) AS distinct_disclosures
            FROM disclosures GROUP BY ts_code
        ), canonical AS (
            SELECT ts_code, count(*) AS canonical_rows,
                   {_group_digest("raw_row_sha")} AS raw_group_sha
            FROM raw_holder_rows GROUP BY ts_code
        ), raw_counts AS (
            SELECT ts_code, count(*) AS raw_rows FROM scoped_raw GROUP BY ts_code
        )
        SELECT * FROM holder_scope LEFT JOIN canonical USING (ts_code)
        LEFT JOIN versions USING (ts_code) LEFT JOIN raw_counts USING (ts_code)
    """)


def select_holder_rows(connection):
    connection.execute(f"""
        CREATE TEMP TABLE selected_holders AS
        WITH picked AS (
            SELECT raw.*, coalesce(review.raw_group_sha = groups.raw_group_sha, false)
                       AS reviewed,
                   CASE WHEN review.raw_group_sha = groups.raw_group_sha
                        THEN approved.holder_suffix END AS holder_suffix
            FROM raw_holder_rows raw JOIN holder_source_groups groups USING (ts_code)
            LEFT JOIN holder_reviews review USING (ts_code)
            LEFT JOIN holder_review_rows approved USING (ts_code, raw_row_sha)
            WHERE CASE WHEN review.raw_group_sha = groups.raw_group_sha
                       THEN approved.raw_row_sha IS NOT NULL
                       WHEN groups.distinct_disclosures > 1 AND groups.dates_orderable
                       THEN raw.ann_date = groups.last_ann_date
                       ELSE raw.ann_date IS NOT DISTINCT FROM groups.first_ann_date END
        ), merged AS (
            SELECT *, CASE WHEN reviewed THEN 0 ELSE count(*) OVER same_position - 1 END
                       AS formatted_duplicates
            FROM picked
            WINDOW same_position AS (
                PARTITION BY ts_code, end_date, ann_date, {_columns(COMPARISON_FIELDS)}
            )
            QUALIFY reviewed OR row_number() OVER (
                same_position ORDER BY (holder_name_key = comparison_name) DESC,
                                       holder_name, raw_row_sha
            ) = 1
        ), typed AS (
            SELECT ts_code, try_strptime(end_date, '%Y%m%d')::DATE AS end_date,
                   CASE WHEN regexp_full_match(ann_date, '[0-9]{{8}}')
                        THEN try_strptime(ann_date, '%Y%m%d')::DATE END AS ann_date,
                   holder_name || coalesce(holder_suffix, '') AS holder_name,
                   holder_name_key || coalesce(holder_suffix, '') AS holder_name_key,
                   comparison_name || coalesce(holder_suffix, '') AS comparison_name,
                   formatted_duplicates,
                   {_number("hold_amount", 0)} AS hold_amount,
                   {_number("hold_ratio", 4)} AS hold_ratio,
                   {_number("hold_float_ratio", 4)} AS hold_float_ratio,
                   {_number("hold_change", 0)} AS hold_change, holder_type,
                   raw_row_sha,
                   merged.ann_date IS NOT NULL AS has_ann_date,
                   merged.hold_ratio IS NOT NULL AS has_hold_ratio,
                   merged.hold_float_ratio IS NOT NULL AS has_hold_float_ratio,
                   merged.hold_change IS NOT NULL AS has_hold_change
            FROM merged
        )
        SELECT *, {_row_digest(BUSINESS_FIELDS)} AS business_row_sha,
               {_row_digest(COMPARISON_FIELDS)} AS comparison_row_sha,
               (comparison_name IS NULL OR comparison_name = '' OR hold_amount IS NULL
                OR (has_ann_date AND ann_date IS NULL)
                OR (has_hold_ratio AND hold_ratio IS NULL)
                OR (has_hold_float_ratio AND hold_float_ratio IS NULL)
                OR (has_hold_change AND hold_change IS NULL)) AS invalid_value
        FROM typed
    """)
    connection.execute(f"""
        CREATE TEMP TABLE holder_results AS
        WITH old_rows AS (
            SELECT ts_code, {_row_digest(BUSINESS_FIELDS)} AS row_sha,
                   {_row_digest(COMPARISON_FIELDS)} AS comparison_row_sha
            FROM (
                SELECT *, {_comparison_name("holder_name_key")} AS comparison_name
                FROM previous_holders SEMI JOIN holder_scope USING (ts_code)
            )
        ), old_groups AS (
            SELECT ts_code, {_group_digest("row_sha")} AS old_group_sha,
                   {_group_digest("comparison_row_sha")} AS old_comparison_sha
            FROM old_rows GROUP BY ts_code
        ), selected_groups AS (
            SELECT ts_code, count(*) AS selected_rows,
                   count(DISTINCT comparison_name) AS distinct_accounts,
                   sum(formatted_duplicates)::BIGINT AS formatted_duplicates,
                   count(*) FILTER (WHERE invalid_value) AS invalid_values,
                   {_group_digest("comparison_row_sha")} AS selected_comparison_sha,
                   {_group_digest("business_row_sha")} AS selected_group_sha
            FROM selected_holders GROUP BY ts_code
        ), compared AS (
            SELECT groups.*, selected.selected_group_sha, old.old_group_sha,
                   coalesce(selected.selected_rows, 0) AS selected_rows,
                   coalesce(selected.formatted_duplicates, 0) AS formatted_duplicates,
                   groups.raw_rows - groups.canonical_rows
                       + coalesce(selected.formatted_duplicates, 0) AS duplicate_rows,
                   CASE WHEN review.ts_code IS NULL
                        THEN old.old_comparison_sha IS DISTINCT FROM selected.selected_comparison_sha
                        ELSE old.old_group_sha IS DISTINCT FROM selected.selected_group_sha
                   END AS group_changed,
                   CASE
                     WHEN groups.raw_rows IS NULL THEN 'Raw 缺少当期股票'
                     WHEN review.ts_code IS NOT NULL AND (
                          review.raw_group_sha IS DISTINCT FROM groups.raw_group_sha
                          OR (review.old_group_sha IS DISTINCT FROM old.old_group_sha
                              AND old.old_group_sha IS DISTINCT FROM selected.selected_group_sha)
                     ) THEN '人工核验依据已变化'
                     WHEN review.ts_code IS NOT NULL
                          AND review.selected_rows IS DISTINCT FROM selected.selected_rows
                       THEN '人工核验所选行与 Raw 不符'
                     WHEN review.ts_code IS NULL AND groups.distinct_disclosures > 1
                          AND NOT groups.dates_orderable
                       THEN '公告名单有差异，待核实有效版本'
                     WHEN selected.invalid_values > 0 THEN '所选记录存在缺失或无法无损转换的字段'
                     WHEN selected.distinct_accounts < selected.selected_rows
                       THEN '同一名单存在有冲突的账户记录'
                     WHEN coalesce(selected.selected_rows, 0) = 0 THEN '有效名单为空'
                     WHEN review.ts_code IS NULL AND groups.distinct_disclosures > 1
                          AND selected.selected_rows < 10
                       THEN '不同公告日的较晚名单少于十条，待核实有效版本'
                     WHEN review.ts_code IS NULL AND old.old_group_sha IS NOT NULL
                          AND old.old_comparison_sha IS DISTINCT FROM selected.selected_comparison_sha
                       THEN '已发布名单有变化，待人工确认'
                   END AS error
            FROM holder_source_groups groups
            LEFT JOIN selected_groups selected USING (ts_code)
            LEFT JOIN old_groups old USING (ts_code)
            LEFT JOIN holder_reviews review USING (ts_code)
        )
        SELECT *, CASE WHEN error IS NULL AND selected_rows < 10
                             AND right(ts_code, 3) IN ('.SH', '.SZ')
                        THEN '有效名单少于十条' END AS warning,
                   error IS NULL AND group_changed AS publish
        FROM compared
    """)


def candidate_holders_sql():
    fields = _columns(SILVER_FIELDS)
    return f"""
        SELECT {fields} FROM previous_holders
        ANTI JOIN (SELECT ts_code FROM holder_results WHERE publish) changed USING (ts_code)
        UNION ALL
        SELECT {_columns(SILVER_FIELDS, "selected.")} FROM selected_holders selected
        SEMI JOIN (SELECT ts_code FROM holder_results WHERE publish) changed USING (ts_code)
    """


def holder_exceptions_sql():
    raw = ("ts_code", "end_date", "ann_date", "holder_name", *BUSINESS_FIELDS)
    previous = ", ".join(f"old.{c}::VARCHAR AS {c}" for c in raw)
    differences = ", ".join(
        f"CASE WHEN before.{c} IS DISTINCT FROM proposed.{c} THEN '{c}' END"
        for c in RAW_VALUES
    )
    return f"""
        WITH errors AS (SELECT ts_code FROM holder_results WHERE error IS NOT NULL),
        proposed AS (
            SELECT *, count(*) OVER (PARTITION BY ts_code, comparison_name) AS versions
            FROM selected_holders SEMI JOIN errors USING (ts_code)
            QUALIFY row_number() OVER (
                PARTITION BY ts_code, holder_name_key ORDER BY raw_row_sha
            ) = 1
        ),
        changes AS (
            SELECT coalesce(before.ts_code, proposed.ts_code) AS ts_code,
                   coalesce(before.holder_name_key, proposed.holder_name_key) AS holder_name_key,
                   CASE WHEN proposed.versions > 1 THEN '候选账户有多个版本'
                        WHEN before.ts_code IS NULL THEN '候选新增'
                        WHEN proposed.ts_code IS NULL THEN '候选缺少'
                        WHEN len(list_filter([{differences}], x -> x IS NOT NULL)) > 0
                        THEN '候选字段变化'
                   END AS change,
                   CASE WHEN before.ts_code IS NOT NULL AND proposed.versions = 1
                        THEN list_filter([{differences}], x -> x IS NOT NULL)
                   END AS changed_fields
            FROM (SELECT * FROM previous_holders SEMI JOIN errors USING (ts_code)) before
            FULL OUTER JOIN proposed USING (ts_code, holder_name_key)
        ), evidence AS (
            SELECT {_columns(raw, "source.")}, 'Raw' AS side, raw_row_sha AS row_sha,
                   picked.raw_row_sha IS NOT NULL AS in_candidate
            FROM raw_holder_rows source SEMI JOIN errors USING (ts_code)
            LEFT JOIN selected_holders picked USING (ts_code, raw_row_sha)
            UNION ALL
            SELECT {previous}, 'Silver' AS side, NULL AS row_sha, false AS in_candidate
            FROM previous_holders old SEMI JOIN errors USING (ts_code)
        )
        SELECT evidence.*, results.error, results.raw_group_sha, results.old_group_sha,
               CASE WHEN side = 'Silver' OR in_candidate THEN changes.change END AS change,
               CASE WHEN side = 'Silver' OR in_candidate THEN changes.changed_fields END
                   AS changed_fields
        FROM evidence JOIN holder_results results USING (ts_code)
        LEFT JOIN changes USING (ts_code, holder_name_key)
        ORDER BY ts_code, holder_name_key, side, row_sha NULLS LAST
    """
