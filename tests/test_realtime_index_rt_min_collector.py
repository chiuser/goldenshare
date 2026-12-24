from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest

from src.biz.queries.realtime_index_rt_min_query_service import IndexMinuteNotEnabled, RealtimeIndexRtMinQueryService
from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.realtime import RealtimeFeedUnavailable, RealtimeStateStoreUnavailable
from src.foundation.realtime.index_rt_min import lag_seconds, session_at
from src.foundation.realtime.index_rt_min_base import read_bases
from tests.realtime_index_minute_helpers import CODES, DAY, TIMES, at, calls, collector, database, row, run, series

A, B, C = CODES
DAILY, LATEST = "rt_idx_min_daily", "rt_idx_min"


def query(obj, code=A):
    return RealtimeIndexRtMinQueryService(store=obj.parent, now_provider=obj.now).build_snapshot(code)


def test_2880_regular_slots_full_day_and_no_lunch_bar():
    obj = collector((A,))
    # Clock and expected rows come from exchange sessions, not the production time helper.
    for start in (at(9, 30), at(13)):
        for i in range(1440):
            stamp = start + timedelta(seconds=i * 5)
            tick = stamp.replace(second=0)
            if tick == at(13):
                tick = at(11, 30)
            run(obj, stamp, [row(tick)])
        close = start + timedelta(hours=2)
        run(obj, close, series(A, close))
        assert query(obj).settlement == "verified"
        run(obj, close + timedelta(seconds=5))
    assert len(calls(obj)) == 2882
    assert calls(obj).count((DAILY, A)) == 3
    data = query(obj)
    assert [p.time for p in data.points] == [stamp.time().isoformat() for stamp in TIMES]
    assert len(data.points) == 241 and data.coverage == "complete"
    assert lag_seconds(at(13, 0, 5), "11:30:00") == 5


def test_cold_rotates_then_partial_missed_without_later_point():
    obj = collector()
    for i, code in enumerate(CODES):
        run(obj, at(9, 30, 5 * i), [row(at(9, 30), code)])
    assert calls(obj) == [(DAILY, code) for code in CODES]
    for i in (0, 5, 10, 15):
        run(obj, at(9, 31, i), [row(at(9, 31)), row(at(9, 31), B), row(at(9, 30), C, close=5)])
    assert calls(obj)[3:] == [(LATEST, ",".join(CODES))] * 3 + [(DAILY, C)]
    assert obj.health["indices"][C]["lag_seconds"] == 15
    run(obj, at(9, 31, 20), [row(at(9, 31)), row(at(9, 31), B)])
    run(obj, at(9, 31, 25), series(C, at(9, 31)))
    assert calls(obj)[-2:] == [(LATEST, ",".join(CODES)), (DAILY, C)]
    assert query(obj, C).coverage == "complete"
    run(obj, at(9, 31, 30))
    assert calls(obj)[-1][0] == LATEST


def test_restart_at_lunch_then_three_indices_share_twelve_latest_calls():
    obj = collector(start=at(12))
    run(obj, at(12))
    assert not calls(obj)
    for i, code in enumerate(CODES):
        run(obj, at(13, 0, 5*i), series(code, at(11, 30)))
    for i in range(12):
        run(obj, at(13, 1, 5*i), [row(at(13, 1), code) for code in reversed(CODES)])
    assert calls(obj) == [(DAILY, code) for code in CODES] + [(LATEST, ",".join(CODES))] * 12
    assert all(query(obj, code).coverage == "complete" for code in CODES)


def test_first_good_row_after_conflict_gets_basis_before_next_recheck():
    obj = collector((A,))
    run(obj, at(9, 30), [row(at(9, 30)), row(at(9, 30), close=3500)])
    assert query(obj).points == [] and obj.health["indices"][A]["conflicts"] == ["09:30:00"]
    run(obj, at(9, 30, 5), [row(at(9, 30))])
    assert query(obj).pre_close == "3578.6268"
    run(obj, at(9, 30, 10), [row(at(9, 30), close=3510)])
    assert not obj.health["indices"][A]["conflicts"] and query(obj).points[0].point == "3510"


