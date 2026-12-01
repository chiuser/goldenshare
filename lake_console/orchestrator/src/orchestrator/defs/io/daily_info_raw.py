"""Audit and atomically publish one daily_info Raw Parquet file."""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import gettempdir

import pandas as pd

from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_FIELDS,
    RAW_DAILY_INFO_SCHEMA,
    daily_info_categories_cover_day,
    daily_info_source_day,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_daily_info_path,
    raw_daily_info_staging_path,
)
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.source_readiness.daily_info import (
    DailyInfoValidationError,
    daily_info_delivery_complete,
)

_SCHEMA = tuple((column.name, column.type) for column in RAW_DAILY_INFO_SCHEMA)
_PROJECTION = ", ".join(
    f'CAST("{name}" AS {kind}) AS "{name}"' for name, kind in _SCHEMA
)


@dataclass(frozen=True, slots=True)
class DailyInfoFileAudit:
    schema_valid: bool
    coverage_valid: bool
    row_count: int
    exchange_counts: dict[str, int]
    file_sha256: str | None = None


def daily_info_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audit_daily_info_file(connection, path: Path, day: str) -> DailyInfoFileAudit:
    relation = read_parquet(path, hive_partitioning=False)
    schema = tuple(
        row[:2]
        for row in connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    )
    if schema != _SCHEMA:
        return DailyInfoFileAudit(False, False, 0, {})
    groups = connection.execute(
        f"SELECT trade_date, exchange, ts_code, count(*) FROM {relation} GROUP BY ALL"
    ).fetchall()
    key_valid = all(
        all(value is not None and value.strip() for value in key) for *key, _ in groups
    )
    counts = {}
    for _, exchange, _, count in groups:
        if exchange is not None:
            counts[exchange] = counts.get(exchange, 0) + count
    expected_day = daily_info_source_day(day)
    coverage = (
        key_valid
        and all(d == expected_day and n == 1 for d, _, _, n in groups)
        and daily_info_categories_cover_day(
            day, {(ex, code) for _, ex, code, _ in groups}
        )
    )
    return DailyInfoFileAudit(
        key_valid,
        coverage,
        sum(row[3] for row in groups),
        dict(sorted(counts.items())),
        daily_info_sha256(path),
    )


def daily_info_staging_root(root: Path) -> Path:
    if root.resolve() == Path(DEFAULT_LAKE_ROOT):
        stage = Path(DEFAULT_LAKE_STAGING_ROOT)
        if not stage.is_dir():
            raise DailyInfoValidationError("正式沪深统计候选目录不可用")
    else:
        temporary_roots = (Path("/private/tmp").resolve(), Path(gettempdir()).resolve())
        if not any(root.resolve().is_relative_to(parent) for parent in temporary_roots):
            raise DailyInfoValidationError(
                "沪深市场每日交易统计只接受正式 Lake 或隔离临时 Lake"
            )
        stage = root.resolve().parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if stage.resolve() != stage:
        raise DailyInfoValidationError("沪深统计候选目录不能指向其他位置")
    return stage


def daily_info_evidence(record):
    if record is None:
        return {}
    return {
        key.removeprefix("goldenshare/"): value.value
        for key, value in record.asset_materialization.metadata.items()
        if key.startswith("goldenshare/")
    }


def daily_info_materialization_metadata(target, evidence):
    return build_materialization_metadata(
        uri=target,
        row_count=evidence["source_row_count"],
        observed_columns=DAILY_INFO_FIELDS,
        extra_metadata=evidence,
    )


def verify_daily_info_staging(staging_root, root):
    anchor = staging_root if staging_root.is_dir() else staging_root.parent
    if anchor.stat().st_dev != (root / "raw").stat().st_dev:
        raise DailyInfoValidationError("沪深统计候选与正式目录必须位于同一文件系统")
    if os.statvfs(anchor).f_bavail < 1:
        raise DailyInfoValidationError("沪深统计候选目录没有可用空间")


def daily_info_file_matches(path, audit, day, evidence):
    return (
        audit.schema_valid
        and audit.coverage_valid
        and evidence.get("trade_date") == day
        and evidence.get("target") == str(path)
        and evidence.get("source_row_count") == audit.row_count
        and evidence.get("exchange_counts") == audit.exchange_counts
        and daily_info_delivery_complete(day, evidence)
        and evidence.get("file_sha256") == audit.file_sha256
    )


