"""Publish one verified margin-detail file and recover an interrupted publication."""

import hashlib
import json
import os
from dataclasses import dataclass
from operator import itemgetter
from pathlib import Path
from tempfile import gettempdir

import dagster as dg
import pandas as pd

from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_ASSET,
    MARGIN_DETAIL_COLUMN_TYPES,
    MARGIN_DETAIL_FIELDS,
    margin_detail_markets_for_day,
    margin_detail_source_day,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_margin_detail_path,
    raw_margin_detail_staging_path,
)
from orchestrator.defs.source_readiness.margin_detail import (
    MarginDetailValidationError,
    download_margin_detail_day,
    margin_detail_delivery_complete,
)

_PROJECTION = ", ".join(
    f"CAST({name} AS {dtype}) AS {name}"
    for name, dtype in MARGIN_DETAIL_COLUMN_TYPES.items()
)
_NUMBER_COLUMNS = {
    name: "float64"
    for name, dtype in MARGIN_DETAIL_COLUMN_TYPES.items()
    if dtype == "DOUBLE"
}


@dataclass(frozen=True, slots=True)
class MarginDetailFileAudit:
    row_count: int
    schema_and_keys_valid: bool
    coverage_valid: bool
    markets: tuple[str, ...]


def _audit_relation(connection, relation: str, day: str) -> MarginDetailFileAudit:
    rows, keyed, unique, matching, markets = connection.execute(
        f"""
        SELECT count(*),
               count(*) FILTER (WHERE coalesce(trade_date, '') <> ''
                                  AND coalesce(trim(ts_code), '') <> ''),
               count(DISTINCT (trade_date, ts_code)),
               count(*) FILTER (WHERE trade_date = ?),
               list_sort(list(DISTINCT split_part(ts_code, '.', -1)) FILTER (WHERE ts_code IS NOT NULL))
        FROM {relation}
        """,
        [margin_detail_source_day(day)],
    ).fetchone()
    markets = tuple(markets or ())
    return MarginDetailFileAudit(
        rows,
        rows == keyed,
        bool(rows)
        and rows == keyed == unique == matching
        and margin_detail_markets_for_day(day).issubset(markets),
        markets,
    )


def audit_margin_detail_file(connection, path: Path, day: str) -> MarginDetailFileAudit:
    relation = read_parquet(path, hive_partitioning=False)
    shape = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    if [(column[0], column[1]) for column in shape] != list(
        MARGIN_DETAIL_COLUMN_TYPES.items()
    ):
        return MarginDetailFileAudit(0, False, False, ())
    return _audit_relation(connection, relation, day)


def margin_detail_materialization(instance, day):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(MARGIN_DETAIL_ASSET), asset_partitions=[day]
        ),
        limit=1,
    ).records
    return records[0] if records else None


def margin_detail_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def margin_detail_staging_root(root: Path) -> Path:
    if root.resolve() == Path(DEFAULT_LAKE_ROOT):
        stage = Path(DEFAULT_LAKE_STAGING_ROOT)
        if not stage.is_dir() or stage.resolve() != stage:
            raise MarginDetailValidationError("正式明细候选目录不可用")
        return stage
    temp_roots = (Path("/private/tmp").resolve(), Path(gettempdir()).resolve())
    if not any(root.resolve().is_relative_to(parent) for parent in temp_roots):
        raise MarginDetailValidationError("明细只接受正式 Lake 或隔离临时 Lake")
    stage = root.resolve().parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if stage.resolve() != stage:
        raise MarginDetailValidationError("明细候选目录不能指向其他位置")
    return stage


def _write_candidate(duckdb, day, candidate, unit):
    with duckdb.connect() as connection:
        return _write_margin_detail_rows(
            connection,
            day,
            candidate,
            unit.records,
            unit.observed_field_sets,
            unit.statistics.row_count,
        )


def _write_margin_detail_rows(
    connection, day, candidate, records, observed_fields, source_count
):
    projection_by_fields = {
        fields: itemgetter(*(fields.index(name) for name in MARGIN_DETAIL_FIELDS))
        for fields in observed_fields
    }
    frame = pd.DataFrame.from_records(
        (projection_by_fields[record.fields](record.values) for record in records),
        columns=MARGIN_DETAIL_FIELDS,
    ).astype(_NUMBER_COLUMNS)
    connection.register("margin_detail_source", frame)
    try:
        source = f"(SELECT {_PROJECTION} FROM margin_detail_source)"
        audit = _audit_relation(connection, source, day)
        if not audit.coverage_valid or source_count != audit.row_count:
            raise MarginDetailValidationError(
                "下载行数、目标日期、证券键或适用市场覆盖不符"
            )

        candidate.parent.mkdir(parents=True, exist_ok=True)
        connection.execute(copy_query_to_parquet(f"SELECT * FROM {source}", candidate))
        disk = read_parquet(candidate, hive_partitioning=False)
        (differences,) = connection.execute(
            f"""
            SELECT count(*) FROM (
                (SELECT * FROM {source} EXCEPT ALL SELECT * FROM {disk})
                UNION ALL
                (SELECT * FROM {disk} EXCEPT ALL SELECT * FROM {source})
            )
            """
        ).fetchone()
        if differences:
            raise MarginDetailValidationError("候选文件与下载的 11 列数据不一致")
    finally:
        connection.unregister("margin_detail_source")
    return audit


