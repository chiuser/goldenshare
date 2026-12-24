"""One replaceable minute document per trading date and index."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, time as midnight, timedelta
import json
import time

from redis.exceptions import RedisError

from src.foundation.realtime.constants import (
    INDEX_RT_DAILY_FEED_KEY, INDEX_RT_MIN_FEED_KEY, INDEX_RT_MIN_FIELDS, INDEX_RT_MIN_FREQ,
)
from src.foundation.realtime.index_rt_min import ELAPSED
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.redis_keys import RealtimeRedisKeys
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable

KEYS = RealtimeRedisKeys(INDEX_RT_MIN_FEED_KEY)
DAILY = RealtimeRedisKeys(INDEX_RT_DAILY_FEED_KEY)

_ACTIVATE = """
local raw = redis.call('GET', KEYS[1])
if (raw or '') ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2])
return 1
"""

_CLAIM = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
local last = redis.call('GET', KEYS[2])
if last and last >= ARGV[2] then return 0 end
if not redis.call('SET', KEYS[3], ARGV[3], 'NX', 'EX', ARGV[4]) then return 0 end
redis.call('SET', KEYS[2], ARGV[2])
return 1
"""

_WRITE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1]
    or redis.call('GET', KEYS[2]) ~= ARGV[2]
    or redis.call('GET', KEYS[3]) ~= ARGV[3] then return 0 end
local prev = redis.call('GET', KEYS[4])
if ARGV[7] == 'raw' then
    if prev ~= ARGV[4] then return 0 end
elseif prev then
    local ok, doc = pcall(cjson.decode, prev)
    if not ok or type(doc) ~= 'table' or doc.slot ~= ARGV[4] then return 0 end
