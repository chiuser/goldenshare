import asyncio
import json
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import os
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from test_etf_realtime_monitor_runtime import (
    DAY, END, FIRST, SPEC, Clock, bars, history, monitor_redis, snapshot, synthetic_baseline,
)

from src.cli import app
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.raw.raw_etf_minute_bar import RawEtfMinuteBar
from src.foundation.realtime.etf_minute_history_pg import (
    configure_etf_history_read, is_etf_history_trade_day, read_pg_etf_monitor_history,
)
from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteStore
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
from src.ops.services.etf_realtime_monitor.live import LiveTiming, run_live_day
from src.ops.services.etf_realtime_monitor.delivery import deliver_next_card
from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, configure_realtime_watchlist

PAST = tuple(day for offset in range(26 + 1) if (day := date(2026, 11, 9) + timedelta(days=offset)).weekday() < 5)


@pytest.fixture(scope="module")
def scratch_pg():
    port = os.environ.get("GOLDENSHARE_ETF_TEST_PG_PORT")
    if not port:
        pytest.skip("需要已准备的回环临时 PostgreSQL 来验证 ETF 正式历史读取")
    engine = create_engine(f"postgresql+psycopg://postgres@127.0.0.1:{int(port)}/etf_live_test")
    with engine.begin() as conn:
        assert conn.scalar(text("select current_database()")) == "etf_live_test"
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
        """), {"days": [*PAST, DAY], "codes": list(EXPANDED_WATCHLIST)})
        conn.execute(text("""
            INSERT INTO raw_tushare.etf_minute_bar (ts_code, freq, trade_time, amount) VALUES
            ('510300.SH','1min','2026-12-04 09:30:00',9000),
            ('510300.SH','1min','2026-12-04 14:58:00',9000),
            ('510300.SH','5min','2026-12-04 09:35:00',9000),
            ('510300.SH','1min','2026-12-07 09:31:00',9000)
            ON CONFLICT (ts_code, freq, trade_time) DO UPDATE SET amount = EXCLUDED.amount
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
        expanded = read_pg_etf_monitor_history(session, DAY, EXPANDED_WATCHLIST, MINUTES)
        assert tuple(expanded) == PAST
        assert sum(len(codes) for slots in expanded.values() for codes in slots.values()) == 75_840
        assert expanded[PAST[-1]][9 * 60 + 35]["588080.SH"] == Decimal(100)
        with pytest.raises(ValueError, match="999999.SH"):
            read_pg_etf_monitor_history(session, DAY, ("999999.SH",), MINUTES)


def test_live_resumes_and_sends_once_with_real_redis_and_pg(monitor_redis, scratch_pg):
    clock = Clock(END - timedelta(seconds=1))
    timing = LiveTiming(
        wait=timedelta(seconds=10), source_window=timedelta(seconds=12),
        poll=timedelta(seconds=2), lease=timedelta(seconds=20),
    )
    store = MonitorStateStore(monitor_redis, prefix="test:etf-live", target="live", day=DAY, spec=SPEC,
                              expires_at=datetime.now(END.tzinfo) + timedelta(hours=1))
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
        return clock() >= END - timedelta(seconds=1)

    assert run_live_day(
        store, source, load_baseline=load_baseline, timing=timing, clock=clock,
        pause=pause_first, stopped=lambda: False, deliver_due=lambda: pytest.fail("premature delivery"),
        emit=emitted.append,
    ) == "stopped"
    assert not any(event["kind"] == "settled" for event in emitted)
    assert clock() == END

    def pause(seconds):
        clock.value += timedelta(seconds=seconds)
        return False

    requests = []
    def bot(request):
        requests.append(request)
        return httpx.Response(200, stream=httpx.ByteStream(b'{"code":0}'))

    async def send():
        async with httpx.MockTransport(bot) as transport:
            return await deliver_next_card(
                store, transport, webhook="https://open.feishu.cn/open-apis/bot/v2/hook/test",
                secret="fixture", clock=clock, timeout_seconds=1, lease_seconds=5,
            )

    forbidden_reload = Mock(side_effect=AssertionError("restart must read the frozen baseline"))
    assert run_live_day(
        store, source, load_baseline=forbidden_reload, timing=timing, clock=clock,
        pause=pause, stopped=lambda: False, deliver_due=lambda: asyncio.run(send()), emit=emitted.append,
    ) == "completed"
    forbidden_reload.assert_not_called()
    settlements = [event for event in emitted if event["kind"] == "settled"]
    assert len(settlements) == 237
    assert settlements[0]["used"] == 13 and settlements[0]["missing_codes"] == [last_code]
    assert len([event for event in emitted if event["kind"] == "late_reconciled"]) == 1
    record = store.read_minute(FIRST)
    assert record["late"] == {last_code: (END + timedelta(seconds=11)).isoformat()}
    assert record["late_checked_at"] == (END + timedelta(seconds=12)).isoformat()
    delivery = store.read_delivery(FIRST)
    assert record["notification"] == "pending"
    assert delivery["status"] == "accepted" and len(requests) == 1
    assert delivery["attempts"][0]["status"] == "accepted"
    assert store.next_delivery_due() is None
    assert list(store.read_state().sent.signatures.values()) == [FIRST]
    assert store.claim_delivery(clock(), "should-not-be-claimed", clock() + timedelta(seconds=3)) is None
    assert all(not time(11, 31) <= stamp.time() < time(13, 1) for _, stamp in observed)
    assert any(event["kind"] == "first_read" and event["coverage"] == 13 for event in emitted)
    assert any(event["kind"] == "all_read" and event["coverage"] == 14 for event in emitted)


