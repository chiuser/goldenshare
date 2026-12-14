"""Daily DC membership review §16. Real SQL and contracts, isolated files and transport."""

import hashlib
import json
import logging
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import dagster as dg
import duckdb
import pytest

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import dc_member_history_repair as repair
from orchestrator.defs.checks import dc_board_silver_checks as checks
from orchestrator.defs.daily_data_audit import board_jobs, jobs
from orchestrator.defs.daily_data_audit import dc_member_review as review
from orchestrator.defs.resources import LakeRootResource
from orchestrator.tushare_download.download_errors import (
    DownloadError,
    DownloadErrorCode,
)
from orchestrator.tushare_download.download_models import AttemptFailure
from tests.test_daily_data_audit_dc_index import _use_source
from tests.test_daily_data_audit_evidence import _materialize
from tests.test_dc_board_checks import _MemoryDuckDB

DAY = date(2026, 12, 14)
PREV = date(2026, 12, 11)
D, P = DAY.isoformat(), PREV.isoformat()
CONTROL = "BK1050.DC"
BOARD = "BK0001.DC"
LOG = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(board_jobs, "sleep", lambda _: None)
    monkeypatch.setattr(
        review.TushareDownloader, "load", lambda: pytest.fail("unexpected download")
    )


def _copy(db, path, sql):
    path.parent.mkdir(exist_ok=True, parents=True)
    db.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET)", [str(path)])


@pytest.fixture
def files(tmp_path, request):
    # Projections of asset_column_schemas, dc_board_silver._member SQL and
    # io/stock_limit_streak. Dates are DATE, not inferred from directory names.
    result = {
        "index": paths.silver_dc_index_path(tmp_path, D),
        "members": paths.silver_dc_member_path(tmp_path, D),
        "previous_members": paths.silver_dc_member_path(tmp_path, P),
        "quotes": paths.silver_stock_daily_path(tmp_path, D),
        "streak": paths.gold_stock_limit_streak_path(tmp_path, P),
    }
    with duckdb.connect() as db:
        _copy(
            db,
            result["index"],
            f"""
            SELECT DATE '{D}' trade_date, ts_code, name, idx_type, up_num, down_num, leading_code
            FROM (VALUES
                ('BK0001.DC','甲','概念板块',1,1,'000002.SZ'),
                ('BK0002.DC','乙','行业板块',1,1,NULL),
                ('BK0003.DC','丙','地域板块',0,0,NULL),
                ('BK0004.DC','丁','概念板块',1,1,NULL),
                ('BK0005.DC','戊','行业板块',NULL,0,'000003.SZ'),
                ('BK0006.DC','己','行业板块',0,0,NULL),
                ('BK0007.DC','庚','概念板块',1,0,'000001.SZ'),
                ('BK1050.DC','昨日涨停_含一字','概念板块',1,0,'000001.SZ')
            ) t(ts_code,name,idx_type,up_num,down_num,leading_code)
        """,
        )
        _copy(
            db,
            result["members"],
            f"""
            SELECT DATE '{D}' trade_date, ts_code, con_code, name FROM (VALUES
                ('BK0001.DC','000001.SZ','一'),
                ('BK0002.DC','000001.SZ','一'),('BK0002.DC','000002.SZ','二'),
                ('BK0004.DC','000001.SZ','一'),('BK0004.DC','000004.SZ','四'),
                ('BK0005.DC','000001.SZ','一'),
                ('BK0006.DC','000003.SZ','三'),
                ('BK0007.DC','000001.SZ','一'),('BK0007.DC','000005.SZ','五'),
                ('BK1050.DC','000001.SZ','一')
            ) t(ts_code,con_code,name)
        """,
        )
        _copy(
            db,
            result["previous_members"],
            f"""
            SELECT DATE '{P}' trade_date, ts_code, con_code
            FROM (VALUES ('BK0002.DC'),('BK0004.DC'),('BK0007.DC')) t(ts_code)
            CROSS JOIN (VALUES ('000001.SZ'),('000002.SZ'),('000003.SZ')) s(con_code)
        """,
        )
        _copy(
            db,
            result["quotes"],
            f"""
            SELECT DATE '{D}' trade_date, ts_code, pct_chg::DOUBLE pct_chg
            FROM (VALUES ('000001.SZ',1),('000002.SZ',0),('000003.SZ',-1),
                         ('000005.SZ',NULL)) t(ts_code,pct_chg)
        """,
        )
        _copy(
            db,
            result["streak"],
            f"""
            SELECT DATE '{P}' trade_date, ts_code, seal_status, sealed_days
            FROM (VALUES ('000001.SZ','封板',1),('000002.SZ','全日停牌',3),
                         ('000003.SZ','炸板',0),('000004.SZ','未知',0)) t(ts_code,seal_status,sealed_days)
        """,
        )
        if getattr(request, "param", None) == "clean":
            for key in ("index", "members"):
                db.execute(
                    f"CREATE TEMP TABLE clean_{key} AS SELECT * FROM read_parquet(?, hive_partitioning=false) "
                    "WHERE ts_code = 'BK1050.DC'",
                    [str(result[key])],
                )
                _copy(db, result[key], f"SELECT * FROM clean_{key}")
    return result