elseif ARGV[4] ~= '' then return 0 end
if tonumber(redis.call('TIME')[1]) >= tonumber(ARGV[6]) then return 0 end
redis.call('SET', KEYS[4], ARGV[5], 'EXAT', ARGV[6])
return 1
"""

_RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""


def _encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _expires(day):
    return int(datetime.combine(day + timedelta(days=1), midnight.min, CN_TIMEZONE).timestamp())


def _decode(raw):
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _number(value):
    if not isinstance(value, str):
        return False
    try:
        return Decimal(value).is_finite()
    except InvalidOperation:
        return False


_ROW_FIELDS = (*INDEX_RT_MIN_FIELDS[3:], "change_pct", "volume_ratio")


def _valid_base(base):
    if not isinstance(base, dict):
        return False
    dates, volumes = base.get("dates", []), base.get("volumes", {})
    if not isinstance(dates, list) or not isinstance(volumes, dict):
        return False
    try:
        for stamp in (*dates, *volumes, base.get("previous_date")):
            if stamp is not None:
                date.fromisoformat(stamp)
    except (TypeError, ValueError):
        return False
    return (None not in dates and all(_number(v) for v in volumes.values())
            and all(base.get(k) is None or _number(base[k]) for k in ("pre_close", "volume_sum")))


def _valid(doc, day, code):
    if (not isinstance(doc, dict) or doc.get("ts_code") != code or doc.get("trade_date") != day
            or doc.get("freq") != INDEX_RT_MIN_FREQ or not isinstance(doc.get("slot"), str)
            or not isinstance(doc.get("rows"), dict) or not isinstance(doc.get("verified"), dict)
            or not isinstance(doc.get("conflicts"), list)
            or any(not isinstance(t, str) or t not in ELAPSED for t in doc["conflicts"])):
        return False
    if not _valid_base(doc.get("base")) or any(type(v) is not bool for v in doc["verified"].values()):
        return False
    try:
        if datetime.fromisoformat(doc["slot"]).date().isoformat() != day:
            return False
        if doc["rows"] and datetime.fromisoformat(doc.get("received_at")).date().isoformat() != day:
            return False
    except (TypeError, ValueError):
        return False
    return all(
        stamp in ELAPSED and isinstance(row, dict) and row.get("close") is not None
        and all(key in row and (row[key] is None or _number(row[key])) for key in _ROW_FIELDS)
        for stamp, row in doc["rows"].items()
    )


class _Documents(dict):
    """Keep corrupt values only for the compare-and-replace in this collection cycle."""
    def __init__(self, day, codes, values):
        super().__init__()
        self.invalid = {}
        for code, raw in zip(codes, values, strict=True):
            if raw is None:
                continue
            doc = raw if isinstance(raw, dict) else _decode(raw)
            if _valid(doc, day, code):
                self[code] = doc
            else:
                self.invalid[code] = raw


_UNREAD = object()


class _Activation:
    def activate(self, state, *, expected=_UNREAD, stopped=lambda: False):
        if expected is _UNREAD:
            expected = self.active()
        if expected and any(expected[key] > state[key] for key in ("version", "started_at", "day")):
            return False
        if stopped():
            return False
        if not state["available"]:
            return self._replace(expected, state)
        pending = dict(state, available=False, pending=True)
        if expected != pending and not self._replace(expected, pending):
            return False
        if self.active() != pending or stopped():
            return False
        try:
            return self._replace(pending, state)
        except RedisError:
            return self.active() == state


class IndexMinuteStore(_Activation):
    def __init__(self, client):
        self.client = client

    def _read(self, keys):
        try:
            return self.client.mget(keys)
        except RedisError as exc:
            raise RealtimeStateStoreUnavailable("指数分钟缓存不可读") from exc

    def query(self, day, code):
        active, raw, snapshot, health = self._read([
            KEYS.active(), KEYS.index_minute_series(day, code), DAILY.index_snapshot(code), DAILY.health(),
        ])
        return _decode(active), _Documents(day, (code,), (raw,)).get(code), _decode(snapshot), _decode(health)

    def active(self):
        raw = self._read([KEYS.active()])[0]
        state = _decode(raw)
        if raw is not None and (not state or type(state.get("version")) is not int
                                or not isinstance(state.get("day"), str)
                                or not isinstance(state.get("started_at"), str)):
            raise RealtimeStateStoreUnavailable("指数分钟名单损坏")
        return state

    def last_slot(self):
        return self._read([KEYS.last_slot()])[0]

    def read(self, day, codes):
        return _Documents(day, codes, self._read([KEYS.index_minute_series(day, code) for code in codes]))

    def _replace(self, previous, state):
        return bool(self.client.eval(_ACTIVATE, 1, KEYS.active(), _encode(previous) if previous else "", _encode(state)))

    def claim(self, state, slot, owner):
        return state["available"] and bool(self.client.eval(_CLAIM, 3, KEYS.active(), KEYS.last_slot(), KEYS.lease(),
                                     _encode(state), slot.isoformat(), owner, state["lease_ttl_seconds"]))

    def owns(self, state, owner):
        return self.client.mget([KEYS.active(), KEYS.lease()]) == [_encode(state), owner]

    def release(self, owner):
        self.client.eval(_RELEASE, 1, KEYS.lease(), owner)

    def write(self, state, owner, slot, previous, doc, *, invalid_raw=None):
        day, code = doc["trade_date"], doc["ts_code"]
        if code not in state["codes"] or day != state["day"] or day != slot.date().isoformat():
            return False
        try:
            return bool(self.client.eval(
                _WRITE, 4, KEYS.active(), KEYS.last_slot(), KEYS.lease(), KEYS.index_minute_series(day, code),
                _encode(state), slot.isoformat(), owner, previous.get("slot", "") if invalid_raw is None else invalid_raw,
                _encode(doc), _expires(slot.date()), "raw" if invalid_raw is not None else "slot",
            ))
        except RedisError:
            # The write may have completed before the connection was lost. Never resend it.
            if self.read(day, (code,)).get(code) == doc:
                return True
            raise


class MemoryIndexMinuteStore(_Activation):
    """In-process counterpart for isolated tests. Dates are driven by the test clock."""
    def __init__(self, parent):
        self.parent = parent
        self.state = None
        self.docs = {}
        self.last = None
        self.owner = None
        self.expires = 0

    def query(self, day, code):
        return (self.active(), self.read(day, (code,)).get(code),
                self.parent.index_daily_store().read((code,)).get(code), self.parent.get_health(INDEX_RT_DAILY_FEED_KEY))

    def active(self):
        return deepcopy(self.state)

    def read(self, day, codes):
        return _Documents(day, codes, (deepcopy(self.docs.get((day, c))) for c in codes))

    def last_slot(self):
        return self.last

    def _replace(self, previous, state):
        if self.state != previous:
            return False
        self.state = deepcopy(state)
        return True

    def claim(self, state, slot, owner):
        if not state["available"] or self.state != state or (self.last and self.last >= slot) or time.monotonic() < self.expires:
            return False
        self.last, self.owner = slot, owner
        self.expires = time.monotonic() + state["lease_ttl_seconds"]
        return True

    def owns(self, state, owner):
        return self.state == state and self.owner == owner and time.monotonic() < self.expires

    def release(self, owner):
        if self.owner == owner:
            self.owner, self.expires = None, 0

    def write(self, state, owner, slot, previous, doc, *, invalid_raw=None):
        day, code = doc["trade_date"], doc["ts_code"]
        if (not self.owns(state, owner) or slot != self.last or code not in state["codes"]
                or day != state["day"] or day != slot.date().isoformat()):
            return False
        current = self.docs.get((day, code), {})
        if invalid_raw is not None:
            if current != invalid_raw:
                return False
        elif not isinstance(current, dict) or current.get("slot") != previous.get("slot"):
            return False
        self.docs[day, code] = deepcopy(doc)
        return True
