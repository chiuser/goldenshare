from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote

from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from typer.testing import CliRunner

from test_etf_realtime_monitor_runtime import Clock, SPEC, bars, history, monitor_redis, snapshot, synthetic_baseline

from src.cli import app
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.models.ops.etf_minute_monitor_archive import (
    EtfMinuteMonitorDayArchive,
    EtfMinuteMonitorDecisionArchive,
    EtfMinuteMonitorDeliveryArchive,
)
from src.ops.services.etf_realtime_monitor.archive import ArchiveResult, archive_trade_date
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
from src.ops.services.etf_realtime_monitor.feishu import DeliveryReceipt
from src.ops.services.etf_realtime_monitor.runner import MonitorRunner, _end_time
from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, configure_realtime_watchlist


MODELS = (EtfMinuteMonitorDayArchive, EtfMinuteMonitorDecisionArchive, EtfMinuteMonitorDeliveryArchive)
BAR_ARCHIVE = "etf_realtime_minute_bar_archive"


def load_migration(name):
    spec = spec_from_file_location(
        name, Path(__file__).resolve().parents[1] / "alembic" / "versions" / f"{name}.py",
    )
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


MIGRATION = load_migration("20261207_000194_add_etf_minute_monitor_archive")
DROP_BAR_MIGRATION = load_migration("20261207_000195_drop_etf_minute_bar_archive")
EXACT_AMOUNT = Decimal("500.0123456789")


@pytest.fixture(scope="module")
def archive_database():
    if not (port := os.environ.get("GOLDENSHARE_ETF_ARCHIVE_TEST_PG_PORT")):
        pytest.skip("需要独立回环 PostgreSQL 测试库与临时表空间目录")
    engine = create_engine(f"postgresql+psycopg://postgres@127.0.0.1:{int(port)}/etf_archive_test")
    try:
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT current_database()")) == "etf_archive_test"
            conn.execute(text("CREATE SCHEMA ops"))
            conn.execute(text("CREATE SCHEMA core_serving"))
            TradeCalendar.__table__.create(conn)
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            with pytest.raises(RuntimeError, match="gs_raw_cold_hdd"):
                MIGRATION.upgrade()
            assert inspect(conn).get_table_names(schema="ops") == []
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("CREATE TABLESPACE gs_raw_cold_hdd LOCATION '/tmp/gs-etf-archive-hdd'")
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            MIGRATION.upgrade()
            DROP_BAR_MIGRATION.upgrade()
        yield engine
    finally:
        engine.dispose()


def test_migration_tables_primary_indexes_and_toast_are_in_the_archive_tablespace(archive_database):
    with archive_database.connect() as conn:
        expected_tables = {model.__tablename__ for model in MODELS}
        inspector = inspect(conn)
        assert set(inspector.get_table_names(schema="ops")) == expected_tables
        parts = conn.execute(text("""
            SELECT c.relname, heaps.relname, c.relkind, s.spcname, pg_relation_filepath(c.oid)
            FROM pg_class heaps
            JOIN pg_namespace n ON n.oid = heaps.relnamespace
            JOIN pg_class c ON c.oid = heaps.oid OR c.oid = heaps.reltoastrelid
                OR c.oid IN (SELECT indexrelid FROM pg_index WHERE indrelid IN (heaps.oid, heaps.reltoastrelid))
            JOIN pg_tablespace s ON s.oid = c.reltablespace
            WHERE n.nspname = 'ops' AND heaps.relname = ANY(:expected)
        """), {"expected": list(expected_tables)}).all()
        assert {row[1] for row in parts if row[2] == "r"} == expected_tables
        assert sum(row[0].startswith("pk_") for row in parts) == 3
        assert sum(row[2] == "t" for row in parts) >= 3
        assert all(row[3] == "gs_raw_cold_hdd" and row[4].startswith("pg_tblspc/") for row in parts)
        for model in MODELS:
            assert {col["name"] for col in inspector.get_columns(model.__tablename__, schema="ops")} == {
                col.name for col in model.__table__.columns
            }