def _review(db, files, *, limit=112, seconds=600):
    plan, report = review._screen(db, files, DAY, PREV)
    budget = board_jobs._RecheckBudget(
        datetime.now(review.SHANGHAI) + timedelta(seconds=seconds), max_requests=limit
    )
    reason = review._recheck(db, DAY, plan, report, budget, LOG)
    review._finish(report, plan, budget, reason)
    return report


def _row(board, stock="000001.SZ", name="一"):
    return "20261214", board, stock, name


def test_screen_and_compare(files, monkeypatch):
    # Missing quotes (BK0004) and NULL (BK0007) are not confirmed flat.
    # Only BK0002 lost capacity because one price is known flat.
    def respond(req, attempt):
        code = dict(req.params)["ts_code"]
        return {
            CONTROL: [_row(code), _row(code, "000002.SZ", "二")],
            BOARD: [_row(code, name="新一"), _row(code, "000002.SZ", "二")],
            "BK0002.DC": [_row(code, name=" 一 "), _row(code, "000002.SZ", "二")],
            "BK0003.DC": [],
            "BK0005.DC": [],
        }[code]

    calls = _use_source(monkeypatch, respond)
    with duckdb.connect() as db:
        report = _review(db, files)
    assert [dict(c.params)["ts_code"] for c in calls] == [
        CONTROL,
        BOARD,
        "BK0002.DC",
        "BK0003.DC",
        "BK0005.DC",
    ]
    for call in calls:
        assert call.api_name == "dc_member"
        assert set(call.fields) == {"trade_date", "ts_code", "con_code", "name"}
        assert dict(call.params) == {
            "ts_code": dict(call.params)["ts_code"],
            "trade_date": "20261214",
            "offset": 0,
            "limit": 5000,
        }
    assert report["status"] == "review"
    assert report["counts"] == {
        "suspected": 4,
        "planned": 5,
        "excess": 1,
        "compared": 5,
        "failed": 0,
        "unstarted": 0,
        "changed": 3,
        "unresolved": 1,
        "requests": 5,
        "retries": 0,
    }
    assert report["reason_counts"] == {
        "empty": 1,
        "missing_leader": 2,
        "shrunk": 1,
        "too_few": 1,
    }
    assert report["samples"]["excess"] == ["BK0006.DC"]
    assert report["control"] == {
        "available": True,
        "local": {"not_confirmed": 0, "absent": 0},
        "source": {"not_confirmed": 1, "absent": 0},
    }
    _, first, second, empty, removed = report["boards"]
    assert (first["added"], first["renamed"], first["removed"]) == (1, 1, 0)
    assert (second["local_count"], second["previous_count"], second["flat"]) == (
        2,
        3,
        1,
    )
    assert second["status"] == "unresolved"
    assert empty["status"] == "both_empty" and empty["local_count"] == 0
    assert removed["removed"] == 1 and removed["status"] == "changed"


