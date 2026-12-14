"""Independent Shanghai-session timer for the homepage indices."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
import logging
import os
import socket
from threading import Event
import time
from uuid import uuid4

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.clients.tushare_client import TushareApiError, TushareHttpClient, TushareRateLimitError
from src.foundation.realtime.config_catalog import INDEX_RT_DAILY_CATALOG
from src.foundation.realtime.constants import INDEX_RT_DAILY_FEED_KEY
from src.foundation.realtime.index_rt_daily import INTERVAL, SESSIONS, fetch_index_daily, next_index_slot, select_daily_rows
from src.foundation.realtime.market_clock import CN_TIMEZONE, RealtimeMarketClock
from src.foundation.realtime.runtime_config import RealtimeIndexRtDailyConfig
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable


def _now():
    return datetime.now(CN_TIMEZONE)


def _timestamp(value):
    return datetime.fromtimestamp(value, CN_TIMEZONE).isoformat() if value is not None else None


class IndexDailyCollector:
    def __init__(self, config: RealtimeIndexRtDailyConfig, store, session_factory, stop: Event, *,
                 now=_now, client=None):
        self.config = config
        self.store = store
        self.session_factory = session_factory
        self.stop = stop
        self.now = now
        self.client = client
        self.codes = ()
        self.attempts = deque()
        self.health = {
            "enabled": config.enabled, "applied_version": config.version, "thread_running": False,
            "collector_id": f"{socket.gethostname()}:{os.getpid()}", "stale_after_seconds": config.stale_after_seconds,
            "collection_status": "unknown", "skipped_slots": 0, "unknown_attempts": 0, "codes": [],
        }

    def report(self, **changes):
        now = self.now()
        minute_start = time.monotonic() - 60
        while self.attempts and self.attempts[0] <= minute_start:
            self.attempts.popleft()
        self.health.update(changes, activity_at=now.isoformat(), calls_last_minute=len(self.attempts))
        if changes.get("last_error"):
            self.health.update(last_failure=self.health["last_error"], last_failure_at=now.isoformat())
        try:
            self.store.set_health(INDEX_RT_DAILY_FEED_KEY, self.health)
        except RealtimeStateStoreUnavailable:
            logging.getLogger(__name__).warning("指数运行状态不可写")

    def run(self, codes: tuple[str, ...], version: str):
        self.codes = codes
        self.health.update(codes=list(codes), universe_version=version, thread_running=True)
        try:
            self.client = self.client or TushareHttpClient()
            self._schedule()
        except Exception as exc:
            # Isolate unexpected thread termination without exposing provider or DB details.
            self.report(last_error=type(exc).__name__, collection_status="unknown", thread_running=False)
            logging.getLogger(__name__).error("指数采集线程退出 %s", type(exc).__name__)
        finally:
            if self.health["thread_running"]:
                self.report(thread_running=False)
            if self.client is not None:
                self.client.session.close()

    def _schedule(self):
        cursor = self.now()
        self.report()
        while not self.stop.is_set():
            slot = next_index_slot(cursor)
            if slot is None:
                cursor = datetime.combine(cursor.date() + timedelta(days=1), SESSIONS[0][0], CN_TIMEZONE)
                slot = cursor
            if (slot > cursor or slot.date() != self.now().date()) and self.health["collection_status"] != "market_closed":
                self.report(collection_status="idle")
            if self.stop.wait(max(0, (slot - self.now()).total_seconds())):
                break
            self.run_slot(slot)
            if self.health["collection_status"] == "market_closed":
                cursor = datetime.combine(slot.date() + timedelta(days=1), SESSIONS[0][0], CN_TIMEZONE)
                continue
            cursor = next_index_slot(slot + INTERVAL)
            now = self.now()
            while cursor and cursor < now:
                self.health["skipped_slots"] += 1
                cursor = next_index_slot(cursor + INTERVAL)
            if cursor is None:
                cursor = slot + INTERVAL
            elif cursor - slot > INTERVAL and cursor.time() == SESSIONS[1][0]:
                self.report(collection_status="idle")

    def run_slot(self, slot: datetime):
        if self.stop.is_set() or not self.config.enabled or next_index_slot(slot) != slot:
            return
        started = time.monotonic()
        timing = {"wake_at": self.now().isoformat()}
        state = self.health
        state.update(scheduled_at=slot.isoformat(), collection_status="unknown", last_error=None,
                     claimed=False, attempt="none", fetched_rows=0, valid_count=0, updated_count=0,
                     missing_codes=[], abnormal_codes=[], unknown_codes=[], timing=timing,
                     invalid_rows=0, unexpected_rows=0, source_times={})
        try:
            with self.session_factory() as session:
                trading = RealtimeMarketClock.trading_day(session, exchange=INDEX_RT_DAILY_CATALOG.exchange, now=slot)
            timing["calendar_ms"] = (time.monotonic() - started) * 1000
            if trading is None:
                state.update(last_error="calendar_missing")
                return
            if not trading:
                state.update(collection_status="market_closed")
                return
            state["collection_status"] = "open"
            if self.stop.is_set() or not slot <= self.now() < slot + INTERVAL:
                state["skipped_slots"] += 1
                return
            daily = self.store.index_daily_store()
            owner = uuid4().hex
            begin = time.monotonic()
            if not daily.claim(slot, owner, self.config.lease_ttl_seconds):
                state["skipped_slots"] += 1
                state["last_error"] = "not_claimed"
                return
            timing["claim_ms"] = (time.monotonic() - begin) * 1000
            state["claimed"] = True
            try:
                self._collect(slot, daily, owner, timing)
            finally:
                daily.release(owner)
        except BoundedTushareError as exc:
            state["last_error"] = exc.code
            if exc.code == "rt_idx_k.slot_missed":
                state["skipped_slots"] += 1
        except TushareRateLimitError:
            state["last_error"] = "rate_limited"
        except (TushareApiError, SQLAlchemyError, RedisError, RealtimeStateStoreUnavailable) as exc:
            state["last_error"] = type(exc).__name__
        finally:
            if "http_start" in timing:
                self.attempts.append(timing["http_start_mono"])
                state["attempt"] = "sent"
            elif "spawn_mono" in timing and state["last_error"] != "rt_idx_k.slot_missed":
                state["attempt"] = "unknown"
                state["unknown_attempts"] += 1
            state.update(request_at=_timestamp(timing.get("http_start")), response_at=_timestamp(timing.get("http_end")),
                         request_ms=(timing["http_end_mono"] - timing["http_start_mono"]) * 1000
                         if "http_end_mono" in timing else None)
            timing["cycle_ms"] = (time.monotonic() - started) * 1000
            self.report(last_error=state["last_error"])

    def _collect(self, slot, daily, owner, timing):
        def check():
            if self.stop.is_set():
                raise BoundedTushareError("rt_idx_k.stopped", "停止采集")

        def before_request():
            check()
            if not daily.owns(owner) or not slot <= self.now() < slot + INTERVAL:
                raise BoundedTushareError("rt_idx_k.slot_missed", "本轮未能按时取源")

        rows = fetch_index_daily(
            self.client, self.codes, maximum=self.config.max_response_bytes, timeout=self.config.source_timeout_seconds,
            check=check, before_request=before_request, timing=timing, send_before=(slot + INTERVAL).timestamp(),
        )
        received = (datetime.fromtimestamp(timing["http_end"], CN_TIMEZONE)
                    if "http_end" in timing else self.now())
        selection = select_daily_rows(rows, self.codes, slot.date(), received)
        timing["normalized_mono"] = time.monotonic()
        rows_to_save = selection.snapshots
        self.health.update(
            fetched_rows=len(rows), valid_count=len(rows_to_save), invalid_rows=selection.invalid_rows,
            unexpected_rows=selection.unexpected_rows, abnormal_codes=list(selection.conflicting),
            missing_codes=[code for code in self.codes if code not in rows_to_save],
            source_times={code: row["trade_time"] for code, row in rows_to_save.items()},
        )
        check()
        if self.now().date() != slot.date():
            self.health["last_error"] = "day_changed"
            return
        outcomes = daily.write(owner, rows_to_save)
        timing["written_mono"] = time.monotonic()
        self.health.update(updated_count=list(outcomes.values()).count("updated"),
                           unknown_codes=[k for k, v in outcomes.items() if v == "unknown"])
        self.health["abnormal_codes"].extend(k for k, v in outcomes.items() if v in ("lost", "older"))
        if self.health["updated_count"]:
            self.health["last_write_at"] = self.now().isoformat()
        if self.health["unknown_codes"] or "lost" in outcomes.values():
            self.health["last_error"] = "write_unconfirmed"
