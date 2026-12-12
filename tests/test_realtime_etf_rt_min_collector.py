from datetime import timedelta
from unittest.mock import Mock

import pytest

from src.foundation.clients.tushare_client import TushareApiError
from src.foundation.realtime.collector_service import RealtimeCollectorService
from src.foundation.realtime.etf_rt_min import TushareEtfRtMinProvider
from src.foundation.realtime.etf_rt_min_collector import EtfRtMinCollector, EtfRtMinCycleResult
from src.foundation.realtime.etf_rt_min_store import EtfMinuteStore, EtfMinuteWindowProgress, EtfMinuteWindowSnapshot
from src.foundation.realtime.market_clock import CollectionWindowContext
from src.foundation.realtime.state_store import InMemoryRealtimeStateStore
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, SAMPLE_DATE, WATCHLIST, at, bar, configure_realtime_watchlist


# Synthetic offsets exercise scheduling branches. Production starts disabled with null parameters.
ENABLED_CONFIG = {
    "enabled": True, "first_request_delay_seconds": 2, "retry_offsets_seconds": [6, 10],
    "source_timeout_seconds": 3, "lease_ttl_seconds": 5, "window_deadline_seconds": 20,
    "max_response_bytes": 4096,
}


def snapshot(bars=(), state="not_ready", gap_reason=None, *, codes=WATCHLIST):
    missing = tuple(code for code in codes if all(row.ts_code != code for row in bars))
    return EtfMinuteWindowSnapshot(bars, codes, missing, (), state, (), None, gap_reason)


def test_offsets_choose_latest_due_slot_and_recover_expired_lease() -> None:
    collector = EtfRtMinCollector(
        config=make_realtime_runtime_config(etf_min=ENABLED_CONFIG).etf_rt_min,
        store=Mock(), health_store=Mock(),
    )
    end = at(SAMPLE_DATE, 10, 30)
    grid = {"1min": (end,)}
    chosen = collector._next_action(end + timedelta(seconds=11), grid, {})
    assert (chosen.freq, chosen.attempt_id, chosen.due_at) == ("1min", 3, end + timedelta(seconds=10))

    reading = {("1min", end): EtfMinuteWindowProgress("partial", 1, end + timedelta(seconds=15))}
    wait = collector._next_action(end + timedelta(seconds=11), {"1min": (end,)}, reading)
    assert wait.attempt_id is None and wait.due_at == end + timedelta(seconds=15)
    take_over = collector._next_action(end + timedelta(seconds=15), {"1min": (end,)}, reading)
    assert take_over.attempt_id == 3
    missed = collector._next_action(end + timedelta(seconds=20), {"1min": (end,)}, reading)
    assert missed.gap_reason == "deadline"


@pytest.mark.parametrize(("hour", "minute", "elapsed", "expanded"), [
    (9, 30, 1, False), (14, 0, 181, False), (15, 0, 241, False), (9, 30, 1, True),
])
def test_unified_collector_requests_only_one_minute_even_with_older_long_period_keys(
    hour, minute, elapsed, expanded, tmp_path, monkeypatch,
):
    if expanded:
        configure_realtime_watchlist(monkeypatch, tmp_path, start=SAMPLE_DATE)
    codes = EXPANDED_WATCHLIST if expanded else WATCHLIST
    end = at(SAMPLE_DATE, hour, minute)
    now = end + timedelta(seconds=2)
    config = make_realtime_runtime_config(etf_min=ENABLED_CONFIG)
    store = Mock(spec=EtfMinuteStore)
    store.start_window_attempt.return_value = True
    store.write_etf_minute_window.return_value = True
    market = Mock()
    market.resolve.return_value = CollectionWindowContext(now, True, "open", ())

    def progress(day, grid):
        assert day == SAMPLE_DATE and list(grid) == ["1min"]
        assert len(grid["1min"]) == elapsed and grid["1min"][-1] == end
        return {("1min", earlier): EtfMinuteWindowProgress("complete", 1) for earlier in grid["1min"][:-1]} | {
            ("60min", end): EtfMinuteWindowProgress("partial", 1),
        }

    complete = snapshot(tuple(bar(end, code) for code in codes), "complete", codes=codes)
    store.read_day_progress.side_effect = progress
    store.read_etf_minute_window.side_effect = [snapshot(codes=codes), complete]
    source = Mock()

    def fetch(**options):
        options["before_request"]()
        return [{"ts_code": code, "freq": "1MIN", "time": end.strftime("%Y-%m-%d %H:%M:%S"),
                 "open": 1, "close": 1, "high": 1, "low": 1, "vol": 0, "amount": 0} for code in codes]

    source.call_bounded.side_effect = fetch
    health = InMemoryRealtimeStateStore()
    live_etf = EtfRtMinCollector(config=config.etf_rt_min, store=store, health_store=health,
                                 provider=TushareEtfRtMinProvider(source), market_clock=market,
                                 now_provider=lambda: now)
    daily = Mock()
    daily.run_cycle.return_value = Mock(status="disabled", collection_status="idle", batch_id=None)
    collector = RealtimeCollectorService(store=health, config=config, daily_collector=daily,
                                         etf_rt_min_collector=live_etf)
    collector.run_due_cycle(Mock())
    source.call_bounded.assert_called_once()
    assert source.call_bounded.call_args.kwargs["params"] == {"freq": "1MIN", "ts_code": ",".join(codes)}
    assert source.call_bounded.call_args.kwargs["etf_trade_date"] == SAMPLE_DATE
    assert [call.args[1] for call in store.read_etf_minute_window.call_args_list] == ["1min", "1min"]
    store.write_etf_minute_window.assert_called_once()
    assert store.write_etf_minute_window.call_args.args[1:3] == ("1min", end)
    assert tuple(row.ts_code for row in store.write_etf_minute_window.call_args.args[3]) == codes