def test_unconfirmed_activation_blocks_fetch_then_restarts_with_smaller_list(monkeypatch):
    original = collector()
    store = original.parent.index_minute_store()
    with monkeypatch.context() as patch:
        patch.setattr(store, "activate", Mock(return_value=False))
        run(original, at(9, 30))
        assert not calls(original) and original.apply_state() is None
    for i, code in enumerate(CODES):
        run(original, at(9, 30, 5 + 5*i), [row(at(9, 30), code)])
    assert query(original, C).last_minute == "09:30:00"
    new = collector((A,), parent=original.parent, start=at(9, 30, 20))
    new.cfg = replace(new.cfg, version=original.cfg.version + 1)
    run(new, at(9, 30, 20), [row(at(9, 30))])
    assert calls(new) == [(DAILY, A)] and query(new).coverage == "complete"
    with pytest.raises(IndexMinuteNotEnabled):
        query(new, C)
    run(original, at(9, 30, 25))
    assert len(calls(original)) == 3 and original.apply_state() is None


def test_gap_null_volume_same_minute_revision_and_non_regression():
    obj = collector((A,))
    run(obj, at(9, 32), [row(at(9, 32)), row(at(9, 30), vol=0)])
    data = query(obj)
    assert data.coverage == "partial" and data.missing_times == ["09:31:00"]
    assert data.points[-1].volume_ratio is None
    run(obj, at(9, 32, 5), [row(at(9, 32), close=3500)])
    run(obj, at(9, 32, 10), [row(at(9, 31), vol=None)])
    assert calls(obj)[-1] == (DAILY, A)
    assert query(obj).points[-1].volume_ratio is None
    run(obj, at(9, 32, 15), [row(at(9, 31), close=222)])
    assert query(obj).points[1].point == "3583"
    run(obj, at(9, 32, 20), [row(at(9, 32)), row(at(9, 32), close=1)])
    assert query(obj).points[-1].point == "3500"
    run(obj, at(9, 32, 25), [row(at(9, 31), vol=0), row(at(9, 32), vol=0)])
    assert calls(obj)[-1] == (DAILY, A)
    assert query(obj).points[-1].volume_ratio == "0.0000"


@pytest.mark.parametrize("i,through,total,base,ratio", [
    (0, at(10, 18), 15173840100, 203306395000, "1.8659"),
    (1, at(14, 28), 12059704643, 76308829624, "0.9118"),
    (2, at(14, 28), 1916186519, 11963976202, "0.9240"),
])
def test_prod_sample_total_shares_and_ratios(i, through, total, base, ratio):
    # LLD §6.2: synthetic allocation of the measured cumulative volumes, including the auction.
    code = CODES[i]
    obj = collector((code,))
    rows = series(code, through)
    rows[0]["vol"] = total - (len(rows) - 1) * 100
    rows[-1]["close"] = "3573.047"
    run(obj, through, rows)
    data = query(obj, code)
    assert Decimal(obj.health["indices"][code]["base"]["volume_sum"]) == base
    assert data.points[0].volume_ratio is None and data.points[-1].volume_ratio == ratio
    if not i:
        assert data.points[-1].change_pct == "-0.1559"


@pytest.mark.parametrize("close,count", [(at(11, 30), 121), (at(15), 241)])
def test_delayed_close_requires_three_more_slots(close, count):
    obj = collector()
    for i, code in enumerate(CODES * 2):
        rows = series(code, close)
        run(obj, close + timedelta(seconds=5 * i), rows[:-1] if i < 3 else rows)
        if i == 3:
            assert query(obj).settlement == "verified"
            assert query(obj, B).settlement == query(obj, C).settlement == "pending"
    assert calls(obj) == [(DAILY, c) for c in CODES * 2]
    for code in CODES:
        assert query(obj, code).settlement == "verified"
        assert len(query(obj, code).points) == count
    run(obj, close + timedelta(minutes=1))
    assert len(calls(obj)) == 6


def test_only_missing_code_after_close_restart_empty_retry_and_midnight():
    obj = collector()
    for i, code in enumerate(CODES):
        run(obj, at(15, 0, 5*i), series(code))
    store = obj.parent.index_minute_store()
    del store.docs[DAY.isoformat(), B]
    obj = collector(parent=obj.parent, start=at(15, 2))
    run(obj, at(15, 2, 40))
    assert calls(obj) == []
    assert query(obj, B).coverage == "waiting" and query(obj, B).settlement == "unverified"
    run(obj, at(15, 2, 45))
    assert obj.health["indices"][B]["recovery_reason"] == "cache_missing"
    run(obj, at(15, 2, 50))
    run(obj, at(15, 3, 45), series(B)[:-1])
    assert query(obj, B).missing_times == ["15:00:00"]
    run(obj, at(15, 4, 45), series(B))
    assert obj.health["indices"][B]["recovery_reason"] == "gap"
    run(obj, at(15, 5, 45))
    assert calls(obj) == [(DAILY, B)] * 3 and query(obj, B).settlement == "verified"
    del store.docs[DAY.isoformat(), B]
    run(obj, at(15, 6, 45), series(B))
    assert len(calls(obj)) == 4
    run(obj, at(0) + timedelta(days=1))
    assert len(calls(obj)) == 4
    with pytest.raises(RealtimeFeedUnavailable):
        query(obj)


