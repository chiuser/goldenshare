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
from orchestrator.defs.daily_data_audit import board_jobs, dc_index_review, jobs
from orchestrator.defs.daily_data_audit import dc_member_refresh as refresh
from orchestrator.defs.daily_data_audit import dc_member_review as review
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.tushare_download.download_errors import (
    DownloadError,
    DownloadErrorCode,
)
from orchestrator.tushare_download.download_models import AttemptFailure
from tests.test_daily_data_audit_dc_index import _use_source
from tests.test_daily_data_audit_evidence import _materialize, _summary_repo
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


def test_review_after_remount(published, files, tmp_path, monkeypatch, remount_lake):
    """Replay the five inputs with the original check versions, as on 2026-12-25."""
    from orchestrator.defs.assets.dc_board import _dc_member_rows_fingerprint
    from orchestrator.defs.io import stock_silver_publication as publication
    from orchestrator.defs.run_contracts.dc_board import (
        DC_DAILY_FIELDS,
        DC_INDEX_FIELDS,
        build_dc_board_tushare_source_snapshot,
    )
    from tests.test_daily_data_audit_dc_index import _parquet

    instance, _ = published
    # Literal Silver projections of dc_board_silver.py. Only the control board,
    # one member, one rising stock. No network request should be made.
    raw_index = {
        "ts_code": CONTROL,
        "name": "昨日涨停_含一字",
        "idx_type": "概念板块",
        "trade_date": "20261214",
        "up_num": 1,
        "down_num": 0,
        "leading_code": "000001.SZ",
    }
    raw_daily = {
        "ts_code": CONTROL,
        "name": raw_index["name"],
        "category": "概念板块",
        "trade_date": "20261214",
        "close": 100.0,
    }
    with duckdb.connect() as db:
        _parquet(
            tmp_path, db, paths.raw_dc_index_path, DAY, [raw_index], DC_INDEX_FIELDS
        )
        _parquet(
            tmp_path, db, paths.raw_dc_daily_path, DAY, [raw_daily], DC_DAILY_FIELDS
        )
        _copy(
            db,
            files["index"],
            f"""
            SELECT '{CONTROL}' ts_code, DATE '{D}' trade_date, '昨日涨停_含一字' AS name,
                NULL::VARCHAR AS "leading", '000001.SZ' leading_code, NULL::DOUBLE pct_change,
                NULL::DOUBLE leading_pct, NULL::DOUBLE total_mv, NULL::DOUBLE turnover_rate,
                1 up_num, 0 down_num, '概念板块' idx_type, NULL::VARCHAR AS "level"
        """,
        )
        for label, day in (("members", D), ("previous_members", P)):
            _copy(
                db,
                files[label],
                f"""
                SELECT DATE '{day}' trade_date, '{CONTROL}' ts_code,
                    '000001.SZ' con_code, '一' AS name
            """,
            )
    versions = {k: _identity(path) for k, path in files.items()}

    def publish_pair(label, day, fingerprint, *, passed=True, pointer=None):
        raw = "raw_tushare_dc_index" if label == "index" else review.RAW
        silver = review.INDEX if label == "index" else review.MEMBER
        version_field = (
            review.BOARD_CLASSIFICATION_FILE_VERSION
            if label == "index"
            else "audit_file_version"
        )
        _materialize(
            instance,
            key=raw,
            partition=day,
            checks=[(f"{raw}_core_check", passed)],
            published={"goldenshare/tushare_source_fingerprint": fingerprint},
        )
        event = instance.fetch_materializations(
            dg.AssetRecordsFilter(dg.AssetKey(raw), asset_partitions=[day]), limit=1
        ).records[0]
        _materialize(
            instance,
            key=silver,
            partition=day,
            checks=[(f"{silver}_core_check", True)],
            tags={
                f"dagster/input_event_pointer/{raw}": str(pointer or event.storage_id)
            },
            check_metadata={f"goldenshare/{version_field}": versions[label]},
        )

    def member_digest(day, name="一"):
        return _dc_member_rows_fingerprint(
            [
                {
                    "trade_date": day.replace("-", ""),
                    "ts_code": CONTROL,
                    "con_code": "000001.SZ",
                    "name": name,
                }
            ]
        )

    def index_digest(**changes):
        return build_dc_board_tushare_source_snapshot(
            trade_date=D, index_rows=[{**raw_index, **changes}], daily_rows=[raw_daily]
        ).source_fingerprint

    publish_pair("index", D, index_digest())
    publish_pair("members", D, member_digest(D))
    publish_pair("previous_members", P, member_digest(P))
    _materialize(
        instance,
        key=review.STREAK,
        partition=P,
        checks=[("gold_stock_limit_streak_partition_contract_check", True)],
        published={"goldenshare/audit_file_version": versions["streak"]},
        digest=hashlib.sha256(files["streak"].read_bytes()).hexdigest(),
    )
    # stock_silver_publication.stock_receipt_matches requires this run's promoted receipt.
    staging = tmp_path / "staging"
    monkeypatch.setattr(publication, "DEFAULT_LAKE_ROOT", str(tmp_path))
    monkeypatch.setattr(publication, "DEFAULT_LAKE_STAGING_ROOT", str(staging))
    quote = instance.fetch_materializations(
        dg.AssetKey(review.QUOTES), limit=1
    ).records[0]
    receipt = (
        publication.stock_silver_directory(
            staging, review.QUOTES, files["quotes"], quote.run_id
        )
        / "receipt.json"
    )
    receipt.parent.mkdir(parents=True)
    receipt.write_text(
        json.dumps(
            {
                "status": "promoted",
                "target": str(files["quotes"]),
                "candidate_identity": versions["quotes"],
                "sha256": hashlib.sha256(files["quotes"].read_bytes()).hexdigest(),
            }
        )
    )
    version = review.review_inputs(instance, DAY, PREV, datetime.now(review.SHANGHAI))[
        0
    ]
    remount_lake(tmp_path)
    assert (
        version
        == review.review_inputs(instance, DAY, PREV, datetime.now(review.SHANGHAI))[0]
    )
    run = _run(instance, tmp_path, version)
    assert run.success
    log = instance.get_records_for_run(
        run.run_id, of_type=dg.DagsterEventType.STEP_OUTPUT
    ).records
    output = (
        log[0]
        .event_log_entry.dagster_event.step_output_data.metadata[review.META]
        .value
    )
    assert output["status"] == "checked" and output["counts"]["requests"] == 0
    assert output["input_versions"] == versions and output["review_version"] == version

    from orchestrator.defs.daily_data_audit import dc_member_files

    check_members = dc_member_files._members_match

    def replace_after_read(db, path, digest):
        matched = check_members(db, path, digest)
        if path == files["previous_members"]:
            # Prove that the review rechecks the observed versions before screening.
            files["members"].touch()
        return matched

    publish_pair("previous_members", P, member_digest(P, name="二"))
    with pytest.raises(dg.Failure, match="previous_members"):
        _run(instance, tmp_path, version)
    publish_pair("previous_members", P, member_digest(P), pointer=999999)
    with pytest.raises(dg.Failure, match="previous_members"):
        _run(instance, tmp_path, version)
    publish_pair("previous_members", P, member_digest(P), passed=False)
    with pytest.raises(dg.Failure, match="previous_members"):
        _run(instance, tmp_path, version)
    publish_pair("previous_members", P, member_digest(P))
    publish_pair("index", D, index_digest(up_num=2))
    with pytest.raises(dg.Failure, match="index"):
        _run(instance, tmp_path, version)
    publish_pair("index", D, index_digest())
    original_receipt = receipt.read_bytes()
    receipt.unlink()
    with pytest.raises(dg.Failure, match="quotes"):
        _run(instance, tmp_path, version)
    receipt.write_bytes(original_receipt)
    monkeypatch.setattr(dc_member_files, "_members_match", replace_after_read)
    monkeypatch.setattr(review, "_screen", lambda *args: pytest.fail("stale review"))
    with pytest.raises(dg.Failure, match="members"):
        _run(instance, tmp_path, version)


