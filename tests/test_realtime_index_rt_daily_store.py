from datetime import datetime, timedelta
from decimal import Decimal

from redis.exceptions import ConnectionError

from src.foundation.realtime.index_rt_daily import select_daily_rows
from src.foundation.realtime.index_rt_daily_store import IndexDailyStore
from src.foundation.realtime.market_clock import CN_TIMEZONE
from tests.realtime_index_redis import redis_client, redis_process_client  # noqa: F401 - isolated Redis fixture
from tests.test_realtime_index_rt_daily_source import CODES, sample_rows

AT = datetime(2026, 12, 14, 14, 4, 24, tzinfo=CN_TIMEZONE)
PREFIX = "rt:feed:tushare_rt_idx_k:snapshot:"


def selected(rows, received=AT):
    return select_daily_rows(rows, CODES, AT.date(), received)


def test_per_code_validity_and_conflicting_latest():
    a, b, c, d, e, f, g, h, i, j = sample_rows()
    result = selected([
        a, dict(a, close=2), dict(a, trade_time="2026-12-14 14:04:25", close=1),
        b, dict(b, close="2"), b, dict(c, close=None), dict(d, close="Infinity"),
        dict(e, trade_time="2026-12-13 14:04:25"), dict(f, trade_time="bad"),
        dict(g, pre_close=None, vol=0, high=None, name=None), dict(h, pre_close=0, name="北证50  "),
        dict(i, ts_code=" 000510.sh ", amount=Decimal("10.000")), dict(i, amount=10),
        dict(j, ts_code="399107.SZ"),
    ])
    assert set(result.snapshots) == {CODES[n] for n in (0, 6, 7, 8)}
    assert result.conflicting == (CODES[1],) and result.invalid_rows == 4 and result.unexpected_rows == 1
    assert result.snapshots[CODES[0]]["close"] == "1"
    assert result.snapshots[CODES[6]]["vol"] == "0" and result.snapshots[CODES[6]]["high"] is None
    assert result.snapshots[CODES[7]]["name"] == "北证50"
    assert result.snapshots[CODES[8]]["amount"] == "10"


def test_redis_expiry_partial_order_and_owner_fence(redis_client):
    store = IndexDailyStore(redis_client)
    snapshots = selected(sample_rows()).snapshots
    assert store.claim(AT, "one", 30)
    next_slot = AT + timedelta(seconds=3)
    assert not store.claim(next_slot, "two", 30)
    start = redis_client.time()[0]
    assert store.write("one", snapshots) == dict.fromkeys(CODES, "updated")
    assert store.read(CODES) == snapshots
    expiration = {code: redis_client.pexpiretime(PREFIX + code) for code in CODES}
    assert all((start + 86400) * 1000 <= ms < (redis_client.time()[0] + 86401) * 1000 for ms in expiration.values())
    store.release("one")
    assert not store.claim(AT, "two", 30)
    assert store.claim(next_slot, "two", 30)
    missing = "899050.BJ"
    again = selected(sample_rows(), next_slot).snapshots
    assert store.write("two", again) == dict.fromkeys(CODES, "duplicate")
    assert expiration == {code: redis_client.pexpiretime(PREFIX + code) for code in CODES}
    newer = {code: dict(row, trade_time="2026-12-14 14:04:27") for code, row in again.items() if code != missing}
    assert len(newer) == 9 and set(store.write("two", newer).values()) == {"updated"}
    assert store.read(CODES) == {**newer, missing: snapshots[missing]}
    assert redis_client.pexpiretime(PREFIX + missing) == expiration[missing]
    assert store.write("two", {missing: dict(again[missing], close="817.2")}) == {missing: "updated"}
    assert store.write("two", {CODES[0]: snapshots[CODES[0]]}) == {CODES[0]: "older"}
    assert redis_client.pexpire("rt:feed:tushare_rt_idx_k:lease", 0)
    assert store.claim(next_slot + timedelta(seconds=3), "three", 30)
    store.release("two")
    assert store.owns("three") and set(store.write("two", snapshots).values()) == {"lost"}
    redis_client.pexpire(PREFIX + missing, 0)
    assert store.read((missing,)) == {}
    assert not redis_client.exists("rt:feed:tushare_rt_idx_k:current_batch")


def test_lost_reply_reconciles_without_replay(redis_client, monkeypatch):
    store = IndexDailyStore(redis_client)
    assert store.claim(AT, "one", 30)
    pipeline = redis_client.pipeline(transaction=False)
    execute = pipeline.execute
    calls = []

    def disconnect(**kwargs):
        calls.append(1)
        execute(**kwargs)
        raise ConnectionError()

    monkeypatch.setattr(pipeline, "execute", disconnect)
    monkeypatch.setattr(redis_client, "pipeline", lambda **kwargs: pipeline)
    assert store.write("one", selected(sample_rows()).snapshots) == dict.fromkeys(CODES, "updated")
    assert calls == [1]
    assert len(store.read(CODES)) == 10


def test_unreadable_write_is_unknown(redis_client, monkeypatch):
    store = IndexDailyStore(redis_client)
    assert store.claim(AT, "one", 30)
    def lost(*args, **kwargs):
        raise ConnectionError()
    monkeypatch.setattr(redis_client, "pipeline", lost)
    monkeypatch.setattr(redis_client, "mget", lost)
    assert store.write("one", selected(sample_rows()).snapshots) == dict.fromkeys(CODES, "unknown")