def test_late_final_bar_fills_without_whole_series_certification():
    obj = collector((A,))
    rows = series(A)
    rows[-3].update(vol=0, amount=0)
    rows[-2].update(vol=0, amount=0)
    rows[-1].update(close="3583.724", amount="7168007550.6", vol=531208000)
    run(obj, at(15), rows[:-1])
    assert query(obj).last_minute == "14:59:00"
    run(obj, at(15, 0, 40), rows[-1:])
    data = query(obj)
    assert data.coverage == "complete" and data.settlement == "unverified"
    assert [r.vol for r in data.points[-3:]] == ["0", "0", "531208000"]
    run(obj, at(15, 1, 40))
    assert len(calls(obj)) == 2


def test_missing_basis_is_restored_without_any_new_source_row():
    sessions = database()
    with sessions.begin() as db:
        db.get(IndexDailyServing, (A, DAY.replace(day=23))).close = None
        db.get(IndexDailyServing, (A, DAY.replace(day=21))).vol = None
    obj = collector((A,), sessions=sessions)
    run(obj, at(15), series(A))
    data = query(obj)
    assert not data.volume_base_ready and data.pre_close is None
    assert data.points[-1].change_pct is data.points[-1].volume_ratio is None
    received = obj.health["indices"][A]["received_at"]
    with sessions.begin() as db:
        db.get(IndexDailyServing, (A, DAY.replace(day=23))).close = Decimal("3578.6268")
        db.get(IndexDailyServing, (A, DAY.replace(day=21))).vol = Decimal("414757263")
    run(obj, at(15, 1))
    data = query(obj)
    assert data.volume_base_ready and data.pre_close == "3578.6268"
    assert data.points[-1].change_pct and data.points[-1].volume_ratio
    assert data.settlement == "verified" and obj.health["indices"][A]["received_at"] == received
    assert calls(obj) == [(DAILY, A)]


def test_calendar_gap_independent_previous_close_no_sixth_day():
    sessions = database()
    with sessions.begin() as db:
        db.get(TradeCalendar, ("SSE", DAY.replace(day=20))).pretrade_date = None
        base = read_bases(db, DAY, {A: {}})[A]
        assert base["pre_close"] == "3578.6268" and base["volume_sum"] is None
        assert base["dates"] == ["2026-12-23", "2026-12-22", "2026-12-21"]


def test_stopped_no_calendar_holiday_failure_or_lease_loss():
    sessions = database()
    with sessions.begin() as db:
        db.get(TradeCalendar, ("SSE", DAY)).is_open = False
    obj = collector((A,), sessions=sessions)
    run(obj, at(9, 30))
    assert query(obj).session == "non_trading_day"
    obj.stop.set()
    run(obj, at(9, 31))
    assert not calls(obj)
    obj = collector((A,))
    obj.client.call_bounded.side_effect = BoundedTushareError("source_timeout", "secret")
    run(obj, at(9, 30))
    run(obj, at(9, 30))
    assert calls(obj) == [(DAILY, A)] and "secret" not in str(obj.health)
    assert query(obj).coverage == "waiting"
    store = obj.parent.index_minute_store()
    store.active = Mock(side_effect=RealtimeStateStoreUnavailable("secret"))
    run(obj, at(9, 30, 5))
    assert len(calls(obj)) == 1 and obj.health["last_error"] == "redis_unavailable"
    assert session_at(at(13), True)[1][-1] == "11:30:00"


def test_post_close_rotating_checks_read_only_assigned_documents():
    obj = collector()
    for i, code in enumerate(CODES):
        run(obj, at(15, 0, 5*i), series(code))
    store = obj.parent.index_minute_store()
    store.read = Mock(wraps=store.read)
    for sec in range(40, 60, 5):
        run(obj, at(15, 0, sec))
    run(obj, at(15, 1))
    assert [c.args[1] for c in store.read.call_args_list] == [(A,), (B,), (C,)]
    assert len(calls(obj)) == 3


def test_cache_loss_before_reconnect_and_recovery_does_not_repeat_slot():
    obj = collector((A,))
    run(obj, at(15), series(A))
    store = obj.parent.index_minute_store()
    store.docs.clear()
    store.state = store.last = None
    run(obj, at(15, 0, 40))
    assert store.active()["codes"] == [A] and query(obj).coverage == "waiting"
    assert len(calls(obj)) == 1
    run(obj, at(15, 1, 40), series(A))
    assert len(calls(obj)) == 2 and query(obj).settlement == "verified"