@pytest.mark.parametrize(
    "change", ["up_num + 1 AS up_num", "'000002.SZ' AS leading_code"]
)
def test_old_index_must_match_more_than_the_board_list(tmp_path, change):
    from orchestrator.defs.assets.dc_board_silver import _dc_index_normalized_sql
    from orchestrator.defs.daily_data_audit.dc_member_files import _index_matches
    from tests.test_daily_data_audit_dc_index import _parquet

    raw = {
        "name": "甲",
        "idx_type": "概念板块",
        "ts_code": BOARD,
        "trade_date": "20261214",
        "up_num": 1,
        "down_num": 0,
        "leading_code": "000001.SZ",
    }
    daily = {
        "name": "甲",
        "category": "概念板块",
        "ts_code": BOARD,
        "trade_date": "20261214",
    }
    fingerprint = dc_index_review.build_dc_board_tushare_source_snapshot(
        trade_date=D, index_rows=[raw], daily_rows=[daily]
    ).source_fingerprint
    with duckdb.connect() as db:
        _parquet(
            tmp_path,
            db,
            paths.raw_dc_index_path,
            DAY,
            [raw],
            dc_index_review.DC_INDEX_FIELDS,
        )
        _parquet(
            tmp_path,
            db,
            paths.raw_dc_daily_path,
            DAY,
            [daily],
            dc_index_review.DC_DAILY_FIELDS,
        )
        projection = _dc_index_normalized_sql(paths.raw_dc_index_path(tmp_path, D))
        path = paths.silver_dc_index_path(tmp_path, D)
        _copy(db, path, f"SELECT * REPLACE ({change}) FROM ({projection})")
        assert not _index_matches(db, tmp_path, D, path, fingerprint)
        _copy(db, path, f"({projection}) UNION ALL ({projection})")
        assert not _index_matches(db, tmp_path, D, path, fingerprint)