def test_drop_bar_archive_preserves_legacy_evidence_and_refuses_external_dependencies(archive_database):
    day = date(2026, 11, 27)
    end = _end_time(day, MINUTES[0])
    with archive_database.connect() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            DROP_BAR_MIGRATION.downgrade()
        conn.execute(EtfMinuteMonitorDayArchive.__table__.insert().values(
            trade_date=day, source_mode="live", coverage="complete", baseline_id="legacy-baseline",
            monitor_revision=1, immutable_digest="legacy-immutable", digest="legacy-digest",
            bar_count=1, decision_count=1, delivery_count=1, evidence={"version": 1},
            archived_at=end, updated_at=end,
        ))
        conn.execute(EtfMinuteMonitorDecisionArchive.__table__.insert().values(
            trade_date=day, minute_end=end, deadline_at=end, decided_at=end, source_state="complete",
            settlement="complete", evidence={"amounts": {"510300.SH": str(EXACT_AMOUNT)}}, late={},
        ))
        conn.execute(EtfMinuteMonitorDeliveryArchive.__table__.insert().values(
            trade_date=day, minute_end=end, target_ref="live", status="accepted", accepted_at=end,
            monitor_revision=1, card_sha256="legacy-card", evidence={"attempts": [{"status": "accepted"}]},
        ))
        insert_quote = text("""
            INSERT INTO ops.etf_realtime_minute_bar_archive
                (trade_date, freq, minute_end, ts_code, amount_yuan, received_at, published_at, source_api)
            VALUES (:trade_date, :freq, :minute_end, :ts_code, :amount_yuan, :received_at, :published_at, :source_api)
        """)
        conn.execute(insert_quote, {"trade_date": day, "freq": "1min", "minute_end": end, "ts_code": "510300.SH",
                                    "amount_yuan": EXACT_AMOUNT, "received_at": end, "published_at": end,
                                    "source_api": "rt_etf_min"})
        read_quote = text("""
            SELECT trade_date, freq, minute_end, ts_code, amount_yuan, received_at, published_at, source_api
            FROM ops.etf_realtime_minute_bar_archive WHERE trade_date = :day
        """)
        saved_quote = dict(conn.execute(read_quote, {"day": day}).mappings().one())
        before = [conn.execute(select(model.__table__).where(model.trade_date == day)).one() for model in MODELS]

        conn.execute(text("CREATE VIEW ops.archive_test_dependency AS SELECT ts_code FROM ops.etf_realtime_minute_bar_archive"))
        with pytest.raises(DBAPIError) as exc:
            with conn.begin_nested(), Operations.context(MigrationContext.configure(conn)):
                DROP_BAR_MIGRATION.upgrade()
        assert exc.value.orig.sqlstate == "2BP01"
        assert inspect(conn).has_table(BAR_ARCHIVE, schema="ops")
        conn.execute(text("DROP VIEW ops.archive_test_dependency"))

        with Operations.context(MigrationContext.configure(conn)):
            DROP_BAR_MIGRATION.upgrade()
        assert not inspect(conn).has_table(BAR_ARCHIVE, schema="ops")
        assert [conn.execute(select(model.__table__).where(model.trade_date == day)).one() for model in MODELS] == before

        with Operations.context(MigrationContext.configure(conn)):
            DROP_BAR_MIGRATION.downgrade()
        assert conn.execute(read_quote, {"day": day}).one_or_none() is None
        conn.execute(insert_quote, saved_quote)
        assert conn.execute(read_quote, {"day": day}).mappings().one() == saved_quote
        spaces = conn.execute(text("""
            SELECT t.spcname FROM pg_class c JOIN pg_tablespace t ON t.oid = c.reltablespace
            WHERE c.oid IN ('ops.etf_realtime_minute_bar_archive'::regclass,
                            'ops.pk_etf_realtime_minute_bar_archive'::regclass)
        """)).scalars().all()
        assert spaces == ["gs_raw_cold_hdd", "gs_raw_cold_hdd"]


