from contextlib import nullcontext
from datetime import timedelta
from threading import Event, enumerate as threads
from unittest.mock import Mock

import pytest

from src.cli_parts import realtime_handlers
from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.clients.tushare_client import TushareRateLimitError
from src.foundation.realtime import InMemoryRealtimeStateStore, RealtimeStateStoreUnavailable
from src.foundation.realtime.index_rt_daily_collector import IndexDailyCollector
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config
from tests.test_realtime_index_rt_daily_source import CODES, sample_rows
from tests.test_realtime_index_rt_daily_store import AT

# Synthetic limits for fault injection only. No runtime defaults.
ENABLED = dict(enabled=True, source_timeout_seconds=4, max_response_bytes=65536,
               stale_after_seconds=8, lease_ttl_seconds=9)


def collector(trading=True):
    session = Mock()
    session.scalar.return_value = trading
    obj = IndexDailyCollector(make_realtime_runtime_config(index=ENABLED).index_rt_daily,
                              InMemoryRealtimeStateStore(), lambda: nullcontext(session), Event(),
                              now=lambda: AT, client=Mock())
    obj.codes = CODES
    obj.client.call_bounded.return_value = sample_rows()
    return obj


@pytest.mark.parametrize("trading,status", [(None, "unknown"), (False, "market_closed")])
def test_closed_or_missing_calendar(trading, status):
    obj = collector(trading)
    obj.run_slot(AT)
    assert obj.health["collection_status"] == status
    assert obj.health["last_error"] == ("calendar_missing" if trading is None else None)
    obj.client.call_bounded.assert_not_called()


def test_virtual_day_endpoints_and_recovery():
    obj = collector()
    now = AT.replace(hour=11, minute=29, second=59)
    attempts = []

    def wait(seconds):
        nonlocal now
        now += timedelta(seconds=seconds, milliseconds=1)
        return len(attempts) == 3

    def take(slot):
        nonlocal now
        attempts.append(slot.strftime("%H:%M:%S"))
        if slot.hour == 13:
            now += timedelta(seconds=4)

    obj.now = lambda: now
    obj.stop.wait = wait
    obj.run_slot = take
    obj._schedule()
    assert attempts == ["11:30:00", "13:00:00", "13:00:06"]
    assert obj.health["skipped_slots"] == 2
    attempts.clear()
    now = AT.replace(hour=14, minute=59, second=59)
    obj._schedule()
    assert attempts[:2] == ["15:00:00", "09:30:00"]


@pytest.mark.parametrize("failure,code", [
    (BoundedTushareError("rt_idx_k.source_deadline_exceeded", "test"), "rt_idx_k.source_deadline_exceeded"),
    (TushareRateLimitError(api_name="rt_idx_k", message="sensitive"), "rate_limited"),
])
def test_no_retry_or_stale_lease(failure, code):
    obj = collector()
    obj.client.call_bounded.side_effect = failure
    obj.run_slot(AT)
    assert obj.health["last_error"] == code and "sensitive" not in str(obj.health)
    assert obj.health["last_failure"] == code
    obj.run_slot(AT)
    obj.client.call_bounded.assert_called_once()
    assert obj.health["skipped_slots"] == 1
    obj.now = lambda: AT + timedelta(seconds=3)
    obj.client.call_bounded.side_effect = None
    obj.run_slot(obj.now())
    assert obj.health["updated_count"] == 10 and obj.client.call_bounded.call_count == 2
    assert obj.health["last_error"] is None and obj.health["last_failure"] == "not_claimed"
    assert obj.health["last_failure_at"] == AT.isoformat()


def test_preflight_and_cross_day_do_not_publish():
    obj = collector()

    def slow_limit(**kwargs):
        obj.now = lambda: AT + timedelta(seconds=3)
        kwargs["before_request"]()
        pytest.fail("missed slot sent")

    obj.client.call_bounded.side_effect = slow_limit
    obj.run_slot(AT)
    assert obj.health["last_error"] == "rt_idx_k.slot_missed"

    def midnight(**kwargs):
        obj.now = lambda: AT + timedelta(days=1)
        return sample_rows()

    obj.client.call_bounded.side_effect = midnight
    obj.run_slot(AT + timedelta(seconds=3))
    assert obj.health["last_error"] == "day_changed"
    assert obj.store.index_daily_store().read(CODES) == {}