def test_different_volume_is_not_a_legacy_device(files, tmp_path, remount_lake):
    path = files["previous_members"]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    record = SimpleNamespace(
        asset_materialization=SimpleNamespace(
            metadata={"goldenshare/file_sha256": dg.MetadataValue.text(digest)}
        )
    )
    source = {(review.MEMBER, P): SimpleNamespace(materialization=record)}

    def verify(expected):
        return review.checked_versions(
            None,
            None,
            tmp_path,
            {"previous_members": path},
            {"previous_members": expected},
            source,
            DAY,
            PREV,
            datetime.now(review.SHANGHAI),
        )

    old_device = _identity(path)
    remount_lake(tmp_path, 1)
    version = review.stat_version(path)
    assert verify(old_device) == {"previous_members": version}
    remount_lake(tmp_path, 2)
    with pytest.raises(dg.Failure, match="previous_members"):
        verify(version)
    record.asset_materialization.metadata["goldenshare/file_sha256"] = (
        dg.MetadataValue.text("0" * 64)
    )
    with pytest.raises(dg.Failure, match="previous_members"):
        verify(old_device)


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


def test_only_refresh_sensor_targets_both_jobs_and_respects_first_day(monkeypatch):
    from orchestrator.definitions import defs

    monkeypatch.delenv("DAGSTER_HOME", raising=False)
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    project = defs()
    dg.Definitions.validate_loadable(project)
    repo = project.get_repository_def()
    job = project.resolve_job_def("silver_dc_member_review_job")
    assert job.graph.node_names() == ["review_dc_member"]
    assert (
        jobs.daily_data_audit_summary_schedule.job_name
        == "daily_data_audit_summary_job"
    )
    sensor = repo.get_sensor_def("daily_data_audit_summary_refresh_sensor")
    assert {t.job_name for t in sensor.targets} == {"daily_data_audit_summary_job", "silver_dc_member_review_job"}
    assert sensor.minimum_interval_seconds == 600
    assert sensor.default_status == dg.DefaultSensorStatus.STOPPED
    assert sensor.tags == {
        "goldenshare/sensor_domain": "platform_observability",
        "goldenshare/sensor_target_layer": "platform",
        "goldenshare/sensor_role": "asset_update",
    }
    # §16.13 首个业务日为 15 日，14 日仅用作成分与封板名单对照。
    assert not refresh.enabled(date(2026, 12, 14))
    assert refresh.enabled(date(2026, 12, 15))
    assert refresh.enabled(date(2026, 12, 16))
    assert jobs._request(DAY, D).job_name == "daily_data_audit_summary_job"

