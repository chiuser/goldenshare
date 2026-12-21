"""M11.5. File calculations use isolated inputs, without a running Dagster instance."""

import json

import pytest

from orchestrator.defs import paths
from orchestrator.defs.asset_guards.dc_board_strength import (
    check_result,
    validate_transfer,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import dc_board_strength as strength
from orchestrator.defs.run_contracts import asset_column_schemas as schemas

DAY = "2026-12-18"
RUN = "isolated"


def _fixture(db, path, schema, query):
    # Physical types and otherwise unused columns from the four producers' contracts.
    # Only the consumed fields have business values. This does not simulate upstream checks.
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ", ".join(f'"{c.name}" {c.type}' for c in schema)
    db.execute(f"CREATE OR REPLACE TEMP TABLE fixture ({cols})")
    db.execute(
        f"INSERT INTO fixture BY NAME SELECT DATE '{DAY}' AS trade_date, * FROM ({query})"
    )
    db.execute(copy_query_to_parquet("SELECT * FROM fixture", path))
    db.execute("DROP TABLE fixture")


@pytest.fixture
def lake(tmp_path):
    tmp = tmp_path.resolve()
    root = tmp / "lake"
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp), temp_policy="existing_no_spill"
    ) as db:
        # V3 concept codes. Labels are deliberately changed for the test date.
        _fixture(
            db,
            paths.silver_dc_index_path(root, DAY),
            schemas.SILVER_DC_INDEX_SCHEMA,
            """
            SELECT 'BK'||code||'.DC' ts_code, label AS name, kind idx_type, tier AS level,
                   leader leading_code, rises up_num, falls down_num, 99.0 pct_change
            FROM (VALUES
              ('0425','甲','概念板块',NULL,'000011.SZ',8,2),
              ('0429','乙','概念板块',NULL,'000002.SZ',2,1),
              ('0447','丙','概念板块',NULL,NULL,NULL,2),
              ('0470','丁','概念板块',NULL,NULL,1,2),
              ('0477','戊','概念板块',NULL,NULL,0,0),
              ('0480','己','概念板块',NULL,NULL,0,0),
              ('0485','空','概念板块',NULL,'000001.SZ',NULL,NULL),
              ('0490','仅停牌','概念板块',NULL,NULL,0,0),
              ('0590','未匹配','概念板块',NULL,NULL,0,0),
              ('1193','仅炸板','概念板块',NULL,NULL,1,0),
              ('0636','B股','概念板块',NULL,NULL,1,0),
              ('1683','近期解禁','概念板块',NULL,NULL,1,0),
              ('9999','新增概念','概念板块',NULL,NULL,1,0),
              ('9001','种植业','行业板块','东财二级行业',NULL,2,0),
              ('9002','改名行业','行业板块','东财二级行业',NULL,1,1),
              ('9003','非二级','行业板块','东财一级行业',NULL,1,1),
              ('9004','地域','地域板块',NULL,NULL,1,1)
            ) t(code,label,kind,tier,leader,rises,falls)
        """,
        )
        _fixture(
            db,
            paths.silver_dc_member_path(root, DAY),
            schemas.SILVER_DC_MEMBER_SCHEMA,
            """
            SELECT 'BK'||code||'.DC' ts_code, printf('%06d.SZ',unnest(ids)) con_code,
                   '成分' AS name
            FROM (VALUES
              ('0425',[1,2,3,4,5,6,7,8,11,12]), ('0429',[1,3]),
              ('0447',[2,3,4,5,6,7,8]), ('0470',[1,3,4]),
              ('0477',[1,3,4]), ('0480',[1,3,4]),
              ('0490',[11]), ('0590',[12]), ('1193',[3]),
              ('9001',[1,3]), ('9002',[1,4]), ('9003',[2]), ('9999',[2])
            ) t(code,ids)
        """,
        )
        _fixture(
            db,
            paths.silver_dc_daily_path(root, DAY),
            schemas.SILVER_DC_DAILY_SCHEMA,
            """
            SELECT 'BK'||code||'.DC' ts_code, category, pct_change
            FROM (VALUES
              ('0425','概念板块',-1), ('0429','概念板块',2), ('0447','行业板块',9),
              ('0470','概念板块',0), ('0470','行业板块',8), ('0477','概念板块',0),
              ('0480','概念板块',NULL), ('9001','行业板块',-2), ('9002','行业板块',1)
            ) t(code,category,pct_change)
        """,
        )
        _fixture(
            db,
            paths.gold_stock_limit_streak_path(root, DAY),
            schemas.GOLD_STOCK_LIMIT_STREAK_SCHEMA,
            """
            SELECT printf('%06d.SZ',i) ts_code, i=11 is_suspended,
                   CASE WHEN i=1 THEN '*ST样本' END AS name,
                   CASE WHEN i=1 THEN '000012.SZ' END AS source_ts_code,
                   10 AS close,10 AS up_limit,
                   CASE WHEN i IN (1,2) THEN '封板' WHEN i=3 THEN '炸板'
                        WHEN i=4 THEN '未知' WHEN i=5 THEN '证据冲突'
                        WHEN i=11 THEN '全日停牌' ELSE '未封板' END seal_status
            FROM range(1,12) t(i)
        """,
        )
        yield db, root


