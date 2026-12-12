from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import os
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from redis import Redis
from redis.exceptions import ConnectionError

from test_realtime_etf_rt_min import redis_client as redis_process_client

from src.foundation.realtime import etf_rt_min_store
from src.foundation.realtime.etf_rt_min import EtfMinuteBar, EtfMinuteSourceObservation
from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteStore, EtfMinuteWindowSnapshot
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
from src.ops.services.etf_realtime_monitor.feishu import classify_webhook_receipt
from src.ops.services.etf_realtime_monitor.runner import MonitorRunner
from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

DAY = date(2026, 12, 7)
END = datetime(2026, 12, 7, 9, 31, tzinfo=CN_TIMEZONE)
SPEC = MonitorSpec.load(DAY)
FIRST = MINUTES[0]
CODE = "510300.SH"
WAIT = timedelta(seconds=10)
AGE = timedelta(minutes=10)


@dataclass
class Clock:
    value: datetime

    def __call__(self):
        return self.value


@pytest.fixture
def monitor_redis(request):
    port = os.environ.get("GOLDENSHARE_ETF_TEST_REDIS_PORT")
    if port is None:
        yield request.getfixturevalue("redis_process_client")
    else:
        with Redis(host="127.0.0.1", port=int(port), socket_timeout=2, decode_responses=True) as client:
            assert client.ping()
            yield client


@pytest.fixture(scope="module")
def history():
    # Constant synthetic history makes each single-minute baseline exactly 100.
    amounts = {minute: dict.fromkeys(SPEC.codes, Decimal(100)) for minute in MINUTES}
    return {day: amounts for day in (
        date(2026, 11, 6) + timedelta(days=offset) for offset in range(31)
    ) if day.weekday() < 5 and day != date(2026, 11, 6)}


@pytest.fixture
def store_factory(monitor_redis):
    prefix = f"test:etf-monitor:{uuid4().hex}"
    server_time, _ = monitor_redis.time()
    expires_at = datetime.fromtimestamp(server_time, CN_TIMEZONE) + timedelta(hours=1)

    def store(day=DAY):
        return MonitorStateStore(
            monitor_redis, prefix=prefix, target="isolated", day=day, spec=SPEC, expires_at=expires_at,
        )

    return store


def baseline(history, day=DAY):
    dates = sorted(item for item in history if item < day)[-20:]
    return build_baseline({item: history[item] for item in dates}, SPEC)


def synthetic_baseline(history, day):
    previous_days = (day - timedelta(days=offset) for offset in range(1, 30))
    trading_days = [item for item in previous_days if item.weekday() < 5][:20]
    return build_baseline(dict.fromkeys(trading_days, next(iter(history.values()))), SPEC)


def bars(end, codes=SPEC.codes, *, at=None, overrides=None):
    published = at or end
    overrides = overrides or {}
    return tuple(EtfMinuteBar(
        end.date(), code, "1min", end, None, None, None, None, None,
        Decimal(str(overrides.get(code, 100))), published, published,
    ) for code in codes)


def snapshot(values=(), attempts=(), *, state=None, codes=SPEC.codes):
    missing = tuple(code for code in codes if code not in {bar.ts_code for bar in values})
    return EtfMinuteWindowSnapshot(
        values, codes, missing, (), state or ("partial" if missing else "complete"), attempts, None,
    )


def setup_runner(store, history, source, clock, *, enqueue=True):
    return MonitorRunner(store, source, clock=clock, wait=WAIT, delivery_age=AGE,
                         baseline=baseline(history), first_delivery_end=END if enqueue else None, replay=True)