def _audit_calendar():
    # Previous open day is Friday. The synthetic calendar is complete over the window.
    return {DAY + timedelta(days=i): (DAY + timedelta(days=i)).weekday() < 5
            for i in range(-50, 20)}


def _summary(instance, **options):
    config = jobs.SummaryConfig(business_date=D, **options)
    result = jobs.daily_data_audit_summary_job.execute_in_process(
        instance=instance,
        run_config=dg.RunConfig(ops={"generate_data_audit_summary": config}),
    )
    assert result.success
    return jobs.read_summary(instance, DAY)


def _later(instance, report, calendar):
    return refresh.next_action(instance, DAY, calendar, datetime.now(review.SHANGHAI), report)


def test_two_target_sensor_summary_and_previous_partition_only(
    published, tmp_path, files, monkeypatch
):
    instance, version = published
    calendar = _audit_calendar()
    monkeypatch.setattr(refresh, "FIRST_DAY", DAY)
    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path))
    monkeypatch.setattr(dc_index_review, "DEFAULT_LAKE_ROOT", str(tmp_path))
    monkeypatch.setattr(jobs, "read_calendar", lambda root, day: calendar)
    calls = _use_source(monkeypatch, lambda req, attempt: [_row(dict(req.params)["ts_code"])])
    report = _summary(instance)
    waiting = report["dc_member_review"]
    assert waiting["status"] == "waiting" and waiting["review_version"] == version
    assert not calls
    repo = _summary_repo()

    def tick():
        with monkeypatch.context() as m:
            # Select the fixture's business day independently of the test runner's date.
            # Keep the actual event timestamps for changes after the first summary.
            refresh_dates = jobs.audit_refresh_dates
            def calendar_for_tick(root, today):
                yesterday = today - timedelta(days=1)
                return {yesterday: False, **calendar}

            m.setattr(jobs, "read_calendar", calendar_for_tick)
            m.setattr(jobs, "audit_refresh_dates", lambda today, cal: refresh_dates(DAY + timedelta(days=1), cal))
            # Exercise real dispatch, suppress unrelated fixture asset lateness.
            m.setattr(jobs, "_report_refresh_request", lambda *args, **kwargs: None)
            m.setattr(jobs, "next_revision", lambda *args: None)
            ctx = dg.build_sensor_context(instance=instance, repository_def=repo)
            return jobs.daily_data_audit_summary_refresh_sensor.evaluate_tick(ctx)

    request, = tick().run_requests
    assert request.job_name == "silver_dc_member_review_job"
    assert request.run_key == f"silver_dc_member_review_job:{D}:{version}"
    assert request.tags["audit/business_date"] == D
    assert request.tags["audit/review_version"] == version
    result = review.silver_dc_member_review_job.execute_in_process(
        instance=instance, run_config=request.run_config, tags=request.tags,
        resources={"lake_root": LakeRootResource(root_path=str(tmp_path)), "duckdb": _MemoryDuckDB()},
    )
    assert result.success and len(calls) == 5
    update, = tick().run_requests
    assert update.job_name == "daily_data_audit_summary_job"
    assert update.run_config["ops"]["generate_data_audit_summary"]["config"]["dc_member_review_refresh"]
    assert result.run_id in update.run_key and update.run_key != request.run_key
    with monkeypatch.context() as m:
        m.setattr(jobs, "revision_report", lambda *a, **kw: pytest.fail("unrelated revision"))
        jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance, run_config=update.run_config, tags=update.tags
        )
    merged = jobs.read_summary(instance, DAY)
    section = merged["dc_member_review"]
    assert section["review_run_id"] == result.run_id
    assert section["status"] == "review" and section["counts"]["compared"] == 5
    assert section["counts"]["suspected"] == 4
    assert {k: v for k, v in report.items() if k not in ("dc_member_review", "generated_at")} == {
        k: v for k, v in merged.items() if k not in ("dc_member_review", "generated_at")
    }
    assert select_daily_audit_alerts(merged, calendar) == select_daily_audit_alerts(report, calendar)
    with monkeypatch.context() as m:
        m.setattr(review, "review_inputs", lambda *a: pytest.fail("unexpected full input query"))
        m.setattr(refresh, "_output", lambda *a: pytest.fail("unexpected output read"))
        assert not tick().run_requests

    # A concurrent older summary can obscure the result. Re-merge, never download again.
    assert result.run_id in _later(instance, report, calendar)
    other = _summary(instance, changed_asset_keys=["silver_stock_daily"])
    assert other["dc_member_review"]["review_run_id"] == result.run_id
    with monkeypatch.context() as m:
        # Other refreshes deliver their own section. They still go through the
        # common, real merge with the exact membership review run.
        m.setattr(jobs, "revision_report", lambda *a, **kw: {
            "status": "complete", "evidence": {"runs": ["revision"]},
        })
        revised = _summary(instance, revision_run_id="revision")
        assert revised["dc_member_review"]["review_run_id"] == result.run_id
        m.setattr(jobs, "_refresh_board_summary", lambda *a: {
            **revised, "board_standard_version": "new-standard",
        })
        classified = _summary(instance, changed_asset_keys=["raw_tushare_dc_index"],
                              board_confirmation_run_id="new-standard")
        assert classified["dc_member_review"]["review_run_id"] == result.run_id
        assert classified["board_standard_version"] == "new-standard"
        minute = _summary(instance, changed_asset_keys=[min(jobs.INDEX_MINUTE_ASSETS)])
        assert minute["dc_member_review"]["review_run_id"] == result.run_id

    def publish_previous(identity):
        _materialize(
            instance, key="silver_dc_member", partition=P,
            checks=[("silver_dc_member_core_check", True)],
            check_metadata={"goldenshare/audit_file_version": identity},
        )

    publish_previous(_identity(files["previous_members"]))
    assert result.run_id in _later(instance, minute, calendar)
    same = _summary(instance, dc_member_review_refresh=True)
    assert _later(instance, same, calendar) is None
    publish_previous("previous-only-change")
    assert isinstance(_later(instance, same, calendar), str)
    replaced = _summary(instance, dc_member_review_refresh=True)
    assert replaced["dc_member_review"]["status"] == "waiting"
    assert "boards" not in replaced["dc_member_review"]
    new = _later(instance, replaced, calendar)
    assert new.job_name == request.job_name and new.run_key != request.run_key
    assert len(calls) == 5


