"""Generate and atomically publish effective shareholder lists for one quarter."""

import os
from datetime import date
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Annotated

import dagster as dg
from pydantic import BaseModel, ConfigDict, Field, model_validator

from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.stock_period_raw import (
    atomic_json,
    durable_directory,
    file_digest,
    read_json,
    safe_path,
    sync_directory,
)
from orchestrator.defs.io.top10_floatholders import validate_holder_file
from orchestrator.defs.io.top10_floatholders_silver_sql import (
    SILVER_FIELDS,
    candidate_holders_sql,
    holder_exceptions_sql,
    prepare_holder_rows,
    select_holder_rows,
)
from orchestrator.defs.paths import (
    raw_top10_floatholders_path,
    silver_stock_top10_floatholders_path,
    silver_stock_top10_floatholders_workdir,
)
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA,
)
from orchestrator.defs.run_contracts.top10_floatholders import normalize_report_period

_REVIEW_DIRECTORY = (
    Path(__file__).resolve().parents[2]
    / "seeds"
    / "basic"
    / "top10_floatholders_reviews"
)
_Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_RequiredText = Annotated[str, Field(min_length=1)]


class HolderReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts_code: _RequiredText
    raw_group_sha: _Digest
    old_group_sha: _Digest | None
    selected_raw_rows: list[_Digest] = Field(min_length=1)
    holder_name_suffixes: dict[_Digest, Annotated[int, Field(gt=0, strict=True)]] = Field(
        default_factory=dict
    )
    disclosure_date: date
    disclosure_url: Annotated[str, Field(pattern=r"^https?://")]
    disclosure_scope: _RequiredText
    reviewer: _RequiredText
    reason: _RequiredText

    @model_validator(mode="after")
    def validate_numbered_rows(self):
        if not self.holder_name_suffixes.keys() <= set(self.selected_raw_rows):
            raise ValueError("股东编号必须对应已选 Raw 行")
        return self


def _load_reviews(connection, period):
    file = safe_path(_REVIEW_DIRECTORY / f"{period}.json")
    content = file.read_bytes() if file.exists() else None
    reviews = []
    if content is not None:
        document = _ReviewDocument.model_validate_json(content)
        if document.report_period.isoformat() != period:
            raise ValueError("人工核验清单的报告期不匹配")
        reviews = document.reviews
    connection.execute("""
        CREATE TEMP TABLE holder_reviews (
            ts_code VARCHAR PRIMARY KEY, raw_group_sha VARCHAR, old_group_sha VARCHAR,
            selected_rows BIGINT
        )
    """)
    connection.execute("""
        CREATE TEMP TABLE holder_review_rows (
            ts_code VARCHAR, raw_row_sha VARCHAR, holder_suffix VARCHAR,
            PRIMARY KEY (ts_code, raw_row_sha)
        )
    """)
    for review in reviews:
        suffixes = {row_sha: str(number) for row_sha, number in review.holder_name_suffixes.items()}
        connection.execute(
            "INSERT INTO holder_reviews VALUES (?, ?, ?, ?)",
            [
                review.ts_code,
                review.raw_group_sha,
                review.old_group_sha,
                len(review.selected_raw_rows),
            ],
        )
        connection.execute(
            "INSERT INTO holder_review_rows SELECT ?, unnest(?::VARCHAR[]), unnest(?::VARCHAR[])",
            [
                review.ts_code,
                review.selected_raw_rows,
                [suffixes.get(row_sha) for row_sha in review.selected_raw_rows],
            ],
        )
    return None if content is None else sha256(content).hexdigest()


class _ReviewDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_period: date
    reviews: list[HolderReview]


def validate_silver_holder_file(connection, path, period):
    parquet = read_parquet(path)
    columns = connection.execute(f"DESCRIBE SELECT * FROM {parquet}").fetchall()
    expected = tuple(
        (column.name, column.type) for column in SILVER_STOCK_TOP10_FLOATHOLDERS_SCHEMA
    )
    if tuple((column[0], column[1]) for column in columns) != expected:
        raise ValueError(f"前十大流通股东 Silver 字段合同不符：{period}")
    rows, invalid, unique = connection.execute(
        f"""
        SELECT count(*),
               count(*) FILTER (WHERE end_date IS DISTINCT FROM ?::DATE
                  OR ts_code IS NULL OR ts_code = ''
                  OR holder_name IS NULL OR holder_name_key IS NULL OR trim(holder_name_key) = ''
                  OR holder_name_key IS DISTINCT FROM replace(holder_name, '－', '-')
                  OR hold_amount IS NULL),
               count(DISTINCT (ts_code, end_date, holder_name_key))
        FROM {parquet}
        """,
        [period],
    ).fetchone()
    if not rows or invalid or rows != unique:
        raise ValueError(f"前十大流通股东 Silver 报告期、必填字段或主键不符：{period}")
    return rows


