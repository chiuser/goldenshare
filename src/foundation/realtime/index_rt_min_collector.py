"""One five-second clock for all selected exchange indices. See minute LLD §4."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
import logging
from threading import Event
import time
from uuid import uuid4

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.clients.tushare_client import TushareApiError, TushareHttpClient, TushareRateLimitError
from src.foundation.realtime.config_catalog import INDEX_RT_MIN_CATALOG
from src.foundation.realtime.constants import INDEX_RT_MIN_DAILY, INDEX_RT_MIN_FEED_KEY, INDEX_RT_MIN_LATEST
from src.foundation.realtime.index_rt_min import (
    CLOSE, LUNCH, OPEN, STEP, fetch_minutes, lag_seconds, merge_series, missing_times, select_minutes,
    session_at, settlement_end,
)
from src.foundation.realtime.index_rt_min_base import DAYS, needs_base, previous_dates, read_bases
from src.foundation.realtime.index_rt_min_store import confirmed_record
from src.foundation.realtime.market_clock import CN_TIMEZONE, RealtimeMarketClock
from src.foundation.realtime.runtime_config import RealtimeIndexRtMinConfig
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable

_STORAGE_ERRORS = (RedisError, RealtimeStateStoreUnavailable)
_LOG = logging.getLogger(__name__)


def _now():
    return datetime.now(CN_TIMEZONE)


def _aligned(stamp):
    rounded = stamp.replace(microsecond=0, second=stamp.second // STEP * STEP)
    return rounded if stamp == rounded else rounded + timedelta(seconds=STEP)


class IndexMinuteCollector:
    def __init__(self, config: RealtimeIndexRtMinConfig, store, session_factory, stop: Event, *,
                 codes, universe_version, config_error=None, now=_now, client=None, is_current=lambda: True):
        self.cfg, self.parent, self.session_factory = config, store, session_factory
        self.stop, self.now, self.client = stop, now, client
        self.codes = codes if config.enabled and not config_error else ()
        self.config_error = config_error
        self.is_current = is_current
        self.instance = uuid4().hex
        self.retired = False
        self.recovering = False
        self.last_claim = None
        self.daily_release = None
        self.started = now().isoformat(timespec="microseconds")
        self.universe_version = universe_version
        self.state = None
        self.confirmed = None
        self.inspect_all = True
        self.attempts = {name: deque() for name in (INDEX_RT_MIN_LATEST, INDEX_RT_MIN_DAILY)}
        self.health = {
            "instance": self.instance, "started_at": self.started, "enabled": config.enabled, "loaded_version": config.version, "universe_version": universe_version,
            "codes": list(self.codes), "thread_running": False, "skipped_slots": 0, "unknown_attempts": 0,
            "unknown_by_api": {name: 0 for name in self.attempts},
            "collection_status": "starting", "last_error": config_error, "indices": {},
        }

    def report(self, **changes):
        if self.retired:
            return
        now = self.now()
        for calls in self.attempts.values():
            while calls and calls[0] <= now.timestamp() - 60:
                calls.popleft()
        self.health.update(changes, activity_at=now.isoformat(),
                           calls_last_minute={api: len(calls) for api, calls in self.attempts.items()})
        if self.health.get("last_error"):
            self.health.update(last_failure=self.health["last_error"], last_failure_at=now.isoformat())
        try:
            report = dict(self.health)
            if not self.confirmed and self.health.get("last_error"):
                report.update(startup_at=self.started, startup_version=self.cfg.version,
                              startup_error=self.health["last_error"])
            self.parent.set_health(INDEX_RT_MIN_FEED_KEY, report)
        except RealtimeStateStoreUnavailable:
            _LOG.warning("指数分钟运行状态不可写")

    def startup_failed(self):
        self.config_error = "startup_failed"
        self.confirmed = None
        self.codes = ()
        self.state = None
        self.health.update(thread_running=False, last_error=self.config_error)
        self.apply_state()

    def _superseded(self, current):
        if current and ((type(current.get("version")) is int and current["version"] > self.cfg.version)
                        or (isinstance(current.get("started_at"), str) and current["started_at"] > self.started)):
            self.retired = True
            self.confirmed = None
        return self.retired

    def _prepare(self, slot):
        if self.retired or self.stop.is_set():
            return None
        day = slot.date().isoformat()
        if self.state is None or self.state["day"] != day:
            if self.state and self.state["is_open"] and self.state["available"]:
                for code, status in self.health["indices"].items():
                    if (not status.get("verified", {}).get("closed") or status.get("missing_times")
                            or status.get("conflicts")):
                        _LOG.warning("指数分钟换日时未核齐 day=%s code=%s last_minute=%s missing=%s conflicts=%s",
                                     self.state["day"], code, status.get("last_minute"),
                                     status.get("missing_times"), status.get("conflicts"))
            self.confirmed = None
            identity = self.state.get("identity") if self.state else None
            if (self.cfg.enabled and not self.config_error and
                    (not self.cfg.universe_version or self.cfg.universe_version != self.universe_version
                     or self.codes != self.cfg.ts_codes)):
                self.config_error = "configuration_conflict"
                self.codes = ()
            if not self.cfg.enabled:
                self.universe_version = None
                self.codes = ()
            self.calendar = None
            self.base_retry = set()
            self.health["base_error"] = None
            self.state = {
                "day": day, "version": self.cfg.version, "universe_version": self.universe_version,
                "started_at": self.started, "enabled": self.cfg.enabled, "codes": list(self.codes),
                "available": not self.config_error, "is_open": None,
                **self.cfg.editable_config(), "instance": self.instance,
                "ts_codes": list(self.codes or self.cfg.ts_codes),
            }
            if identity:
                self.state.update(codes=[], identity=identity)
            self.unserved = deque()
            self.cold = deque(self.codes)
            self.pending = deque()
            self.after_latest = False
            self.settling = None
            self.health["indices"] = {code: {"recovery_attempts": 0} for code in self.codes}
            self.inspect_all = True
        # Settlement takes over before any fallible calendar, ownership or cache operation.
        if self.cold:
            for end in (LUNCH, CLOSE):
                elapsed = (slot - datetime.combine(slot.date(), end, CN_TIMEZONE)).total_seconds()
                if 0 <= elapsed <= self.cfg.settlement_seconds:
                    self.cold.clear()
        if self.codes and self.state["is_open"] is None:
            try:
                with self.session_factory() as session:
                    self.state["is_open"] = RealtimeMarketClock.trading_day(
                        session, exchange=INDEX_RT_MIN_CATALOG.exchange, now=slot,
                    )
            except SQLAlchemyError:
                self.health["last_error"] = "calendar_unavailable"

        minutes = self.parent.index_minute_store()
        current = minutes.active()
        if self._superseded(current) or self.stop.is_set() or self.now().date() != slot.date():
            return None
        valid = confirmed_record(current, day)
        if current != self.state or (self.state["available"] and not valid):
            if self.confirmed and current is None:
                self.recovering = True
                self.inspect_all = True
            self.confirmed = None
            if not self.is_current():
                self.health.update(last_error="instance_unconfirmed", collection_status="unavailable")
                return None
            # Even a failed start must retain the previous evidence for same-version conflicts.
            if current and current.get("version") == self.cfg.version:
                identity = current.get("identity") or {
                    k: current.get(k) for k in (*self.cfg.editable_config(), "codes", "universe_version")
                }
                if current.get("identity") or valid or (current.get("pending") and not current.get("available")):
                    if self.config_error or not isinstance(identity, dict) or any(
                            self.state.get(k) != v for k, v in identity.items()):
                        self.config_error = self.config_error or "configuration_conflict"
                        self.state.update(available=False, codes=[], identity=identity)
            if self.config_error == "startup_failed" and "identity" not in self.state:
                self.state["identity"] = dict(self.cfg.editable_config(), codes=list(self.cfg.ts_codes),
                                              universe_version=self.universe_version)
            if self.recovering and minutes.last_slot() is not None:
                self.recovering = False
            if not minutes.activate(self.state, expected=current, stopped=lambda: (
                    self.stop.is_set() or self.now().date() != slot.date())):
                self.health["last_error"] = "active_not_confirmed"
                return None
        self.confirmed = dict(self.state) if self.state["available"] else None
        if not self.confirmed:
            self.health.update(last_error=self.config_error, collection_status="unavailable", codes=[])
            self.health["indices"] = {}
            return None
        if self.recovering:
            self.recovering = False
            self.health["skipped_slots"] += 1
            return None
        return minutes

    def apply_state(self):
        """Called by the common collector. Loading a revision alone does not acknowledge it."""
        try:
            if not self.codes:
                self._prepare(self.now())
                self.report(collection_status="disabled" if not self.cfg.enabled else "unavailable")
            confirmed = self.confirmed
            if confirmed:
                current = self.parent.index_minute_store().active()
                if (not self._superseded(current) and current == confirmed
                        and confirmed_record(current, self.now().date().isoformat())):
                    return confirmed
        except _STORAGE_ERRORS:
            return None
        return None

    def shared_apply_state(self):
        state = self.apply_state()
        if self.retired or (not state and not self.is_current()):
            raise RealtimeStateStoreUnavailable("无法确认当前采集进程")
        return state

    def run(self):
        try:
            self.client = self.client or TushareHttpClient()
            self.health["thread_running"] = True
            self.report()
            slot = _aligned(self.now())
            while not self.retired and not self.stop.wait(max(0, (slot - self.now()).total_seconds())):
                self.run_slot(slot)
                following = slot + timedelta(seconds=STEP)
                slot = max(following, _aligned(self.now()))
                self.health["skipped_slots"] += int((slot - following).total_seconds() // STEP)
        except Exception as exc:
            # An unexpected thread exit must remain observable without logging provider payloads.
            if self.confirmed is None:
                self.startup_failed()
            else:
                self.health.update(last_error=type(exc).__name__, collection_status="failed")
            _LOG.error("指数分钟线程退出 %s", type(exc).__name__)
        finally:
            self.report(thread_running=False)
            if self.client is not None:
                self.client.session.close()

    def _work(self, slot, phase):
        """Return which documents need inspection, which need a base and the assigned recovery code."""
        elapsed = int((slot - datetime.combine(slot.date(), OPEN, CN_TIMEZONE)).total_seconds())
        bases = set()
        if elapsed % self.cfg.base_recheck_seconds == 0:
            bases = {code for code, status in self.health["indices"].items()
                     if self.inspect_all or code in self.base_retry
                     or (status.get("count") and needs_base(status.get("base", {})))}
        if phase == "trading":
            return self.codes, bases, None
        end = LUNCH if phase == "lunch" else CLOSE
        past = (slot - datetime.combine(slot.date(), end, CN_TIMEZONE)).total_seconds()
        if past <= self.cfg.settlement_seconds:
            return self.codes, bases, None
        assigned = None
        if phase == "closed":
            first = _aligned(settlement_end(slot, phase, self.state))
            interval = self.cfg.post_close_check_interval_seconds
            for i, code in enumerate(self.codes):
                due = first + timedelta(seconds=i * STEP)
                if due <= slot:
                    seconds = int((slot - due).total_seconds())
                    if seconds % interval == 0:
                        assigned = code
                    due += timedelta(seconds=(seconds // interval + 1) * interval)
                info = self.health["indices"][code]
                info["next_check"] = due.isoformat() if due.date() == slot.date() else None
        targets = tuple(c for c in self.codes if self.inspect_all or c == assigned or c in bases)
        return targets, bases, assigned

    def _choose(self, slot, phase, expected, docs, assigned):
        if phase == "trading":
            if self.cold:
                return INDEX_RT_MIN_DAILY, (self.cold.popleft(),), "startup"
            reasons = {}
            for code in self.codes:
                doc = docs.get(code, {})
                holes = missing_times(doc, expected)
                if not doc:
                    reasons[code] = "cache_missing"
                elif doc.get("conflicts"):
                    reasons[code] = "conflict"
                elif holes:
                    if holes[0] < max(doc["rows"], default=""):
                        reasons[code] = "gap"
                    elif lag_seconds(slot, holes[0]) >= self.cfg.minute_lag_seconds:
                        reasons[code] = "lag"
            self.pending = deque(code for code in self.pending if code in reasons)
            self.pending.extend(c for c in reasons if c not in self.pending)
            if self.after_latest and self.pending:
                self.after_latest = False
                code = self.pending.popleft()
                return INDEX_RT_MIN_DAILY, (code,), reasons[code]
            self.after_latest = True
            return INDEX_RT_MIN_LATEST, self.codes, "latest"

        end = LUNCH if phase == "lunch" else CLOSE
        elapsed = (slot - datetime.combine(slot.date(), end, CN_TIMEZONE)).total_seconds()
        if elapsed <= self.cfg.settlement_seconds:
            if self.settling != phase:
                self.settling = phase
                self.queue = deque(self.codes)
            for _ in range(len(self.queue)):
                code = self.queue[0]
                self.queue.rotate(-1)
                doc = docs.get(code, {})
                if (not doc.get("verified", {}).get(phase) or doc.get("conflicts")
                        or missing_times(doc, expected)):
                    return INDEX_RT_MIN_DAILY, (code,), phase
        elif assigned:
            doc = docs.get(assigned, {})
            if missing_times(doc, expected) or doc.get("conflicts"):
                status = self.health["indices"][assigned]
                if self.unserved and self.unserved[0] != assigned:
                    # Do not consume the next waiting index's opportunity at its assigned slot.
                    due = self.health["indices"][self.unserved[0]]["next_check"]
                    interval = 60 / self.cfg.daily_max_calls_per_minute
                    earliest = max(self.now().timestamp(), (self.daily_release or 0) + interval)
                    # Ownership checks may consume the rest of this slot before release.
                    # A release strictly before slot end must still leave the head a chance.
                    deadline = datetime.fromisoformat(due).timestamp() + STEP if due else None
                    latest_finish = slot.timestamp() + STEP + max(interval, self.cfg.source_timeout_seconds)
                    if deadline and (latest_finish >= deadline or earliest + interval >= deadline):
                        status["last_result"] = "quota_reserved"
                        self.health["last_error"] = "quota_reserved"
                        if assigned not in self.unserved:
                            self.unserved.append(assigned)
                        return None, (), None
                status["recovery_reason"] = "cache_missing" if not doc else "conflict" if doc.get("conflicts") else "gap"
                return INDEX_RT_MIN_DAILY, (assigned,), "post_close"
            if assigned in self.unserved:
                self.unserved.remove(assigned)
            self.health["indices"][assigned]["last_result"] = "cache_complete"
        return None, (), None

    def _request(self, minutes, owner, slot, api, codes):
        end = slot.timestamp() + STEP
        timing = {}
        missed = False

        def check():
            now = self.now()
            if self.stop.is_set() or now.date() != slot.date():
                raise BoundedTushareError("stopped", "停止指数分钟采集")
            if "spawn_mono" not in timing and now.timestamp() >= end:
                raise BoundedTushareError("slot_missed", "错过本轮发送时间")

        def before():
            check()
            if not minutes.owns(self.state, owner):
                raise BoundedTushareError("lease_lost", "采集权已失效")
            check()

        try:
            before()
            return fetch_minutes(self.client, api, codes, self.cfg, check, before, timing, end)
        except BoundedTushareError as exc:
            missed = exc.code.endswith("slot_missed")
            if missed:
                self.health["skipped_slots"] += 1
            raise
        finally:
            if "http_start" in timing:
                self.attempts[api].append(timing["http_start"])
                self.health["last_request_at"] = datetime.fromtimestamp(timing["http_start"], CN_TIMEZONE).isoformat()
            elif "spawn_mono" in timing and timing.get("authorized", True) and not missed:
                self.health["unknown_attempts"] += 1
                self.health["unknown_by_api"][api] += 1
            if api == INDEX_RT_MIN_DAILY and "released_at" in timing:
                self.daily_release = timing["released_at"]
            for code in codes:
                info = self.health["indices"][code]
                info["send_status"] = (
                    "sent" if "http_start" in timing else "send_unknown"
                    if "spawn_mono" in timing and timing.get("authorized", True) and not missed else "not_sent"
                )
                if "released_at" in timing:
                    info["last_release"] = datetime.fromtimestamp(timing["released_at"], CN_TIMEZONE).isoformat()
                if "http_start" in timing:
                    info["last_sent"] = self.health["last_request_at"]
                    if self.health["reason"] == "post_close":
                        info["recovery_attempts"] += 1
                        if code in self.unserved:
                            self.unserved.remove(code)
                elif info["send_status"] == "not_sent":
                    if self.health["reason"] == "post_close" and code not in self.unserved:
                        self.unserved.append(code)
                    elif self.health["reason"] in ("lunch", "closed"):
                        self.queue.remove(code)
                        self.queue.appendleft(code)
            self.health["response_bytes"] = timing.get("response_bytes")

    def _collect(self, minutes, owner, slot, phase, expected, targets, base_due, assigned):
        docs = minutes.read(self.state["day"], targets)
        if self.stop.is_set() or self.now().date() != slot.date():
            return
        checked_at = self.now().isoformat()
        inspecting = self.inspect_all
        self.inspect_all = False
        for code in targets:
            self.health["indices"][code].update(send_status="not_sent", last_result="cache_checked")
        api, codes, reason = self._choose(slot, phase, expected, docs, assigned)
        health = self.health["indices"]
        incoming, conflicts = {}, {}
        received = None
        if api:
            self.health.update(last_api=api, reason=reason, last_request_slot=slot.isoformat())
            for code in codes:
                health[code].update(reason=reason, last_attempt=slot.isoformat())
            try:
                rows = self._request(minutes, owner, slot, api, codes)
                incoming, conflicts, invalid = select_minutes(rows, codes, slot.date(), expected)
                self.health.update(invalid_rows=invalid, last_error=None if rows else "empty")
            except BoundedTushareError as exc:
                self.health["last_error"] = "slot_missed" if exc.code.endswith("slot_missed") else exc.code
            except TushareRateLimitError:
                self.health["last_error"] = "rate_limited"
            except (TushareApiError, ValueError) as exc:
                self.health["last_error"] = type(exc).__name__
            received = self.now()
            for code in codes:
                if incoming.get(code):
                    health[code]["last_received"] = received.isoformat()
                health[code]["last_result"] = ("conflict" if conflicts.get(code) else
                                               "received" if incoming.get(code) else
                                               self.health["last_error"] or "missing")
        if self.stop.is_set() or self.now().date() != slot.date():
            return
        needed = {}
        for code in targets:
            cached = docs.get(code, {})
            base = cached.get("base", {})
            if not cached.get("rows") and not incoming.get(code):
                self.base_retry.discard(code)
                continue
            mismatch = self.calendar and (
                (base.get("volume_sum") is not None and base.get("dates") != self.calendar[0])
                or (base.get("pre_close") is not None and base.get("previous_date") != self.calendar[1])
            )
            if (inspecting or code in docs.corrected or (mismatch and code not in self.base_retry)
                    or (code in base_due and (needs_base(base) or code in self.base_retry))
                    or (not cached.get("rows") and needs_base(base))):
                needed[code] = base
        bases = {}
        if needed:
            try:
                with self.session_factory() as session:
                    calendar = self.calendar or previous_dates(session, slot.date())
                    if len(calendar[0]) == DAYS:
                        self.calendar = calendar
                    bases = read_bases(session, slot.date(), needed, calendar=calendar)
            except SQLAlchemyError:
                # Even a complete-looking cached basis may still need calendar verification.
                self.base_retry.update(needed)
            else:
                self.base_retry.difference_update(needed)
        self.health["base_error"] = "base_unavailable" if self.base_retry else None
        for code in targets:
            if self.stop.is_set() or self.now().date() != slot.date():
                return
            prior = docs.get(code, {})
            doc = merge_series(
                prior, code, slot, base=bases.get(code), api=api, received=received,
                incoming=incoming.get(code, {}), conflicts=conflicts.get(code, set()),
                session=phase, expected=expected,
            )
            if doc is None and code in docs.corrected:
                doc = dict(prior, slot=slot.isoformat())
            invalid_raw = docs.invalid.get(code)
            if doc and (invalid_raw is None or (api == INDEX_RT_MIN_DAILY and incoming.get(code))):
                if self.stop.is_set() or self.now().date() != slot.date():
                    return
                try:
                    published = minutes.write(self.state, owner, slot, prior, doc, invalid_raw=invalid_raw)
                except _STORAGE_ERRORS:
                    self.inspect_all = True
                    self.health["last_error"] = "publish_unknown"
                    health[code]["last_result"] = "publish_unknown"
                    published = None
                if published:
                    docs[code] = doc
                    health[code]["last_published"] = self.now().isoformat()
                    if doc.get("received_at") and doc["received_at"] != prior.get("received_at"):
                        self.health["last_success_at"] = doc["received_at"]
                elif published is False:
                    self.health["last_error"] = "write_not_confirmed"
                    health[code]["last_result"] = "write_not_confirmed"
            saved = docs.get(code, {})
            missing = missing_times(saved, expected)
            health[code].update(
                checked_at=checked_at, last_minute=max(saved.get("rows", {}), default=None),
                received_at=saved.get("received_at"), count=len(saved.get("rows", {})), expected=len(expected),
                missing_times=missing, lag_seconds=lag_seconds(slot, missing[0]) if missing else 0,
                conflicts=saved.get("conflicts", []), verified=saved.get("verified", {}),
                base=saved.get("base", {}),
            )

    def run_slot(self, slot):
        if self.stop.is_set() or not self.codes:
            return
        if slot != _aligned(slot) or not slot <= self.now() < slot + timedelta(seconds=STEP):
            self.health["skipped_slots"] += 1
            return
        started = time.monotonic()
        self.health.update(last_error=None)
        try:
            minutes = self._prepare(slot)
            if minutes is None:
                return
            if self.state["is_open"] is None:
                self.health.update(collection_status="calendar_unknown")
                return
            phase, expected = session_at(slot, self.state["is_open"])
            self.health["collection_status"] = phase
            if not expected:
                return
            targets, base_due, assigned = self._work(slot, phase)
            if not targets:
                return
            self.health["last_slot"] = slot.isoformat()
            owner = uuid4().hex
            if self.stop.is_set() or not slot <= self.now() < slot + timedelta(seconds=STEP):
                return
            if (self.last_claim and self.last_claim >= slot) or not minutes.claim(self.state, slot, owner):
                self.health["skipped_slots"] += 1
                self.health["last_error"] = "not_claimed"
                return
            self.last_claim = slot
            try:
                if not self.stop.is_set() and self.now().date() == slot.date():
                    self._collect(minutes, owner, slot, phase, expected, targets, base_due, assigned)
            finally:
                minutes.release(owner)
        except _STORAGE_ERRORS:
            self.inspect_all = True
            self.health["last_error"] = "redis_unavailable"
        finally:
            self.report(cycle_ms=(time.monotonic() - started) * 1000)