@pytest.mark.parametrize("mode", ["clean", "no_control", "excess", "control_diff"])
def test_zero_network_does_not_always_mean_clean(files, mode):
    with duckdb.connect() as db:
        _copy(
            db,
            files["index"],
            f"""
            SELECT DATE '{D}' trade_date, '{BOARD if mode == "no_control" else CONTROL}' ts_code,
              '示例' AS name, '概念板块' idx_type, {int(mode != "excess")} up_num,
              0 down_num, NULL::VARCHAR leading_code
        """,
        )
        if mode == "control_diff":
            _copy(
                db,
                files["streak"],
                f"""
                SELECT DATE '{P}' trade_date,'000002.SZ' ts_code,'封板' seal_status
            """,
            )
        report = _review(db, files)
    assert report["status"] == ("checked" if mode == "clean" else "review")
    assert report["counts"]["requests"] == report["counts"]["planned"] == 0
    if mode == "control_diff":
        assert report["control"]["local"] == {"absent": 1, "not_confirmed": 1}


def test_control_is_only_requested_once_and_dual_empty_with_unknown_counts(
    files, monkeypatch
):
    with duckdb.connect() as db:
        _copy(
            db,
            files["index"],
            f"""
            SELECT DATE '{D}' trade_date, ts_code, '样例' AS name, '概念板块' idx_type,
                   up_num, 0 down_num, NULL::VARCHAR leading_code
            FROM (VALUES ('BK1050.DC',2),('BK0003.DC',NULL)) t(ts_code,up_num)
        """,
        )
        calls = _use_source(monkeypatch, lambda r, n: [])
        report = _review(db, files)
    assert len(calls) == report["counts"]["suspected"] == 2
    assert report["boards"][1]["status"] == "unresolved"


@pytest.mark.parametrize(
    "case",
    [
        "wrong_day",
        "wrong_board",
        "blank",
        "null_name",
        "number_name",
        "duplicate",
        "repeat_page",
        "cancel",
    ],
)
def test_bad_response_rejects_whole_board_then_continues(files, monkeypatch, case):
    def respond(req, attempt):
        params = dict(req.params)
        if params["ts_code"] != CONTROL:
            return [_row(params["ts_code"])]
        if case == "repeat_page" and not params["offset"]:
            return [_row(CONTROL, f"{n:06}.SZ") for n in range(5000)]
        if case == "cancel":
            return AttemptFailure(DownloadErrorCode.CANCELLED)
        return {
            "wrong_day": [("20261211", CONTROL, "000001.SZ", "一")],
            "wrong_board": [_row(BOARD)],
            "blank": [_row(CONTROL, name=" ")],
            "null_name": [_row(CONTROL, name=None)],
            "number_name": [_row(CONTROL, name=100)],
            "duplicate": [_row(CONTROL), _row(CONTROL)],
            "repeat_page": [_row(CONTROL)],
        }[case]

    calls = _use_source(monkeypatch, respond)
    with duckdb.connect() as db:
        report = _review(db, files)
    assert report["status"] == "incomplete"
    assert report["counts"]["failed"] == 1 and report["counts"]["compared"] == 4
    assert report["boards"][0]["status"] == "failed"
    assert "source" not in report["control"]
    if case == "repeat_page":
        assert [dict(r.params)["offset"] for r in calls[:2]] == [0, 5000]


@pytest.mark.parametrize("stop", ["full_page", "retry", "timeout", "config"])
def test_budget_distinguishes_unstarted_from_failed(files, monkeypatch, stop):
    def respond(req, n):
        if stop == "retry":
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        return [_row(CONTROL, f"{i:06}.SZ") for i in range(5000)]

    calls = _use_source(monkeypatch, respond)
    if stop == "config":

        def fail_load():
            raise DownloadError(DownloadErrorCode.CONFIGURATION)

        monkeypatch.setattr(review.TushareDownloader, "load", fail_load)
    with duckdb.connect() as db:
        report = _review(db, files, limit=1, seconds=44 if stop == "timeout" else 600)
    attempted = int(stop in ("full_page", "retry"))
    assert report["status"] == "incomplete"
    assert (
        len(calls)
        == report["counts"]["requests"]
        == report["counts"]["failed"]
        == attempted
    )
    assert report["counts"]["compared"] == 0
    assert report["counts"]["unstarted"] == 5 - attempted
    assert report["samples"]["unstarted"][0] == (BOARD if attempted else CONTROL)