@pytest.mark.parametrize("status", ["FAILURE", "CANCELED", "SUCCESS", "STARTED"])
def test_no_resubmission_or_reuse_after_failed_incomplete_or_running_review(monkeypatch, status):
    def get_runs(*, filters, limit):
        assert limit == 1 and filters.job_name == "silver_dc_member_review_job"
        return [SimpleNamespace(run_id="later", is_finished=status != "STARTED",
                                status=dg.DagsterRunStatus[status])]

    def output(run_id, *, of_type, limit):
        assert run_id == "later" and limit == 1 and of_type == dg.DagsterEventType.STEP_OUTPUT
        return SimpleNamespace(records=[])

    instance = SimpleNamespace(get_runs=get_runs, get_records_for_run=output)
    monkeypatch.setattr(refresh, "FIRST_DAY", DAY)
    monkeypatch.setattr(review, "review_inputs", lambda *args: ("v2", {}))
    calendar = _audit_calendar()
    seen = datetime.now(review.SHANGHAI)
    prior = {"generated_at": "t", "dc_member_review": {"status": "waiting", "reason": "旧版"}}
    action = _later(instance, prior, calendar)
    assert isinstance(action, str) and "later" in action
    data = refresh.merge(instance, DAY, calendar, seen, prior)
    current = data["dc_member_review"]
    assert current["status"] == ("waiting" if status == "STARTED" else "incomplete")
    assert current["review_run_id"] == "later" and "counts" not in current
    monkeypatch.setattr(refresh, "_inputs_changed", lambda *args: {})
    assert _later(instance, data, calendar) is None


