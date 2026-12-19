"""Validate the registry and its command against a disposable PostgreSQL cluster."""

import json
import os
import secrets
import subprocess
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import dagster as dg
import psycopg2
import pytest
from psycopg2.extensions import make_dsn

from orchestrator.defs import confirmed_business_facts_cli
from orchestrator.defs.assets.etf_daily import silver_etf_daily
from orchestrator.defs.checks.etf_daily_checks import (
    silver_etf_daily_basic_coverage_check,
)
from orchestrator.defs.confirmed_business_facts import (
    READ_URL,
    SHANGHAI,
    WRITE_URL,
    ConfirmedFactsError,
    Evidence,
    FactDetails,
    FactType,
    connect_confirmed_facts,
    correct_fact,
    find_effective_facts,
    list_fact_history,
    read_fact_revisions,
    read_latest_fund_trade_facts,
    record_fund_trade_fact,
    register_fact,
    resolve_fund_status,
    revoke_fact,
)
from orchestrator.defs.confirmed_business_facts_cli import main
from orchestrator.defs.daily_data_audit import jobs as audit_jobs
from orchestrator.defs.daily_data_audit.evidence import read_summary
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.jobs.etf_daily import silver_etf_daily_update_job
from orchestrator.defs.resources import (
    ConfirmedBusinessFactsResource,
    DuckDBResource,
    LakeRootResource,
)
from orchestrator.defs.run_contracts.etf_daily import (
    RAW_FUND_DAILY_CHECKS,
    SILVER_ETF_DAILY_BLOCKING_CHECKS,
)
from tests import test_etf_daily_no_trade_audit
from tests.etf_daily_test_support import basic_row, make_roots, write_basic_reference
from tests.test_etf_daily_no_trade_audit import (
    CAPTURED,
    RAW,
    SILVER,
    SSE,
    SZSE,
    _audit,
    _response,
)
from tests.test_etf_daily_no_trade_audit import (
    DAY as TRADE_DAY,
)
from tests.test_etf_daily_no_trade_audit import (
    PARTITION as TRADE_PARTITION,
)

fund_publication = test_etf_daily_no_trade_audit.publication

DAY_16 = date(2026, 11, 16)
DAY_17 = date(2026, 11, 17)
DAY_18 = date(2026, 11, 18)
ETF = "530080.SH"
LIQUIDATION = FactType.FUND_LIQUIDATION_STARTED
EVIDENCE = Evidence(
    "天弘基金", "https://example.test/fund-announcement", "test-article"
)