def test_peak_does_not_send_request_113(files, monkeypatch):
    def respond(req, n):
        code = dict(req.params)["ts_code"]
        if code == CONTROL and n == 1:
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        if code == "BK0110.DC":
            return [_row(code, f"{i:06}.SZ") for i in range(5000)]
        return [_row(code)]

    calls = _use_source(monkeypatch, respond)
    with duckdb.connect() as db:
        # Duplicate request for the control consumes the second slot. A full
        # page at request 112 must not cause a 113th call or partial comparison.
        _copy(
            db,
            files["index"],
            f"""
            SELECT DATE '{D}' trade_date, 'BK' || lpad(i::VARCHAR,4,'0') || '.DC' ts_code,
                   '峰值样例' AS name, '行业板块' idx_type, 3 up_num, 0 down_num,
                   NULL::VARCHAR leading_code
            FROM (SELECT * FROM range(1,141) UNION ALL SELECT 1050) t(i)
        """,
        )
        report = _review(db, files)
    assert report["counts"]["requests"] == len(calls) == 112
    assert report["counts"]["retries"] == 1
    assert report["counts"]["failed"] == 1
    assert report["counts"]["compared"] == 110 and report["counts"]["unstarted"] == 30
    assert (
        len(report["samples"]["unstarted"])
        == len(report["samples"]["differences"])
        == 20
    )
    assert report["boards"][-1]["code"] == "BK0110.DC"
    assert report["boards"][-1]["status"] == "failed"
    budget = board_jobs._RecheckBudget(
        datetime.now(review.SHANGHAI) + timedelta(seconds=600)
    )
    assert budget.max_requests == 1200