def _save_checkpoint(path: Path, evidence: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(evidence), encoding="utf-8")
    os.replace(temporary, path)


def _verify_file(duckdb, path, day, evidence):
    with duckdb.connect() as connection:
        return _verify_margin_detail_file(connection, path, day, evidence)


def _verify_margin_detail_file(connection, path, day, evidence):
    audit = audit_margin_detail_file(connection, path, day)
    if not (
        audit.schema_and_keys_valid
        and audit.coverage_valid
        and audit.row_count == evidence["source_row_count"]
        and list(audit.markets) == evidence["markets"]
        and margin_detail_delivery_complete(day, evidence)
        and margin_detail_sha256(path) == evidence["file_sha256"]
    ):
        raise MarginDetailValidationError("文件与明细字段、分页、市场或候选指纹不一致")
    return audit


def verify_margin_detail_staging(staging_root, lake_root, target):
    candidate_directory = staging_root if staging_root.is_dir() else staging_root.parent
    target_directory = target.parent if target.parent.is_dir() else lake_root / "raw"
    if candidate_directory.stat().st_dev != target_directory.stat().st_dev:
        raise MarginDetailValidationError("明细候选和正式目录必须位于同一文件系统")
    if os.statvfs(candidate_directory).f_bavail < 1:
        raise MarginDetailValidationError("明细候选目录没有可用空间")


def publish_margin_detail_history_day(
    connection, lake_root, day, run_id, records, window
):
    staging_root = margin_detail_staging_root(lake_root)
    target = raw_margin_detail_path(lake_root, day)
    if target.exists():
        raise MarginDetailValidationError(f"{day} 已存在正式文件，请核对物化和检查")
    candidate = raw_margin_detail_staging_path(staging_root, run_id, day)
    checkpoint = candidate.with_name("checkpoint.json")
    verify_margin_detail_staging(staging_root, lake_root, target)
    fields = tuple(dict.fromkeys(record.fields for record in records))
    audit = _write_margin_detail_rows(
        connection, day, candidate, records, fields, len(records)
    )
    evidence = {
        "trade_date": day,
        "target": str(target),
        "candidate_run_id": run_id,
        "file_sha256": margin_detail_sha256(candidate),
        "source_row_count": len(records),
        "source_window": window,
        "markets": list(audit.markets),
        "download_complete": True,
        "published": False,
    }
    _verify_margin_detail_file(connection, candidate, day, evidence)
    _promote_margin_detail_candidate(candidate, target, checkpoint, evidence)
    _verify_margin_detail_file(connection, target, day, evidence)
    _save_checkpoint(checkpoint, {**evidence, "published": True})
    return target, evidence


def _promote_margin_detail_candidate(candidate, target, checkpoint, evidence):
    target.parent.mkdir(parents=True, exist_ok=True)
    if candidate.stat().st_dev != target.parent.stat().st_dev:
        raise MarginDetailValidationError("明细候选与目标必须位于同一文件系统")
    _save_checkpoint(checkpoint, evidence)
    os.replace(candidate, target)


def publish_margin_detail_day(
    *,
    duckdb,
    lake_root: Path,
    day: str,
    run_id: str,
    previous_run_id: str | None,
):
    staging_root = margin_detail_staging_root(lake_root)
    target = raw_margin_detail_path(lake_root, day)
    candidate = raw_margin_detail_staging_path(staging_root, run_id, day)
    checkpoint = candidate.with_name("checkpoint.json")
    verify_margin_detail_staging(staging_root, lake_root, target)

    previous = None
    if previous_run_id and previous_run_id != run_id:
        previous = raw_margin_detail_staging_path(
            staging_root, previous_run_id, day
        ).with_name("checkpoint.json")
    saved = checkpoint if checkpoint.is_file() else previous
    if saved and saved.is_file():
        evidence = json.loads(saved.read_text(encoding="utf-8"))
        if evidence["trade_date"] != day or evidence["target"] != str(target):
            raise MarginDetailValidationError("候选记录不属于本分区")
        candidate = raw_margin_detail_staging_path(
            staging_root, evidence["candidate_run_id"], day
        )
    else:
        if target.exists():
            raise MarginDetailValidationError("已有正式明细文件缺少候选记录")
        unit = download_margin_detail_day(day)
        audit = _write_candidate(duckdb, day, candidate, unit)
        evidence = {
            "trade_date": day,
            "target": str(target),
            "candidate_run_id": run_id,
            "file_sha256": margin_detail_sha256(candidate),
            "source_row_count": audit.row_count,
            "source_request_count": unit.statistics.request_count,
            "source_page_count": unit.statistics.accepted_page_count,
            "last_offset": unit.termination.last_position.offset,
            "markets": list(audit.markets),
            "download_complete": True,
            "published": False,
        }

    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        if evidence["published"]:
            raise MarginDetailValidationError("原先已发布的正式明细文件缺失")
        _verify_file(duckdb, candidate, day, evidence)
        _promote_margin_detail_candidate(candidate, target, checkpoint, evidence)

    _verify_file(duckdb, target, day, evidence)
    _save_checkpoint(checkpoint, {**evidence, "published": True})
    return target, evidence