def test_collector_persists_partial_then_finishes_the_same_minute() -> None:
    end = at(SAMPLE_DATE, 10, 31)
    now = end + timedelta(seconds=2)
    health = InMemoryRealtimeStateStore()
    store = Mock(spec=EtfMinuteStore)
    store.read_day_progress.return_value = {}
    store.start_window_attempt.return_value = True
    store.write_etf_minute_window.return_value = True
    partial = snapshot((bar(end, WATCHLIST[0]),), "partial")
    complete = snapshot(tuple(bar(end, code) for code in WATCHLIST), "complete")
    store.read_etf_minute_window.side_effect = [snapshot(), partial, partial, complete]
    market = Mock()
    market.resolve.return_value = CollectionWindowContext(now, True, "open", ())
    provider = Mock()
    calls = []

    def fetch(freq, **options):
        assert freq == "1min"
        options["check"]()
        options["before_request"]()
        calls.append(now)
        return [
            {
                "ts_code": code, "freq": "1MIN",
                "time": "2026-12-04 10:31:00" if len(calls) > 1 or index == 0 else "2026-12-04 10:30:00",
                "open": 1, "close": 1, "high": 1, "low": 1, "vol": 0, "amount": 0,
            }
            for index, code in enumerate(WATCHLIST)
        ]

    provider.fetch.side_effect = fetch
    collector = EtfRtMinCollector(
        config=make_realtime_runtime_config(etf_min=ENABLED_CONFIG, etf_min_version=4).etf_rt_min,
        store=store, health_store=health, provider=provider, market_clock=market, now_provider=lambda: now,
    )
    first = collector.run_cycle(Mock())
    assert first.state == "partial" and first.stored_rows == 1
    assert store.start_window_attempt.call_args.kwargs["attempt"].outcome == "unknown"
    saved = store.write_etf_minute_window.call_args
    assert [row.ts_code for row in saved.args[3]] == [WATCHLIST[0]]
    assert saved.kwargs["attempt"].observations[WATCHLIST[1]].reason == "previous_bar"

    now = end + timedelta(seconds=6)
    store.read_day_progress.return_value = {("1min", end): EtfMinuteWindowProgress("partial", 1)}
    second = collector.run_cycle(Mock())
    assert second.state == "complete" and second.stored_rows == 14
    assert [start.kwargs["attempt"].attempt_id for start in store.start_window_attempt.call_args_list] == [1, 2]
    assert health.get_health("tushare_etf_rt_min_1min")["applied_version"] == 4

    store.read_day_progress.return_value = {("1min", end): EtfMinuteWindowProgress("complete", 2)}
    store.read_etf_minute_window.side_effect = None
    store.read_etf_minute_window.return_value = snapshot(state="gap", gap_reason="deadline")
    backlog = collector.run_cycle(Mock())
    assert provider.fetch.call_count == 2
    assert backlog.state == "gap" and backlog.minute_end < end


