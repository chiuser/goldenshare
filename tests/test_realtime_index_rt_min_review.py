"""LLD §13. Faults injected against the exchange grid and isolated database in minute helpers."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock, patch
import json

import pytest

from src.foundation.clients import tushare_client as src, bounded_tushare_call as tx
from src.foundation.realtime import (
    RealtimeCollectorService,
    REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY as KEY,
    RealtimeFeedUnavailable,
    RealtimeStateStoreUnavailable,
)
from src.foundation.realtime.index_rt_min_store import IndexMinuteStore
from src.foundation.realtime.runtime_config import RealtimeRuntimeConfigError, _build_index_minute
from src.foundation.realtime.state_store import RedisRealtimeStateStore
from tests.realtime_index_minute_helpers import (
    CODES,
    OPTIONS,
    at,
    calls,
    collector,
    row,
    run,
    series,
    database,
)
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config
from tests.test_realtime_index_rt_min_audit import monitor, snapshot, start

A, B, C = CODES
D = "2026-12-24"


@pytest.mark.parametrize("close", [at(11, 30), at(15)])
@pytest.mark.parametrize("q", [11, 12])
def test_late_cold_start(q, close):
    start = close - timedelta(seconds=15)
    settle, interval = 10, 60
    codes = CODES
    o = collector(
        codes,
        daily_max_calls_per_minute=q,
        settlement_seconds=settle,
        post_close_check_interval_seconds=interval,
        start=start,
    )
    o.client = src.TushareHttpClient("isolated")
    origin = start
    now = 0
    o.now = lambda: origin + timedelta(seconds=now)

    def sleep(sec):
        nonlocal now
        now += sec

    tick = Mock()
    tick.monotonic.side_effect = lambda: now
    tick.time.side_effect = lambda: o.now().timestamp()
    tick.sleep.side_effect = sleep
    sent = []

    def local(*, timing, payload, authorize_send, **kw):
        authorize_send()
        code = payload["params"]["ts_code"]
        sent.append((o.now().strftime("%H:%M:%S.%f")[:12], code))
        timing["http_start"] = o.now().timestamp()
        return "rows", series(code, through=o.now())

    with (
        patch.object(src, "time", tick),
        patch.object(src, "_rate_limiters", {}),
        patch.object(tx, "call_bounded", local),
    ):
        for i in range(0, int((close - start).total_seconds()) + settle + 1, 5):
            now = i
            o.run_slot(origin + timedelta(seconds=i))
    assert [code for _, code in sent] == list(CODES) * 2
    assert [snapshot(o, c).settlement for c in codes] == ["verified"] * 3
    o.client.session.close()


def test_six_releases_must_finish_before_second_thirty():
    with pytest.raises(RealtimeRuntimeConfigError, match="399006.SZ"):
        _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=10, settlement_seconds=10), 1)
    assert _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=6, ts_codes=[A]), 1).enabled


@pytest.mark.parametrize("delay", [0, 2])
def test_recovery_cannot_starve_second_code(delay):
    o = collector((A, B), daily_max_calls_per_minute=7, settlement_seconds=25)
    o.client = src.TushareHttpClient("isolated")
    origin = at(15, 0, 40)
    t = [0]
    o.now = lambda: origin + timedelta(seconds=t[0])
    tick = Mock()
    tick.monotonic.side_effect = lambda: t[0]
    tick.time.side_effect = lambda: o.now().timestamp()
    tick.sleep.side_effect = lambda sec: t.__setitem__(0, t[0] + sec)
    s = o.parent.index_minute_store()
    first = s.owns

    def slow(*args):
        if t[0] % 60 == 0:
            t[0] += delay
        return first(*args)

    s.owns = slow
    sent = []

    def local(*, timing, payload, authorize_send, **kw):
        authorize_send()
        c = payload["params"]["ts_code"]
        sent.append((o.now().strftime("%H:%M:%S"), c))
        timing["http_start"] = o.now().timestamp()
        return "rows", series(c) if c == B else []

    with (
        patch.object(src, "time", tick),
        patch.object(src, "_rate_limiters", {}),
        patch.object(tx, "call_bounded", local),
    ):
        for i in range(0, 191, 5):
            if i < t[0]:
                continue
            t[0] = i
            o.run_slot(origin + timedelta(seconds=i))
    assert [v for v, c in sent if c == B] == ["15:01:45" if delay else "15:00:48"]
    assert snapshot(o, B).settlement == "verified"
    assert o.health["indices"][B]["recovery_attempts"] == 1
    o.client.session.close()


@pytest.mark.parametrize("damage", ["duplicate", "reversed", "holiday", "sum"])
def test_corrupt_dates_cannot_supply_another_index(damage):
    o = collector()
    for i, c in enumerate(CODES):
        run(o, at(10, 0, i * 5), [dict(r, vol=10_000_000) for r in series(c, at(10))])
    store = o.parent.index_minute_store()
    base = store.docs[D, A]["base"]
    if damage == "duplicate":
        base.update(dates=["2026-12-23"] * 5, volumes={}, volume_sum=None)
    elif damage == "reversed":
        base["dates"].reverse()
    elif damage == "holiday":
        base["dates"][3] = "2026-12-20"
        base["volumes"]["2026-12-20"] = base["volumes"].pop("2026-12-18")
    else:
        base["volume_sum"] = "1"
    if damage != "holiday":
        assert snapshot(o).points[-1].volume_ratio is None
        assert len(snapshot(o).points) == 31
    store.docs[D, B]["base"] = {}
    for r in store.docs[D, B]["rows"].values():
        r.update(change_pct=None, volume_ratio=None)
    p = collector(parent=o.parent, start=at(10, 1))
    run(p, at(10, 1), [])
    assert store.docs[D, B]["base"]["volume_sum"] == "76308829624.0000"
    assert snapshot(p, B).points[-1].volume_ratio == "0.1625"
    assert store.docs[D, A]["base"]["dates"] == [
        "2026-12-23",
        "2026-12-22",
        "2026-12-21",
        "2026-12-18",
        "2026-12-17",
    ]
    assert snapshot(p).points[-1].volume_ratio is not None
    assert store.docs[D, A]["received_at"] == at(10).isoformat()


@pytest.mark.parametrize("gap", [at(10), at(14)])
@pytest.mark.parametrize("repair", ["short", "empty", "full"])
def test_revoke_inherited_verification_before_repair(gap, repair):
    o = collector((A,))
    run(o, at(11, 30), series(A, at(11, 30)))
    run(o, at(15), series(A))
    store = o.parent.index_minute_store()
    del store.docs[D, A]["rows"][gap.time().isoformat()]
    run(o, at(15, 0, 40), {"short": [row(gap)], "empty": [], "full": series(A)}[repair])
    assert snapshot(o).settlement == ("verified" if repair == "full" else "unverified")
    assert snapshot(o).coverage == ("partial" if repair == "empty" else "complete")
    flags = store.docs[D, A]["verified"]
    assert bool(flags.get("lunch")) == (gap == at(14))
    assert bool(flags.get("closed")) == (repair == "full")
    assert monitor(o, o.now()).indices[A]["verified"] == flags
    if repair == "empty":
        assert store.docs[D, A]["received_at"] == at(15).isoformat()
    run(o, at(15, 1, 40))
    assert len(calls(o)) == (4 if repair == "empty" else 3)


@pytest.mark.parametrize(
    "change",
    [
        {"pending": True},
        {"ts_codes": [B]},
        {"codes": [A, B]},
        {"universe_version": None},
        {"max_response_bytes": None},
        {"is_open": 1},
        {"enabled": 1},
        {"lease_ttl_seconds": 0},
        {"instance": ""},
    ],
)
def test_broken_active_record_not_authoritative(change):
    o = start()
    run(o, at(10), series(A, at(10)))
    s = o.parent.index_minute_store()
    s.state.update(change)
    with pytest.raises(RealtimeFeedUnavailable):
        snapshot(o)
    report = monitor(o, at(10))
    assert report.applied_version is None and not report.indices


@pytest.mark.parametrize("last", [20, 25])
@pytest.mark.parametrize("failure", ["read", "claim"])
def test_settlement_owns_cold_start_before_cache_read(last, failure):
    o = start()
    run(o, at(11, 30), series(A, at(11, 30)))
    p = start(parent=o.parent, start=at(11, 30, last))
    with patch.object(
        o.parent.index_minute_store(), failure, side_effect=RealtimeStateStoreUnavailable("offline")
    ):
        run(p, p.now())
    run(p, at(11, 30, last + 5))
    run(p, at(13))
    assert calls(p) == [("rt_idx_min", A)]
    fresh = start(parent=o.parent, start=at(11, 31))
    run(fresh, at(13, 0, 5))
    assert calls(fresh) == [("rt_idx_min_daily", A)]


def test_recovery_cache_check_records_no_send():
    o = start()
    run(o, at(15, 0, 40), series(A))
    run(o, at(15, 1, 40))
    item = monitor(o, o.now()).indices[A]
    assert item["last_result"] == "cache_complete" and item["send_status"] == "not_sent"
    assert item["recovery_attempts"] == 1 and item["last_sent"] == at(15, 0, 40).isoformat()


def test_new_apply_state_survives_late_unconfirmed_process():
    def driver(o, ident):
        cfg = replace(make_realtime_runtime_config(), index_rt_min=o.cfg)
        return RealtimeCollectorService(
            store=o.parent,
            config=cfg,
            collector_id=ident,
            index_minute_state=o.shared_apply_state,
            index_minute_instance=o.instance,
        )

    old = start()
    run(old, at(10), series(A, at(10)))
    store = old.parent.index_minute_store()
    prev = driver(old, "old")
    prev._record_config_apply_state()
    store.state = store.last = None
    old.is_current = lambda: False
    run(old, at(10, 0, 5))
    new = start(B, 2, start=at(10, 0, 6), parent=old.parent)
    run(new, at(10, 0, 10), series(B, at(10)))
    cur = driver(new, "new")
    cur._record_config_apply_state()
    prev._record_config_apply_state()
    state = new.parent.get_health(KEY)
    assert state["collector_id"] == "new" and state["objects"]["index_rt_min"]["version"] == 2


def test_new_failed_start_is_visible_beside_confirmed_one():
    old = start()
    run(old, at(10), series(A, at(10)))
    new = start(B, 2, start=at(10, 0, 5), parent=old.parent)
    new.is_current = lambda: False
    run(new, new.now())
    old.report()
    report = monitor(new, at(10, 0, 6))
    assert report.applied_version == 1 and list(report.indices) == [A]
    assert (
        report.startup_error == "instance_unconfirmed"
        and report.startup_version == 2
        and report.startup_at == new.started
    )
    assert not calls(new)
    new.is_current = lambda: True
    run(new, at(10, 0, 10))
    assert monitor(new, new.now()).startup_error is None


@pytest.mark.parametrize("version,codes", [("v2", CODES), (None, CODES), ("v1", (B, A, C))])
def test_stored_selection_checked_without_redis(version, codes, monkeypatch):
    from src.app.dependencies import realtime
    from src.cli_parts import realtime_handlers
    from src.foundation.realtime.index_rt_min_collector import IndexMinuteCollector
    from src.foundation.realtime import InMemoryRealtimeStateStore

    cfg = make_realtime_runtime_config(
        index_min=OPTIONS | dict(universe_version=version, ts_codes=list(codes))
    )
    monkeypatch.setattr(realtime, "index_minute_universe", lambda: ("v1", CODES))
    monkeypatch.setattr(IndexMinuteCollector, "run", Mock())
    parent = InMemoryRealtimeStateStore()
    for _ in range(2):
        s = parent.index_minute_store()
        s.last = s.state = None
        with realtime_handlers._index_threads(cfg, parent, database()) as (_, worker):
            assert not worker.codes and worker.config_error and not worker.apply_state()
            assert s.active()["available"] is False
    IndexMinuteCollector.run.assert_not_called()


def parser_for(rows):
    # Real redis-py parser, simulated RESP array. No sockets or Redis server.
    r = RedisRealtimeStateStore.from_url("redis://127.0.0.1:1/0")._client
    c = r.connection_pool.make_connection()
    sock = Mock()
    c._sock = sock
    c._parser.on_connect(c)
    sock.recv.side_effect = [
        b"*%d\r\n" % len(rows) + b"".join((b"$%d\r\n" % len(raw) + raw + b"\r\n") for raw in rows)
    ]
    r.execute_command = Mock(side_effect=lambda name, *keys, **opts: r.parse_response(c, name, **opts))
    return IndexMinuteStore(r)


@pytest.mark.parametrize("invalid", [b"{bad", b"\xff"])
def test_mget_parser_isolates_invalid_value(invalid):
    o = collector()
    for i, c in enumerate(CODES):
        run(o, at(10, 0, 5 * i), series(c, at(10)))
    s = o.parent.index_minute_store()
    a = json.dumps(s.docs[D, A]).encode()
    docs = parser_for([a, invalid, json.dumps(s.docs[D, C]).encode()]).read(D, CODES)
    assert list(docs) == [A, C] and docs.invalid[B] == invalid
    active = json.dumps(s.active()).encode()
    for key in range(4):
        values = [active, a, b"{}", b"{}"]
        values[key] = invalid
        quotes = parser_for(values)
        with patch.object(o.parent, "index_minute_store", return_value=quotes):
            if key == 0:
                with pytest.raises(RealtimeFeedUnavailable):
                    snapshot(o)
            else:
                data = snapshot(o)
                assert len(data.points) == (0 if key == 1 else 31) and data.live_point is None
        quotes.client.execute_command.assert_called_once()


@pytest.mark.parametrize("lost", ["active", "both"])
def test_conflict_survives_restarts_and_key_loss(lost):
    owner = start()
    run(owner, at(10), [row(at(10))])
    s = owner.parent.index_minute_store()
    for second in (5, 10, 15):
        if second == 15:
            s.state = None
            if lost == "both":
                s.last = None
        bad = start(parent=owner.parent, start=at(10, 0, second))
        bad.universe_version = "v2"
        run(bad, bad.now())
        assert not calls(bad) and not bad.apply_state()
        with pytest.raises(RealtimeFeedUnavailable):
            snapshot(bad)
    next_day = at(10) + timedelta(days=1)
    bad.now = lambda: next_day
    assert not bad.apply_state() and not calls(bad)
    assert s.active()["day"] == "2026-12-25" and s.active()["available"] is False


def test_repeated_waiters_keep_original_slots_and_leave_on_recovery():
    from src.foundation.clients.bounded_tushare_call import BoundedTushareError

    o = collector(daily_max_calls_per_minute=12)
    run(o, at(15, 0, 40), [])
    o.client.call_bounded.side_effect = BoundedTushareError("slot_missed", "quota")
    for code, sec in ((B, 45), (C, 50)):
        run(o, at(15, 0, sec))
        assert o.health["indices"][code]["recovery_attempts"] == 0
    assert list(o.unserved) == [B, C]
    o.client.call_bounded.side_effect = None
    run(o, at(15, 1, 40))
    a = o.health["indices"][A]
    assert a["last_result"] == "quota_reserved" and a["send_status"] == "not_sent"
    assert a["last_sent"] == at(15, 0, 40).isoformat()
    run(o, at(15, 1, 45), series(B))
    run(o, at(15, 1, 50), series(C))
    assert list(o.unserved) == [A]
    run(o, at(15, 2, 40), series(A))
    assert not o.unserved
    assert [o.health["indices"][c]["recovery_attempts"] for c in CODES] == [2, 1, 1]


def test_morning_conflict_revokes_even_on_complete_afternoon_repair():
    o = start()
    run(o, at(11, 30), series(A, at(11, 30)))
    run(o, at(15), series(A))
    store = o.parent.index_minute_store()
    store.docs[D, A]["conflicts"] = ["10:00:00"]
    assert not store.read(D, (A,))[A]["verified"]
    run(o, at(15, 0, 40), [row(at(10))])
    assert not store.docs[D, A]["verified"]
    assert snapshot(o).settlement == "unverified"


def test_correcting_flags_on_failed_write_does_not_forge_publication():
    o = start()
    run(o, at(15), series(A))
    store = o.parent.index_minute_store()
    del store.docs[D, A]["rows"]["10:00:00"]
    with patch.object(store, "write", return_value=False):
        run(o, at(15, 0, 40), series(A))
    assert snapshot(o).settlement == "unverified" and snapshot(o).coverage == "partial"
    assert not monitor(o, o.now()).indices[A]["verified"]
    run(o, at(15, 1, 40), series(A))
    assert snapshot(o).settlement == "verified"


def test_report_without_minute_object_must_prove_ownership():
    o = start()
    run(o, at(10), series(A, at(10)))
    state = dict(index_minute_instance=o.instance, objects={"index_rt_min": o.apply_state()})
    o.parent.set_health(KEY, state)
    other = {"objects": {"stock_rt_min": {"version": 7}}}
    for payload in (other, dict(other, index_minute_instance="wrong")):
        o.parent.set_health(KEY, payload)
        assert o.parent.get_health(KEY) == state
    o.parent.set_health(KEY, dict(other, index_minute_instance=o.instance))
    assert o.parent.get_health(KEY)["objects"] == other["objects"]


def test_health_write_failure_does_not_take_back_confirmed_minutes():
    o = start()
    with patch.object(o.parent, "set_health", side_effect=RealtimeStateStoreUnavailable("offline")):
        run(o, at(10), series(A, at(10)))
    assert snapshot(o).coverage == "complete"
    assert monitor(o, o.now()).indices == {}
    assert o.apply_state()["codes"] == [A]


def test_bad_active_bytes_are_compared_verbatim_before_replacement():
    o = start()
    run(o, at(10), [row(at(10))])
    store = parser_for([b"\xff"])
    expected = store.active()
    store.client.eval = Mock(return_value=0)
    assert not store.activate(o.apply_state(), expected=expected)
    assert store.client.eval.call_args.args[3] == b"\xff"


def test_session_calendar_is_shared_only_after_database_verification():
    from sqlalchemy import event

    sessions = database()
    statements = []
    event.listen(
        sessions.kw["bind"],
        "before_cursor_execute",
        lambda conn, cur, sql, values, *_: statements.append((sql, values)),
    )
    o = collector(sessions=sessions)
    for i, code in enumerate(CODES):
        run(o, at(10, 0, i * 5), series(code, at(10)))
    assert len([sql for sql, _ in statements if "trade_calendar" in sql and "LIMIT" in sql]) == 1
    statements.clear()
    s = o.parent.index_minute_store()
    base = s.docs[D, B]["base"]
    base["volumes"].pop("2026-12-18")
    base["volume_sum"] = None
    run(o, at(10, 1), [])
    assert not any("trade_calendar" in sql for sql, _ in statements)
    assert [values for sql, values in statements if "index_daily_serving" in sql] == [(B, "2026-12-18")]


def test_restart_rechecks_calendar_at_base_interval_after_database_interruption():
    from sqlalchemy.exc import SQLAlchemyError
    from src.foundation.realtime import index_rt_min_collector as module

    old = start()
    run(old, at(15), series(A))
    base = old.parent.index_minute_store().docs[D, A]["base"]
    base["dates"][3] = "2026-12-20"
    base["volumes"]["2026-12-20"] = base["volumes"].pop("2026-12-18")
    current = start(parent=old.parent, start=at(15, 0, 40))
    with patch.object(module, "previous_dates", side_effect=SQLAlchemyError("offline")):
        run(current, current.now())
    assert current.health["base_error"] == "base_unavailable"
    run(current, at(15, 1))
    assert current.health["base_error"] is None and not calls(current)
    assert current.health["indices"][A]["base"]["dates"][3] == "2026-12-18"


@pytest.mark.parametrize("interrupt", ["stop", "midnight"])
def test_waiter_does_not_send_when_stop_or_date_changes_before_release(interrupt):
    from src.foundation.clients.bounded_tushare_call import BoundedTushareError

    o = collector((A, B), daily_max_calls_per_minute=7)
    run(o, at(15, 0, 40))
    o.client.call_bounded.side_effect = BoundedTushareError("slot_missed", "quota")
    run(o, at(15, 0, 45))
    run(o, at(15, 1, 40))
    assert o.health["indices"][A]["last_result"] == "quota_reserved"
    assert list(o.unserved) == [B, A]

    def interrupt_wait(**kwargs):
        if interrupt == "stop":
            o.stop.set()
        else:
            o.now = lambda: at(0) + timedelta(days=1)
        kwargs["check"]()
        pytest.fail("must stop before sending")

    o.client.call_bounded.side_effect = interrupt_wait
    run(o, at(15, 1, 45))
    info = o.health["indices"][B]
    assert not info["recovery_attempts"] and info["send_status"] == "not_sent"
    assert o.health["last_error"] == "stopped"