def verify_holder_publication(connection, target, period, proof):
    if proof["period"] != period or proof["target"] != str(target):
        raise ValueError("前十大流通股东 Silver 发布记录范围不符")
    rows = validate_silver_holder_file(connection, target, period)
    if rows != proof["row_count"] or file_digest(target) != proof["sha256"]:
        raise ValueError("前十大流通股东 Silver 文件与发布记录不一致")
    return rows


def _check_cancel(context):
    run = context.instance.get_run_by_id(context.run.run_id)
    if run is not None and run.status in {
        dg.DagsterRunStatus.CANCELING,
        dg.DagsterRunStatus.CANCELED,
    }:
        raise InterruptedError("前十大流通股东 Silver 作业已取消")


def _original_paths(context, root, period, original_run_id, codes):
    original = context.instance.get_run_by_id(original_run_id)
    if (
        original is None
        or original.job_name != context.job_name
        or original.status
        not in {dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED}
    ):
        raise ValueError("发布恢复只接受同一作业失败或取消的运行")
    original_work = silver_stock_top10_floatholders_workdir(root, original_run_id)
    original_scope = read_json(original_work / "range.json")
    if original_scope["report_period"] != period or (
        codes and codes != original_scope["ts_codes"]
    ):
        raise ValueError("发布恢复的报告期或股票范围与原运行不一致")
    return original_work, original_scope


def _recover_publication(
    connection, target, period, target_sha, work, original, original_scope
):
    name = f"{period}.json"
    record = original / "publication" / name
    proof = read_json(record) if record.is_file() else None
    if proof is not None and (
        proof["target"] != str(target) or proof["period"] != period
    ):
        raise ValueError("原 Silver 发布记录范围不符")
    if proof is not None and target_sha == proof["sha256"]:
        verify_holder_publication(connection, target, period, proof)
        recovered = {**proof, "published": True}
        result = {
            **read_json(original / "result.json"),
            "published": recovered,
            "recovered_from_run_id": original.name,
        }
        atomic_json(work / "range.json", original_scope)
        atomic_json(work / "publication" / name, recovered)
        atomic_json(work / "result.json", result)
        return result
    if target_sha != original_scope["previous_sha256"]:
        raise ValueError("正式 Silver 已是第三个版本，请核对后重新提交")
    return None


def _summarize_groups(connection):
    cursor = connection.execute("""
        SELECT ts_code, coalesce(raw_rows, 0) AS raw_rows,
               coalesce(duplicate_rows, 0) AS duplicate_rows,
               selected_rows, raw_group_sha, old_group_sha, source_announcement_dates,
               CASE WHEN error IS NULL THEN canonical_rows - formatted_duplicates - selected_rows
                    ELSE 0 END AS discarded_disclosure_rows,
               CASE WHEN error IS NULL THEN selected_rows ELSE 0 END AS accepted_source_rows,
               CASE WHEN error IS NOT NULL THEN coalesce(canonical_rows, 0) - formatted_duplicates
                    ELSE 0 END AS unresolved_source_rows,
               error, warning, publish, old_group_sha IS NOT NULL AS had_published
        FROM holder_results ORDER BY ts_code
    """)
    fields = [column[0] for column in cursor.description]
    return [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]


def _write_candidate(connection, work, period):
    candidate = work / "candidate.parquet"
    query = candidate_holders_sql()
    connection.execute(
        copy_query_to_parquet(
            f"SELECT * FROM ({query}) ORDER BY ts_code, end_date, holder_name_key",
            candidate,
        )
    )
    rows = validate_silver_holder_file(connection, candidate, period)
    fields = ", ".join(SILVER_FIELDS)
    diff = connection.execute(f"""
        WITH approved AS (SELECT ts_code FROM holder_results WHERE publish),
        expected AS (
            SELECT {fields} FROM previous_holders
            WHERE ts_code NOT IN (SELECT ts_code FROM approved)
            UNION ALL
            SELECT {fields} FROM selected_holders
            WHERE ts_code IN (SELECT ts_code FROM approved)
        ), actual AS (
            SELECT {fields} FROM {read_parquet(candidate)}
        )
        SELECT 1 FROM (
            (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
            UNION ALL
            (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
        ) difference LIMIT 1
    """).fetchone()
    if diff:
        raise ValueError("前十大流通股东 Silver 候选与获准写入的名单不一致")
    return candidate, rows


