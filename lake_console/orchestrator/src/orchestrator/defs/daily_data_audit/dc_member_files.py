"""Validate the original DC review inputs across a Lake remount."""

import dagster as dg

from orchestrator.defs import paths
from orchestrator.defs.assets.dc_board_silver import _dc_index_normalized_sql
from orchestrator.defs.daily_data_audit.dc_index_review import (
    RAW_DC_INDEX,
    _read_source_rows,
)
from orchestrator.defs.daily_data_audit.evidence import (
    load_partition_evidence,
    metadata,
    verified_stock_version,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.io.lake_file_version import (
    legacy_candidate,
    matches_file,
    stat_version,
)
from orchestrator.defs.run_contracts.dc_board import (
    DC_DAILY_FIELDS,
    DC_INDEX_FIELDS,
    DC_INDEX_PLACEHOLDER_SQL,
    RAW_DC_INDEX_CHECKS,
    RAW_DC_MEMBER_CHECKS,
    build_dc_board_tushare_source_snapshot,
)


def _members_match(db, path, fingerprint):
    # Same four fields, compact JSON and row order as dc_board._dc_member_rows_fingerprint.
    actual = db.execute(
        f"""
        SELECT sha256(to_json(list(
            [strftime(trade_date, '%Y%m%d'), ts_code, con_code, name]
            ORDER BY trade_date, ts_code, con_code, name
        ))) FROM {read_parquet(path)}
        """
    ).fetchone()[0]
    return actual == fingerprint


def _index_matches(db, root, day, path, fingerprint):
    raw = paths.raw_dc_index_path(root, day)
    daily = paths.raw_dc_daily_path(root, day)
    before = stat_version(raw), stat_version(daily)
    if None in before or raw.resolve() != raw or daily.resolve() != daily:
        return False
    snapshot = build_dc_board_tushare_source_snapshot(
        trade_date=day,
        index_rows=_read_source_rows(db, raw, DC_INDEX_FIELDS),
        daily_rows=_read_source_rows(db, daily, DC_DAILY_FIELDS),
    )
    if snapshot.source_fingerprint != fingerprint:
        return False
    # Codes alone do not prove the leader or the advance/decline counts.
    same = db.execute(
        f"""
        WITH projected AS (
            SELECT DISTINCT * FROM ({_dc_index_normalized_sql(raw)}) normalized
            WHERE NOT ({DC_INDEX_PLACEHOLDER_SQL})
        ), published AS (SELECT * FROM {read_parquet(path)})
        SELECT NOT EXISTS (FROM published EXCEPT ALL FROM projected)
           AND NOT EXISTS (FROM projected EXCEPT ALL FROM published)
        """
    ).fetchone()[0]
    return same and before == (stat_version(raw), stat_version(daily))


def _source_fingerprint(source, raw, silver):
    if not source or not source.materialization:
        return None
    checks = RAW_DC_INDEX_CHECKS if raw == RAW_DC_INDEX else RAW_DC_MEMBER_CHECKS
    if not all(
        k in source.checks and source.checks[k].evaluation.passed for k in checks
    ):
        return None
    pointer = (silver.asset_materialization.tags or {}).get(
        f"dagster/input_event_pointer/{raw}"
    )
    if pointer != str(source.materialization.storage_id):
        return None
    return metadata(source.materialization.asset_materialization).get(
        "tushare_source_fingerprint"
    )


def checked_versions(
    instance, db, root, files, versions, evidence, day, previous, observed_at
):
    """Keep the review identity unchanged. Return the versions to guard this read."""
    current = {name: stat_version(path) for name, path in files.items()}
    if current == versions:
        return current
    d, p = day.isoformat(), previous.isoformat()
    inputs = {
        "index": ("silver_dc_index", d),
        "members": ("silver_dc_member", d),
        "quotes": ("silver_stock_daily", d),
        "previous_members": ("silver_dc_member", p),
        "streak": ("gold_stock_limit_streak", p),
    }
    sources = {}
    for name, path in files.items():
        published, live = versions[name], current[name]
        if published == live:
            continue
        if not legacy_candidate(published, live) or path.resolve() != path:
            raise dg.Failure(f"复查文件与已检查版本不一致 {name}")
        key, partition = inputs[name]
        record = evidence[key, partition].materialization
        digest = metadata(record.asset_materialization).get("file_sha256")
        if digest is not None:
            if matches_file(path, published, live, digest):
                continue
        elif name == "quotes":
            if verified_stock_version(
                instance, root, key, record, path, published, live
            ):
                continue
        elif name != "streak":
            raw = RAW_DC_INDEX if name == "index" else "raw_tushare_dc_member"
            sources[name] = (raw, partition)
            continue
        raise dg.Failure(f"复查文件缺少匹配的发布摘要或回执 {name}")

    missing = set(sources.values()) - evidence.keys()
    if missing:
        targets = tuple(
            target
            for dt in (day, previous)
            for target in targets_for_day(dt, {})
            if (target.asset_key, target.partition) in missing
        )
        evidence = {
            **evidence,
            **load_partition_evidence(instance, targets, day, observed_at),
        }
    for name, source in sources.items():
        fingerprint = _source_fingerprint(
            evidence.get(source), source[0], evidence[inputs[name]].materialization
        )
        if not fingerprint:
            raise dg.Failure(f"复查文件缺少绑定的原始发布和检查 {name}")
        if name == "index":
            valid = _index_matches(db, root, d, files[name], fingerprint)
        else:
            valid = _members_match(db, files[name], fingerprint)
        if not valid:
            raise dg.Failure(f"复查文件与原始发布内容不一致 {name}")
    return current