def test_after_cutoff_uses_only_on_time_rows_and_records_late_once(store_factory, history):
    store = store_factory()
    start = END + timedelta(seconds=1)
    cutoff = END + WAIT
    late = cutoff + timedelta(microseconds=1)
    clock = Clock(END + timedelta(seconds=5))
    first_codes = tuple(code for code in SPEC.codes if code.endswith(".SH"))
    old_codes = tuple(code for code in SPEC.codes if code.endswith(".SZ"))
    assert (len(first_codes), len(old_codes)) == (9, 5)
    target_code = old_codes[-1]
    overrides = {"510300.SH": 400, "510310.SH": 800}
    early = tuple(replace(bar, open=Decimal("4"), close=Decimal("4.01"))
                  for bar in bars(END, first_codes, at=start, overrides=overrides))
    before_cutoff = cutoff - timedelta(seconds=1)
    next_start = cutoff - timedelta(milliseconds=500)
    before_late = bars(END, old_codes[:-1], at=before_cutoff)
    late_bar, = bars(END, (target_code,), at=late, overrides={target_code: 800})
    later = (replace(late_bar, open=Decimal("4"), close=Decimal("3.99")),)
    old = EtfMinuteAttempt(
        1, END, start, "response", 14,
        {code: EtfMinuteSourceObservation(END - timedelta(minutes=1), "previous_bar") for code in old_codes},
        9, start,
    )
    close = EtfMinuteAttempt(2, cutoff - timedelta(seconds=2), before_cutoff, "response", 14, {}, 4, before_cutoff)
    late_attempt = EtfMinuteAttempt(
        3, next_start, late, "response", 14,
        {target_code: EtfMinuteSourceObservation(END, "target_bar")}, 1, late,
    )
    reader = Mock(return_value=snapshot(early, (old,)))
    runner = setup_runner(store, history, reader, clock)
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=1))
    assert runner.run_once("worker") == "waiting"

    clock.value = late + timedelta(seconds=1)
    reader.return_value = snapshot(early + before_late + later, (old, close, late_attempt))
    assert runner.run_once("worker") == "committed"
    record = store.read_minute(FIRST)
    assert record["source_state"] == "complete" and record["settlement"] == "cutoff_partial"
    assert record["used_codes"] == [code for code in SPEC.codes if code != target_code]
    assert record["missing_codes"] == [target_code]
    assert record["missing_details"][target_code] == {
        "reason": "result_not_recorded_by_deadline", "source_minute_end": "2026-12-07T09:30:00+08:00",
        "attempt_id": 3, "source_attempt_id": 1,
    }
    assert record["selected"]["signature"][0] == "指数异动"
    assert record["total"]["reason"] == "incomplete_total"
    assert record["late"] == {target_code: late.isoformat()}
    original = store.read_delivery(FIRST)
    assert original["card"]["header"]["template"] == "red"

    restarted = MonitorRunner(store_factory(), reader, clock=clock, wait=WAIT, delivery_age=AGE)
    assert restarted.run_once("worker") == "waiting"
    assert not restarted.reconcile_late(FIRST)
    assert store.read_minute(FIRST) == record
    assert store.read_delivery(FIRST) == original


def test_cutoff_boundary_and_late_refresh_keep_the_original_judgment(store_factory, history):
    store = store_factory()
    clock = Clock(END + WAIT)
    on_time = bars(END, SPEC.codes[:-1], at=clock(), overrides={CODE: 400})
    reader = Mock(return_value=snapshot(on_time))
    runner = setup_runner(store, history, reader, clock)
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=1))
    assert runner.run_once("worker") == "committed"
    record = store.read_minute(FIRST)
    assert record["used_codes"] == list(SPEC.codes[:-1])
    original = store.read_delivery(FIRST)
    clock.value += timedelta(milliseconds=1)
    late_code = SPEC.codes[-1]
    reader.return_value = snapshot(on_time + bars(END, (late_code,), at=clock()))
    restarted = MonitorRunner(store_factory(), reader, clock=clock, wait=WAIT, delivery_age=AGE)
    assert restarted.reconcile_late(FIRST)
    assert not restarted.reconcile_late(FIRST)
    assert store.read_minute(FIRST) == record | {"late": {late_code: clock().isoformat()}}
    assert store.read_delivery(FIRST) == original


