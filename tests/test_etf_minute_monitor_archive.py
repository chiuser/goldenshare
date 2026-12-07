from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, time, timedelta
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
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from test_etf_realtime_monitor_runtime import Clock, SPEC, bars, history, monitor_redis, snapshot, synthetic_baseline

from src.cli import app
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.realtime.constants import ETF_RT_MIN_PERIODS
from src.foundation.realtime.etf_rt_min import EtfMinuteBar, etf_minute_end_times
from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteStore
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.models.ops.etf_minute_monitor_archive import (
    EtfMinuteMonitorDayArchive,
    EtfMinuteMonitorDecisionArchive,
    EtfMinuteMonitorDeliveryArchive,
    EtfRealtimeMinuteBarArchive,
)
from src.ops.services.etf_realtime_monitor.archive import ArchiveResult, archive_trade_date
from src.ops.services.etf_realtime_monitor.baseline import MINUTES
from src.ops.services.etf_realtime_monitor.feishu import DeliveryReceipt
from src.ops.services.etf_realtime_monitor.runner import MonitorRunner, _end_time
from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore


MODELS = (EtfMinuteMonitorDayArchive, EtfRealtimeMinuteBarArchive,
          EtfMinuteMonitorDecisionArchive, EtfMinuteMonitorDeliveryArchive)
_MIGRATION_SPEC = spec_from_file_location(
    "etf_archive_migration", Path(__file__).resolve().parents[1] / "alembic" / "versions"
    / "20261207_000194_add_etf_minute_monitor_archive.py",
)
MIGRATION = module_from_spec(_MIGRATION_SPEC)
_MIGRATION_SPEC.loader.exec_module(MIGRATION)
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
        assert sum(row[0].startswith("pk_") for row in parts) == 4
        assert sum(row[2] == "t" for row in parts) >= 3
        assert all(row[3] == "gs_raw_cold_hdd" and row[4].startswith("pg_tblspc/") for row in parts)
        for model in MODELS:
            assert {col["name"] for col in inspector.get_columns(model.__tablename__, schema="ops")} == {
                col.name for col in model.__table__.columns
            }