def test_archive_full_day_is_atomic_idempotent_and_retains_late_evidence(
    archive_database, monitor_redis, history, monkeypatch, tmp_path,
):
    # The test calendar is authoritative and explicitly opens its synthetic previous day.
    day = datetime.now(CN_TIMEZONE).date() - timedelta(days=1)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=day + timedelta(days=1))
    end = datetime.combine(day, time(9, 31), CN_TIMEZONE)
    close = datetime.combine(day, time(15, 5), CN_TIMEZONE)
    first_archive = datetime.combine(day + timedelta(days=3), time.min, CN_TIMEZONE)
    state_expiry = datetime.combine(day + timedelta(days=7), time.min, CN_TIMEZONE)
    sessions = sessionmaker(archive_database)
    with sessions.begin() as session:
        session.add_all([TradeCalendar(exchange="SSE", trade_date=day, is_open=True),
                         TradeCalendar(exchange="SSE", trade_date=day - timedelta(days=1), is_open=False)])
    monitor = MonitorStateStore(monitor_redis, prefix="rt:etf:monitor:live", target="live", day=day, spec=SPEC)

    def archive(when=first_archive, store=monitor, factory=sessions):
        return archive_trade_date(day, session_factory=factory, monitor=store, now=when)

    waiting = archive(close - timedelta(minutes=6))
    assert (waiting.status, waiting.reason) == ("waiting", "before_market_close")
    closed_monitor = Mock(day=day - timedelta(days=1), target="live")
    assert archive_trade_date(closed_monitor.day, session_factory=sessions,
                              monitor=closed_monitor, now=close).status == "market_closed"
    closed_monitor.read_completed_day.assert_not_called()

    # Only decision state is written to Redis, and the first archive occurs after quote retention.
    last_code = SPEC.codes[-1]
    clock = Clock(end)

    def read_at_cutoff(date, freq, minute_end):
        # Simulate original publication times without changing the real Redis quote contract.
        if minute_end == end:
            return snapshot(bars(minute_end, SPEC.codes[:-1], overrides={"510300.SH": EXACT_AMOUNT}))
        return snapshot(bars(minute_end))

    runner = MonitorRunner(monitor, read_at_cutoff, clock=clock, wait=timedelta(seconds=10),
                           delivery_age=timedelta(seconds=60), baseline=synthetic_baseline(history, day),
                           first_delivery_end=end)
    assert monitor.acquire("archive-test-producer", clock(), close)
    for minute in MINUTES:
        clock.value = _end_time(day, minute) + timedelta(seconds=10)
        assert runner.run_once("archive-test-producer") == "committed"
    assert runner.run_once("archive-test-producer") == "done"
    waiting = archive()
    assert (waiting.status, waiting.reason) == ("waiting", "monitor_not_finalized")
    assert monitor.record_late(MINUTES[0], {}, checked_at=end + timedelta(seconds=27))
    assert archive().status == "waiting"
    claim_clock = end + timedelta(seconds=11)
    token = "isolated-send-token-must-not-be-archived"
    assert monitor.claim_delivery(claim_clock, token, claim_clock + timedelta(seconds=5))
    assert archive().status == "waiting"
    assert monitor.finish_delivery(MINUTES[0], token, DeliveryReceipt("unknown"), claim_clock + timedelta(seconds=1))
    old_monitor = monitor.read_completed_day()
    assert old_monitor is not None

    def interrupted_session():
        session = sessions()

        @event.listens_for(session, "before_flush")
        def fail_during_write(session, flush_context, instances):
            if any(isinstance(row, EtfMinuteMonitorDecisionArchive) for row in session.new):
                raise RuntimeError("isolated archive interruption")

        return session

    with pytest.raises(RuntimeError, match="isolated archive interruption"):
        archive(factory=interrupted_session)
    with sessions() as session:
        assert session.get(EtfMinuteMonitorDayArchive, day) is None

    with archive_database.connect() as conn:
        wal_before = conn.scalar(text("SELECT pg_current_wal_lsn()"))
    started = perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = tuple(pool.map(lambda _: archive(), range(2)))
    assert sorted(item.status for item in results) == ["unchanged", "written"]
    assert all((item.coverage, item.bar_count, item.decision_count, item.delivery_count) == ("partial", 0, 237, 1)
               for item in results)
    elapsed = perf_counter() - started
    with archive_database.connect() as conn:
        wal_bytes = conn.scalar(text("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), :before)"), {"before": wal_before})
        relation_bytes = sum(conn.scalar(text("SELECT pg_total_relation_size(:name)"), {"name": model.__table__.fullname})
                             for model in MODELS)
    print(f"isolated archive and concurrent readback: {elapsed:.3f}s, WAL {wal_bytes} B, archive relations {relation_bytes} B")

    endpoint = monitor_redis.connection_pool.connection_kwargs
    redis_url = f"unix://{quote(endpoint['path'])}" if "path" in endpoint else f"redis://127.0.0.1:{endpoint['port']}"
    settings = SimpleNamespace(etf_archive_mode="live", redis_url=redis_url)
    monkeypatch.setattr("src.cli.SessionLocal", sessions)
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: settings)
    cli = CliRunner()
    command = "ops-etf-minute-monitor-archive"
    cli_runs = (
        (close, [command, "--scheduled"]),
        (first_archive, [command, "--trade-date", day.isoformat(), "--mode", "live", "--apply"]),
    )
    for now, args in cli_runs:
        monkeypatch.setattr("src.cli_parts.realtime_handlers.datetime", SimpleNamespace(now=lambda _zone: now))
        outcome = cli.invoke(app, args)
        assert outcome.exit_code == 0, outcome.output
        assert json.loads(outcome.output) == {"status": "unchanged", "coverage": "partial", "trade_date": day.isoformat(),
                                               "mode": "live", "bar_count": 0, "decision_count": 237,
                                               "delivery_count": 1}

    with sessions() as session:
        original = session.get(EtfMinuteMonitorDayArchive, day)
        assert original.evidence["version"] == 2 and "windows" not in original.evidence
        decision = session.get(EtfMinuteMonitorDecisionArchive, (day, end))
        assert decision.evidence["amounts"]["510300.SH"] == str(EXACT_AMOUNT)
        assert decision.evidence["missing_codes"] == [last_code] and decision.late == {}
        delivery = session.get(EtfMinuteMonitorDeliveryArchive, (day, end, "live"))
        assert delivery.status == "unknown" and delivery.accepted_at is None
        assert token not in json.dumps(delivery.evidence)

    # Represent a committed v1 day after its quote table has been dropped. Both versions use the
    # same frozen monitor digest, while v1 also stores the original five-period coverage and count.
    with sessions.begin() as session:
        legacy = session.get(EtfMinuteMonitorDayArchive, day)
        legacy.evidence = legacy.evidence | {"version": 1, "windows": [{"freq": "5min", "state": "complete"}]}
        legacy.bar_count = 4438
        legacy.coverage = "complete"
        legacy.immutable_digest = "prior-quote-and-monitor-digest"

    assert monitor.record_late(MINUTES[0], {last_code: (end + timedelta(seconds=14)).isoformat()})
    assert monitor.finish_delivery(MINUTES[0], token, DeliveryReceipt("accepted", 0), first_archive)
    assert archive(first_archive).status == "updated"
    with sessions() as session:
        legacy = session.get(EtfMinuteMonitorDayArchive, day)
        assert (legacy.bar_count, legacy.coverage, legacy.immutable_digest) == (4438, "complete", "prior-quote-and-monitor-digest")
        assert legacy.evidence["version"] == 1 and legacy.evidence["windows"] == [{"freq": "5min", "state": "complete"}]
        decision = session.get(EtfMinuteMonitorDecisionArchive, (day, end))
        assert decision.evidence["missing_codes"] == [last_code]
        assert decision.late == {last_code: (end + timedelta(seconds=14)).isoformat()}
        delivery = session.get(EtfMinuteMonitorDeliveryArchive, (day, end, "live"))
        assert delivery.status == "accepted" and delivery.accepted_at == first_archive

    stale_store = Mock(day=day, target="live")
    stale_store.spec = SPEC
    stale_store.has_expired.return_value = False
    stale_store.read_completed_day.return_value = old_monitor
    assert archive(first_archive, store=stale_store).status == "stale"
    assert archive(first_archive).status == "unchanged"
    current_monitor = monitor.read_completed_day()
    rewritten = dict(current_monitor.decisions)
    rewritten[MINUTES[0]] = rewritten[MINUTES[0]] | {"decision": "rewritten_test_record"}
    stale_store.read_completed_day.return_value = replace(current_monitor, decisions=rewritten)
    with pytest.raises(ValueError, match="已冻结"):
        archive(first_archive, store=stale_store)
    missing_day = day - timedelta(days=2)
    with sessions.begin() as session:
        session.add(TradeCalendar(exchange="SSE", trade_date=missing_day, is_open=True))
    empty_store = MonitorStateStore(monitor_redis, prefix="rt:etf:monitor:live", target="live", day=missing_day, spec=SPEC)
    missing = archive_trade_date(missing_day, session_factory=sessions, monitor=empty_store, now=state_expiry)
    assert (missing.status, missing.reason, missing.bar_count) == ("source_missing", "redis_retention_expired", 0)
    assert archive(state_expiry).status == "unchanged"
    with sessions() as session:
        assert session.get(EtfMinuteMonitorDayArchive, missing_day) is None
    with archive_database.connect() as conn:
        assert not inspect(conn).has_table(BAR_ARCHIVE, schema="ops")


