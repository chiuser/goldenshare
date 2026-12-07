from datetime import date, datetime, time, timedelta
from decimal import Decimal
import os
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from test_etf_realtime_monitor_runtime import (
    DAY, END, FIRST, SPEC, Clock, bars, monitor_redis, snapshot, store_factory,
)

from src.cli import app
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.raw.raw_etf_minute_bar import RawEtfMinuteBar
from src.foundation.realtime.etf_minute_history_pg import (
    configure_etf_history_read, is_etf_history_trade_day, read_pg_etf_monitor_history,
)
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, build_baseline
from src.ops.services.etf_realtime_monitor.shadow import ShadowTiming, run_shadow_day

PAST = tuple(day for offset in range(26 + 1) if (day := date(2026, 11, 9) + timedelta(days=offset)).weekday() < 5)


@pytest.fixture(scope="module")
def scratch_pg():
    port = os.environ.get("GOLDENSHARE_ETF_TEST_PG_PORT")
    if not port:
        pytest.skip("需要已准备的回环临时 PostgreSQL 来验证 ETF 旁路读取")
    engine = create_engine(f"postgresql+psycopg://postgres@127.0.0.1:{int(port)}/etf_shadow_test")
    with engine.begin() as conn:
        assert conn.scalar(text("select current_database()")) == "etf_shadow_test"
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS core_serving"))
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS raw_tushare"))
        TradeCalendar.__table__.create(conn, checkfirst=True)
        RawEtfMinuteBar.__table__.create(conn, checkfirst=True)
        conn.execute(text("""
            INSERT INTO core_serving.trade_calendar (exchange, trade_date, is_open)
            SELECT 'SSE', d, true FROM unnest(CAST(:days AS date[])) AS d
            ON CONFLICT DO NOTHING
        """), {"days":[*PAST, DAY]})
        conn.execute(text("""
            INSERT INTO raw_tushare.etf_minute_bar (ts_code, freq, trade_time, amount)
            SELECT code, '1min', minute, 100
            FROM unnest(CAST(:days AS date[])) AS d
            CROSS JOIN unnest(CAST(:codes AS varchar[])) AS code
            CROSS JOIN LATERAL (
                SELECT m AS minute FROM generate_series(
                    d + time '09:31', d + time '11:30', interval '1 minute'
                ) AS m
                UNION ALL
                SELECT m FROM generate_series(
                    d + time '13:01', d + time '14:57', interval '1 minute'
                ) AS m
            ) AS minutes
            ON CONFLICT DO NOTHING
        """), {"days":list(PAST), "codes":list(SPEC.codes)})
        conn.execute(text("""
            INSERT INTO raw_tushare.etf_minute_bar (ts_code, freq, trade_time, amount) VALUES
            ('510300.SH','1min','2026-12-04 09:30:00',9000),
            ('510300.SH','1min','2026-12-04 14:58:00',9000),
            ('510300.SH','5min','2026-12-04 09:35:00',9000),
            ('510300.SH','1min','2026-12-07 09:31:00',9000)
            ON CONFLICT DO NOTHING
        """))
    yield engine
    engine.dispose()


def test_pg_baseline_is_read_only_and_reads_exactly_twenty_prior_days(scratch_pg):
    with Session(scratch_pg) as session:
        configure_etf_history_read(session, 5)
        assert session.scalar(text("SHOW transaction_read_only")) == "on"
        assert session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        assert is_etf_history_trade_day(session, DAY)
        assert not is_etf_history_trade_day(session, date(2026, 12, 6))
        history = read_pg_etf_monitor_history(session, DAY, SPEC.codes, MINUTES)
        assert tuple(history) == PAST
        assert sum(len(codes) for slots in history.values() for codes in slots.values()) == 66_360
        assert tuple(history[PAST[-1]]) == MINUTES
        assert history[PAST[-1]][9 * 60 + 35]["510300.SH"] == Decimal(100)
        with pytest.raises(ValueError, match="999999.SH"):
            read_pg_etf_monitor_history(session, DAY, ("999999.SH",), MINUTES)


def test_shadow_resumes_and_advances_simulated_not_real_delivery(store_factory, scratch_pg):
    clock = Clock(END)
    timing = ShadowTiming(
        wait=timedelta(seconds=10), source_window=timedelta(seconds=12),
        poll=timedelta(seconds=2), lease=timedelta(seconds=20),
    )
    store = store_factory()
    last_code = SPEC.codes[-1]
    observed = []
    emitted = []

    def source(day, freq, end):
        assert (day, freq) == (DAY, "1min")
        observed.append((end, clock()))
        if end == END:
            early = bars(end, SPEC.codes[:-1], overrides={"510300.SH": 500})
            late = end + timedelta(seconds=11)
            return snapshot(early + (bars(end, (last_code,), at=late) if clock() >= late else ()))
        return snapshot(bars(end))

    def load_baseline():
        with Session(scratch_pg) as session:
            configure_etf_history_read(session, 5)
            return build_baseline(read_pg_etf_monitor_history(session, DAY, SPEC.codes, MINUTES), SPEC)

    def pause_first(seconds):
        clock.value += timedelta(seconds=seconds)
        return clock() >= END + timedelta(seconds=4)

    assert run_shadow_day(
        store, source, load_baseline=load_baseline, timing=timing, clock=clock,
        pause=pause_first, stopped=lambda: False, emit=emitted.append,
    ) == "stopped"
    assert not any(event["kind"] == "settled" for event in emitted)

    def pause(seconds):
        clock.value += timedelta(seconds=seconds)
        return False

    forbidden_reload = Mock(side_effect=AssertionError("restart must read the frozen baseline"))
    assert run_shadow_day(
        store_factory(), source, load_baseline=forbidden_reload, timing=timing, clock=clock,
        pause=pause, stopped=lambda: False, emit=emitted.append,
    ) == "completed"
    forbidden_reload.assert_not_called()
    settlements = [event for event in emitted if event["kind"] == "settled"]
    assert len(settlements) == 237
    assert settlements[0]["used"] == 13 and settlements[0]["missing_codes"] == [last_code]
    assert len([event for event in emitted if event["kind"] == "late_reconciled"]) == 1
    record = store.read_minute(FIRST)
    assert record["late"] == {last_code: (END + timedelta(seconds=11)).isoformat()}
    assert record["late_checked_at"] == (END + timedelta(seconds=12)).isoformat()
    simulated = store.read_delivery(FIRST)
    assert simulated["status"] == record["notification"] == "simulated_accepted"
    assert simulated["attempts"][0]["status"] == "simulated_accepted"
    assert list(store.read_state().sent.signatures.values()) == [FIRST]
    assert store.claim_delivery(clock(), "should-not-be-claimed", clock() + timedelta(seconds=3)) is None
    assert all(not time(11, 31) <= stamp.time() < time(13, 1) for _, stamp in observed)
    assert any(event["kind"] == "first_read" and event["coverage"] == 13 for event in emitted)
    assert any(event["kind"] == "all_read" and event["coverage"] == 14 for event in emitted)


def test_shadow_command_rejects_live_before_opening_connections(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("live mode must never start"))
    monkeypatch.setattr("src.cli._run_etf_minute_monitor_shadow_impl", forbidden)
    args = [
        "ops-etf-minute-monitor", "--trade-date", "2026-12-07", "--mode", "live",
        "--history-timeout-seconds", "5", "--wait-seconds", "10", "--source-window-seconds", "12",
        "--poll-seconds", "1", "--redis-timeout-seconds", "2", "--lease-seconds", "10",
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 2 and "仅支持 shadow" in result.output
    forbidden.assert_not_called()