@pytest.fixture(scope="module")
def registry_urls():
    if os.environ.get("DG_CONFIRMED_FACTS_TEST_POSTGRES") != "1":
        pytest.skip(
            "Set DG_CONFIRMED_FACTS_TEST_POSTGRES=1 for the isolated PostgreSQL test"
        )
    pg_bin = Path("/opt/homebrew/opt/postgresql@18/bin")
    with TemporaryDirectory(prefix="dg-facts-", dir="/private/tmp") as directory:
        root = Path(directory)
        socket = root / "socket"
        socket.mkdir(mode=0o700)
        data = root / "data"
        password_file = root / "pw"
        password_file.write_text(secrets.token_urlsafe(24), encoding="utf-8")
        password_file.chmod(0o600)
        owner_password = password_file.read_text(encoding="utf-8")
        subprocess.run(
            [
                pg_bin / "initdb",
                "-D",
                data,
                "-U",
                "facts_test_owner",
                "--auth=scram-sha-256",
                f"--pwfile={password_file}",
                "--encoding=UTF8",
                "--no-locale",
            ],
            check=True,
            capture_output=True,
        )
        try:
            subprocess.run(
                [
                    pg_bin / "pg_ctl",
                    "-D",
                    data,
                    "-l",
                    root / "server.log",
                    "-o",
                    (
                        f"-c listen_addresses='' -c unix_socket_directories='{socket}' "
                        "-c unix_socket_permissions=0700 -p 55439"
                    ),
                    "-w",
                    "start",
                ],
                check=True,
                capture_output=True,
            )

            def dsn(user, password, database="goldenshare_lake_meta"):
                return make_dsn(
                    host=str(socket),
                    port=55439,
                    dbname=database,
                    user=user,
                    password=password,
                )

            bootstrap = psycopg2.connect(
                dsn("facts_test_owner", owner_password, "postgres")
            )
            try:
                bootstrap.autocommit = True
                with bootstrap.cursor() as cursor:
                    cursor.execute(
                        "SELECT current_setting('data_directory'), inet_server_addr()"
                    )
                    assert cursor.fetchone() == (str(data), None)
                    cursor.execute("CREATE DATABASE goldenshare_lake_meta")
            finally:
                bootstrap.close()

            read_password = secrets.token_urlsafe(24)
            write_password = secrets.token_urlsafe(24)
            owner = psycopg2.connect(dsn("facts_test_owner", owner_password))
            try:
                with owner, owner.cursor() as cursor:
                    cursor.execute(
                        "CREATE ROLE facts_test_reader LOGIN PASSWORD %s",
                        (read_password,),
                    )
                    cursor.execute(
                        "CREATE ROLE facts_test_writer LOGIN PASSWORD %s",
                        (write_password,),
                    )
                    ddl = (
                        Path(__file__).resolve().parents[1]
                        / "sql/create_confirmed_business_facts.sql"
                    )
                    cursor.execute(ddl.read_text(encoding="utf-8"))
                    cursor.execute(
                        """
                        GRANT SELECT ON public.confirmed_business_facts
                            TO facts_test_reader, facts_test_writer;
                        GRANT INSERT (fact_id, revision, action, subject_type, subject_key,
                            fact_type, time_precision, effective_from, effective_until, evidence, reason)
                            ON public.confirmed_business_facts TO facts_test_writer;
                        """
                    )
            finally:
                owner.close()
            yield (
                dsn("facts_test_reader", read_password),
                dsn("facts_test_writer", write_password),
            )
        finally:
            if (data / "postmaster.pid").exists():
                subprocess.run(
                    [pg_bin / "pg_ctl", "-D", data, "-m", "fast", "-w", "stop"],
                    check=True,
                    capture_output=True,
                )


@pytest.fixture
def registry(monkeypatch, registry_urls):
    monkeypatch.setenv(READ_URL, registry_urls[0])
    monkeypatch.setenv(WRITE_URL, registry_urls[1])


def _read_day(day, key=ETF):
    with connect_confirmed_facts() as db:
        return find_effective_facts(
            db,
            subject_type="etf",
            fact_types=(LIQUIDATION,),
            window_start=day,
            window_end_exclusive=date.fromordinal(day.toordinal() + 1),
            subject_keys=(key,),
        )


def test_full_day_suspension_expires_on_resumption_and_can_be_revoked(registry, capsys):
    code = "512970.SH"
    fact_type = FactType.FUND_FULL_DAY_SUSPENSION
    assert main([
        "register", "--subject-key", code, "--fact-type", fact_type.value,
        "--effective-from", DAY_16.isoformat(), "--effective-until", DAY_18.isoformat(),
        "--reason", "测试公告确认两个整日停牌",
        "--evidence", EVIDENCE.publisher, EVIDENCE.url,
    ]) == 0
    registered = json.loads(capsys.readouterr().out)
    assert registered["time_precision"] == "day"

    def active_on(day):
        with connect_confirmed_facts() as db:
            return find_effective_facts(
                db, subject_type="etf", fact_types=(fact_type,), subject_keys=(code,),
                window_start=day, window_end_exclusive=day + timedelta(days=1),
            )

    assert not active_on(DAY_16 - timedelta(days=1))
    assert active_on(DAY_16)[0].fact_id == registered["fact_id"]
    assert active_on(DAY_17)[0].revision == 1
    assert not active_on(DAY_18)
    with connect_confirmed_facts(writable=True) as db:
        revoke_fact(db, fact_id=registered["fact_id"], expected_revision=1, reason="测试撤销")
    assert not active_on(DAY_16)
    with connect_confirmed_facts() as db:
        recorded, = read_fact_revisions(
            db, ((registered["fact_id"], 1), (registered["fact_id"], 99))
        )
    assert recorded.action == "confirm" and recorded.applies_on(DAY_16)
    assert not recorded.applies_on(DAY_18)