def _identity(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def _member_check(root, day):
    return checks.silver_dc_member_core_check.node_def.compute_fn.decorated_fn(
        SimpleNamespace(partition_keys=(day,)),
        LakeRootResource(root_path=str(root)),
        _MemoryDuckDB(),
    )


def test_replacement_during_check_does_not_change_production_conclusion(
    files, tmp_path, monkeypatch
):
    versions = iter([[1, 2, 3, 4, 5], [1, 3, 3, 4, 5]])
    monkeypatch.setattr(checks, "stat_version", lambda path: next(versions))
    outcome = _member_check(tmp_path, D)
    assert outcome.passed and "goldenshare/audit_file_version" not in outcome.metadata


@pytest.fixture
def published(tmp_path, files):
    home = tmp_path / "dg"
    home.mkdir()
    with dg.DagsterInstance.local_temp(
        str(home), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        # Use the actual member check, dynamic file versions and native Dagster
        # input pointer. Other producers are replaced at the audited metadata boundary.
        check = _member_check(tmp_path, D)
        assert check.passed
        partitions = dg.StaticPartitionsDefinition([D])

        @dg.asset(name="raw_tushare_dc_member", partitions_def=partitions)
        def raw():
            return dg.MaterializeResult(metadata={"goldenshare/file_sha256": "raw-one"})

        @dg.asset(name="silver_dc_member", deps=[raw], partitions_def=partitions)
        def member():
            return dg.MaterializeResult()

        @dg.asset_check(
            asset=raw,
            name="raw_tushare_dc_member_core_check",
            partitions_def=partitions,
        )
        def raw_check():
            return dg.AssetCheckResult(passed=True)

        @dg.asset_check(
            asset=member, name="silver_dc_member_core_check", partitions_def=partitions
        )
        def silver_check():
            return check

        dg.materialize(
            [raw, member, raw_check, silver_check], instance=instance, partition_key=D
        )
        versions = {k: _identity(path) for k, path in files.items()}
        _materialize(
            instance,
            key="silver_dc_member",
            partition=P,
            checks=[("silver_dc_member_core_check", True)],
            check_metadata={
                "goldenshare/audit_file_version": versions["previous_members"]
            },
        )
        _materialize(
            instance,
            key="silver_dc_index",
            partition=D,
            checks=[("silver_dc_index_core_check", True)],
            check_metadata={
                "goldenshare/audit_board_classification_file_version": versions["index"]
            },
        )
        _materialize(
            instance,
            key="gold_stock_limit_streak",
            partition=P,
            checks=[("gold_stock_limit_streak_partition_contract_check", True)],
            published={"goldenshare/audit_file_version": versions["streak"]},
        )
        _materialize(
            instance,
            key="silver_stock_daily",
            partition=D,
            legacy_checks=True,
            published={"goldenshare/audit_file_version": versions["quotes"]},
            checks=[
                (f"silver_stock_daily_{suffix}_check", True)
                for suffix in (
                    "contract",
                    "key_integrity",
                    "value_domain",
                    "lifecycle_coverage",
                    "tradable_universe",
                    "partition_allowed",
                )
            ],
        )
        payload = ["dc_member_review_v1", D, P, sorted(versions.items())]
        expected = hashlib.sha256(
            json.dumps(payload, separators=(",", ":")).encode()
        ).hexdigest()
        yield instance, expected


def _run(instance, root, version):
    return review.silver_dc_member_review_job.execute_in_process(
        instance=instance,
        resources={
            "lake_root": LakeRootResource(root_path=str(root)),
            "duckdb": _MemoryDuckDB(),
        },
        run_config={
            "ops": {
                "review_dc_member": {
                    "config": {
                        "business_date": D,
                        "previous_trade_date": P,
                        "review_version": version,
                    }
                }
            }
        },
    )


@pytest.mark.parametrize(
    "files, expected, requests",
    [("clean", "checked", 0), ("mixed", "review", 5), ("mixed", "incomplete", 5)],
    indirect=["files"],
)
def test_job_reads_one_batch_and_records_only_metadata(
    published, tmp_path, files, monkeypatch, expected, requests
):
    instance, version = published
    observed = []
    read = review.load_partition_evidence

    def track(instance, targets, day, at):
        observed.append((len(targets), sum(len(t.check_names) for t in targets)))
        return read(instance, targets, day, at)

    monkeypatch.setattr(review, "load_partition_evidence", track)

    def respond(req, attempt):
        code = dict(req.params)["ts_code"]
        if expected == "incomplete" and code == BOARD:
            return AttemptFailure(DownloadErrorCode.PERMISSION_OR_PARAMETER)
        return [_row(code)]

    calls = _use_source(monkeypatch, respond) if requests else []
    before = {k: _identity(p) for k, p in files.items()}
    run = _run(instance, tmp_path, version)
    assert run.success and observed == [(6, 11)] and len(calls) == requests
    assert not run.get_asset_materialization_events()
    assert {k: _identity(p) for k, p in files.items()} == before
    records = instance.get_records_for_run(
        run.run_id, of_type=dg.DagsterEventType.STEP_OUTPUT
    ).records
    assert len(records) == 1
    output = (
        records[0]
        .event_log_entry.dagster_event.step_output_data.metadata["dc_member_review"]
        .value
    )
    assert output["review_version"] == version
    assert output["review_run_id"] == run.run_id
    assert (output["business_date"], output["previous_trade_date"]) == (D, P)
    assert output["counts"]["requests"] == requests and output["status"] == expected
    assert output["counts"]["failed"] == int(expected == "incomplete")
    assert output["input_versions"] == before
    assert "isolated-token" not in json.dumps(output)
    assert instance.get_run_by_id(run.run_id).tags["audit/review_version"] == version


def test_native_versions_and_failed_or_replaced_inputs(published, files, tmp_path):
    instance, version = published

    def current():
        return review.review_inputs(instance, DAY, PREV, datetime.now(review.SHANGHAI))[
            0
        ]

    assert current() == version
    with pytest.raises(dg.Failure, match="输入已换版"):
        _run(instance, tmp_path, "stale")

    # Same checks, new raw event: a previously published member file is now stale.
    _materialize(
        instance,
        key="raw_tushare_dc_member",
        partition=D,
        digest="raw-two",
        checks=[("raw_tushare_dc_member_core_check", True)],
    )
    with pytest.raises(ValueError, match="最新原始层"):
        current()

    _materialize(
        instance,
        key="silver_dc_member",
        partition=D,
        published={
            "goldenshare/raw_sha256": "raw-one",
            "goldenshare/audit_file_version": _identity(files["members"]),
        },
        checks=[("silver_dc_member_core_check", True)],
    )
    with pytest.raises(ValueError, match="最新原始层"):
        current()
    # Use the actual repair event producer against the temporary Dagster instance.
    path = files["members"]
    receipt = {
        "target": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "after": _identity(path),
        "result": {
            "day": D,
            "total": 10,
            "raw_sha256": "raw-two",
            "input": "isolated",
            "previous": 1,
            "counts": {},
            "observations": [],
        },
    }
    instance.report_runless_asset_event(
        repair._event(D, "silver_dc_member", receipt, repair.delivery.MATERIALIZE, None)
    )
    event = instance.fetch_materializations(
        dg.AssetRecordsFilter(dg.AssetKey("silver_dc_member"), asset_partitions=[D]),
        limit=1,
    ).records[0]
    assert not event.run_id
    with pytest.raises(ValueError, match="silver_dc_member"):
        current()
    instance.report_runless_asset_event(
        repair._event(
            D, "silver_dc_member", receipt, "silver_dc_member_core_check", event
        )
    )
    assert current() == version

    def prior(meta, passed=True):
        _materialize(
            instance,
            key="silver_dc_member",
            partition=P,
            check_metadata=meta,
            checks=[("silver_dc_member_core_check", passed)],
        )

    prior({})
    with pytest.raises(ValueError, match="缺少文件版本"):
        current()
    identity = _identity(files["previous_members"])
    prior({"goldenshare/audit_file_version": identity}, passed=False)
    with pytest.raises(ValueError, match="2026-12-11 silver_dc_member"):
        current()
    prior({"goldenshare/audit_file_version": identity})
    assert current() == version
    path = files["previous_members"]
    path.touch()
    assert _identity(path) != identity
    with pytest.raises(dg.Failure, match="previous_members"):
        _run(instance, tmp_path, version)
    prior({"goldenshare/audit_file_version": _identity(path)})
    assert current() != version


def test_file_change_during_download_invalidates_output(
    published, files, tmp_path, monkeypatch
):
    instance, version = published

    def respond(req, attempt):
        if dict(req.params)["ts_code"] == CONTROL:
            files["quotes"].touch()
        return []

    _use_source(monkeypatch, respond)
    with pytest.raises(dg.Failure, match="quotes"):
        _run(instance, tmp_path, version)


def test_merged_evidence_rejects_unbound_or_missing_check(published):
    instance, _ = published
    _materialize(
        instance,
        key="silver_stock_daily",
        partition=D,
        checks=[("silver_stock_daily_contract_check", True)],
    )
    # Do not borrow the five other checks from the previous materialization.
    with pytest.raises(ValueError, match="silver_stock_daily"):
        review.review_inputs(instance, DAY, PREV, datetime.now(review.SHANGHAI))


def test_independent_job_is_not_automated():
    defs = dg.Definitions(
        jobs=[review.silver_dc_member_review_job],
        resources={
            "lake_root": LakeRootResource(root_path="/unused"),
            "duckdb": _MemoryDuckDB(),
        },
    )
    dg.Definitions.validate_loadable(defs)
    job = defs.resolve_job_def("silver_dc_member_review_job")
    assert job.graph.node_names() == ["review_dc_member"]
    assert (
        jobs.daily_data_audit_summary_schedule.job_name
        == "daily_data_audit_summary_job"
    )
    assert (
        jobs.daily_data_audit_summary_refresh_sensor.job_name
        == "daily_data_audit_summary_job"
    )
