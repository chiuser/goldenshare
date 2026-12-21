"""File identity for promotion and the separate checks of a published ranking."""

from datetime import datetime

from orchestrator.defs.asset_guards.stock_limit_streak import checked_id, target
from orchestrator.defs.checks.daily_audit_coverage import (
    BOARD_CLASSIFICATION_FILE_VERSION,
    stat_version,
)
from orchestrator.defs.daily_data_audit.evidence import (
    load_partition_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import SHANGHAI
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.partitions import (
    cn_a_dc_daily_trade_days,
    cn_a_dc_index_trade_days,
    cn_a_dc_member_trade_days,
    cn_a_stock_trade_days,
)
from orchestrator.defs.run_contracts import dc_board_strength as contract
from orchestrator.defs.run_contracts.asset_column_schemas import (
    GOLD_DC_BOARD_STRENGTH_SCHEMA,
)

# The producer computes this on the eligible directory, before joining any members.
KEY_DIGEST = "sha256(coalesce(string_agg(ts_code, ',' ORDER BY ts_code), ''))"

_GROUP_CHECK = """
    SELECT board_type, count(*) AS boards, countif(sealed_count > 0) AS ranked,
           count(DISTINCT sealed_rank) AS distinct_sealed,
           count(DISTINCT excess_rank) AS distinct_excess,
           min(sealed_rank) AS first_sealed, max(sealed_rank) AS last_sealed,
           min(excess_rank) AS first_excess, max(excess_rank) AS last_excess,
           countif((
                board_type IN ('概念','二级行业') AND trim(name)<>''
                AND market_traded_count=$n AND market_sealed_count=$f
                AND market_sealed_count BETWEEN 0 AND market_traded_count
                AND traded_count BETWEEN 0 AND market_traded_count
                AND sealed_count BETWEEN 0 AND least(traded_count, market_sealed_count)
                AND suspended_count>=0 AND unmatched_count>=0
                AND member_count=traded_count+suspended_count+unmatched_count
                AND unknown_count>=0 AND conflict_count>=0
                AND sealed_count+unknown_count+conflict_count<=traded_count
                AND quote_missing IS NOT NULL AND (NOT quote_missing OR pct_change IS NULL)
                AND excess_numerator IS NOT NULL AND isfinite(excess_sealed_count)
                AND (sealed_count>0)=(sealed_rank IS NOT NULL)
                AND (sealed_count>0)=(excess_rank IS NOT NULL)
           ) IS NOT TRUE) AS invalid
    FROM actual GROUP BY board_type
"""


def _inspect(db, path, day, expected, *, published, compare_directory=False):
    source = read_parquet(path)
    columns = db.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
    if [(c[0], c[1]) for c in columns] != [
        (c.name, c.type) for c in GOLD_DC_BOARD_STRENGTH_SCHEMA
    ]:
        raise ValueError(f"{day} 最强板块统计物理列或类型不符")
    params = {"day": day}
    group_query = ""
    if compare_directory:
        group_query = """, (SELECT count(*) FROM actual a
            FULL JOIN (SELECT ts_code FROM strength_directory WHERE board_type IS NOT NULL) d
            ON d.ts_code=a.ts_code WHERE d.ts_code IS NULL OR a.ts_code IS NULL)"""
    if published:
        params.update(
            n=expected["market_traded_count"], f=expected["market_sealed_count"]
        )
        group_query = f", (SELECT list(g) FROM ({_GROUP_CHECK}) g)"
    result = db.execute(
        f"""WITH actual AS MATERIALIZED (SELECT * FROM {source})
        SELECT count(*), count(DISTINCT ts_code), {KEY_DIGEST},
               countif(trade_date IS DISTINCT FROM $day::DATE)
               {group_query}
        FROM actual""",
        params,
    ).fetchone()
    rows = expected["output_rows"]
    if result[:4] != (rows, rows, expected["directory_sha256"], 0) or (
        compare_directory and result[4]
    ):
        raise ValueError(
            f"{day} 最强板块统计日期、主键集合或行数不符，预期 {rows} 行，"
            f"实际 {result[0]} 行、{result[1]} 个代码，检查文件 {path}"
        )
    if published:
        return result[4] or []


def validate_transfer(db, path, day, expected, *, compare_directory=False):
    """Only schema, partition, business keys and transfer coverage gate the rename."""
    _inspect(
        db, path, day, expected, published=False, compare_directory=compare_directory
    )


def check_result(db, path, day, expected):
    """One output scan, without repeating the stock join or ranking calculation."""
    groups = _inspect(db, path, day, expected, published=True)
    for group in groups:
        label = group["board_type"]
        ranked = group["ranked"]
        if group["invalid"]:
            raise ValueError(f"{day} 最强板块统计 {label} 计数或字段不符")
        for kind in ("sealed", "excess"):
            if group[f"distinct_{kind}"] != ranked or (
                ranked
                and (group[f"first_{kind}"] != 1 or group[f"last_{kind}"] != ranked)
            ):
                raise ValueError(f"{day} {label} {kind} 名次不连续或重复")
    observed = {g["board_type"]: [g["boards"], g["ranked"]] for g in groups}
    if observed != expected["groups"]:
        raise ValueError(f"{day} 板块分类或入榜数量不符")


BOARD_PARTITIONS = (
    cn_a_dc_index_trade_days,
    cn_a_dc_member_trade_days,
    cn_a_dc_daily_trade_days,
)


def require_partitions(instance, day, *, stock=True):
    partitions = (
        (*BOARD_PARTITIONS, cn_a_stock_trade_days) if stock else BOARD_PARTITIONS
    )
    for definition in partitions:
        if day not in instance.event_log_storage.get_existing_dynamic_partitions(
            definition.name, [day]
        ):
            raise ValueError(f"{day} 等待分区登记 {definition.name}")


def read_batch(instance, items, at):
    return load_partition_evidence(
        instance, items, items[0].expected_date, at, require_unambiguous_checks=True
    )


def input_evidence(instance, day, at, *, include_output=False):
    """Only the four same-day publications are inputs. Never walk the ladder backward."""
    items = tuple(target(key, day) for key in contract.INPUTS)
    requested = items + (target(contract.ASSET, day),) if include_output else items
    batch = read_batch(instance, requested, at)
    publications = {}
    for item in items:
        publications[item.asset_key] = checked_id(item, batch[item.asset_key, day])
    return publications, batch


def production_inputs(instance, day, files, *, include_output=False):
    publications, batch = input_evidence(
        instance, day, datetime.now(SHANGHAI), include_output=include_output
    )
    versions = {key: stat_version(path) for key, path in files.items()}
    checks = {}
    for key, path in files.items():
        bundle = batch[key, day]
        published = metadata(bundle.materialization.asset_materialization)
        (check,) = bundle.checks.values()
        checks[key] = check.id
        proof = metadata(check.evaluation)
        if (
            published.get("dagster/uri") != str(path)
            or published.get("dagster/row_count") is None
            or published["dagster/row_count"] != proof.get("checked_row_count")
        ):
            raise ValueError(f"{day} {key} 物化路径或检查行数不符，请核对 {path}")
        for version in (
            published.get("audit_file_version"),
            published.get("board_classification_input", {}).get("target_version"),
            proof.get("audit_file_version"),
        ):
            if version is not None and version != versions[key]:
                raise ValueError(
                    f"{day} {key} 文件版本已变化，请核对物化 {publications[key]}"
                )
        # The quote check stores the directory version, not the quote file version.
        index_version = proof.get(BOARD_CLASSIFICATION_FILE_VERSION)
        if index_version is not None and index_version != versions["silver_dc_index"]:
            raise ValueError(f"{day} {key} 检查对应的板块列表已变化，请复核同日列表")
    return {"publications": publications, "checks": checks, "versions": versions}, (
        batch[contract.ASSET, day].materialization if include_output else None
    )