@pytest.mark.parametrize("fund_publication", [None], indirect=True)
def test_fund_trade_registry_check_only_and_audit_refresh(registry, fund_publication, tmp_path, monkeypatch, capsys):
    instance, lake, _, report_check, raw_id, silver_id = fund_publication
    monkeypatch.setattr(
        "orchestrator.maintenance.etf_daily_no_trade_audit._now", lambda: CAPTURED.isoformat()
    )
    output = tmp_path / "capture"
    # Like the 2026-12-18 cases, neither the frozen names nor the snapshot says LOF.
    report = _audit(fund_publication, output, fetch=lambda request, timeout: _response(
        request, snapshot_name="港股精选",
    ))
    assert report["run_status"] == "complete"
    commands = ["record-fund-trade-observations", "--date", TRADE_PARTITION, "--report", str(output / "report.json")]
    writer = confirmed_business_facts_cli._write_trade_observation

    def fail_second(day, code, entries):
        if code == SSE:
            raise ConfirmedFactsError("模拟第二只提交前中断")
        return writer(day, code, entries)

    with monkeypatch.context() as patch:
        patch.setattr(confirmed_business_facts_cli, "_write_trade_observation", fail_second)
        assert main(commands, lake_root=lake) == 1
        assert [entry["status"] for entry in json.loads(capsys.readouterr().out)] == ["confirm", "failed"]
    assert main(commands, lake_root=lake) == 0
    saved = {entry["ts_code"]: entry for entry in json.loads(capsys.readouterr().out)}
    assert {code: value["status"] for code, value in saved.items()} == {SSE: "confirm", SZSE: "reused"}
    assert main(commands, lake_root=lake) == 0
    assert [entry["status"] for entry in json.loads(capsys.readouterr().out)] == ["reused", "reused"]
    with connect_confirmed_facts() as db:
        evidence = deepcopy(read_latest_fund_trade_facts(db, TRADE_DAY, [SZSE])[SZSE].evidence)
    assert evidence[-1]["close_proof"]["snapshot_close_rule"] == "szse_code_range_202603"
    assert evidence[-1]["close_proof"]["snapshot_session_ends_at"] == "15:00:00"
    evidence[-1]["close_proof"]["fund_basic_names"]["reference_fingerprint"] = "0" * 64
    with connect_confirmed_facts(writable=True) as db, pytest.raises(ConfirmedFactsError, match="版本已变化"):
        record_fund_trade_fact(db, day=TRADE_DAY, code=SZSE, evidence=evidence)

    for key, names in ((RAW, RAW_FUND_DAILY_CHECKS), (SILVER, SILVER_ETF_DAILY_BLOCKING_CHECKS)):
        for name in names:
            report_check(
                {"content_hash": report["inputs"]["raw_content_hash"]},
                key=key, check_name=name, same_run=True,
            )
    struct = dg.Definitions(
        assets=[silver_etf_daily],
        jobs=[silver_etf_daily_update_job],
        asset_checks=[silver_etf_daily_basic_coverage_check],
        resources={
            "lake_root": LakeRootResource(root_path=str(lake)),
            "duckdb": DuckDBResource(),
            "confirmed_business_facts": ConfirmedBusinessFactsResource(),
        },
    )
    instance.add_dynamic_partitions(silver_etf_daily.partitions_def.name, [TRADE_PARTITION])
    key = silver_etf_daily_basic_coverage_check.check_key
    job = struct.resolve_job_def("silver_etf_daily_update_job").get_subset(
        asset_selection=set(), asset_check_selection={key}
    )
    assert not job.asset_layer.executable_asset_keys

    original_targets = audit_jobs.targets_for_day
    monkeypatch.setattr(audit_jobs, "read_calendar", lambda _root, _day: {TRADE_DAY: True})
    monkeypatch.setattr(audit_jobs, "targets_for_day", lambda day, calendar: tuple(
        item for item in original_targets(day, calendar) if item.asset_key in {RAW, SILVER}
    ))
    monkeypatch.setattr(audit_jobs, "DEFAULT_LAKE_ROOT", str(lake))

    def daily_summary(changed):
        summary_run = audit_jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config={"ops": {"generate_data_audit_summary": {"config": {
                "business_date": TRADE_PARTITION, "changed_asset_keys": changed,
            }}}},
        )
        assert summary_run.success
        return {row["scope"]["asset_key"]: row for row in read_summary(instance, TRADE_DAY)["rows"]}

    initial = daily_summary([])
    assert [initial[key]["completeness"]["status"] for key in (RAW, SILVER)] == ["pending", "pending"]
    result = job.execute_in_process(instance=instance, partition_key=TRADE_PARTITION)
    assert not result.get_asset_materialization_events()
    evaluation, = result.get_asset_check_evaluations()
    assert evaluation.passed and evaluation.target_materialization_data.storage_id == silver_id
    value = evaluation.metadata["goldenshare/fund_daily_coverage_verification"].value
    assert (value["raw_materialization_id"], value["silver_materialization_id"]) == (raw_id, silver_id)
    assert value["no_trade_count"] == 2
    assert {ref["fact_id"] for ref in value["evidence_refs"]} == {item["fact_id"] for item in saved.values()}
    new = daily_summary([SILVER])
    for key in (RAW, SILVER):
        assert new[key]["completeness"]["status"] == "complete"
        assert new[key]["completeness"]["expected_count"] == new[key]["completeness"]["actual_count"] == 1
        assert new[key]["update"] == initial[key]["update"]

    fact_id = saved[SSE]["fact_id"]
    assert main([
        "revoke-fund-trade-observation", "--fact-id", fact_id, "--expected-revision", "1", "--reason", "核验撤销",
    ]) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == 2
    result = job.execute_in_process(instance=instance, partition_key=TRADE_PARTITION)
    evaluation, = result.get_asset_check_evaluations()
    assert not evaluation.passed
    value = evaluation.metadata["goldenshare/fund_daily_coverage_verification"].value
    assert value["no_trade_count"] == value["silver"]["pending_count"] == 1
    assert value["silver"]["samples"] == [{"ts_code": SSE, "reason_code": "trade_evidence_revoked"}]
    assert daily_summary([SILVER])[SILVER]["completeness"]["status"] == "pending"

    assert main(commands, lake_root=lake) == 1
    assert json.loads(capsys.readouterr().out)[-1]["status"] == "failed"
    with pytest.raises(SystemExit):
        main([
            "correct-fund-trade-observation", "--fact-id", fact_id, "--expected-revision", "1",
            "--report", str(output / "report.json"),
        ], lake_root=lake)
    assert "版本已变化" in capsys.readouterr().err
    assert main([
        "correct-fund-trade-observation", "--fact-id", fact_id, "--expected-revision", "2",
        "--report", str(output / "report.json"),
    ], lake_root=lake) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == 3
    with connect_confirmed_facts() as db:
        records = read_latest_fund_trade_facts(db, TRADE_DAY, [SSE, SZSE])
        assert records[SSE].revision == 3 and records[SZSE].revision == 1
        assert not read_latest_fund_trade_facts(db, TRADE_DAY + timedelta(days=1), [SSE])
        original, = read_fact_revisions(db, [(fact_id, 1)])
        assert original.evidence[0]["trade_status"] == "no_trade"

    correction = tmp_path / "traded"
    corrected_report = _audit(
        fund_publication, correction, fetch=lambda request, timeout: _response(
            request, volume=10 if request.ts_code == SSE else 0,
            amount=10 if request.ts_code == SSE else 0,
        ),
    )
    assert corrected_report["run_status"] == "complete"
    assert corrected_report["counts"]["traded"] == 1
    assert main([
        "correct-fund-trade-observation", "--fact-id", fact_id, "--expected-revision", "3",
        "--report", str(correction / "report.json"),
    ], lake_root=lake) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == 4
    result = job.execute_in_process(instance=instance, partition_key=TRADE_PARTITION)
    evaluation, = result.get_asset_check_evaluations()
    assert not evaluation.passed
    after_trade = daily_summary([SILVER])
    for key in (RAW, SILVER):
        completeness = after_trade[key]["completeness"]
        assert (completeness["status"], completeness["missing_count"]) == ("gap", 1)
        assert "待核实 0 只" in completeness["reason"]["message"]


