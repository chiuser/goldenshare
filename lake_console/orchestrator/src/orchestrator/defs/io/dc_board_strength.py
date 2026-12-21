"""Compute both Eastmoney rankings from one trading day and publish one Gold file."""

import json
import os
from datetime import date
from functools import cache

from orchestrator.defs import paths
from orchestrator.defs.asset_guards.dc_board_strength import (
    KEY_DIGEST,
    validate_transfer,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.dc_board_candidate import (
    assert_dc_board_candidate_can_promote,
    dc_board_staging_root,
)
from orchestrator.defs.io.limit_list_d import fingerprint, safe_path, save_record
from orchestrator.defs.run_contracts import dc_board_strength as contract
from orchestrator.defs.run_contracts.dc_board import DC_BOARD_FAILURE_SAMPLE_LIMIT
from orchestrator.seeds.board.eastmoney_dc_concept_classification import (
    V3,
    load_classification_seed,
)
from orchestrator.seeds.board.eastmoney_dc_industry_hierarchy import (
    load_eastmoney_dc_industry_hierarchy_seed,
)


@cache
def _classification():
    hierarchy = load_eastmoney_dc_industry_hierarchy_seed()
    if (V3.version, hierarchy.version) != (
        contract.CONCEPT_VERSION,
        contract.INDUSTRY_VERSION,
    ):
        raise ValueError("最强板块统计的概念分类或行业层级版本已变化")
    concepts = [
        {"code": code, "kind": kind} for code, _, kind in load_classification_seed(V3)
    ]
    industries = [r.name for r in hierarchy.rows if r.industry_level == 2]
    return (
        concepts,
        industries,
        {
            "concept_version": V3.version,
            "concept_sha256": V3.content_sha256,
            "industry_version": hierarchy.version,
            "industry_sha256": hierarchy.seed_sha256,
            "reference_date": V3.reference_date.isoformat(),
        },
    )


def classification_metadata():
    return _classification()[2]


def input_paths(root, day):
    return {
        "silver_dc_index": paths.silver_dc_index_path(root, day),
        "silver_dc_member": paths.silver_dc_member_path(root, day),
        "silver_dc_daily": paths.silver_dc_daily_path(root, day),
        "gold_stock_limit_streak": paths.gold_stock_limit_streak_path(root, day),
    }


def _load_inputs(db, files, day):
    concepts, industries, _ = _classification()
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE strength_stocks AS
        SELECT ts_code, is_suspended, seal_status,
               countif(NOT is_suspended) OVER ()::INTEGER AS n,
               countif(NOT is_suspended AND seal_status='封板') OVER ()::INTEGER AS f,
               NOT is_suspended AND seal_status='封板' AS sealed
        FROM {read_parquet(files["gold_stock_limit_streak"])} WHERE trade_date=$day::DATE""",
        {"day": day},
    )
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE strength_directory AS
        WITH labels AS (SELECT unnest($concepts) AS item)
        SELECT i.trade_date, i.ts_code, i.name, i.leading_code, i.up_num+i.down_num AS reported,
               i.idx_type, i.level, item.kind AS concept_kind,
               CASE WHEN i.idx_type='行业板块' AND i.level='东财二级行业' THEN '二级行业'
                    WHEN i.idx_type='概念板块' AND item.kind='概念板块' THEN '概念'
               END AS board_type,
               trim(i.name) NOT IN (SELECT unnest($industries)) AS name_changed,
               q.ts_code IS NULL AS quote_missing, q.pct_change
        FROM {read_parquet(files["silver_dc_index"])} i
        LEFT JOIN labels ON item.code=i.ts_code
        LEFT JOIN {read_parquet(files["silver_dc_daily"])} q
            ON q.trade_date=i.trade_date AND q.ts_code=i.ts_code AND q.category=i.idx_type
        WHERE i.trade_date=$day::DATE""",
        {"day": day, "concepts": concepts, "industries": industries},
    )
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE strength_members AS
        SELECT d.ts_code, d.board_type, m.con_code, m.con_code=d.leading_code AS leader,
               s.ts_code IS NULL AS unmatched, s.is_suspended, s.seal_status, s.sealed
        FROM {read_parquet(files["silver_dc_member"])} m
        JOIN strength_directory d USING (trade_date, ts_code)
        LEFT JOIN strength_stocks s ON s.ts_code=m.con_code
        WHERE d.board_type IS NOT NULL"""
    )


_RANKINGS = """
    CREATE OR REPLACE TEMP TABLE strength_rankings AS
    WITH market AS (
        SELECT max(n) AS market_traded_count, max(f) AS market_sealed_count FROM strength_stocks
    ), counts AS (
        SELECT ts_code, count(*)::INTEGER AS members, bool_or(leader) AS leader_found,
               countif(is_suspended)::INTEGER AS halted,
               countif(unmatched)::INTEGER AS missing,
               countif(NOT is_suspended)::INTEGER AS traded,
               countif(sealed)::INTEGER AS sealed,
               countif(NOT is_suspended AND seal_status='未知')::INTEGER AS unknowns,
               countif(NOT is_suspended AND seal_status='证据冲突')::INTEGER AS conflicts
        FROM strength_members GROUP BY ts_code
    ), boards AS (
        SELECT d.trade_date, d.ts_code, d.name, d.board_type, market.*,
               coalesce(c.members,0) AS member_count, coalesce(c.halted,0) AS suspended_count,
               coalesce(c.missing,0) AS unmatched_count, coalesce(c.traded,0) AS traded_count,
               coalesce(c.sealed,0) AS sealed_count, coalesce(c.unknowns,0) AS unknown_count,
               coalesce(c.conflicts,0) AS conflict_count, d.quote_missing, d.pct_change,
               sealed_count::BIGINT * market_traded_count
                   - traded_count::BIGINT * market_sealed_count AS excess_numerator,
               excess_numerator / market_traded_count AS excess_sealed_count,
               d.reported > member_count AS reported_count_exceeds_members,
               CASE WHEN d.leading_code IS NOT NULL THEN NOT coalesce(c.leader_found,false)
               END AS leader_missing
        FROM strength_directory d LEFT JOIN counts c USING (ts_code) CROSS JOIN market
        WHERE d.board_type IS NOT NULL
    ), ranked AS (
        SELECT ts_code,
               row_number() OVER (PARTITION BY board_type ORDER BY sealed_count DESC,
                   pct_change DESC NULLS LAST, ts_code)::INTEGER AS sealed_rank,
               row_number() OVER (PARTITION BY board_type ORDER BY excess_numerator DESC,
                   sealed_count DESC, pct_change DESC NULLS LAST, ts_code)::INTEGER AS excess_rank
        FROM boards WHERE sealed_count>0
    )
    SELECT b.* EXCLUDE (reported_count_exceeds_members, leader_missing),
           r.sealed_rank, r.excess_rank, b.reported_count_exceeds_members, b.leader_missing
    FROM boards b LEFT JOIN ranked r USING (ts_code)
