"""Redis transactions for a single trading day and notification target."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
import json

from redis import Redis
from redis.exceptions import ConnectionError, TimeoutError as RedisTimeoutError, WatchError

from src.foundation.realtime.etf_minute_history import HISTORY_DAYS
from src.foundation.realtime.market_clock import CN_TIMEZONE

from .baseline import MINUTES, RULES_VERSION, Baseline, MonitorSpec
from .decisions import EventState, SentHistory, Signature
from .feishu import DeliveryReceipt
from .state_codec import (
    dumps, pack_baseline, pack_events, pack_sent, unpack_baseline, unpack_events,
    unpack_message, unpack_sent, unpack_signature,
)

_NEXT = dict(zip((None, *MINUTES), (*MINUTES, None), strict=True))
_HOLDS_SIGNATURE = {"pending", "inflight", "unknown"}


@dataclass(frozen=True)
class DayState:
    revision: int
    cursor: int | None
    events: EventState
    sent: SentHistory
    recent: dict[int, dict[str, Decimal]]

    @property
    def next_minute(self) -> int | None:
        return _NEXT[self.cursor]


@dataclass(frozen=True, slots=True)
class CompletedMonitorDay:
    revision: int
    baseline_id: str
    baseline: dict
    events: dict
    sent: dict
    decisions: dict[int, dict]
    deliveries: dict[int, dict]


class MonitorStateStore:
    def __init__(
        self, client: Redis, *, prefix: str, target: str, day: date,
        spec: MonitorSpec, expires_at: datetime | None = None,
    ) -> None:
        self._client = client
        self.day = day
        self.spec = spec
        self.target = target
        self._version = sha256(dumps([RULES_VERSION, spec.codes, spec.groups]).encode()).hexdigest()
        self._expires = int((expires_at or datetime.combine(
            day + timedelta(days=7), time.min, CN_TIMEZONE,
        )).timestamp())
        key = f"{prefix}:{target}:{day}"
        self._baseline = f"{key}:baseline"
        self._state = f"{key}:state"
        self._minutes = f"{key}:minute"
        self._messages = f"{key}:message"
        self._pending = f"{key}:pending"
        self._lease = f"{key}:lease"

    def _execute(self, pipe, *keys: str) -> None:
        for key in keys:
            pipe.expireat(key, self._expires)
        pipe.execute()

    def has_checkpoint(self) -> bool:
        return bool(self._client.exists(self._baseline, self._state))

    def open_baseline(self, baseline: Baseline | None = None) -> tuple[str, Baseline]:
        candidate = pack_baseline(baseline) if baseline is not None else None
        with self._client.pipeline() as pipe:
            pipe.watch(self._state, self._baseline)
            raw = pipe.get(self._baseline)
            version = pipe.hget(self._state, "baseline_id")
            if raw is None and version is None:
                if baseline is None or candidate is None:
                    raise ValueError("监控尚无冻结基准")
                if (baseline.spec != self.spec or len(baseline.dates) != HISTORY_DAYS
                        or tuple(sorted(set(baseline.dates))) != baseline.dates
                        or baseline.dates[-1] >= self.day):
                    raise ValueError("监控基准须使用指定名单和完整的前 20 个交易日")
                identity = sha256(f"{self._version}\n{candidate}".encode()).hexdigest()
                pipe.multi()
                pipe.set(self._baseline, candidate)
                pipe.hset(self._state, mapping={
                    "baseline_id": identity, "revision": 0, "sent": pack_sent(SentHistory()),
                })
                self._execute(pipe, self._baseline, self._state)
                return identity, baseline

            if raw is None or version is None:
                raise ValueError("基准和日状态不完整")
            encoded = raw.decode() if isinstance(raw, bytes) else raw
            identity = sha256(f"{self._version}\n{encoded}".encode()).hexdigest()
            if version not in (identity, identity.encode()) or (candidate is not None and candidate != encoded):
                raise ValueError("当日冻结基准和当前配置不一致")
            return identity, unpack_baseline(encoded, self.spec)

    def acquire(self, token: str, now: datetime, until: datetime) -> bool:
        if until <= now:
            raise ValueError("消费者领取期须晚于当前时间")
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._lease)
                raw = pipe.get(self._lease)
                if raw:
                    previous, expires = json.loads(raw)
                    if previous != token and datetime.fromisoformat(expires) > now:
                        return False
                pipe.multi()
                pipe.set(self._lease, dumps([token, until.isoformat()]))
                self._execute(pipe, self._lease)
                return True
        except WatchError:
            return False

    def release(self, token: str) -> None:
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._lease)
                current = pipe.get(self._lease)
                if current and json.loads(current)[0] == token:
                    pipe.multi()
                    pipe.delete(self._lease)
                    pipe.execute()
        except WatchError:
            return

    def read_state(self) -> DayState:
        revision, cursor, events, sent, recent = self._client.hmget(
            self._state, ("revision", "cursor", "events", "sent", "recent"),
        )
        if revision is None or sent is None or (cursor is not None and (events is None or recent is None)):
            raise ValueError("监控日状态不存在或不完整")
        return DayState(
            int(revision),
            int(cursor) if cursor is not None else None,
            unpack_events(events, self.day, self.spec) if events else EventState(self.day, self.spec),
            unpack_sent(sent),
            {int(slot): {code: Decimal(amount) for code, amount in amounts.items()}
             for slot, amounts in json.loads(recent or "{}").items()},
        )

    def pending_signatures(self, minute: int, now: datetime) -> frozenset[Signature]:
        preceding = self._client.hmget(self._messages, tuple(str(slot) for slot in range(minute - 3, minute)))
        records = (json.loads(raw) for raw in preceding if raw)
        return frozenset(unpack_signature(record["message"]["signature"])
                         for record in records if record["status"] in _HOLDS_SIGNATURE
                         and (record["status"] != "pending" or now < datetime.fromisoformat(record["send_before"])))

    def commit_minute(
        self, expected: DayState, token: str, now: datetime, baseline_id: str,
        minute: int, events: EventState, recent: dict[int, dict[str, Decimal]],
        record: dict, delivery: dict | None,
    ) -> bool:
        if expected.next_minute != minute:
            raise ValueError("监控分钟必须紧接已结算游标")
        field = str(minute)
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._state, self._lease)
                raw = pipe.get(self._lease)
                if not raw:
                    return False
                owner, until = json.loads(raw)
                if owner != token or now >= datetime.fromisoformat(until):
                    return False
                revision, cursor, version = pipe.hmget(self._state, ("revision", "cursor", "baseline_id"))
                if (revision is None or int(revision) != expected.revision
                        or (int(cursor) if cursor is not None else None) != expected.cursor
                        or version not in (baseline_id, baseline_id.encode())):
                    return False
                pipe.multi()
                state = {
                    "revision": expected.revision + 1,
                    "cursor": minute,
                    "events": pack_events(events),
                    "recent": dumps({slot: {code: str(amount) for code, amount in amounts.items()}
                                     for slot, amounts in recent.items()}),
                }
                pipe.hset(self._state, mapping=state)
                pipe.hset(self._minutes, field, dumps(record))
                if delivery is not None:
                    pipe.hset(self._messages, field, dumps(delivery))
                    pipe.zadd(self._pending, {field: now.timestamp()})
                self._execute(pipe, self._state, self._minutes, self._messages, self._pending)
                return True
        except WatchError:
            return False
        except (ConnectionError, RedisTimeoutError):
            # An acknowledged readback is the only proof that this minute committed.
            committed = self.read_minute(minute)
            return committed is not None and dumps(committed | {"late": record["late"]}) == dumps(record)

    def read_minute(self, minute: int) -> dict | None:
        raw = self._client.hget(self._minutes, str(minute))
        return json.loads(raw) if raw is not None else None

    def read_delivery(self, minute: int) -> dict | None:
        raw = self._client.hget(self._messages, str(minute))
        return json.loads(raw) if raw is not None else None

    def has_expired(self, now: datetime) -> bool:
        return now.timestamp() >= self._expires

    def read_completed_day(self) -> CompletedMonitorDay | None:
        """Freeze the completed day and final delivery states in one Redis read."""
        minutes = tuple(map(str, MINUTES))
        with self._client.pipeline(transaction=True) as pipe:
            pipe.hmget(self._state, ("revision", "cursor", "baseline_id", "events", "sent"))
            pipe.get(self._baseline)
            pipe.hmget(self._minutes, minutes)
            pipe.hmget(self._messages, minutes)
            pipe.zcard(self._pending)
            (revision, cursor, baseline_id, events, sent), baseline, decisions, deliveries, pending = pipe.execute()
        if pending or cursor is None or int(cursor) != MINUTES[-1] or any(row is None for row in decisions):
            return None
        if None in (revision, baseline_id, events, sent, baseline):
            raise ValueError("收盘监控缺少冻结基准或已提交日状态")
        if sha256(f"{self._version}\n{baseline}".encode()).hexdigest() != baseline_id:
            raise ValueError("收盘监控基准标识与内容不符")
        day_decisions = {minute: json.loads(row) for minute, row in zip(MINUTES, decisions, strict=True)}
        if any(row.get("missing_codes") != [] and not row.get("late_checked_at") for row in day_decisions.values()):
            return None
        day_deliveries = {minute: json.loads(row) for minute, row in zip(MINUTES, deliveries, strict=True) if row}
        if any(row["status"] in {"pending", "inflight"} for row in day_deliveries.values()):
            return None
        return CompletedMonitorDay(int(revision), baseline_id, json.loads(baseline), json.loads(events),
                                   json.loads(sent), day_decisions, day_deliveries)

    def read_late_candidates(self) -> tuple[int, ...]:
        records = self._client.hmget(self._minutes, tuple(map(str, MINUTES)))
        return tuple(
            record["minute"] for raw in records if raw
            if (record := json.loads(raw))["missing_codes"] != [] and record.get("late_checked_at") is None
        )

    def record_late(self, minute: int, arrivals: dict[str, str], *, checked_at: datetime | None = None) -> bool:
        if not arrivals and checked_at is None:
            return False
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._minutes)
                raw = pipe.hget(self._minutes, str(minute))
                if raw is None:
                    return False
                record = json.loads(raw)
                late = record["late"]
                added = {code: stamp for code, stamp in arrivals.items() if code not in late}
                first_final_check = checked_at is not None and record.get("late_checked_at") is None
                if not added and not first_final_check:
                    return False
                late.update(added)
                if first_final_check:
                    record["late_checked_at"] = checked_at.isoformat()
                pipe.multi()
                pipe.hset(self._minutes, str(minute), dumps(record))
                self._execute(pipe, self._minutes)
                return True
        except WatchError:
            return False

    def next_delivery_due(self) -> datetime | None:
        first = self._client.zrange(self._pending, 0, 0, withscores=True)
        return datetime.fromtimestamp(first[0][1], CN_TIMEZONE) if first else None

    def claim_delivery(self, now: datetime, token: str, until: datetime) -> dict | None:
        if until <= now:
            raise ValueError("发送领取期须晚于当前时间")
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._messages, self._pending, self._state)
                due = pipe.zrangebyscore(self._pending, "-inf", now.timestamp(), start=0, num=1)
                if not due or not pipe.hexists(self._state, "baseline_id"):
                    return None
                field = due[0]
                record = json.loads(pipe.hget(self._messages, field))
                terminal = "unknown" if record["status"] == "inflight" else (
                    "expired" if now >= datetime.fromisoformat(record["send_before"]) else None
                )
                if terminal:
                    record["status"] = terminal
                    if terminal == "unknown":
                        record["attempts"][-1].update(status=terminal, review_at=now.isoformat())
                else:
                    if any(attempt["token"] == token for attempt in record["attempts"]):
                        return None
                    record.update(status="inflight", token=token)
                    record["attempts"].append({"token": token, "started_at": now.isoformat(), "status": "inflight"})

                pipe.multi()
                pipe.hset(self._messages, field, dumps(record))
                if terminal:
                    pipe.zrem(self._pending, field)
                else:
                    pipe.zadd(self._pending, {field: until.timestamp()})
                pipe.hincrby(self._state, "revision", 1)
                self._execute(pipe, self._state, self._messages, self._pending)
                return None if terminal else record
        except WatchError:
            return None

    def finish_delivery(
        self, minute: int, token: str, receipt: DeliveryReceipt, now: datetime,
        *, retry_at: datetime | None = None,
    ) -> bool:
        try:
            with self._client.pipeline() as pipe:
                pipe.watch(self._messages, self._pending, self._state)
                raw = pipe.hget(self._messages, str(minute))
                if raw is None or not pipe.hexists(self._state, "baseline_id"):
                    return False
                record = json.loads(raw)
                if record.get("token") != token or (
                    record["status"] != "inflight"
                    and (record["status"], receipt.status) != ("unknown", "accepted")
                ):
                    return False

                attempt = record["attempts"][-1]
                attempt.update(status=receipt.status, code=receipt.code, finished_at=now.isoformat())
                if receipt.reason is not None:
                    attempt["reason"] = receipt.reason
                if receipt.status == "unknown":
                    attempt["review_at"] = now.isoformat()
                retry = (receipt.status == "known_failure" and receipt.retryable and retry_at is not None
                         and now < retry_at < datetime.fromisoformat(record["send_before"]))
                record["status"] = "pending" if retry else receipt.status
                confirmed = None
                if receipt.status == "accepted":
                    sent = pipe.hget(self._state, "sent")
                    if sent is None:
                        return False
                    confirmed = unpack_sent(sent).confirmed(unpack_message(record["message"]))

                pipe.multi()
                pipe.hset(self._messages, str(minute), dumps(record))
                if retry:
                    pipe.zadd(self._pending, {str(minute): retry_at.timestamp()})
                else:
                    pipe.zrem(self._pending, str(minute))
                if confirmed is not None:
                    pipe.hset(self._state, "sent", pack_sent(confirmed))
                pipe.hincrby(self._state, "revision", 1)
                self._execute(pipe, self._state, self._messages, self._pending)
                return True
        except WatchError:
            return False
