"""Validate and publish the manual Eastmoney board classification snapshot."""

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG

from duckdb import DuckDBPyConnection

from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import (
    copy_query_to_parquet,
    describe_parquet_query,
    read_parquet,
)
from orchestrator.defs.io.lake_file_version import volume_identity
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    dc_concept_classification_run_dir,
    silver_dc_concept_classification_path,
    silver_dc_index_path,
)
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA,
    SILVER_DC_CONCEPT_CLASSIFICATION_V1_SCHEMA,
    SILVER_DC_INDEX_SCHEMA,
    ColumnContract,
)
from orchestrator.seeds.board.eastmoney_dc_concept_classification import (
    INDUSTRY_TAG_FIELDS,
    ClassificationRow,
    ClassificationVersion,
    ConceptMemberCount,
    IndustryTagRow,
    IndustryTagVersion,
    canonical_sha256,
    classification_version,
    industry_tag_metadata,
    load_classification_seed,
    load_industry_tag_seed,
    validate_classification,
    validate_code_names,
    validate_industry_tags,
)

_REFERENCE_COLUMNS = ("trade_date", "idx_type", "ts_code", "name")
_REFERENCE_TYPES = {column.name: column.type for column in SILVER_DC_INDEX_SCHEMA}


@dataclass(frozen=True, slots=True)
class ClassificationPublication:
    target_path: Path
    reference_path: Path
    reference_file_sha256: str
    target_file_sha256: str
    written: bool


def _check_path(path: Path) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(f"东方财富板块映射需要绝对路径 {path}")
    if any(part.is_symlink() for part in (*reversed(path.parents), path)):
        raise ValueError(f"东方财富板块映射路径含符号链接 {path}")


def _file_identity(path: Path) -> dict[str, int] | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not S_ISREG(info.st_mode):
        raise ValueError(f"东方财富板块映射路径须为普通文件 {path}")
    return {
        "device": volume_identity(path, info),
        "inode": info.st_ino,
        "bytes": info.st_size,
        "mtime_ns": info.st_mtime_ns,
    }


def _file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _assert_identity(path: Path, expected: dict[str, int] | None) -> None:
    _check_path(path)
    if _file_identity(path) != expected:
        raise ValueError(f"东方财富板块映射运行期间文件发生变化 {path}")


def _require_same_device(source: Path, target_directory: Path) -> None:
    if source.stat().st_dev != target_directory.stat().st_dev:
        raise ValueError("东方财富板块映射 staging 与目标须在同一文件系统")