def _evidence(root):
    files = strength.input_paths(root, DAY)
    # IDs only exercise checkpoint binding, not Dagster event storage.
    return {
        "publications": dict(zip(files, range(1, 5), strict=True)),
        "checks": dict(zip(files, range(11, 15), strict=True)),
        "versions": {k: stat_version(v) for k, v in files.items()},
        "cancelled": lambda: False,
    }


def _run(lake, **changes):
    db, root = lake
    return strength.publish(db, root, DAY, RUN, **(_evidence(root) | changes))


def _folder(root):
    return root.parent / "lake_staging" / "dc_board_strength" / "run_id=isolated" / DAY


def test_two_rankings_and_market_scope(lake):
    db, root = lake
    target, record = _run(lake)
    info = record["result"]
    assert (
        target
        == root / "gold/board/dc_board_strength/trade_date=2026-12-18/part-000.parquet"
    )
    assert record == json.loads((_folder(root) / "checkpoint.json").read_text())
    assert record["identity"]["classification"]["reference_date"] == "2026-12-17"
    assert info["groups"] == {"概念": [10, 6], "二级行业": [2, 2]}
    assert (info["styles"], info["special"]) == (1, 1)
    assert (info["regions"], info["level_one"], info["level_three"]) == (1, 1, 0)
    assert {"ts_code": "BK9999.DC", "reason": "概念未分类"} in info["samples"]
    assert info["issues"]["概念未分类"] == info["issues"]["二级行业名称待核实"] == 1
    assert info["issues"]["无二级行业"] == 7 and info["issues"]["多个二级行业"] == 1
    assert info["sealed_without_industry"] == info["sealed_multiple_industries"] == 1
    assert info["issues"]["未知"] == info["issues"]["证据冲突"] == 1
    assert len(info["samples"]) <= 20
    assert db.execute("SHOW TABLES").fetchall() == []
    check_result(db, target, DAY, info)
    data = read_parquet(target)
    assert db.execute(
        f"SELECT DISTINCT market_traded_count,market_sealed_count FROM {data}"
    ).fetchall() == [(10, 2)]
    # f*10 - 2*n. The two 0% boards tie on all criteria other than code.
    assert db.execute(f"""SELECT name,traded_count,sealed_count,excess_numerator,
        excess_sealed_count,sealed_rank,excess_rank,pct_change,quote_missing
        FROM {data} WHERE sealed_rank IS NOT NULL ORDER BY ts_code""").fetchall() == [
        ("甲", 8, 2, 4, 0.4, 1, 2, -1, False),
        ("乙", 2, 1, 6, 0.6, 2, 1, 2, False),
        ("丙", 7, 1, -4, -0.4, 5, 6, None, True),
        ("丁", 3, 1, 4, 0.4, 3, 3, 0, False),
        ("戊", 3, 1, 4, 0.4, 4, 4, 0, False),
        ("己", 3, 1, 4, 0.4, 6, 5, None, False),
        ("种植业", 2, 1, 6, 0.6, 2, 2, -2, False),
        ("改名行业", 2, 1, 6, 0.6, 1, 1, 1, False),
    ]
    assert db.execute(f"""SELECT name,member_count,suspended_count,unmatched_count,
        unknown_count,conflict_count,reported_count_exceeds_members,leader_missing
        FROM {data} WHERE name IN ('甲','乙','丙') ORDER BY ts_code""").fetchall() == [
        ("甲", 10, 1, 1, 1, 1, False, False),
        ("乙", 2, 0, 0, 0, 0, True, True),
        ("丙", 7, 0, 0, 1, 1, None, None),
    ]
    assert (
        db.execute(f"""SELECT name,member_count,suspended_count,unmatched_count,
        traded_count,excess_numerator,leader_missing FROM {data}
        WHERE sealed_rank IS NULL AND excess_rank IS NULL ORDER BY ts_code""").fetchall()
        == [
            ("空", 0, 0, 0, 0, 0, True),
            ("仅停牌", 1, 1, 0, 0, 0, None),
            ("未匹配", 1, 0, 1, 0, 0, None),
            ("仅炸板", 1, 0, 0, 1, -2, None),
        ]
    )


