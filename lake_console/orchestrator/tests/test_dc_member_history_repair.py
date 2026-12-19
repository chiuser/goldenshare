"""DC repair LLD §15. Small literal projections of the actual Raw, Silver and Gold inputs."""

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import dc_member_history_repair as repair
from orchestrator.defs.bootstrap import dc_member_history_repair_cli as cli
from orchestrator.defs.checks.dc_board_checks import raw_tushare_dc_member_core_check
from orchestrator.defs.checks.dc_board_silver_checks import silver_dc_member_core_check
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.tushare_download.download_errors import DownloadErrorCode
from orchestrator.tushare_download.download_models import AttemptFailure
from tests.test_daily_data_audit_dc_index import _use_source
from tests.test_daily_data_audit_evidence import _materialize
from tests.test_dc_board_checks import _MemoryDuckDB

DAY = "2026-10-20"
BOARD = "BK1124.DC"
OTHER = "BK0001.DC"
RAW, SILVER = repair.RAW, repair.SILVER
paths = repair.paths
OLD = (("20261020", BOARD, "000001.SZ", "甲"), ("20261020", OTHER, "000002.SZ", "乙"))
NEW = (OLD[0], ("20261020", BOARD, "000002.SZ", "乙"))


def noop(*args):
    pass


def fingerprint(rows):
    return hashlib.sha256(
        json.dumps(sorted(rows), ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def _write(db, path, sql):
    path.parent.mkdir(parents=True, exist_ok=True)
    db.execute(f"COPY ({sql}) TO '{path}' (FORMAT PARQUET)")


def _members(db, root, raw, day, records, *, invalid_type=False):
    fn = paths.raw_dc_member_path if raw else paths.silver_dc_member_path
    kind = "VARCHAR" if raw else "DATE"
    if invalid_type:
        kind = "INTEGER" if raw else "VARCHAR"
    expr = "day" if raw else "strptime(day,'%Y%m%d')"
    _write(
        db,
        fn(root, day),
        f"SELECT {expr}::{kind} trade_date,ts_code,con_code,name FROM (VALUES {','.join(map(str, records))}) t(day,ts_code,con_code,name)",
    )


def _inputs(db, root):
    # Project only fields consumed here. Both member schemas follow DC_MEMBER_FIELDS.
    for raw in (True, False):
        _members(db, root, raw, DAY, OLD)
    for d in ("2026-10-19", "2026-10-21"):
        _members(db, root, False, d, [(d.replace("-", ""), *NEW[1][1:])])
    _write(
        db,
        paths.silver_trade_calendar_path(root),
        """SELECT 'SSE' exchange,true is_open, d::DATE trade_date FROM (VALUES ('2026-10-19'),('2026-10-20'),('2026-10-21')) t(d)""",
    )
    idx = """SELECT DATE '2026-10-20' trade_date,ts_code,'样例' AS name,kind idx_type,'东财二级行业' AS level,'000002.SZ' leading_code,1 up_num,1 down_num
          FROM (VALUES ('BK1124.DC','概念板块'),('BK0001.DC','行业板块')) t(ts_code,kind)"""
    _write(
        db,
        paths.raw_dc_index_path(root, DAY),
        f"SELECT ts_code,'20261020' trade_date FROM ({idx})",
    )
    _write(db, paths.silver_dc_index_path(root, DAY), idx)
    _write(
        db,
        paths.silver_dc_daily_path(root, DAY),
        f"SELECT ts_code,trade_date,idx_type category,1.0::DOUBLE pct_change FROM ({idx})",
    )
    _write(
        db,
        paths.silver_stock_daily_path(root, DAY),
        """SELECT DATE '2026-10-20' trade_date,ts_code,pct_chg::DOUBLE pct_chg FROM (VALUES ('000001.SZ',-1),('000002.SZ',10)) t(ts_code,pct_chg)""",
    )
    _write(
        db,
        paths.gold_stock_limit_streak_path(root, DAY),
        """SELECT DATE '2026-10-20' trade_date,ts_code,seal_status,false is_suspended FROM (VALUES ('000001.SZ','未封板'),('000002.SZ','封板')) t(ts_code,seal_status)""",
    )


def seed(instance, day, rule):
    instance.add_dynamic_partitions(repair.cn_a_dc_member_trade_days.name, [day])
    for a, names in repair.CHECKS.items():
        result = _materialize(
            instance,
            key=a,
            partition=day,
            published={
                "dagster/row_count": rule.total,
                "goldenshare/tushare_source_fingerprint": rule.raw_fingerprint,
            },
            checks=((names[0], True),),
            fail_run=True,
        )
        assert result.success
    live = repair.delivery.scoped_evidence(instance, {day: repair.CHECKS})
    return replace(
        rule,
        raw_id=live[RAW, day].materialization.storage_id,
        silver_id=live[SILVER, day].materialization.storage_id,
    )


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path / "lake"
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp_path), temp_policy="existing_no_spill"
    ) as db:
        _inputs(db, root)
        rule = replace(
            repair.DAYS[DAY],
            total=2,
            raw_fingerprint=fingerprint(OLD),
            boards={BOARD: repair.Board(1, 1, 1, 1, 0, fingerprint(NEW))},
        )
        monkeypatch.setitem(repair.DAYS, DAY, rule)
        monkeypatch.setattr(repair.board_jobs, "sleep", noop)
        yield repair.Repair(
            root,
            tmp_path
            / "staging"
            / "dc_member_history_repair"
            / "run_id=test"
            / f"trade_date={DAY}",
            DAY,
            db,
            None,
        )