def test_unknown_calendar_can_become_open_and_conflicting_universe_stops_fetch():
    sessions = database()
    now = at(9, 30) + timedelta(days=1)
    obj = collector((A,), sessions=sessions, start=now)
    run(obj, now)
    assert obj.health["collection_status"] == "calendar_unknown" and not calls(obj)
    with sessions.begin() as db:
        db.add(TradeCalendar(exchange="SSE", trade_date=now.date(), pretrade_date=DAY, is_open=True))
    run(obj, now + timedelta(seconds=5), [row(now)])
    assert query(obj).coverage == "complete"
    new = collector((A,), sessions=sessions, start=now + timedelta(seconds=10), parent=obj.parent)
    new.universe_version = "v2"
    run(new, new.now())
    assert new.apply_state() is None and not calls(new)
    with pytest.raises(RealtimeFeedUnavailable):
        query(new)


def test_attempt_cannot_skip_or_commit_after_cancel_or_owner_expiry():
    obj = collector((A,))
    run(obj, at(9, 30, 1))
    assert not calls(obj)

    def delayed(**kwargs):
        obj.now = lambda: at(9, 30, 10)
        kwargs["before_request"]()
        pytest.fail("late request left the process")

    obj.client.call_bounded.side_effect = delayed
    run(obj, at(9, 30, 5))
    assert obj.health["last_error"] == "slot_missed"

    def lost(**kwargs):
        obj.parent.index_minute_store().expires = 0
        return [row(at(9, 30))]

    obj.client.call_bounded.side_effect = lost
    run(obj, at(9, 30, 10))
    assert query(obj).coverage == "waiting" and obj.health["last_error"] == "write_not_confirmed"

    def cancelled(**kwargs):
        obj.stop.set()
        return [row(at(9, 30))]

    obj.client.call_bounded.side_effect = cancelled
    run(obj, at(9, 30, 15))
    assert query(obj).coverage == "waiting"


def test_wrong_day_ignored_and_health_failure_does_not_undo_business(monkeypatch):
    obj = collector((A,))
    monkeypatch.setattr(obj.parent, "set_health", Mock(side_effect=RealtimeStateStoreUnavailable("offline")))
    run(obj, at(9, 30), [row(at(9, 30))])
    run(obj, at(9, 31), [row(at(9, 31) - timedelta(days=1))])
    result = query(obj)
    assert result.last_minute == "09:30:00" and result.missing_times == ["09:31:00"]
    assert obj.health["invalid_rows"] == 1


def test_real_thread_stop_shared_with_daily_and_bad_universe_isolated(monkeypatch):
    from contextlib import nullcontext
    from threading import Event, enumerate as threads

    from src.cli_parts import realtime_handlers
    from src.foundation.realtime import InMemoryRealtimeStateStore
    from src.foundation.realtime.index_rt_daily_collector import IndexDailyCollector
    from src.foundation.realtime.index_rt_min_collector import IndexMinuteCollector
    from tests.realtime_runtime_config_helpers import make_realtime_runtime_config
    from tests.realtime_index_minute_helpers import OPTIONS
    from tests.test_realtime_index_rt_daily_collector import ENABLED

    active = Event()
    daily = Event()
    store = InMemoryRealtimeStateStore()
    from src.app.dependencies.realtime import index_minute_universe
    cfg = make_realtime_runtime_config(index_min=OPTIONS | {"universe_version": index_minute_universe()[0]},
                                       index=ENABLED)

    def day_run(self, *args):
        daily.set()
        self.stop.wait()

    def minute_run(self):
        active.set()
        self.stop.wait()

    monkeypatch.setattr(IndexDailyCollector, "run", day_run)
    monkeypatch.setattr(IndexMinuteCollector, "run", minute_run)
    with realtime_handlers._index_threads(cfg, store, nullcontext) as (stop, worker):
        assert active.wait(5) and daily.wait(5)
        assert worker.stop is stop and worker.codes == CODES
    assert stop.is_set() and not any(t.name in ("index-rt-daily", "index-rt-min") for t in threads())
    active.clear()
    cfg = make_realtime_runtime_config(index_min=OPTIONS | {"ts_codes": ["999999.SH"]})
    with realtime_handlers._index_threads(cfg, store, nullcontext) as (_, worker):
        assert worker.apply_state() is None and not active.is_set()
        assert not store.index_minute_store().active()["available"]