def test_collector_closes_permission_failure_without_retry() -> None:
    end = at(SAMPLE_DATE, 9, 31)
    now = end + timedelta(seconds=2)
    store = Mock(spec=EtfMinuteStore)
    store.read_day_progress.return_value = {}
    store.read_etf_minute_window.side_effect = [snapshot(), snapshot(state="gap", gap_reason="source_contract_or_permission")]
    store.start_window_attempt.return_value = True
    store.write_etf_minute_window.return_value = True
    market = Mock()
    market.resolve.return_value = CollectionWindowContext(now, True, "open", ())
    provider = Mock()

    def fetch(_freq, **options):
        options["before_request"]()
        raise TushareApiError(api_name="rt_etf_min", code=201, message="permission denied")

    provider.fetch.side_effect = fetch
    collector = EtfRtMinCollector(
        config=make_realtime_runtime_config(etf_min=ENABLED_CONFIG).etf_rt_min,
        store=store, health_store=InMemoryRealtimeStateStore(), provider=provider,
        market_clock=market, now_provider=lambda: now,
    )
    assert collector.run_cycle(Mock()).state == "gap"
    saved = store.write_etf_minute_window.call_args.kwargs
    assert saved["close_window"] and saved["attempt"].error_code == "201"
    assert saved["gap_reason"] == "source_contract_or_permission"


def test_collector_uses_trading_day_not_the_intraday_open_flag() -> None:
    end = at(SAMPLE_DATE, 15)
    now = end + timedelta(seconds=2)
    store, provider, market = Mock(spec=EtfMinuteStore), Mock(), Mock()
    store.read_day_progress.return_value = {}
    store.read_etf_minute_window.side_effect = [snapshot(), snapshot((bar(end, WATCHLIST[0]),), "partial")]
    store.start_window_attempt.return_value = store.write_etf_minute_window.return_value = True
    collector = EtfRtMinCollector(
        config=make_realtime_runtime_config(etf_min=ENABLED_CONFIG).etf_rt_min,
        store=store, health_store=InMemoryRealtimeStateStore(), provider=provider,
        market_clock=market, now_provider=lambda: now,
    )
    market.resolve.return_value = CollectionWindowContext(now, False, "market_closed", ())
    assert collector.run_cycle(Mock()).next_due_at is None
    store.read_day_progress.assert_not_called()
    provider.fetch.assert_not_called()

    market.resolve.return_value = CollectionWindowContext(now, True, "idle", ())

    def fetch(freq, **kwargs):
        assert freq == "1min"
        kwargs["before_request"]()
        return [{"ts_code": "510300.SH", "time": "2026-12-04 15:00:00", "freq": "1MIN", "amount": 0,
                 "open": 1, "close": 1, "high": 1, "low": 1, "vol": 0}]

    provider.fetch.side_effect = fetch
    result = collector.run_cycle(Mock())
    assert result.minute_end == end and result.state == "partial"
    provider.fetch.assert_called_once()


def test_unified_collector_default_disabled_and_enabled_sleep() -> None:
    now = at(SAMPLE_DATE, 10, 31)
    candidate = Mock(now=Mock(return_value=now))
    candidate.run_cycle.return_value = EtfRtMinCycleResult(now + timedelta(seconds=2))
    health = InMemoryRealtimeStateStore()
    daily = Mock()
    daily.run_cycle.return_value = Mock(status="disabled", collection_status="idle")
    daily.run_cycle.return_value.batch_id = None
    disabled = RealtimeCollectorService(
        store=health, config=make_realtime_runtime_config(etf_min_version=4),
        daily_collector=daily, etf_rt_min_collector=candidate,
    )
    disabled.run_due_cycle(Mock())
    candidate.run_cycle.assert_not_called()
    assert health.get_health("realtime_config_apply_state")["objects"]["etf_rt_min"]["version"] == 4

    enabled = RealtimeCollectorService(
        store=health, config=make_realtime_runtime_config(etf_min=ENABLED_CONFIG),
        daily_collector=daily, etf_rt_min_collector=candidate, monotonic_provider=lambda: 200,
    )
    assert enabled.run_due_cycle(Mock()).next_sleep_seconds == 2
    candidate.run_cycle.assert_called_once()