def test_backlog_before_first_delivery_is_recorded_without_preparing_a_card(store_factory, history):
    store = store_factory()
    clock = Clock(END + timedelta(minutes=2))
    runner = MonitorRunner(
        store, Mock(return_value=snapshot(bars(END, overrides={CODE: 400}))), clock=clock, wait=WAIT,
        delivery_age=AGE, baseline=baseline(history), first_delivery_end=END + timedelta(minutes=1),
    )
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=1))
    assert runner.run_once("worker") == "committed"
    record = store.read_minute(FIRST)
    assert record["selected"] is not None and record["notification"] == "record_only"
    assert store.read_delivery(FIRST) is None


def test_early_completion_and_empty_window_differ_from_read_failure(store_factory, history):
    store = store_factory()
    clock = Clock(END + timedelta(seconds=4))
    reader = Mock(return_value=snapshot(bars(END, at=END + timedelta(seconds=2))))
    runner = setup_runner(store, history, reader, clock)
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=5))
    assert runner.run_once("worker") == "committed"
    assert store.read_minute(FIRST)["settlement"] == "complete"
    assert store.read_minute(FIRST)["missing_codes"] == []

    reader.side_effect = RealtimeStateStoreUnavailable("disconnected")
    clock.value = END + timedelta(minutes=1, seconds=4)
    assert runner.run_once("worker") == "waiting"
    clock.value += timedelta(seconds=6)
    assert runner.run_once("worker") == "committed"
    unknown = store.read_minute(FIRST + 1)
    assert unknown["settlement"] == "coverage_unknown" and unknown["missing_codes"] is None

    reader.side_effect = None
    reader.return_value = snapshot(state="gap")
    clock.value += timedelta(minutes=1)
    assert runner.run_once("worker") == "committed"
    empty = store.read_minute(FIRST + 2)
    assert empty["settlement"] == "cutoff_empty" and empty["missing_codes"] == list(SPEC.codes)
    assert set(item["reason"] for item in empty["missing_details"].values()) == {"not_requested"}


def test_restart_rejects_old_consumer_and_keeps_frozen_baseline(store_factory, history):
    store = store_factory()
    clock = Clock(END + timedelta(seconds=4))
    reader = Mock(return_value=snapshot(bars(END, overrides={CODE: 400})))
    runner = setup_runner(store, history, reader, clock)
    assert store.acquire("old", clock(), clock() + timedelta(seconds=1))
    assert not store.acquire("new", clock(), clock() + timedelta(minutes=1))
    clock.value += timedelta(seconds=1)
    assert store_factory().acquire("new", clock(), clock() + timedelta(minutes=5))
    assert runner.run_once("old") == "conflict"
    assert store.read_minute(FIRST) is None and store.read_delivery(FIRST) is None
    assert runner.run_once("new") == "committed"
    clone = MonitorRunner(store_factory(), reader, clock=clock, wait=WAIT, delivery_age=AGE)
    assert clone.run_once("new") == "waiting"
    assert reader.call_count == 2
    assert store_factory().open_baseline()[1] == baseline(history)
    assert store.read_state().cursor == FIRST


def test_commit_reads_back_an_acknowledgement_lost_after_exec(store_factory, history, monitor_redis):
    store = store_factory()
    clock = Clock(END + timedelta(seconds=5))
    runner = setup_runner(store, history, Mock(return_value=snapshot(bars(END, overrides={CODE: 400}))), clock)
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=1))

    pipeline = monitor_redis.pipeline()
    execute = pipeline.execute

    def committed_but_disconnected():
        execute()
        raise ConnectionError("lost transaction acknowledgement")

    with patch.object(pipeline, "execute", side_effect=committed_but_disconnected):
        with patch.object(monitor_redis, "pipeline", return_value=pipeline):
            assert runner.run_once("worker") == "committed"
    assert store.read_state().cursor == FIRST
    assert store.read_delivery(FIRST)["status"] == "pending"