"""


def _prepare(db, files, day):
    """Keep the unexpanded stock universe and the eligible keys independent of results."""
    _load_inputs(db, files, day)
    db.execute(_RANKINGS)
    summary = db.execute(
        f"""WITH industries AS (
            SELECT con_code, count(*) AS assignments FROM strength_members
            WHERE board_type='二级行业' GROUP BY con_code
        ), trading AS (
            SELECT s.*, coalesce(i.assignments,0) AS assignments
            FROM strength_stocks s LEFT JOIN industries i ON s.ts_code=i.con_code
            WHERE NOT is_suspended
        ), issues AS (
            SELECT ts_code, '概念未分类' reason FROM strength_directory
            WHERE idx_type='概念板块' AND concept_kind IS NULL
            UNION ALL SELECT ts_code, '二级行业名称待核实' FROM strength_directory
                WHERE board_type='二级行业' AND name_changed
            UNION ALL SELECT ts_code, CASE WHEN assignments=0 THEN '无二级行业' ELSE '多个二级行业' END
                FROM trading WHERE assignments<>1
            UNION ALL SELECT ts_code, seal_status FROM trading WHERE seal_status IN ('未知','证据冲突')
            UNION ALL SELECT ts_code, '未报成分' FROM strength_rankings WHERE member_count=0
            UNION ALL SELECT ts_code, '领涨股缺席' FROM strength_rankings WHERE leader_missing
            UNION ALL SELECT ts_code, '目录涨跌家数超过成分数' FROM strength_rankings
                WHERE reported_count_exceeds_members
            UNION ALL SELECT ts_code, '未报行情' FROM strength_rankings WHERE quote_missing
            UNION ALL SELECT ts_code, '成分未匹配' FROM strength_rankings WHERE unmatched_count>0
        ), samples AS (
            SELECT * FROM issues
            ORDER BY reason IN ('概念未分类','二级行业名称待核实') DESC, reason, ts_code
            LIMIT {DC_BOARD_FAILURE_SAMPLE_LIMIT}
        ), directory AS (
            SELECT count(*) AS output_rows, {KEY_DIGEST} AS directory_sha256
            FROM strength_directory WHERE board_type IS NOT NULL
        ), excluded AS (
            SELECT count(*) FILTER (idx_type='概念板块' AND concept_kind='风格板块') AS styles,
                   count(*) FILTER (idx_type='概念板块' AND concept_kind='特殊板块') AS special,
                   count(*) FILTER (idx_type='地域板块') AS regions,
                   count(*) FILTER (idx_type='行业板块' AND level='东财一级行业') AS level_one,
                   count(*) FILTER (idx_type='行业板块' AND level='东财三级行业') AS level_three
            FROM strength_directory
        )
        SELECT directory.*, excluded.*,
            (SELECT max(n) FROM strength_stocks) AS market_traded_count,
            (SELECT max(f) FROM strength_stocks) AS market_sealed_count,
            (SELECT countif(sealed AND assignments=0) FROM trading) AS sealed_without_industry,
            (SELECT countif(sealed AND assignments>1) FROM trading) AS sealed_multiple_industries,
            (SELECT map(list(board_type), list([boards,ranked])) FROM
                (SELECT d.board_type, count(*) boards, countif(r.sealed_count>0) ranked
                 FROM strength_directory d LEFT JOIN strength_rankings r USING (ts_code)
                 WHERE d.board_type IS NOT NULL GROUP BY d.board_type)) AS groups_by_type,
            (SELECT map(list(reason), list(n)) FROM
                (SELECT reason, count(*) n FROM issues GROUP BY reason)) AS issues,
            (SELECT list(samples ORDER BY reason,ts_code) FROM samples) AS samples
        FROM directory CROSS JOIN excluded
        """
    )
    info = dict(
        zip([c[0] for c in summary.description], summary.fetchone(), strict=True)
    )
    if not info["market_traded_count"]:
        raise ValueError(f"{day} 没有交易股票，无法计算市场封板比例")
    info["groups"] = info.pop("groups_by_type") or {}
    info["issues"] = info["issues"] or {}
    info["samples"] = info["samples"] or []
    return info


def _write_candidate(db, files, day, candidate):
    try:
        info = _prepare(db, files, day)
        db.execute(
            copy_query_to_parquet(
                "SELECT * FROM strength_rankings ORDER BY board_type, ts_code",
                candidate,
            )
        )
        validate_transfer(db, candidate, day, info, compare_directory=True)
        return {**info, "sha256": fingerprint(candidate)}
    finally:
        db.execute("""
            DROP TABLE IF EXISTS temp.strength_rankings;
            DROP TABLE IF EXISTS temp.strength_members;
            DROP TABLE IF EXISTS temp.strength_directory;
            DROP TABLE IF EXISTS temp.strength_stocks;
        """)


def _verify_saved(db, path, day, info):
    if fingerprint(path) != info["sha256"]:
        raise ValueError(
            f"{day} 最强板块统计文件与已验收候选摘要不符，保留现场：{path}"
        )
    validate_transfer(db, path, day, info)


def _versions(files):
    return {key: stat_version(path) for key, path in files.items()}


def publish(db, root, day, operation, *, publications, checks, versions, cancelled):
    """Publish once using evidence selected by the caller, or resume the same operation."""
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError(f"交易日格式不符：{day}")
    if cancelled():
        raise InterruptedError(f"{day} 最强板块统计已取消")
    folder = paths.dc_board_strength_run_dir(
        dc_board_staging_root(root), operation, day
    )
    checkpoint = safe_path(folder / "checkpoint.json")
    target = safe_path(paths.gold_dc_board_strength_path(root, day))
    candidate = safe_path(folder / target.name)
    files = input_paths(root, day)
    if set(publications) != files.keys() or set(checks) != files.keys():
        raise ValueError(f"{day} 最强板块统计缺少四项输入依据")
    if versions != _versions(files) or None in versions.values():
        raise ValueError(f"{day} 最强板块统计输入文件版本不符")
    identity = {
        "operation": operation,
        "trade_date": day,
        "target": str(target),
        "original_target_version": None,
        "rule_version": contract.RULE_VERSION,
        "classification": classification_metadata(),
        "input_paths": {key: str(path) for key, path in files.items()},
        "input_publications": publications,
        "input_checks": checks,
        "input_versions": versions,
    }
    if checkpoint.exists():
        record = json.loads(checkpoint.read_text(encoding="utf-8"))
        if record["identity"] != identity:
            raise ValueError(f"{day} 最强板块统计检查点与本次输入不符")
    else:
        if target.exists() or candidate.exists():
            raise FileExistsError(f"{day} 已有最强板块统计文件但无匹配检查点")
        record = {"identity": identity, "stage": "planned"}
        save_record(checkpoint, record)

    if record["stage"] == "planned":
        if target.exists():
            raise FileExistsError(f"{day} 最强板块统计目标已存在")
        info = _write_candidate(db, files, day, candidate)
        record.update(stage="validated", result=info)
        save_record(checkpoint, record)
    else:
        info = record["result"]
        if record["stage"] == "published":
            if stat_version(target) != info["audit_file_version"]:
                raise ValueError(f"{day} 最强板块统计目标版本已变化")
            _verify_saved(db, target, day, info)
            return target, record
        if record["stage"] != "validated":
            raise ValueError(f"{day} 最强板块统计检查点阶段无效")
        if candidate.exists():
            _verify_saved(db, candidate, day, info)

    if candidate.exists():
        if cancelled():
            raise InterruptedError(f"{day} 最强板块统计提升前取消")
        if versions != _versions(files):
            raise ValueError(f"{day} 最强板块统计计算期间输入文件已变化")
        if target.exists():
            raise FileExistsError(f"{day} 最强板块统计目标已存在")
        target.parent.mkdir(parents=True, exist_ok=True)
        assert_dc_board_candidate_can_promote(candidate, target)
        os.replace(candidate, target)
    # A crash after the rename leaves only the validated digest and the target.
    _verify_saved(db, target, day, info)
    info["audit_file_version"] = stat_version(target)
    record["stage"] = "published"
    save_record(checkpoint, record)
    return target, record
