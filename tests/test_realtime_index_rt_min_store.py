import json
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest
from redis.exceptions import ConnectionError

from src.foundation.realtime.index_rt_min_store import IndexMinuteStore
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable
from tests.realtime_index_minute_helpers import CODES, DAY, at, collector, row, run
from tests import realtime_index_redis

redis_process_client = realtime_index_redis.redis_process_client
redis_client = realtime_index_redis.redis_client

A, B, C = CODES


def test_four_keys_one_read_no_query_side_effects():
    client = Mock()
    client.execute_command.return_value = ['{"enabled":true}', None, '{"close":"3583.5"}', None]
    result = IndexMinuteStore(client).query("2026-12-24", A)
    assert result == ({"enabled": True}, None, {"close": "3583.5"}, None)
    client.execute_command.assert_called_once_with("MGET",
        "rt:feed:tushare_rt_idx_min:1MIN:active", "rt:feed:tushare_rt_idx_min:1MIN:series:2026-12-24:000001.SH",
        "rt:feed:tushare_rt_idx_k:snapshot:000001.SH", "rt:feed:tushare_rt_idx_k:health",
        NEVER_DECODE=True,
    )
    assert len(client.mock_calls) == 1
    client.execute_command.side_effect = ConnectionError("private")
    with pytest.raises(RealtimeStateStoreUnavailable):
        IndexMinuteStore(client).query("2026-12-24", A)


def _document(stamp):
    # LLD §5. Full minute values as persisted, including legitimate nulls and zeroes.
    point = dict(open="3583", close="3583.1", high="3584", low="3583", vol="0", amount=None,
                 change_pct=None, volume_ratio=None)
    return dict(ts_code=A, trade_date=stamp.date().isoformat(), slot=stamp.isoformat(), freq="1MIN",
                base={}, rows={"09:30:00": point}, verified={}, conflicts=[], received_at=stamp.isoformat(),
                source="rt_idx_min_daily")


def test_lost_ack_readback_no_replay():
    client = Mock()
    store = IndexMinuteStore(client)
    doc = _document(at(10))
    active = dict(codes=[A], day=doc["trade_date"])
    client.eval.side_effect = ConnectionError("reply lost")
    client.execute_command.return_value = [json.dumps(doc)]
    assert store.write(active, "one", at(10), {}, doc)
    client.eval.assert_called_once()
    client.execute_command.return_value = [None]
    with pytest.raises(ConnectionError):
        store.write(active, "one", at(10), {}, doc)
    assert client.eval.call_count == 2


def test_reconnect_old_generation_removed_codes_and_stale_receipt():
    obj = collector()
    run(obj, at(9, 30), [row(at(9, 30))])
    store = obj.parent.index_minute_store()
    prior = store.active()
    store.state = store.last = None
    run(obj, at(9, 30, 5))
    assert store.active() == prior and obj.client.call_bounded.call_count == 1
    assert store.claim(prior, at(9, 30, 10), "one")
    assert store.activate(dict(prior, version=1, codes=[B]))
    assert not store.activate(prior)
    assert not store.owns(prior, "one")
    assert not store.write(prior, "one", at(9, 30, 10), {}, {"ts_code": A, "trade_date": DAY.isoformat()})
    assert obj.apply_state() is None
    run(obj, at(9, 30, 15))
    assert obj.client.call_bounded.call_count == 1


def test_real_redis_expiry_ownership_and_cas(redis_client):
    # Use the isolated server's actual calendar date so EXAT cannot expire a historical sample.
    today = datetime.fromtimestamp(redis_client.time()[0], CN_TIMEZONE)
    day = today.date().isoformat()
    stamp = today.replace(hour=9, minute=30, second=0, microsecond=0)
    from src.foundation.realtime import REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY
    from src.foundation.realtime.state_store import RedisRealtimeStateStore
    from tests.realtime_index_minute_helpers import OPTIONS
    state = dict(OPTIONS, available=True, version=1, instance="one", day=day, is_open=True,
                 started_at=stamp.isoformat(), lease_ttl_seconds=30, codes=[A, B], ts_codes=[A, B], universe_version="v1")
    store = IndexMinuteStore(redis_client)
    assert store.activate(state)
    assert store.claim(state, stamp, "one")
    assert not store.claim(state, stamp + timedelta(seconds=5), "two")
    doc = _document(stamp)
    assert store.write(state, "one", stamp, {}, doc)
    assert not store.write(state, "one", stamp, {}, doc)
    assert store.query(day, A) == (state, doc, None, None)
    assert store.read(day, (A, B)) == {A: doc}
    prefix = "rt:feed:tushare_rt_idx_min:1MIN"
    expiry = (stamp + timedelta(days=1)).replace(hour=0, minute=0)
    assert redis_client.expiretime(f"{prefix}:series:{day}:{A}") == int(expiry.timestamp())
    store.release("one")
    assert not store.claim(state, stamp, "two")
    later = stamp + timedelta(seconds=5)
    assert store.claim(state, later, "two")
    store.release("one")
    assert store.owns(state, "two")
    assert not store.write(state, "one", later, doc, doc)
    assert store.write(state, "two", later, doc, dict(doc, slot=later.isoformat()))
    # Real Lua must compare malformed bytes without cjson.decode on the repair path.
    key = f"{prefix}:series:{day}:{A}"
    redis_client.set(key, "{bad")
    batch = store.read(day, (A, B))
    assert not batch and batch.invalid == {A: b"{bad"}
    redis_client.set(key, "{different")
    assert not store.write(state, "two", later, {}, doc, invalid_raw=batch.invalid[A])
    assert redis_client.get(key) == "{different"
    repaired = dict(doc, slot=later.isoformat())
    assert store.write(state, "two", later, {}, repaired, invalid_raw="{different")
    assert store.read(day, (A,)) == {A: repaired}
    assert redis_client.expiretime(key) == int(expiry.timestamp())
    redis_client.set(key, b"\xff")
    assert store.read(day, (A, B)).invalid == {A: b"\xff"}
    assert store.write(state, "two", later, {}, repaired, invalid_raw=b"\xff")
    assert store.read(day, (A,)) == {A: repaired}
    newer = dict(state, version=2, codes=[B], ts_codes=[B], instance="new")
    assert store.activate(newer)
    shared = RedisRealtimeStateStore(redis_client)
    report = dict(index_minute_instance="new", objects={"index_rt_min": newer})
    shared.set_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY, report)
    shared.set_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY, dict(index_minute_instance="one", objects={}))
    assert shared.get_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY) == report
    assert not store.activate(state)
    assert not store.write(state, "two", later, {}, dict(doc, ts_code=B))