def test_expired_delivery_enters_review_and_old_acceptance_cannot_rewind_indexes(store_factory, history):
    store = store_factory()
    clock = Clock(END)

    def reader(day, frequency, end):
        assert (day, frequency) == (DAY, "1min")
        overrides = {CODE: 400} if end in (END, END + timedelta(minutes=5)) else {}
        return snapshot(bars(end, overrides=overrides))

    runner = setup_runner(store, history, reader, clock)
    assert store.acquire("worker", clock(), END + timedelta(minutes=10))
    assert runner.run_once("worker") == "committed"
    assert store.claim_delivery(clock(), "early", END + timedelta(minutes=6)) is not None
    assert store.claim_delivery(clock(), "duplicate", END + timedelta(minutes=6)) is None
    for offset in range(1, 6):
        clock.value = END + timedelta(minutes=offset)
        assert runner.run_once("worker") == "committed"

    restored = store_factory()
    new_card = restored.claim_delivery(clock(), "recent", END + timedelta(minutes=7))
    assert new_card["message"]["minute"] == FIRST + 5
    accepted = classify_webhook_receipt(200, b'{"code":0}')
    assert restored.finish_delivery(FIRST + 5, "recent", accepted, clock())
    clock.value = END + timedelta(minutes=6)
    assert restored.claim_delivery(clock(), "next", END + timedelta(minutes=7)) is None
    assert restored.read_delivery(FIRST)["status"] == "unknown"
    assert restored.claim_delivery(clock(), "next", END + timedelta(minutes=7)) is None
    assert restored.finish_delivery(FIRST, "early", accepted, clock())
    assert restored.read_delivery(FIRST)["status"] == "accepted"
    assert restored.read_delivery(FIRST)["attempts"][0]["review_at"] == clock().isoformat()
    assert not restored.finish_delivery(FIRST, "early", accepted, clock())
    sent = restored.read_state().sent
    assert list(sent.signatures.values()) == [FIRST + 5]
    assert sent.singles[CODE, 1][0] == FIRST + 5


def test_explicit_retry_uses_same_card_and_receipt_must_match_token(store_factory, history):
    store = store_factory()
    clock = Clock(END)
    runner = setup_runner(store, history, Mock(return_value=snapshot(bars(END, overrides={CODE: 400}))), clock)
    assert store.acquire("worker", clock(), END + timedelta(minutes=1))
    assert runner.run_once("worker") == "committed"
    first = store.claim_delivery(clock(), "first", END + timedelta(seconds=3))
    assert first
    receipt = classify_webhook_receipt(200, b'{"code":11232}')
    retry_at = END + timedelta(seconds=5)
    assert not store.finish_delivery(FIRST, "other", receipt, clock(), retry_at=retry_at)
    assert store.finish_delivery(FIRST, "first", receipt, clock(), retry_at=retry_at)
    assert store.claim_delivery(clock(), "retry", END + timedelta(seconds=8)) is None
    assert store.claim_delivery(retry_at, "first", END + timedelta(seconds=8)) is None
    second = store.claim_delivery(retry_at, "retry", END + timedelta(seconds=8))
    assert second["card"] == first["card"] and len(second["attempts"]) == 2
    unknown = classify_webhook_receipt(None, b"")
    assert store.finish_delivery(FIRST, "retry", unknown, retry_at, retry_at=END + timedelta(seconds=6))
    assert store.claim_delivery(END + timedelta(seconds=9), "other", END + timedelta(seconds=12)) is None