def test_missing_input_waits_without_repeat_or_touching_unrelated_requests(monkeypatch):
    def unavailable(*args):
        raise ValueError("复查输入缺少文件版本 previous_members")

    monkeypatch.setattr(review, "review_inputs", unavailable)
    calendar = _audit_calendar()
    now = datetime.now(review.SHANGHAI)
    first = {"generated_at": "t"}
    assert refresh.merge(None, DAY, calendar, now, first) is first
    monkeypatch.setattr(refresh, "FIRST_DAY", DAY)
    report = refresh.merge(None, DAY, calendar, now, first)
    assert report["dc_member_review"]["status"] == "waiting"
    assert _later(None, report, calendar) is None
    existing = [jobs._request(DAY, "other", ["silver_stock_daily"])]
    assert jobs._member_refresh(None, existing, DAY, calendar, now, first) is None
    assert len(existing) == 1

@pytest.mark.parametrize("field", ["business_date", "previous_trade_date", "review_version", "review_run_id"])
def test_wrong_output_binding_cannot_be_reused(field):
    section = {"business_date": D, "previous_trade_date": P, "review_version": "current",
               "review_run_id": "current-run", "observed_at": "now"}
    old = {**section, "status": "checked", field: "different", "counts": {"requests": 1},
           "boards": [{"code": BOARD}]}
    output = SimpleNamespace(metadata={"dc_member_review": dg.MetadataValue.json(old)})
    event = SimpleNamespace(step_output_data=output)
    record = SimpleNamespace(event_log_entry=SimpleNamespace(dagster_event=event))
    instance = SimpleNamespace(get_records_for_run=lambda *a, **kw: SimpleNamespace(records=[record]))
    merged = refresh._output(instance, "current-run", section)
    assert merged["status"] == "incomplete" and "boards" not in merged


def test_standalone_refresh_requires_a_report_and_no_other_intent(monkeypatch):
    monkeypatch.setattr(refresh, "FIRST_DAY", DAY)
    monkeypatch.setattr(jobs, "read_calendar", lambda *a: _audit_calendar())
    context = SimpleNamespace(instance=SimpleNamespace(add_run_tags=lambda *a: None), run_id="isolated")
    for previous, extra in [(None, {}), ({"rows": []}, {"changed_asset_keys": ["silver_stock_daily"]}),
                            ({"rows": []}, {"revision_run_id": "revision"})]:
        monkeypatch.setattr(jobs, "read_summary", lambda *a, saved=previous: saved)
        config = jobs.SummaryConfig(business_date=D, dc_member_review_refresh=True, **extra)
        with pytest.raises(dg.Failure, match="单独刷新东方财富板块成分"):
            jobs.generate_data_audit_summary.compute_fn.decorated_fn(context, config)


def test_completed_refresh_key_never_triggers_second_automatic_attempt(monkeypatch):
    monkeypatch.setattr(refresh, "next_action", lambda *a: "same-unit")
    requests = []
    def get_runs(*, filters, limit):
        assert limit == 1 and filters.job_name == "daily_data_audit_summary_job"
        assert filters.tags == {"dagster/run_key": "daily_data_audit_summary_job:same-unit"}
        return [SimpleNamespace(is_finished=True, run_id="failed-summary")]

    reason = jobs._member_refresh(SimpleNamespace(get_runs=get_runs), requests, DAY, {}, None, {})
    assert not requests and "failed-summary" in reason


def test_transient_evidence_error_does_not_publish_old_success(monkeypatch):
    def unreadable(*args):
        raise OSError("private path")

    monkeypatch.setattr(refresh, "FIRST_DAY", DAY)
    monkeypatch.setattr(review, "review_inputs", unreadable)
    report = {"rows": [], "dc_member_review": {"status": "checked", "boards": ["old"]}}
    updated = refresh.merge(None, DAY, _audit_calendar(), datetime.now(review.SHANGHAI), report)
    assert updated["rows"] == []
    assert updated["dc_member_review"]["status"] == "waiting"
    assert "old" not in str(updated) and "private" not in str(updated)