def test_archive_full_day_is_atomic_idempotent_and_retains_late_evidence(
    archive_database, monitor_redis, history, monkeypatch,
):
    # The test calendar is authoritative and explicitly opens its synthetic previous day.
    day = datetime.now(CN_TIMEZONE).date() - timedelta(days=1)
    end = datetime.combine(day, time(9, 31), CN_TIMEZONE)
    close = datetime.combine(day, time(15, 0, 30), CN_TIMEZONE)
    sessions = sessionmaker(archive_database)
    with sessions.begin() as session:
        session.add_all([TradeCalendar(exchange="SSE", trade_date=day, is_open=True),
                         TradeCalendar(exchange="SSE", trade_date=day - timedelta(days=1), is_open=False)])
    quote_store = EtfMinuteStore(monitor_redis)
    monitor = MonitorStateStore(monitor_redis, prefix="rt:etf:monitor:live", target="live", day=day, spec=SPEC)
    archive = lambda when=close, quote_source=quote_store, store=monitor, factory=sessions: archive_trade_date(
        day, session_factory=factory, quotes=quote_source, monitor=store, now=when,
    )
    waiting = archive(close - timedelta(minutes=1))
    assert (waiting.status, waiting.reason) == ("waiting", "before_market_close")
    closed_monitor = Mock(day=day - timedelta(days=1), target="live")
    assert archive_trade_date(closed_monitor.day, session_factory=sessions, quotes=quote_store,
                              monitor=closed_monitor, now=close).status == "market_closed"
    closed_monitor.read_completed_day.assert_not_called()

    last_code = SPEC.codes[-1]
    for freq in ETF_RT_MIN_PERIODS:
        for minute_end in etf_minute_end_times(day, freq, is_trading_day=True):
            codes = SPEC.codes[:-1] if freq == "5min" and minute_end.time() == time(9, 35) else SPEC.codes
            rows = [EtfMinuteBar(day, code, freq, minute_end, None, None, None, None, None,
                                 EXACT_AMOUNT if minute_end == end and code == "510300.SH" else Decimal(100),
                                 minute_end) for code in codes]
            assert quote_store.write_etf_minute_window(
                day, freq, minute_end, rows, close_window=True,
                attempt=EtfMinuteAttempt(1, minute_end, minute_end, "response", len(rows)),
                gap_reason="deadline" if len(codes) == 13 else None,
            )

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

    def quote_for_incomplete_day(when, freq, minute_end):
        original = quote_store.read_etf_minute_window(when, freq, minute_end)
        if freq == "60min" and minute_end.hour == 15:
            return replace(original, state="partial")
        return original

    incomplete_source = Mock()
    incomplete_source.read_etf_minute_window.side_effect = quote_for_incomplete_day
    waiting = archive(quote_source=incomplete_source)
    assert (waiting.status, waiting.reason) == ("waiting", "quote_window_not_finalized")
    assert waiting.details == {"freq": "60min", "minute_end": f"{day}T15:00:00+08:00", "source_state": "partial"}

    def interrupted_session():
        session = sessions()

        @event.listens_for(session, "before_flush")
        def fail_during_write(session, flush_context, instances):
            if any(isinstance(row, EtfRealtimeMinuteBarArchive) for row in session.new):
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
    assert all((item.coverage, item.bar_count, item.decision_count, item.delivery_count) == ("partial", 4437, 237, 1)
               for item in results)
    elapsed = perf_counter() - started
    with archive_database.connect() as conn:
        wal_bytes = conn.scalar(text("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), :before)"), {"before": wal_before})
        relation_bytes = sum(conn.scalar(text("SELECT pg_total_relation_size(:name)"), {"name": model.__table__.fullname})
                             for model in MODELS)
    print(f"isolated archive and concurrent readback: {elapsed:.3f}s, WAL {wal_bytes} B, archive relations {relation_bytes} B")

    endpoint = monitor_redis.connection_pool.connection_kwargs
    redis_url = f"unix://{quote(endpoint['path'])}" if "path" in endpoint else f"redis://127.0.0.1:{endpoint['port']}"
    settings = SimpleNamespace(etf_archive_mode="live", redis_url=redis_url, etf_live_redis_url=redis_url)
    monkeypatch.setattr("src.cli.SessionLocal", sessions)
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: settings)
    monkeypatch.setattr("src.cli_parts.realtime_handlers.datetime", SimpleNamespace(now=lambda _zone: close))
    cli = CliRunner()
    command = "ops-etf-minute-monitor-archive"
    for args in ([command, "--scheduled"], [command, "--trade-date", day.isoformat(), "--mode", "live", "--apply"]):
        outcome = cli.invoke(app, args)
        assert outcome.exit_code == 0, outcome.exception
        assert json.loads(outcome.output) == {"status": "unchanged", "coverage": "partial", "trade_date": day.isoformat(),
                                               "mode": "live", "bar_count": 4437, "decision_count": 237,
                                               "delivery_count": 1}

    with sessions() as session:
        original = session.get(EtfMinuteMonitorDayArchive, day)
        assert len(original.evidence["windows"]) == 317
        assert next(item for item in original.evidence["windows"] if item["state"] == "gap")["missing_codes"] == [last_code]
        quote = session.get(EtfRealtimeMinuteBarArchive, (day, "1min", end, "510300.SH"))
        assert quote.amount_yuan == EXACT_AMOUNT and quote.source_api == "rt_etf_min"
        decision = session.get(EtfMinuteMonitorDecisionArchive, (day, end))
        assert decision.evidence["missing_codes"] == [last_code] and decision.late == {}
        delivery = session.get(EtfMinuteMonitorDeliveryArchive, (day, end, "live"))
        assert delivery.status == "unknown" and delivery.accepted_at is None
        assert token not in json.dumps(delivery.evidence)
        quote_before = quote.published_at

    assert monitor.record_late(MINUTES[0], {last_code: (end + timedelta(seconds=14)).isoformat()})
    expired_at = close + timedelta(days=3)
    assert monitor.finish_delivery(MINUTES[0], token, DeliveryReceipt("accepted", 0), expired_at)
    expired_source = Mock()
    expired_source.read_etf_minute_window.side_effect = AssertionError("must not reread expired quotes")
    assert archive(expired_at, quote_source=expired_source).status == "updated"
    expired_source.read_etf_minute_window.assert_not_called()
    with sessions() as session:
        decision = session.get(EtfMinuteMonitorDecisionArchive, (day, end))
        assert decision.evidence["missing_codes"] == [last_code]
        assert decision.late == {last_code: (end + timedelta(seconds=14)).isoformat()}
        delivery = session.get(EtfMinuteMonitorDeliveryArchive, (day, end, "live"))
        assert delivery.status == "accepted" and delivery.accepted_at == expired_at
        assert session.get(EtfRealtimeMinuteBarArchive, (day, "1min", end, "510300.SH")).published_at == quote_before

    stale_store = Mock(day=day, target="live")
    stale_store.spec = SPEC
    stale_store.read_completed_day.return_value = old_monitor
    assert archive(expired_at, store=stale_store).status == "stale"
    assert archive(expired_at).status == "unchanged"
    current_monitor = monitor.read_completed_day()
    rewritten = dict(current_monitor.decisions)
    rewritten[MINUTES[0]] = rewritten[MINUTES[0]] | {"decision": "rewritten_test_record"}
    stale_store.read_completed_day.return_value = replace(current_monitor, decisions=rewritten)
    with pytest.raises(ValueError, match="已冻结"):
        archive(expired_at, store=stale_store)
    missing_day = day - timedelta(days=2)
    with sessions.begin() as session:
        session.add(TradeCalendar(exchange="SSE", trade_date=missing_day, is_open=True))
    empty_store = Mock(day=missing_day, target="live")
    empty_store.read_completed_day.return_value = None
    missing = archive_trade_date(missing_day, session_factory=sessions, quotes=expired_source,
                                 monitor=empty_store, now=expired_at)
    assert (missing.status, missing.reason, missing.bar_count) == ("source_missing", "redis_retention_expired", 0)
    with sessions() as session:
        assert session.scalar(select(EtfMinuteMonitorDayArchive.trade_date).where(
            EtfMinuteMonitorDayArchive.trade_date == missing_day,
        )) is None
    with archive_database.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        with pytest.raises(RuntimeError, match="已有数据"):
            MIGRATION.downgrade()