def test_competing_senders_can_only_claim_once(store_factory, history):
    store = store_factory()
    clock = Clock(END)
    runner = setup_runner(store, history, Mock(return_value=snapshot(bars(END, overrides={CODE: 400}))), clock)
    assert store.acquire("worker", clock(), END + timedelta(minutes=1))
    assert runner.run_once("worker") == "committed"
    assert store.pending_signatures(FIRST + 3, END + timedelta(minutes=3))
    assert not store.pending_signatures(FIRST + 4, END + timedelta(minutes=4))
    start = Barrier(2)

    def claim(token):
        start.wait(timeout=3)
        return store_factory().claim_delivery(clock(), token, END + timedelta(seconds=5))

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = list(executor.map(claim, ("left", "right")))
    assert sum(item is not None for item in claims) == 1
    assert len(store.read_delivery(FIRST)["attempts"]) == 1


def test_expired_pending_signature_no_longer_blocks_and_state_retains_seven_days(monitor_redis, history):
    now = datetime.fromtimestamp(monitor_redis.time()[0], CN_TIMEZONE)
    day = now.date()
    end = datetime.combine(day, time(9, 31), CN_TIMEZONE)
    prefix = f"test:etf-retention:{uuid4().hex}"
    store = MonitorStateStore(monitor_redis, prefix=prefix, day=day, target="isolated", spec=SPEC)
    usable = timedelta(minutes=1, seconds=20)
    runner = MonitorRunner(
        store, Mock(return_value=snapshot(bars(end, overrides={CODE: 400}))), clock=lambda: end, wait=WAIT,
        delivery_age=usable, baseline=synthetic_baseline(history, day), first_delivery_end=end,
    )
    assert store.acquire("worker", end, end + timedelta(minutes=5))
    assert runner.run_once("worker") == "committed"
    assert store.pending_signatures(FIRST + 1, end + usable - timedelta(microseconds=1))
    assert not store.pending_signatures(FIRST + 1, end + usable)
    assert store.claim_delivery(end + usable, "too-late", end + usable + timedelta(seconds=1)) is None
    assert store.read_delivery(FIRST)["status"] == "expired"
    expected = datetime.combine(day + timedelta(days=7), time.min, CN_TIMEZONE)
    for suffix in ("baseline", "state", "minute", "message", "lease"):
        assert monitor_redis.expiretime(f"{prefix}:isolated:{day}:{suffix}") == int(expected.timestamp())


def test_consumes_actual_foundation_redis_snapshot(monitor_redis, store_factory, history, monkeypatch):
    prefix = f"test:etf-source:{uuid4().hex}"
    for factory in (etf_rt_min_store._bar_key, etf_rt_min_store._window_key, etf_rt_min_store._lease_key):
        monkeypatch.setattr(
            etf_rt_min_store, factory.__name__, lambda *args, create=factory: f"{prefix}:{create(*args)}",
        )
    seconds, microseconds = monitor_redis.time()
    server_now = datetime.fromtimestamp(seconds, CN_TIMEZONE).replace(microsecond=microseconds)
    day = server_now.date() - timedelta(days=1)
    end = server_now.replace(hour=9, minute=31, second=0, microsecond=0) - timedelta(days=1)
    producer = EtfMinuteStore(monitor_redis)
    clock = Clock(server_now + timedelta(seconds=2))
    store = store_factory(day)
    wait = (clock() - end) + timedelta(seconds=5)
    runner = MonitorRunner(store, producer.read_etf_minute_window, clock=clock, wait=wait,
                           delivery_age=wait + timedelta(minutes=1), baseline=synthetic_baseline(history, day))
    assert store.acquire("worker", clock(), clock() + timedelta(minutes=1))
    values = bars(end)
    first = EtfMinuteAttempt(1, server_now, server_now, "response", 9)
    assert producer.write_etf_minute_window(day, "1min", end, values[:9], attempt=first)
    assert runner.run_once("worker") == "waiting"
    second = EtfMinuteAttempt(2, server_now, server_now, "response", 5)
    assert producer.write_etf_minute_window(day, "1min", end, values[9:], attempt=second)
    assert runner.run_once("worker") == "committed"
    assert store.read_minute(FIRST)["used_codes"] == list(SPEC.codes)
    assert store.read_delivery(FIRST) is None
