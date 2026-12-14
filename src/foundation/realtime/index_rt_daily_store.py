"""One current daily snapshot per index, fenced by the in-flight owner."""
from __future__ import annotations

from datetime import datetime
import json
import time

from redis.exceptions import RedisError

from src.foundation.realtime.config_catalog import INDEX_RT_DAILY_TTL_SECONDS
from src.foundation.realtime.constants import INDEX_RT_DAILY_FEED_KEY
from src.foundation.realtime.redis_keys import RealtimeRedisKeys
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable


KEYS = RealtimeRedisKeys(INDEX_RT_DAILY_FEED_KEY)

_CLAIM = """
local last = redis.call('GET', KEYS[2])
if last and last >= ARGV[1] then return 0 end
if not redis.call('SET', KEYS[1], ARGV[2], 'NX', 'EX', ARGV[3]) then return 0 end
redis.call('SET', KEYS[2], ARGV[1])
return 1
"""

_RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""

_WRITE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 'lost' end
local prior = redis.call('GET', KEYS[2])
if prior then
    local stored = cjson.decode(prior)
    local incoming = cjson.decode(ARGV[2])
    if stored.trade_time > incoming.trade_time then return 'older' end
    if stored.trade_time == incoming.trade_time then
        local same = true
        for key,value in pairs(incoming) do
            if key ~= 'received_at' and stored[key] ~= value then same = false break end
        end
        if same then return 'duplicate' end
    end
end
redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3])
return 'updated'
"""


class IndexDailyStore:
    def __init__(self, client):
        self.client = client

    def claim(self, slot: datetime, owner: str, ttl: int) -> bool:
        return bool(self.client.eval(_CLAIM, 2, KEYS.lease(), KEYS.last_slot(), slot.isoformat(), owner, ttl))

    def release(self, owner: str) -> None:
        self.client.eval(_RELEASE, 1, KEYS.lease(), owner)

    def owns(self, owner: str) -> bool:
        return self.client.get(KEYS.lease()) == owner

    def read(self, codes: tuple[str, ...]) -> dict[str, dict]:
        if not codes:
            return {}
        try:
            values = self.client.mget([KEYS.index_snapshot(code) for code in codes])
            return {code: json.loads(raw) for code, raw in zip(codes, values, strict=True) if raw is not None}
        except (RedisError, ValueError) as exc:
            raise RealtimeStateStoreUnavailable("无法读取指数实时日线") from exc

    def write(self, owner: str, snapshots: dict[str, dict]) -> dict[str, str]:
        if not snapshots:
            return {}
        try:
            with self.client.pipeline(transaction=False) as pipeline:
                for code, row in snapshots.items():
                    pipeline.eval(_WRITE, 2, KEYS.lease(), KEYS.index_snapshot(code), owner,
                                  json.dumps(row, ensure_ascii=False), INDEX_RT_DAILY_TTL_SECONDS)
                outcomes = pipeline.execute(raise_on_error=False)
            results = {code: result for code, result in zip(snapshots, outcomes, strict=True)
                       if not isinstance(result, RedisError)}
        except RedisError:
            results = {}
        # A lost reply is not a reason to replay the writes or extend expiry.
        uncertain = tuple(code for code in snapshots if code not in results)
        if uncertain:
            try:
                saved = self.read(uncertain)
            except RealtimeStateStoreUnavailable:
                saved = {}
            for code in uncertain:
                results[code] = "updated" if snapshots[code] == saved.get(code) else "unknown"
        return results


class MemoryIndexDailyStore:
    """In-process counterpart for tests. Atomicity and expiry are verified against Redis."""
    def __init__(self):
        self.rows = {}
        self.owner = None
        self.last_slot = None
        self.expires = 0.0

    def claim(self, slot: datetime, owner: str, ttl: int) -> bool:
        if time.monotonic() < self.expires or (self.last_slot and self.last_slot >= slot):
            return False
        self.owner, self.last_slot, self.expires = owner, slot, time.monotonic() + ttl
        return True

    def release(self, owner: str) -> None:
        if self.owner == owner:
            self.expires = 0

    def owns(self, owner: str) -> bool:
        return self.owner == owner and time.monotonic() < self.expires

    def read(self, codes: tuple[str, ...]) -> dict[str, dict]:
        return {code: self.rows[code][0] for code in codes
                if code in self.rows and self.rows[code][1] > time.monotonic()}

    def write(self, owner: str, snapshots: dict[str, dict]) -> dict[str, str]:
        outcomes = {}
        for code, row in snapshots.items():
            old = self.read((code,)).get(code)
            if not self.owns(owner):
                outcomes[code] = "lost"
            elif old and old["trade_time"] > row["trade_time"]:
                outcomes[code] = "older"
            elif old and old == {**row, "received_at": old["received_at"]}:
                outcomes[code] = "duplicate"
            else:
                self.rows[code] = row, time.monotonic() + INDEX_RT_DAILY_TTL_SECONDS
                outcomes[code] = "updated"
        return outcomes