def _publish(connection, target, previous_sha, period, work, candidate, rows):
    parent = durable_directory(target.parent)
    if candidate.stat().st_dev != parent.stat().st_dev:
        raise ValueError("前十大流通股东 Silver 候选和目标不在同一文件系统")
    receipt = work / "publication" / f"{period}.json"
    proof = {
        "period": period,
        "target": str(target),
        "previous_sha256": previous_sha,
        "sha256": file_digest(candidate),
        "row_count": rows,
    }
    atomic_json(receipt, proof)
    with candidate.open("rb") as file:
        os.fsync(file.fileno())
    os.replace(candidate, target)
    sync_directory(parent)
    verify_holder_publication(connection, target, period, proof)
    proof["published"] = True
    atomic_json(receipt, proof)
    return proof


def execute_silver_holders(context, config, root):
    start = monotonic()
    period = normalize_report_period(config.report_period)
    work = durable_directory(
        silver_stock_top10_floatholders_workdir(root, context.run.run_id)
    )
    target = safe_path(silver_stock_top10_floatholders_path(root, period))
    raw = safe_path(raw_top10_floatholders_path(root, period))
    codes = sorted(set(config.ts_codes))
    previous_sha = file_digest(target) if target.is_file() else None
    config_settings = DuckDBConnectionSettings(temp_directory=work / "duckdb")
    with connect_configured_duckdb(config_settings) as connection:
        _check_cancel(context)
        if config.original_run_id:
            original, scope = _original_paths(
                context, root, period, config.original_run_id, codes
            )
            recovered = _recover_publication(
                connection,
                target,
                period,
                previous_sha,
                work,
                original,
                scope,
            )
            if recovered:
                recovered["elapsed_seconds"] = monotonic() - start
                atomic_json(work / "result.json", recovered)
                return recovered
            codes = scope["ts_codes"]

        context.log.info(f"{period} 读取前十大流通股东 Raw 和已发布名单")
        raw_rows = validate_holder_file(connection, raw, period)
        if previous_sha is not None:
            validate_silver_holder_file(connection, target, period)
        scope = {
            "report_period": period,
            "ts_codes": codes,
            "raw_sha256": file_digest(raw),
            "previous_sha256": previous_sha,
            "review_version": _load_reviews(connection, period),
        }
        atomic_json(work / "range.json", scope)
        _check_cancel(context)

        prepare_elapsed = monotonic() - start
        generate_started = monotonic()
        context.log.info(f"{period} 生成候选名单并对账")
        prepare_holder_rows(
            connection,
            read_parquet(raw),
            read_parquet(target) if previous_sha else None,
            codes,
        )
        select_holder_rows(connection)
        groups = _summarize_groups(connection)
        errors = [group for group in groups if group["error"] is not None]
        warnings = [group for group in groups if group["warning"] is not None]
        publish_count = sum(group["publish"] for group in groups)
        evidence = work / "exceptions.parquet"
        if errors:
            connection.execute(copy_query_to_parquet(holder_exceptions_sql(), evidence))
            context.log.error(
                f"{period} 有 {len(errors)} 只股票待人工处理，见 {work / 'result.json'}"
            )
        if warnings:
            context.log.warning(
                f"{period} 有 {len(warnings)} 只沪深股票的有效名单少于十条，"
                f"按实际条数处理，见 {work / 'result.json'}"
            )
        result = {
            "report_period": period,
            "source_file_rows": raw_rows,
            "selected_stocks": len(groups),
            "publishable_stocks": publish_count,
            "preserved_stocks": sum(
                group["had_published"] and not group["publish"] for group in groups
            ),
            "error_stocks": len(errors),
            "warning_stocks": len(warnings),
            "exceptions_path": str(evidence) if errors else None,
            "groups": groups,
            "published": None,
            "stage_seconds": {
                "read_inputs": prepare_elapsed,
                "generate_and_record_exceptions": monotonic() - generate_started,
            },
        }
        atomic_json(work / "result.json", result)
        if publish_count:
            _check_cancel(context)
            context.log.info(f"{period} 校验候选，{publish_count} 只股票将发布")
            candidate_started = monotonic()
            candidate, rows = _write_candidate(connection, work, period)
            result["stage_seconds"]["write_and_validate_candidate"] = (
                monotonic() - candidate_started
            )
            atomic_json(work / "result.json", result)
            _check_cancel(context)
            publication_started = monotonic()
            result["published"] = _publish(
                connection, target, previous_sha, period, work, candidate, rows
            )
            result["stage_seconds"]["replace_and_read_back"] = (
                monotonic() - publication_started
            )
            context.log.info(f"{period} 正式文件已读回核对，{rows} 行")

        result["elapsed_seconds"] = monotonic() - start
        atomic_json(work / "result.json", result)
        return result