def test_partial_and_lost_health_do_not_revert_quotes():
    obj = collector()
    obj.store.set_health = Mock(side_effect=RealtimeStateStoreUnavailable("no health"))
    obj.run_slot(AT)
    daily = obj.store.index_daily_store()
    first = daily.read(CODES)
    assert len(first) == 10
    obj.now = lambda: AT + timedelta(seconds=3)
    obj.client.call_bounded.return_value = [dict(row, close="1.5") for row in sample_rows() if row["ts_code"] != "899050.BJ"]
    obj.run_slot(obj.now())
    assert obj.health["missing_codes"] == ["899050.BJ"] and obj.health["updated_count"] == 9
    assert daily.read(CODES)["899050.BJ"] == first["899050.BJ"]


def test_cli_concurrent_and_bounded_exit(monkeypatch):
    active = Event()
    ended = Event()
    store = InMemoryRealtimeStateStore()

    def run(self):
        active.set()
        assert self.stop.wait(5)
        ended.set()

    def etf_cycle(_):
        assert active.wait(5)
        return Mock(feed_runs=())

    monkeypatch.setattr(IndexDailyCollector, "_schedule", run)
    monkeypatch.setattr(realtime_handlers, "get_realtime_runtime_config",
                        lambda _: make_realtime_runtime_config(index=ENABLED))
    monkeypatch.setattr(realtime_handlers, "build_realtime_state_store", lambda _: store)
    monkeypatch.setattr(realtime_handlers, "RealtimeCollectorService", lambda **_: Mock(run_due_cycle=etf_cycle))
    realtime_handlers.run_realtime_collector_serve(session_local=nullcontext, max_cycles=1, echo_fn=Mock())
    assert ended.is_set() and not any(t.name == "index-rt-daily" for t in threads())
    assert store.get_health("tushare_rt_idx_k")["thread_running"] is False


def test_disabled_and_bad_universe_are_isolated(monkeypatch):
    store = InMemoryRealtimeStateStore()
    with realtime_handlers._index_daily_thread(make_realtime_runtime_config().index_rt_daily, store, nullcontext, Event()) as stop:
        assert stop is None
    assert store.get_health("tushare_rt_idx_k")["collection_status"] == "disabled"
    from src.biz.services.wealth.market.index_detail.index_detail_universe import IndexDetailQueryError, IndexDetailUniverseService
    monkeypatch.setattr(IndexDetailUniverseService, "load_universe", Mock(side_effect=IndexDetailQueryError()))
    with realtime_handlers._index_daily_thread(make_realtime_runtime_config(index=ENABLED).index_rt_daily, store, nullcontext, Event()) as stop:
        assert stop is None
    assert store.get_health("tushare_rt_idx_k")["last_error"] == "universe_unavailable"


def test_outside_slots_and_stop_are_not_outbound():
    obj = collector()
    for hour, minute in [(9, 0), (12, 15), (15, 1)]:
        obj.run_slot(AT.replace(hour=hour, minute=minute, second=0))
    obj.stop.set()
    obj.run_slot(AT)
    obj.client.call_bounded.assert_not_called()


def test_abnormal_exit_is_observable_and_unknown_attempt_is_separate():
    obj = collector()

    def failed(**kwargs):
        kwargs["timing"]["spawn_mono"] = 1
        raise BoundedTushareError("source_connection_failed", "test")

    obj.client.call_bounded.side_effect = failed
    obj.run_slot(AT)
    assert obj.health["unknown_attempts"] == 1 and obj.health["calls_last_minute"] == 0
    obj._schedule = Mock(side_effect=RuntimeError("sensitive"))
    obj.run(CODES, "v1")
    health = obj.store.get_health("tushare_rt_idx_k")
    assert not health["thread_running"] and health["last_error"] == "RuntimeError"
    assert "sensitive" not in str(health)