@pytest.mark.parametrize("mode", ["zero", "suspended", "empty"])
def test_day_without_confirmed_seals(lake, mode):
    db, root = lake
    file = paths.gold_stock_limit_streak_path(root, DAY)
    db.execute(f"CREATE TEMP TABLE old AS SELECT * FROM {read_parquet(file)}")
    select = {
        "zero": "SELECT * REPLACE ('未封板' AS seal_status) FROM old WHERE NOT is_suspended",
        "suspended": "SELECT * FROM old WHERE is_suspended",
        "empty": "SELECT * FROM old WHERE false",
    }[mode]
    db.execute(copy_query_to_parquet(select, file))
    if mode == "zero":
        path, record = _run(lake)
        assert record["result"]["groups"] == {"概念": [10, 0], "二级行业": [2, 0]}
        check_result(db, path, DAY, record["result"])
        assert db.execute(f"""SELECT count(*), count(excess_rank),count(sealed_rank),
            max(abs(excess_numerator)) FROM {read_parquet(path)}""").fetchone() == (
            12,
            0,
            0,
            0,
        )
    else:
        with pytest.raises(ValueError, match="没有交易股票"):
            _run(lake)
        assert not paths.gold_dc_board_strength_path(root, DAY).exists()


@pytest.mark.parametrize(
    "broken",
    [
        "SELECT * FROM strength_rankings WHERE name<>'空'",
        "SELECT * REPLACE ('BK9999.DC' AS ts_code) FROM strength_rankings",
        "SELECT * REPLACE (CASE WHEN name='甲' THEN 'BK9999.DC' ELSE ts_code END AS ts_code) FROM strength_rankings",
        "SELECT * REPLACE (DATE '2026-12-17' AS trade_date) FROM strength_rankings",
        "SELECT * REPLACE (sealed_rank::BIGINT AS sealed_rank) FROM strength_rankings",
    ],
)
def test_invalid_candidate_stops_before_rename(lake, monkeypatch, broken):
    db, root = lake
    with monkeypatch.context() as m:
        m.setattr(
            strength,
            "copy_query_to_parquet",
            lambda sql, path: copy_query_to_parquet(broken, path),
        )
        with pytest.raises(ValueError, match="主键集合|物理列"):
            _run(lake)
    assert not paths.gold_dc_board_strength_path(root, DAY).exists()
    assert (
        json.loads((_folder(root) / "checkpoint.json").read_text())["stage"]
        == "planned"
    )
    target, record = _run(lake)
    check_result(db, target, DAY, record["result"])


@pytest.mark.parametrize(
    "expression",
    [
        "0 AS sealed_rank",
        "excess_rank+1 AS excess_rank",
        "coalesce(sealed_rank,1) AS sealed_rank",
        "member_count+1 AS member_count",
        "market_sealed_count+1 AS market_sealed_count",
        "traded_count AS unknown_count",
        "NULL::BIGINT AS excess_numerator",
    ],
)
def test_business_check_is_separate(lake, expression):
    db, root = lake
    target, record = _run(lake)
    path = root.parent / "broken.parquet"
    db.execute(
        copy_query_to_parquet(
            f"SELECT * REPLACE ({expression}) FROM {read_parquet(target)}", path
        )
    )
    validate_transfer(db, path, DAY, record["result"])
    with pytest.raises(ValueError, match="计数或字段|名次不连续"):
        check_result(db, path, DAY, record["result"])


def _no_compute(*args):
    pytest.fail("已核验的候选或目标不应重算")


def test_cancel_resume_replay_and_version_conflicts(lake, monkeypatch):
    db, root = lake
    with pytest.raises(InterruptedError):
        _run(lake, cancelled=lambda: True)
    assert not _folder(root).exists()
    with pytest.raises(InterruptedError):
        _run(lake, cancelled=iter([False, True]).__next__)
    candidate = _folder(root) / "part-000.parquet"
    ino = candidate.stat().st_ino
    assert not paths.gold_dc_board_strength_path(root, DAY).exists()
    monkeypatch.setattr(strength, "_prepare", _no_compute)
    target, record = _run(lake)
    assert not candidate.exists() and target.stat().st_ino == ino
    assert _run(lake) == (target, record)
    check_result(db, target, DAY, record["result"])
    before = stat_version(target)
    for key in ("checks", "publications"):
        changed = _evidence(root)[key] | {"silver_dc_member": 999}
        with pytest.raises(ValueError, match="检查点"):
            _run(lake, **{key: changed})
    with pytest.raises(FileExistsError):
        strength.publish(db, root, DAY, "other", **_evidence(root))
    assert stat_version(target) == before
    target.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="目标版本"):
        _run(lake)
    assert target.read_bytes() == b"wrong"