def test_expanded_archive_resumes_and_replays_the_target_date_with_its_original_watchlist(
    archive_database, monitor_redis, monkeypatch, tmp_path,
):
    day = datetime.now(CN_TIMEZONE).date() - timedelta(days=4)
    close = datetime.combine(day, time(15, 5), CN_TIMEZONE)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=day, rollback=day + timedelta(days=1))
    spec = MonitorSpec.load(day)
    assert spec.codes == EXPANDED_WATCHLIST
    assert MonitorSpec.load(day + timedelta(days=1)).codes == SPEC.codes

    sessions = sessionmaker(archive_database)
    with sessions.begin() as session:
        session.add(TradeCalendar(exchange="SSE", trade_date=day, is_open=True))

    def store_for(specification):
        return MonitorStateStore(monitor_redis, prefix="rt:etf:monitor:live", target="live",
                                 day=day, spec=specification)

    def source(_, freq, minute_end):
        assert freq == "1min"
        codes = spec.codes[:-1] if minute_end == _end_time(day, MINUTES[0]) else spec.codes
        return snapshot(bars(minute_end, codes), codes=spec.codes)

    history_day = {minute: dict.fromkeys(EXPANDED_WATCHLIST, Decimal(100)) for minute in MINUTES}
    baseline = build_baseline({day - timedelta(days=index): history_day for index in range(1, 21)}, spec)
    clock = Clock(_end_time(day, MINUTES[0]) + timedelta(seconds=10))
    store = store_for(spec)
    options = {"clock": clock, "wait": timedelta(seconds=10), "delivery_age": timedelta(seconds=60)}
    runner = MonitorRunner(store, source, baseline=baseline, **options)
    assert store.acquire("expanded-producer", clock(), close)
    assert runner.run_once("expanded-producer") == "committed"
    with pytest.raises(ValueError, match="冻结基准和当前配置不一致"):
        store_for(SPEC).open_baseline()

    resumed = MonitorRunner(store_for(spec), source, **options)
    for minute in MINUTES[1:]:
        clock.value = _end_time(day, minute) + timedelta(seconds=10)
        assert resumed.run_once("expanded-producer") == "committed"
    assert resumed.run_once("expanded-producer") == "done"
    assert store.record_late(MINUTES[0], {}, checked_at=_end_time(day, MINUTES[0]) + timedelta(seconds=27))

    endpoint = monitor_redis.connection_pool.connection_kwargs
    redis_url = f"unix://{quote(endpoint['path'])}" if "path" in endpoint else f"redis://127.0.0.1:{endpoint['port']}"
    settings = SimpleNamespace(etf_archive_mode="live", redis_url=redis_url)
    monkeypatch.setattr("src.cli.SessionLocal", sessions)
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: settings)
    for now, args, expected in (
        (close, ["--scheduled"], "written"),
        (close + timedelta(days=1), ["--trade-date", day.isoformat(), "--mode", "live", "--apply"], "unchanged"),
    ):
        monkeypatch.setattr("src.cli_parts.realtime_handlers.datetime", SimpleNamespace(now=lambda _zone: now))
        result = CliRunner().invoke(app, ["ops-etf-minute-monitor-archive", *args])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert (payload["status"], payload["coverage"], payload["decision_count"]) == (expected, "partial", 237)

    with sessions() as session:
        archived = session.get(EtfMinuteMonitorDayArchive, day)
        assert archived.evidence["codes"] == list(EXPANDED_WATCHLIST)
        assert archived.evidence["version"] == 2
        decision = session.get(EtfMinuteMonitorDecisionArchive, (day, _end_time(day, MINUTES[0])))
        assert decision.evidence["missing_codes"] == ["588080.SH"]