def test_archive_cli_defaults_to_no_writes_and_rejects_primary_db_for_shadow(monkeypatch):
    blocked = Mock(side_effect=AssertionError("archive resources were opened before authorization"))
    config = SimpleNamespace(etf_archive_mode="disabled", etf_shadow_redis_url="redis://quote:6379/2",
                             database_url="postgresql+psycopg://writer@primary/core",
                             etf_shadow_archive_database_url="postgresql+psycopg://other@alias/core")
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
    assert unsafe.exit_code == 2 and "名称不同" in unsafe.output
    blocked.assert_not_called()


def test_archive_cli_logs_connection_failure_without_sensitive_data(monkeypatch):
    marker = "redis-password-must-not-appear"
    config = SimpleNamespace(etf_archive_mode="live", redis_url=f"redis://user:{marker}@private/0",
                             etf_live_redis_url="redis://private/4")
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: config)
    monkeypatch.setattr("redis.Redis.from_url", Mock(side_effect=RedisConnectionError(config.redis_url)))
    result = CliRunner().invoke(app, ["ops-etf-minute-monitor-archive", "--scheduled"])
    assert result.exit_code == 1 and json.loads(result.output)["reason"] == "ConnectionError"
    assert marker not in result.output


def test_archive_cli_routes_shadow_writes_to_the_isolated_postgresql(monkeypatch):
    config = SimpleNamespace(etf_archive_mode="shadow", redis_url="redis://quotes/0",
                             etf_shadow_redis_url="redis://monitor/15", database_url="postgresql+psycopg:///prod",
                             etf_shadow_archive_database_url="postgresql+psycopg:///isolated_archive")
    calendar_session = Mock(side_effect=AssertionError("composition test must not open a PostgreSQL connection"))
    redis = Mock(side_effect=lambda url, **options: nullcontext(url))
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: config)
    monkeypatch.setattr("src.cli.SessionLocal", calendar_session)
    monkeypatch.setattr("redis.Redis.from_url", redis)

    def verify_route(day, *, session_factory, quotes, monitor, now, calendar_session_factory):
        with session_factory() as session:
            assert session.get_bind().url.database == "isolated_archive"
        assert calendar_session_factory is calendar_session
        assert monitor.target == "shadow"
        assert day == now.date() == monitor.day
        assert [call.args[0] for call in redis.call_args_list] == [config.redis_url, config.etf_shadow_redis_url]
        return ArchiveResult("waiting", reason="quote_window_not_finalized", details={"freq": "60min"})

    monkeypatch.setattr("src.ops.services.etf_realtime_monitor.archive.archive_trade_date", verify_route)
    result = CliRunner().invoke(app, ["ops-etf-minute-monitor-archive", "--scheduled"])
    payload = json.loads(result.output)
    assert result.exit_code == 1 and payload["status"] == "waiting"
    assert payload["reason"] == "quote_window_not_finalized" and payload["details"] == {"freq": "60min"}