def test_registry_history_and_fresh_retry(registry):
    initial = FactDetails(DAY_16, None, (EVIDENCE,), "公告确认 16 日起进入清算")
    with connect_confirmed_facts(writable=True) as db:
        fact = register_fact(
            db, subject_key=ETF, fact_type=LIQUIDATION, details=initial
        )
    assert fact.revision == 1 and fact.recorded_by == "facts_test_writer"
    assert not _read_day(date(2026, 11, 15))
    assert _read_day(DAY_16)[0].fact_id == fact.fact_id
    with connect_confirmed_facts(writable=True) as db:
        repeated = register_fact(
            db, subject_key=ETF, fact_type=LIQUIDATION, details=initial
        )
    assert repeated == fact

    new_details = FactDetails(DAY_18, date(2026, 11, 20), (EVIDENCE,), "公告日期更正")
    with connect_confirmed_facts(writable=True) as db:
        corrected = correct_fact(
            db, fact_id=fact.fact_id, expected_revision=1, details=new_details
        )
    assert corrected.revision == 2 and not _read_day(DAY_17)
    assert _read_day(DAY_18)[0].revision == 2
    assert not _read_day(date(2026, 11, 20))
    with connect_confirmed_facts(writable=True) as db:
        assert (
            correct_fact(
                db, fact_id=fact.fact_id, expected_revision=1, details=new_details
            ).revision
            == 2
        )
        with pytest.raises(ConfirmedFactsError, match="版本"):
            correct_fact(db, fact_id=fact.fact_id, expected_revision=1, details=initial)
    for _ in range(2):
        with connect_confirmed_facts(writable=True) as db:
            assert (
                revoke_fact(
                    db, fact_id=fact.fact_id, expected_revision=2, reason="撤销"
                ).revision
                == 3
            )
    assert not _read_day(DAY_18)
    with connect_confirmed_facts() as db:
        history = list_fact_history(db, fact_id=fact.fact_id)
        assert [(item.revision, item.action) for item in history] == [
            (3, "revoke"),
            (2, "correct"),
            (1, "confirm"),
        ]