def test_archive_cli_defaults_to_no_writes_and_rejects_retired_shadow(monkeypatch):
    blocked = Mock(side_effect=AssertionError("archive resources were opened before authorization"))
    config = SimpleNamespace(etf_archive_mode="disabled")
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: config)
    monkeypatch.setattr("src.cli.SessionLocal", blocked)
    monkeypatch.setattr("redis.Redis.from_url", blocked)
    monkeypatch.setattr("sqlalchemy.create_engine", blocked)
    cli = CliRunner()
    command = "ops-etf-minute-monitor-archive"
    day = datetime.now(CN_TIMEZONE).date().isoformat()
    disabled = cli.invoke(app, [command, "--scheduled"])
    assert disabled.exit_code == 0 and json.loads(disabled.output)["status"] == "disabled"
    manual = [command, "--trade-date", day, "--mode", "shadow"]
    unapproved = cli.invoke(app, manual)
    assert unapproved.exit_code == 2 and "--apply" in unapproved.output
    mixed = cli.invoke(app, [*manual, "--scheduled"])
    assert mixed.exit_code == 2 and "不可" in mixed.output
    unsafe = cli.invoke(app, [*manual, "--apply"])
    assert unsafe.exit_code == 2 and "须为 live" in unsafe.output
    blocked.assert_not_called()