def test_retired_monitor_commands_are_rejected(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("retired modes must never run"))
    monkeypatch.setattr("src.cli._run_etf_minute_monitor_live_impl", forbidden)
    for args in (["ops-etf-minute-monitor", "--mode", "shadow"], ["ops-etf-minute-monitor-send-trial"]):
        assert CliRunner().invoke(app, args).exit_code == 2
    forbidden.assert_not_called()


def test_formal_cli_reads_one_redis_and_posts_only_the_live_card(monitor_redis, scratch_pg, monkeypatch, tmp_path):
    redis_time, _ = monitor_redis.time()
    # Use a different date from the archive test, inside the real Redis retention window.
    day = datetime.fromtimestamp(redis_time, CN_TIMEZONE).date() - timedelta(days=2)
    end = datetime.combine(day, time(9, 31), CN_TIMEZONE)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=day)
    spec = MonitorSpec.load(day)
    assert spec.codes == EXPANDED_WATCHLIST
    clock = Clock(end - timedelta(seconds=1))
    endpoint = monitor_redis.connection_pool.connection_kwargs
    settings = SimpleNamespace(
        redis_url=f"redis://127.0.0.1:{endpoint['port']}",
        etf_live_webhook_url="https://open.feishu.cn/open-apis/bot/v2/hook/test",
        etf_live_webhook_secret="fixture",
    )
    sessions = sessionmaker(scratch_pg)
    with scratch_pg.begin() as conn:
        conn.execute(text("""INSERT INTO core_serving.trade_calendar (exchange, trade_date, is_open)
            VALUES ('SSE', :day, true) ON CONFLICT DO NOTHING"""), {"day": day})
    monkeypatch.setattr("src.foundation.config.settings.get_settings", lambda: settings)
    monkeypatch.setattr("src.cli.SessionLocal", sessions)
    monkeypatch.setattr("src.cli_parts.realtime_handlers.datetime", SimpleNamespace(now=lambda _: clock()))
    attempt = EtfMinuteAttempt(1, end, end + timedelta(seconds=1), "response", 16)
    values = tuple(replace(row, open=Decimal("4"), close=Decimal("3.99")) if row.ts_code == "510180.SH" else row
                   for row in bars(end, spec.codes, overrides={"510180.SH": 500}))
    assert EtfMinuteStore(monitor_redis).write_etf_minute_window(
        day, "1min", end, values, attempt=attempt,
    )
    read_window = EtfMinuteStore.read_etf_minute_window

    def read_on_test_clock(store, day, freq, end):
        window = read_window(store, day, freq, end)
        return replace(window, bars=tuple(replace(row, published_at=end) for row in window.bars))

    monkeypatch.setattr(EtfMinuteStore, "read_etf_minute_window", read_on_test_clock)
    transport = Mock(side_effect=lambda request: httpx.Response(200, stream=httpx.ByteStream(b'{"code":0}')))
    monkeypatch.setattr("httpx.AsyncHTTPTransport", lambda **options: httpx.MockTransport(transport))

    def run_until_first_window(*args, **kwargs):
        def pause(seconds):
            if clock() + timedelta(seconds=seconds) > end + timedelta(seconds=27):
                return True
            clock.value += timedelta(seconds=seconds)
            return False

        return run_live_day(*args, **(kwargs | {"pause": pause}))

    monkeypatch.setattr("src.ops.services.etf_realtime_monitor.live.run_live_day", run_until_first_window)
    result = CliRunner().invoke(app, ["ops-etf-minute-monitor"])
    assert result.exit_code == 0, result.exception
    assert '"status":"accepted"' in result.output
    store = MonitorStateStore(monitor_redis, prefix="rt:etf:monitor:live", target="live", day=day, spec=spec)
    assert store.read_minute(FIRST)["used_codes"] == list(EXPANDED_WATCHLIST)
    assert store.read_delivery(FIRST)["status"] == "accepted"
    transport.assert_called_once()
    sent_card = json.loads(transport.call_args.args[0].content)["card"]
    assert sent_card["header"]["template"] == "green"
    assert "510180.SH" in json.dumps(sent_card, ensure_ascii=False)
    assert "16 只合计倍数" in json.dumps(sent_card, ensure_ascii=False)


def test_recovery_does_not_create_cards_for_windows_before_start(monitor_redis, history):
    store = MonitorStateStore(monitor_redis, prefix="test:etf-live-recovery", target="live", day=DAY, spec=SPEC,
                              expires_at=datetime.now(END.tzinfo) + timedelta(hours=1))
    clock = Clock(END + timedelta(seconds=1))
    def pause(_):
        return True

    def source(day, freq, end):
        return snapshot(bars(end, overrides={"510300.SH": 500}))

    assert run_live_day(
        store, source, load_baseline=lambda: synthetic_baseline(history, DAY),
        timing=LiveTiming(timedelta(seconds=27), timedelta(seconds=27), timedelta(seconds=1), timedelta(seconds=15)),
        clock=clock, pause=pause, stopped=lambda: False, emit=lambda _: None,
        deliver_due=lambda: pytest.fail("recovery must not deliver a previously closed window"),
    ) == "stopped"
    assert store.read_minute(FIRST)["notification"] == "record_only"
    assert store.read_delivery(FIRST) is None