def test_transaction_and_roles(registry, registry_urls):
    key = "159918.SZ"
    details = FactDetails(DAY_16, None, (EVIDENCE,), "隔离样本")
    with (
        pytest.raises(RuntimeError, match="interrupted"),
        connect_confirmed_facts(writable=True) as db,
    ):
        register_fact(db, subject_key=key, fact_type=LIQUIDATION, details=details)
        raise RuntimeError("interrupted before commit")
    assert not _read_day(DAY_16, key)
    with connect_confirmed_facts(writable=True) as db:
        fact = register_fact(
            db, subject_key=key, fact_type=LIQUIDATION, details=details
        )
    assert _read_day(DAY_16, key)[0].fact_id == fact.fact_id
    for url in registry_urls:
        db = psycopg2.connect(url)
        try:
            with (
                pytest.raises(psycopg2.errors.InsufficientPrivilege),
                db,
                db.cursor() as cursor,
            ):
                cursor.execute(
                    "UPDATE public.confirmed_business_facts SET reason = 'overwrite'"
                )
        finally:
            db.close()
    with (
        pytest.raises(psycopg2.errors.ReadOnlySqlTransaction),
        connect_confirmed_facts() as db,
    ):
        register_fact(
            db, subject_key="159919.SZ", fact_type=LIQUIDATION, details=details
        )