def _fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_checkpoint(path: Path, state: dict, phase: str) -> None:
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump({**state, "phase": phase}, stream, ensure_ascii=False, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    _fsync_directory(path.parent)


def _connection_settings(run_dir: Path) -> DuckDBConnectionSettings:
    return DuckDBConnectionSettings(temp_directory=run_dir, threads=1)


def _validate_reference(
    connection: DuckDBPyConnection,
    path: Path,
    version: ClassificationVersion,
    seed: Sequence[ClassificationRow],
) -> None:
    relation = read_parquet(path, hive_partitioning=False)
    projection = ", ".join(_REFERENCE_COLUMNS)
    schema = connection.execute(
        f"DESCRIBE SELECT {projection} FROM {relation}"
    ).fetchall()
    if [(row[0], row[1]) for row in schema] != [
        (column, _REFERENCE_TYPES[column]) for column in _REFERENCE_COLUMNS
    ]:
        raise ValueError("板块目录参考文件的物理字段类型不符")
    rows = connection.execute(
        f"SELECT {projection} FROM {relation} WHERE idx_type = '概念板块' LIMIT ?",
        [version.row_count + 1],
    ).fetchall()
    if len(rows) > version.row_count:
        raise ValueError("板块目录参考文件超出批准行数")
    if any(trade_date != version.reference_date for trade_date, _, _, _ in rows):
        raise ValueError("板块目录参考文件的物理交易日与批准版本不符")
    pairs = [(code, name) for _, _, code, name in rows]
    validate_code_names(pairs, source="板块目录参考文件")
    reference = dict(pairs)
    approved = {code: name for code, name, _ in seed}
    missing = approved.keys() - reference.keys()
    extra = reference.keys() - approved.keys()
    renamed = [
        code
        for code in approved.keys() & reference.keys()
        if approved[code] != reference[code]
    ]
    if missing or extra or renamed:
        raise ValueError(
            "板块目录参考文件与批准映射不符。"
            f"缺少 {len(missing)} 个 {sorted(missing)[:5]}，"
            f"多出 {len(extra)} 个 {sorted(extra)[:5]}，"
            f"名称不同 {len(renamed)} 个 {sorted(renamed)[:5]}"
        )
    if canonical_sha256(pairs) != version.reference_sha256:
        raise ValueError("板块目录参考内容指纹与批准版本不符")


def _validate_snapshot(
    connection: DuckDBPyConnection,
    path: Path,
    versions: Sequence[ClassificationVersion],
) -> ClassificationVersion:
    schema = [
        (row[0], row[1])
        for row in connection.execute(describe_parquet_query(path)).fetchall()
    ]
    matching_versions = [
        version
        for version in versions
        if schema
        == [
            (column.name, column.type)
            for column in classification_snapshot_schema(version)
        ]
    ]
    if not matching_versions:
        raise ValueError(f"板块映射 Parquet 的物理字段与合同不符 {path.name}")
    relation = read_parquet(path, hive_partitioning=False)
    projection = ", ".join(column for column, _ in schema)
    rows = connection.execute(
        f"SELECT {projection} FROM {relation} LIMIT ?",
        [max(spec.row_count for spec in matching_versions) + 1],
    ).fetchall()
    if not rows:
        raise ValueError("板块映射 Parquet 为空")
    version = next(
        (spec for spec in matching_versions if spec.version == rows[0][3]), None
    )
    if version is None or any(
        row[3:5] != (version.version, version.reference_date) for row in rows
    ):
        raise ValueError("板块映射 Parquet 的版本或参考交易日不属于本次允许的版本")
    validate_classification(
        [row[:3] for row in rows], version, source="板块映射 Parquet"
    )
    if version.industry_tags is not None:
        _validate_snapshot_tags(rows, version.industry_tags)
    return version


def classification_snapshot_schema(
    version: ClassificationVersion,
) -> tuple[ColumnContract, ...]:
    if version.industry_tags is None:
        return SILVER_DC_CONCEPT_CLASSIFICATION_V1_SCHEMA
    return SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA


def _validate_snapshot_tags(rows: Sequence[tuple], spec: IndustryTagVersion) -> None:
    concepts = set()
    counts = []
    tags = []
    for code, _, board_type, _, _, reference_date, count, level_2, level_3 in rows:
        if board_type != "概念板块":
            if (reference_date, count, level_2, level_3) != (None, None, None, None):
                raise ValueError(f"风格或特殊板块的行业标签字段必须为空 {code}")
            continue
        if reference_date != spec.reference_date or level_2 is None or level_3 is None:
            raise ValueError(f"概念标签参考交易日或列表无效 {code}")
        concepts.add(code)
        counts.append((code, count))
        for level, entries in ((2, level_2), (3, level_3)):
            sort_keys = []
            if len(tags) + len(entries) > spec.tag_count:
                raise ValueError("板块映射 Parquet 超出批准的行业标签数量")
            for entry in entries:
                if entry is None or any(value is None for value in entry.values()):
                    raise ValueError(f"板块映射 Parquet 含空行业标签元素 {code}")
                values = tuple(entry[field] for field in INDUSTRY_TAG_FIELDS)
                sort_keys.append((-values[2], values[0]))
                tags.append((code, level, *values))
            if sort_keys != sorted(sort_keys):
                raise ValueError(f"行业标签顺序不符 {code} {level}")
    validate_industry_tags(concepts, spec, counts, tags)


def _write_candidate(
    connection: DuckDBPyConnection,
    path: Path,
    version: ClassificationVersion,
    seed: Sequence[ClassificationRow],
    industry_tags: tuple[list[ConceptMemberCount], list[IndustryTagRow]] | None = None,
) -> None:
    select = """
        SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::VARCHAR[]) AS name,
               unnest(?::VARCHAR[]) AS board_type, ?::VARCHAR AS baseline_version,
               ?::DATE AS code_reference_trade_date
    """
    columns = [list(column) for column in zip(*seed, strict=True)]
    params = [*columns, version.version, version.reference_date]
    if industry_tags is not None:
        member_counts, tags = industry_tags
        list_type = SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA[-1].type
        select = f"""
            WITH classification AS ({select}),
            counts AS (
                SELECT unnest(?::VARCHAR[]) AS ts_code,
                       unnest(?::INTEGER[]) AS member_stock_count
            ),
            tags AS (
                SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::INTEGER[]) AS industry_level,
                       unnest(?::VARCHAR[]) AS industry_ts_code,
                       unnest(?::VARCHAR[]) AS industry_name,
                       unnest(?::INTEGER[]) AS member_stock_count,
                       unnest(?::DECIMAL(5,2)[]) AS member_share_percent,
                       unnest(?::BOOLEAN[]) AS is_reference
            ),
            grouped AS (
                SELECT ts_code, industry_level,
                       list(struct_pack(
                           industry_ts_code := industry_ts_code, industry_name := industry_name,
                           member_stock_count := member_stock_count, member_share_percent := member_share_percent,
                           is_reference := is_reference
                       ) ORDER BY member_stock_count DESC, industry_ts_code) AS items
                FROM tags GROUP BY ts_code, industry_level
            )
            SELECT c.ts_code, c.name, c.board_type, c.baseline_version, c.code_reference_trade_date,
                   CASE WHEN c.board_type = '概念板块' THEN ?::DATE END AS industry_tag_reference_trade_date,
                   n.member_stock_count AS industry_tag_member_stock_count,
                   level_2.items AS industry_level_2_tags,
                   CASE WHEN c.board_type = '概念板块'
                        THEN coalesce(level_3.items, []::{list_type}) END AS industry_level_3_tags
            FROM classification c
            LEFT JOIN counts n USING (ts_code)
            LEFT JOIN grouped level_2 ON level_2.ts_code = c.ts_code AND level_2.industry_level = 2
            LEFT JOIN grouped level_3 ON level_3.ts_code = c.ts_code AND level_3.industry_level = 3
        """
        params.extend(
            [
                *[list(column) for column in zip(*member_counts, strict=True)],
                *[list(column) for column in zip(*tags, strict=True)],
                version.industry_tags.reference_date,
            ]
        )
    connection.execute(
        copy_query_to_parquet(select + " ORDER BY ts_code", path),
        params,
    )


def publish_classification_snapshot(
    root: Path, run_id: str, version: ClassificationVersion
) -> ClassificationPublication:
    seed = load_classification_seed(version)
    if version.industry_tags is not None:
        concepts = {code for code, _, board_type in seed if board_type == "概念板块"}
        industry_tags = load_industry_tag_seed(version.industry_tags, concepts)
    else:
        industry_tags = None
    run_dir = dc_concept_classification_run_dir(root, run_id)
    staging_root = run_dir.parent.parent
    target = silver_dc_concept_classification_path(root)
    reference = silver_dc_index_path(root, version.reference_date.isoformat())
    for path in (root, run_dir, target, reference):
        _check_path(path)
    if root == staging_root or not root.is_dir() or not staging_root.is_dir():
        raise ValueError(
            "东方财富板块映射需要已存在且相互独立的 Lake 和 staging 根目录"
        )
    if Path("/Volumes") in root.parents and (
        root != Path(DEFAULT_LAKE_ROOT)
        or staging_root != Path(DEFAULT_LAKE_STAGING_ROOT)
        or not root.parent.is_mount()
    ):
        raise ValueError("东方财富板块映射的正式 Lake 或 staging 挂载不符")
    _require_same_device(staging_root, root)

    reference_identity = _file_identity(reference)
    reference_hash = _file_sha256(reference)
    prior_identity = _file_identity(target)
    versions = [version]
    if version.previous_version is not None:
        if prior_identity is None:
            raise ValueError("正式板块映射缺少批准的前序版本")
        versions.append(classification_version(version.previous_version))

    run_dir.mkdir(parents=True)
    checkpoint = run_dir / "publication.json"
    candidate = run_dir / "candidate.parquet"
    state = {
        "baseline_version": version.version,
        "reference_path": str(reference),
        "reference_date": version.reference_date.isoformat(),
        "reference_identity": reference_identity,
        "reference_file_sha256": reference_hash,
        "reference_sha256": version.reference_sha256,
        "content_sha256": version.content_sha256,
        "target_path": str(target),
        "prior_target_identity": prior_identity,
        **industry_tag_metadata(version),
    }
    with connect_configured_duckdb(
        _connection_settings(run_dir), temp_policy="existing_no_spill"
    ) as conn:
        _validate_reference(conn, reference, version, seed)
        _assert_identity(reference, reference_identity)
        if prior_identity is not None:
            prior_version = _validate_snapshot(conn, target, versions)
            prior_hash = _file_sha256(target)
            _assert_identity(target, prior_identity)
            state.update(
                prior_target_version=prior_version.version,
                prior_target_sha256=prior_hash,
            )
            if prior_version == version:
                _assert_identity(reference, reference_identity)
                state.update(
                    target_identity=prior_identity, target_file_sha256=prior_hash
                )
                _write_checkpoint(checkpoint, state, "verified_existing")
                return ClassificationPublication(
                    target, reference, reference_hash, prior_hash, False
                )

        state["candidate_path"] = str(candidate)
        _write_checkpoint(checkpoint, state, "building_candidate")
        _write_candidate(conn, candidate, version, seed, industry_tags)
        candidate_identity = _file_identity(candidate)
        _validate_snapshot(conn, candidate, [version])

    with candidate.open("rb") as stream:
        os.fsync(stream.fileno())
    candidate_hash = _file_sha256(candidate)
    state.update(
        candidate_identity=candidate_identity, candidate_file_sha256=candidate_hash
    )
    _write_checkpoint(checkpoint, state, "prepared")
    _assert_identity(reference, reference_identity)
    _assert_identity(candidate, candidate_identity)
    _assert_identity(target, prior_identity)
    target.parent.mkdir(parents=True, exist_ok=True)
    _require_same_device(candidate, target.parent)
    os.replace(candidate, target)
    _fsync_directory(target.parent)
    target_hash = _file_sha256(target)
    _assert_identity(target, candidate_identity)
    if target_hash != candidate_hash:
        raise ValueError("正式板块映射字节指纹与已校验候选不符")
    state.update(target_identity=candidate_identity, target_file_sha256=target_hash)
    _write_checkpoint(checkpoint, state, "published")
    return ClassificationPublication(
        target, reference, reference_hash, target_hash, True
    )


def check_published_classification(
    root: Path, run_id: str, version: ClassificationVersion, expected_file_sha256: str
) -> Path:
    target = silver_dc_concept_classification_path(root)
    _check_path(target)
    identity = _file_identity(target)
    run_dir = dc_concept_classification_run_dir(root, run_id)
    with connect_configured_duckdb(
        _connection_settings(run_dir), temp_policy="existing_no_spill"
    ) as conn:
        _validate_snapshot(conn, target, [version])
    if _file_sha256(target) != expected_file_sha256:
        raise ValueError("正式板块映射与本次物化文件的字节指纹不符")
    _assert_identity(target, identity)
    return target