@pytest.fixture
def task(sample, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    with dg.DagsterInstance.local_temp(
        str(home), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        monkeypatch.setitem(repair.DAYS, DAY, seed(instance, DAY, sample.rule))
        sample.instance = instance
        yield sample


def prepare(task, monkeypatch):
    calls = _use_source(monkeypatch, lambda req, n: NEW)
    plan = task.prepare(repair.board_jobs.TushareDownloader.load, noop, noop)
    assert [dict(c.params) for c in calls] == [
        {"ts_code": BOARD, "trade_date": "20261020", "limit": 5000, "offset": 0}
    ] * 2
    assert task.prepare(lambda: pytest.fail("重取已完成板块"), noop, noop) == plan
    return plan


def test_pair_replay_after_replace_and_partial_registration(task, monkeypatch):
    # Project the three columns used by the original v2 ranking query.
    current = paths.silver_dc_concept_classification_path(task.root)
    projection = """SELECT 'BK1124.DC' ts_code, '概念板块' board_type,
        'eastmoney_dc_concept_classification.cn_a.{}' baseline_version"""
    _write(task.db, current, projection.format("v2"))
    plan = prepare(task, monkeypatch)
    assert plan["added"] == 1
    assert (
        plan["impact"]["classification"]
        == "eastmoney_dc_concept_classification.cn_a.v2"
    )
    assert plan["impact"]["classification_sha256"] == repair.digest({BOARD: "概念板块"})
    _write(task.db, current, projection.format("v3"))
    impact = plan["impact"]["top20"]
    assert impact["概念板块.count"] == {"before": [], "after": [[BOARD, 2, 1, 0, 1.0]]}
    assert impact["行业板块.excess"]["after"] == [[OTHER, 1, 1, 1, 1.0]]
    before = task.inspect()["targets"]
    token = plan["confirmation"]
    with pytest.raises(ValueError):
        task.publish("unconfirmed", noop)
    orig = repair.work.io._sync_directory

    def stop(path):
        orig(path)
        if path == task.targets[RAW].parent:
            raise InterruptedError

    with monkeypatch.context() as m:
        m.setattr(repair.work.io, "_sync_directory", stop)
        with pytest.raises(InterruptedError):
            task.publish(token, noop)
    assert task._files()[RAW]["status"] == "promoting"
    assert repair.work.io._digest(task.targets[SILVER]) == before[SILVER]["sha256"]
    assert repair.work.io._digest(task.targets[RAW]) == plan["layers"][RAW]
    assert task.publish(token, noop)["total"] == 3
    assert task.publish(token, noop)["files"] == plan["layers"]
    preview = task.events("preview-events", None, noop, noop)
    with pytest.raises(ValueError):
        task.events("register", token, noop, noop)
    send = task.instance.report_runless_asset_event
    sent = []

    def interrupt(e):
        send(e)
        sent.append(e)
        if len(sent) == 3:
            raise InterruptedError

    monkeypatch.setattr(task.instance, "report_runless_asset_event", interrupt)
    with pytest.raises(InterruptedError):
        task.events("register", preview["confirmation"], noop, noop)
    again = task.events("preview-events", None, noop, noop)
    assert again["preview"][DAY][RAW]["missing"] == []
    assert again["preview"][DAY][SILVER]["missing"] == [repair.CHECKS[SILVER][0]]
    task.events("register", again["confirmation"], noop, noop)
    result = task.events("verify", None, noop, noop)
    assert result["audit"] == {RAW: "complete", SILVER: "complete"}
    for a, state in result["events"][DAY].items():
        assert state["current"] > before[a]["previous"]
        assert state["missing"] == []
    done = task.events("preview-events", None, noop, noop)
    task.events("register", done["confirmation"], noop, noop)
    assert len(sent) == 4


def test_v2_ranking_excludes_codes_only_known_since_v3(sample):
    # Deliberately inject a v3-only code into this synthetic historical directory.
    # A v3 lookup would incorrectly include its style in the digest instead of null.
    db, root = sample.db, sample.root
    assert not paths.silver_dc_concept_classification_path(root).exists()
    _write(
        db,
        paths.silver_dc_index_path(root, DAY),
        """SELECT DATE '2026-10-20' trade_date,ts_code,name,'概念板块' idx_type,
                  NULL::VARCHAR AS level FROM (VALUES
                  ('BK1124.DC','毫米波概念'),('BK1771.DC','历史新低')) t(ts_code,name)""",
    )
    _members(db, root, False, DAY, [*NEW, ("20261020", "BK1771.DC", "000002.SZ", "乙")])
    db.execute(
        "CREATE TEMP TABLE additions AS SELECT 'BK1124.DC' ts_code,'000002.SZ' con_code"
    )
    impact = repair._impact(db, root, DAY, sample.rule, sample.targets[SILVER])
    assert impact["classification_sha256"] == repair.digest(
        {BOARD: "概念板块", "BK1771.DC": None}
    )
    assert impact["top20"]["概念板块.count"] == {
        "before": [],
        "after": [(BOARD, 2, 1, 0, 1.0)],
    }


def test_whitelist_inspect_and_no_side_effects(task):
    params = ["--day", DAY, "--storage", "fixture"]
    args = cli.parse(params)
    assert args.stage == "inspect"
    stage = task.root.parent / "staging"
    info = cli.execute(
        args,
        task.root,
        stage,
        task.db,
        task.instance,
        noop,
        noop,
        factory=lambda: pytest.fail("inspect download"),
    )
    assert info["requests_if_short"] == 2
    assert not stage.exists()
    for command in (
        ["publish", "--operation", "a"],
        ["register", "--operation", "a"],
        ["prepare", "--operation", "../x"],
        ["--day", "2026-11-24"],
    ):
        with pytest.raises(SystemExit):
            cli.parse(params + command)


def test_real_scope_uses_only_lld_boards():
    assert [(day, len(r.boards), r.expected) for day, r in repair.DAYS.items()] == [
        ("2026-10-20", 1, 98908),
        ("2026-11-13", 1, 104143),
        ("2026-11-26", 10, 104778),
    ]
    assert set(repair.DAYS["2026-11-26"].boards) == {
        f"BK{n}.DC"
        for n in [
            "0683",
            "0854",
            "0800",
            "0917",
            "0164",
            "0590",
            "0707",
            "0588",
            "0804",
            "0457",
        ]
    }
    assert sum(b.unpriced for b in repair.DAYS["2026-11-26"].boards.values()) == 3
    assert (
        repair.DAYS[DAY].boards[BOARD].fingerprint
        == "88ef1419832c1e1210d9dd8084ac4bec586235b5de2d27fdd13a000a0d8a288a"
    )


@pytest.mark.parametrize("raw", [True, False])
@pytest.mark.parametrize(
    "problem", ["ok", "type", "date", "duplicate", "unknown", "no_name"]
)
def test_matches_formal_core_check(sample, raw, problem):
    records = {
        "duplicate": (OLD[0], OLD[0]),
        "date": (("20261019", *NEW[0][1:]), OLD[1]),
        "unknown": (("20261020", "BK9999.DC", *NEW[0][2:]), OLD[1]),
        "no_name": ((*OLD[0][:3], ""), OLD[1]),
    }.get(problem, OLD)
    _members(sample.db, sample.root, raw, DAY, records, invalid_type=problem == "type")
    check = raw_tushare_dc_member_core_check if raw else silver_dc_member_core_check
    result = check.node_def.compute_fn.decorated_fn(
        SimpleNamespace(partition_keys=(DAY,)),
        LakeRootResource(root_path=str(sample.root)),
        _MemoryDuckDB(),
    )
    assert result.passed == (problem == "ok")
    if not raw:
        version = result.metadata.get("goldenshare/audit_file_version")
        if result.passed:
            info = paths.silver_dc_member_path(sample.root, DAY).stat()
            assert version.value == [
                info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
            ]
        else:
            assert version is None
    if result.passed:
        repair._check_files(sample.db, sample.root, DAY, sample.targets, 2)
    else:
        with pytest.raises(ValueError, match="文件检查|目录外板块"):
            repair._check_files(sample.db, sample.root, DAY, sample.targets, 2)


@pytest.mark.parametrize(
    "second",
    [
        (),
        (NEW[0], NEW[0]),
        (("20261019", *NEW[0][1:]), NEW[1]),
        ((*NEW[0][:3], "改名"), NEW[1]),
        (NEW[0], ("20261020", BOARD, "000003.SZ", "丙")),
        (("20261020", OTHER, *NEW[0][2:]), NEW[1]),
    ],
)
def test_inconsistent_or_bad_second_response_is_not_saved(sample, monkeypatch, second):
    responses = iter((NEW, second))
    calls = _use_source(monkeypatch, lambda req, n: next(responses))
    with pytest.raises(ValueError):
        repair._fetch(
            repair.board_jobs.TushareDownloader.load,
            sample.directory,
            DAY,
            sample.rule,
            noop,
            noop,
        )
    assert len(calls) == 2
    assert not (sample.directory / (BOARD + ".json")).exists()
    assert repair.read_json(sample.directory / "budget.json")["requests"] == 2


def test_terminal_page_error_and_resume_budget(sample, monkeypatch):
    def response(req, n):
        if dict(req.params)["offset"] == 0:
            return tuple(("20261020", BOARD, f"{i:06}.SZ", "示例") for i in range(5000))
        return AttemptFailure(DownloadErrorCode.PERMISSION_OR_PARAMETER)

    calls = _use_source(monkeypatch, response)

    def fetch():
        return repair._fetch(
            repair.board_jobs.TushareDownloader.load,
            sample.directory,
            DAY,
            sample.rule,
            noop,
            noop,
        )

    with pytest.raises(ValueError):
        fetch()
    assert [dict(x.params)["offset"] for x in calls] == [0, 5000]
    assert not (sample.directory / (BOARD + ".json")).exists()
    spent = repair.read_json(sample.directory / "budget.json")
    assert spent["requests"] == 2
    monkeypatch.setattr(repair.board_jobs, "DC_BOARD_MAX_REQUESTS_PER_PARTITION", 3)
    retry = _use_source(monkeypatch, lambda req, n: NEW)
    with pytest.raises(ValueError, match="请求数上限"):
        fetch()
    assert len(retry) == 1
    updated = repair.read_json(sample.directory / "budget.json")
    assert updated["deadline"] == spent["deadline"] and updated["requests"] == 3


def test_completed_board_not_refetched_after_failure(sample, monkeypatch):
    second = (OLD[1],)
    rule = replace(
        sample.rule,
        boards={
            **sample.rule.boards,
            OTHER: repair.Board(1, 0, 1, 0, 0, fingerprint(second)),
        },
    )
    it = iter((NEW, NEW, second, (), second, second))
    calls = _use_source(monkeypatch, lambda req, n: next(it))
    for ix in range(2):
        if ix == 0:
            with pytest.raises(ValueError, match="响应已变化"):
                repair._fetch(
                    repair.board_jobs.TushareDownloader.load,
                    sample.directory,
                    DAY,
                    rule,
                    noop,
                    noop,
                )
        else:
            repair._fetch(
                repair.board_jobs.TushareDownloader.load,
                sample.directory,
                DAY,
                rule,
                noop,
                noop,
            )
    assert [dict(c.params)["ts_code"] for c in calls] == [BOARD] * 2 + [OTHER] * 4


@pytest.mark.parametrize("problem", ["neighbor", "leader", "rename", "replaced"])
def test_business_evidence_can_disprove_even_stable_response(sample, problem):
    db = sample.db
    if problem == "neighbor":
        _members(db, sample.root, False, "2026-10-19", [("20261019", *OLD[1][1:])])
    if problem == "leader":
        _write(
            db,
            paths.silver_dc_index_path(sample.root, DAY),
            "SELECT 'BK1124.DC' ts_code, DATE '2026-10-20' trade_date, 1 up_num, 1 down_num,'000003.SZ' leading_code",
        )
    db.execute(
        "CREATE TEMP TABLE response(trade_date VARCHAR,ts_code VARCHAR,con_code VARCHAR,name VARCHAR)"
    )
    rows = {
        "rename": ((*NEW[0][:3], "新名"), NEW[1]),
        "replaced": (("20261020", BOARD, "000003.SZ", "丙"), NEW[1]),
    }.get(problem, NEW)
    db.executemany("insert into response values (?,?,?,?)", rows)
    with pytest.raises(ValueError, match="相邻日|领涨股|原有股票"):
        repair._validate_source(db, sample.root, DAY, sample.rule, sample.targets[RAW])


@pytest.mark.parametrize("missing", [True, False])
def test_v2_evidence_required_before_publishing(task, monkeypatch, tmp_path, missing):
    plan = prepare(task, monkeypatch)
    before = task.targets[RAW].read_bytes()
    path = tmp_path / "classification.csv"
    if not missing:
        # Keep the type counts unchanged to exercise the frozen content fingerprint.
        path.write_text(
            repair.V2.csv_path.read_text(encoding="utf-8").replace(
                "毫米波概念", "错误名称"
            ),
            encoding="utf-8",
        )
    monkeypatch.setattr(repair, "V2", replace(repair.V2, csv_path=path))
    with pytest.raises(
        FileNotFoundError if missing else ValueError,
        match="classification.csv" if missing else "分类内容与批准版本不符",
    ):
        task.publish(plan["confirmation"], noop)
    assert task.targets[RAW].read_bytes() == before


@pytest.mark.parametrize(
    "problem", ["prior", "second_file", "changed_input", "wrong_binding", "target"]
)
def test_paired_checks_before_replacing_raw(task, monkeypatch, problem):
    plan = prepare(task, monkeypatch)
    before = task.targets[RAW].read_bytes()
    second = task.directory / SILVER
    if problem == "prior":
        repair.work.checkpoint(second / "prior.json", {})
    elif problem == "second_file":
        (second / "candidate.parquet").write_bytes(
            (task.directory / RAW / "candidate.parquet").read_bytes()
        )
    elif problem == "changed_input":
        _write(
            task.db,
            paths.silver_dc_daily_path(task.root, DAY),
            f"""SELECT ts_code,trade_date,idx_type category,2.0::DOUBLE pct_change
                FROM {repair.parquet(paths.silver_dc_index_path(task.root, DAY))}""",
        )
    elif problem == "wrong_binding":
        task.instance.report_runless_asset_event(
            repair.delivery.events.AssetCheckEvaluation(
                asset_key=dg.AssetKey(SILVER),
                partition=DAY,
                check_name=repair.CHECKS[SILVER][0],
                passed=False,
                blocking=True,
            )
        )
    else:
        _members(
            task.db, task.root, False, DAY, [OLD[0], (*OLD[1][:3], "未选板块已变化")]
        )
    reason = {
        "prior": "回执",
        "second_file": "版本",
        "changed_input": "排名或分类",
        "wrong_binding": "检查未绑定最新物化",
        "target": "版本",
    }[problem]
    with pytest.raises(ValueError, match=reason):
        task.publish(plan["confirmation"], noop)
    assert task.targets[RAW].read_bytes() == before


def test_runless_check_slot_stays_occupied_after_new_normal_run(task, monkeypatch):
    # The old occupied slot predates the latest normal check. Its binding cannot mask the conflict.
    task.instance.report_runless_asset_event(
        repair.delivery.events.AssetCheckEvaluation(
            asset_key=dg.AssetKey(SILVER),
            partition=DAY,
            check_name=repair.CHECKS[SILVER][0],
            passed=True,
            blocking=True,
        )
    )
    monkeypatch.setitem(repair.DAYS, DAY, seed(task.instance, DAY, task.rule))
    assert (
        repair.delivery.scoped_evidence(task.instance, {DAY: repair.CHECKS})[
            SILVER, DAY
        ]
        .checks[repair.CHECKS[SILVER][0]]
        .evaluation.passed
    )
    with pytest.raises(ValueError, match="无运行编号检查已占用"):
        task.inspect()


def test_before_replace_and_uncertain_event_intent(task, monkeypatch):
    token = prepare(task, monkeypatch)["confirmation"]
    before = task.targets[RAW].read_bytes()

    def cancel():
        if task._files()[RAW]["status"] == "promoting":
            raise InterruptedError

    with pytest.raises(InterruptedError):
        task.publish(token, cancel)
    assert task.targets[RAW].read_bytes() == before
    task.publish(token, noop)
    preview = task.events("preview-events", None, noop, noop)

    def fail_before_send(e):
        raise InterruptedError

    monkeypatch.setattr(task.instance, "report_runless_asset_event", fail_before_send)
    with pytest.raises(InterruptedError):
        task.events("register", preview["confirmation"], noop, noop)
    with pytest.raises(ValueError, match="登记结果不确定"):
        task.events("preview-events", None, noop, noop)


def test_unselected_change_detected_even_if_layers_agree(task, monkeypatch):
    original = repair.copy_query_to_parquet

    def alter(sql, path):
        if path.parent.name == RAW:
            sql = f"""SELECT * REPLACE (CASE WHEN ts_code='BK0001.DC' THEN '其他' ELSE name END AS name) FROM ({sql})"""
        return original(sql, path)

    monkeypatch.setattr(repair, "copy_query_to_parquet", alter)
    _use_source(monkeypatch, lambda req, n: NEW)
    with pytest.raises(ValueError, match="未选板块"):
        task.prepare(repair.board_jobs.TushareDownloader.load, noop, noop)
    assert not (task.directory / "preview.json").exists()


def test_retry_charged_to_same_budget(sample, monkeypatch):
    answers = iter([AttemptFailure(DownloadErrorCode.RATE_LIMIT), NEW, NEW])
    calls = _use_source(monkeypatch, lambda req, n: next(answers))
    info = repair._fetch(
        repair.board_jobs.TushareDownloader.load,
        sample.directory,
        DAY,
        sample.rule,
        noop,
        noop,
    )
    assert len(calls) == 3 and info[BOARD]["retries"] == 1
    budget = repair.read_json(sample.directory / "budget.json")
    assert (budget["requests"], budget["retries"]) == (3, 1)


def test_inflight_writer_same_day_only(task, monkeypatch):
    def writer(d):
        return SimpleNamespace(
            tags={"dagster/partition": d},
            job_name="silver_dc_member_update_job",
            run_id="active",
        )

    monkeypatch.setattr(
        task.instance, "get_runs", lambda filters: [writer("2026-11-26")]
    )
    task._writers()
    monkeypatch.setattr(task.instance, "get_runs", lambda filters: [writer(DAY)])
    with pytest.raises(ValueError, match="运行冲突"):
        task.inspect()


def test_cancel_between_layers_resumes_only_silver(task, monkeypatch):
    plan = prepare(task, monkeypatch)

    def cancel():
        if task._files()[RAW]["status"] == "promoted":
            raise InterruptedError

    with pytest.raises(InterruptedError):
        task.publish(plan["confirmation"], cancel)
    first = task.targets[RAW].stat()
    assert task._files()[SILVER]["status"] == "validated"
    assert task.publish(plan["confirmation"], noop)["total"] == 3
    assert task.targets[RAW].stat().st_ino == first.st_ino