def test_cli_reads_verified_basic_and_fact(registry, tmp_path, monkeypatch, capsys):
    @contextmanager
    def isolated_duckdb(self):
        with connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=tmp_path / "duckdb")
        ) as db:
            yield db

    monkeypatch.setattr(DuckDBResource, "connect", isolated_duckdb)
    lake_root, staging_root = make_roots(tmp_path)
    reference = write_basic_reference(
        lake_root=lake_root,
        staging_root=staging_root,
        rows=[basic_row("510330.SH", list_status="L")],
    )
    reference_path = tmp_path / "reference.json"
    reference_path.write_text(reference.model_dump_json(), encoding="utf-8")
    key = "510330.SH"
    assert (
        main(
            [
                "register",
                "--subject-key",
                key,
                "--fact-type",
                str(LIQUIDATION),
                "--effective-from",
                "2026-11-16",
                "--reason",
                "隔离样本",
                "--evidence",
                "天弘基金",
                "https://example.test/test-article",
            ]
        )
        == 0
    )
    registered = json.loads(capsys.readouterr().out)
    assert registered["effective_from"] == "2026-11-16T00:00:00+08:00"
    assert (
        main(
            [
                "fund-status",
                "--subject-key",
                key,
                "--date",
                "2026-11-17",
                "--basic-reference",
                str(reference_path),
            ],
            lake_root=lake_root,
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["source_status"] == "L" and result["status"] == "清算中"
    assert result["fact"]["fact_id"] == registered["fact_id"]
    assert result["basic_reference_fingerprint"] == reference.reference_fingerprint


def test_input_validation():
    with pytest.raises(ConfirmedFactsError, match="日期"):
        FactDetails(DAY_18, DAY_17, (EVIDENCE,), "日期倒置")
    with pytest.raises(ConfirmedFactsError, match="公告"):
        FactDetails(DAY_16, None, (), "没有证据")
    with pytest.raises(ConfirmedFactsError, match="公告"):
        Evidence("", "file:///private/tmp/test")


def test_today_cannot_use_an_old_basic_reference(tmp_path, capsys):
    with pytest.raises(SystemExit) as problem:
        main(
            [
                "fund-status",
                "--subject-key",
                ETF,
                "--date",
                datetime.now(SHANGHAI).date().isoformat(),
                "--basic-reference",
                str(tmp_path / "old-snapshot.json"),
            ],
            lake_root=tmp_path,
        )
    assert problem.value.code == 1
    assert "最新已核验" in capsys.readouterr().err


def test_registered_delisting_takes_precedence_on_its_effective_date(registry):
    key = "159920.SZ"
    with connect_confirmed_facts(writable=True) as db:
        register_fact(
            db,
            subject_key=key,
            fact_type=LIQUIDATION,
            details=FactDetails(DAY_16, None, (EVIDENCE,), "清算公告"),
        )
        delisted = register_fact(
            db,
            subject_key=key,
            fact_type=FactType.FUND_DELISTED,
            details=FactDetails(DAY_18, None, (EVIDENCE,), "终止上市公告"),
        )
    with connect_confirmed_facts() as db:
        previous_day = find_effective_facts(
            db,
            subject_type="etf",
            fact_types=tuple(FactType),
            window_start=DAY_17,
            window_end_exclusive=DAY_18,
            subject_keys=(key,),
        )
        next_day = find_effective_facts(
            db,
            subject_type="etf",
            fact_types=tuple(FactType),
            window_start=DAY_18,
            window_end_exclusive=date(2026, 11, 19),
            subject_keys=(key,),
        )
    assert (
        resolve_fund_status(
            subject_key=key,
            business_date=DAY_17,
            source_status="L",
            effective_facts=previous_day,
        ).status
        == "清算中"
    )
    result = resolve_fund_status(
        subject_key=key,
        business_date=DAY_18,
        source_status="L",
        effective_facts=next_day,
    )
    assert result.status == "退市" and result.fact == delisted