def test_archive_cli_logs_connection_failure_without_sensitive_data(monkeypatch):
    marker = "redis-password-must-not-appear"
    config = SimpleNamespace(etf_archive_mode="live", redis_url=f"redis://user:{marker}@private/0")
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: config)
    monkeypatch.setattr("redis.Redis.from_url", Mock(side_effect=RedisConnectionError(config.redis_url)))
    result = CliRunner().invoke(app, ["ops-etf-minute-monitor-archive", "--scheduled"])
    assert result.exit_code == 1 and json.loads(result.output)["reason"] == "ConnectionError"
    assert marker not in result.output


def test_archive_cli_reuses_production_redis_and_database(monkeypatch):
    config = SimpleNamespace(etf_archive_mode="live", redis_url="redis://quotes/0")
    sessions = Mock(side_effect=AssertionError("composition test must not open a PostgreSQL connection"))
    redis = Mock(side_effect=lambda url, **options: nullcontext(url))
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: config)
    monkeypatch.setattr("src.cli.SessionLocal", sessions)
    monkeypatch.setattr("redis.Redis.from_url", redis)

    def verify_route(day, *, session_factory, monitor, now):
        assert session_factory is sessions
        assert monitor.target == "live"
        assert day == now.date() == monitor.day
        assert [call.args[0] for call in redis.call_args_list] == [config.redis_url]
        return ArchiveResult("waiting", reason="monitor_not_finalized")

    monkeypatch.setattr("src.ops.services.etf_realtime_monitor.archive.archive_trade_date", verify_route)
    result = CliRunner().invoke(app, ["ops-etf-minute-monitor-archive", "--scheduled"])
    payload = json.loads(result.output)
    assert result.exit_code == 1 and payload["status"] == "waiting"
    assert payload["reason"] == "monitor_not_finalized"