def _save_checkpoint(path, evidence):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(evidence), encoding="utf-8")
    os.replace(temporary, path)


def _write_candidate(connection, candidate, rows):
    frame = pd.DataFrame(
        {
            name: pd.array(
                values,
                dtype={"BIGINT": "Int64", "VARCHAR": "string", "DOUBLE": "Float64"}[
                    kind
                ],
            )
            for (name, kind), values in zip(
                _SCHEMA, zip(*rows, strict=True), strict=True
            )
        }
    )
    connection.register("daily_info_source", frame)
    try:
        projected = f"(SELECT {_PROJECTION} FROM daily_info_source)"
        connection.execute(
            copy_query_to_parquet(f"SELECT * FROM {projected}", candidate)
        )
        disk = read_parquet(candidate, hive_partitioning=False)
        differences = connection.execute(
            f"""SELECT count(*) FROM (
                (SELECT * FROM {projected} EXCEPT ALL SELECT * FROM {disk})
                UNION ALL
                (SELECT * FROM {disk} EXCEPT ALL SELECT * FROM {projected})
            )"""
        ).fetchone()[0]
        if differences:
            raise DailyInfoValidationError("候选文件与下载的 14 列数据不一致")
    finally:
        connection.unregister("daily_info_source")


def _write_verified_checkpoint(checkpoint, target, evidence):
    stat = target.stat()
    evidence = {
        **evidence,
        "file_size": stat.st_size,
        "file_mtime_ns": stat.st_mtime_ns,
    }
    _save_checkpoint(checkpoint, evidence)
    return evidence


def recover_daily_info_file(connection, target, day, checkpoint, run_id):
    """Use the checked file only when the parent run recorded its exact identity."""
    if not target.is_file() or not checkpoint.is_file():
        return None
    evidence = json.loads(checkpoint.read_text(encoding="utf-8"))
    if evidence.get("candidate_run_id") != run_id:
        raise DailyInfoValidationError(f"{day} 的候选记录不属于原运行")
    if not daily_info_file_matches(
        target, audit_daily_info_file(connection, target, day), day, evidence
    ):
        raise DailyInfoValidationError(f"{day} 的正式文件与原运行候选不一致")
    return _write_verified_checkpoint(checkpoint, target, evidence)


def publish_daily_info_file(
    connection,
    root,
    staging_root,
    day,
    run_id,
    rows,
    delivery,
    *,
    replace_sha256=None,
):
    target = raw_daily_info_path(root, day)
    candidate = raw_daily_info_staging_path(staging_root, run_id, day)
    candidate.parent.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    if candidate.resolve() != candidate or target.resolve() != target:
        raise DailyInfoValidationError(f"{day} 的候选和正式文件必须位于已确认的目录")
    if candidate.parent.stat().st_dev != target.parent.stat().st_dev:
        raise DailyInfoValidationError("沪深统计候选与正式目录必须位于同一文件系统")
    _write_candidate(connection, candidate, rows)
    audit = audit_daily_info_file(connection, candidate, day)
    evidence = {
        **delivery,
        "target": str(target),
        "trade_date": day,
        "candidate_run_id": run_id,
        "source_row_count": len(rows),
        "download_complete": True,
        "exchange_counts": audit.exchange_counts,
        "file_sha256": audit.file_sha256,
    }
    if not daily_info_file_matches(target, audit, day, evidence):
        raise DailyInfoValidationError(f"{day} 的候选与源交付或物理字段不一致")
    if target.exists() and (
        replace_sha256 is None or daily_info_sha256(target) != replace_sha256
    ):
        raise DailyInfoValidationError(f"{day} 已有不匹配的正式文件，请核对")
    checkpoint = candidate.with_name("checkpoint.json")
    _save_checkpoint(checkpoint, evidence)
    os.replace(candidate, target)
    audit = audit_daily_info_file(connection, target, day)
    if not daily_info_file_matches(target, audit, day, evidence):
        raise DailyInfoValidationError(f"{day} 的正式文件读回失败")
    return target, _write_verified_checkpoint(checkpoint, target, evidence), audit