@pytest.mark.parametrize("tamper", [False, True])
def test_crash_after_rename(lake, monkeypatch, tamper):
    _, root = lake

    def stop(path, record):
        if record["stage"] == "published":
            raise InterruptedError
        save(path, record)

    save = strength.save_record
    with monkeypatch.context() as m:
        m.setattr(strength, "save_record", stop)
        with pytest.raises(InterruptedError):
            _run(lake)
    target = paths.gold_dc_board_strength_path(root, DAY)
    assert (
        json.loads((_folder(root) / "checkpoint.json").read_text())["stage"]
        == "validated"
    )
    monkeypatch.setattr(strength, "_prepare", _no_compute)
    if tamper:
        target.write_bytes(b"wrong")
        with pytest.raises(ValueError, match="摘要"):
            _run(lake)
        assert target.read_bytes() == b"wrong"
    else:
        before = stat_version(target)
        assert (
            _run(lake)[1]["result"]["audit_file_version"]
            == before
            == stat_version(target)
        )


@pytest.mark.parametrize("change", ["input", "target", "candidate"])
def test_file_changes_during_publication(lake, change):
    _, root = lake
    target = paths.gold_dc_board_strength_path(root, DAY)
    source = paths.silver_dc_member_path(root, DAY)
    polls = []

    def cancel():
        polls.append(True)
        if len(polls) == 2:
            if change == "input":
                source.write_bytes(b"changed")
            elif change == "target":
                target.parent.mkdir(parents=True)
                target.write_bytes(b"occupied")
            else:
                return True
        return False

    with pytest.raises(
        {"input": ValueError, "target": FileExistsError, "candidate": InterruptedError}[
            change
        ]
    ):
        _run(lake, cancelled=cancel)
    assert len(polls) == 2
    if change == "target":
        assert target.read_bytes() == b"occupied"
    else:
        assert not target.exists()
        if change == "candidate":
            (_folder(root) / "part-000.parquet").write_bytes(b"changed")
        with pytest.raises(ValueError, match="检查点|摘要"):
            _run(lake)
        assert not target.exists()


def test_physical_date_filters_all_four_inputs(lake):
    db, root = lake
    # Deliberately mix dates under one directory to detect a Hive column or code-only join.
    for path in strength.input_paths(root, DAY).values():
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE mixed AS SELECT * FROM {read_parquet(path)}"
        )
        db.execute(
            copy_query_to_parquet(
                "SELECT * FROM mixed UNION ALL SELECT * REPLACE (DATE '2026-12-17' AS trade_date) FROM mixed",
                path,
            )
        )
    target, record = _run(lake)
    check_result(db, target, DAY, record["result"])
    assert db.execute(f"""SELECT market_traded_count, member_count, sealed_count
            FROM {read_parquet(target)} WHERE name='甲'""").fetchall() == [(10, 10, 2)]


def test_stale_input_evidence_does_not_start(lake):
    _, root = lake
    kw = _evidence(root)
    paths.silver_dc_daily_path(root, DAY).write_bytes(b"changed")
    with pytest.raises(ValueError, match="输入文件版本"):
        _run(lake, **kw)
    with pytest.raises(ValueError, match="四项输入"):
        _run(lake, checks={})
    assert not _folder(root).exists()


def test_only_four_day_inputs_and_one_scan_each(lake):
    db, root = lake
    seen = []

    class Trace:
        def execute(self, sql, *args):
            seen.append(sql)
            return db.execute(sql, *args)

    polls = []
    path, record = _run((Trace(), root), cancelled=lambda: polls.append(1))
    assert len(polls) == 2
    queries = [q for q in seen if not q.strip().startswith("DROP")]
    assert len(queries) == 10
    assert sum(q.count("read_parquet(") for q in queries) == 8
    for file in strength.input_paths(root, DAY).values():
        assert sum(q.count(str(file)) for q in queries) == 1
    seen.clear()
    check_result(Trace(), path, DAY, record["result"])
    assert len(seen) == 2 and all(str(path) in q for q in seen)
