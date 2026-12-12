from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.clients.tushare_client import TushareApiError, TushareHttpClient, TushareRateLimitError
from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist
from src.foundation.realtime.config_catalog import ETF_RT_MIN_CATALOG
from src.foundation.realtime.constants import ETF_RT_MIN_COLLECTION_PERIODS
from src.foundation.realtime.etf_rt_min import EtfMinuteBar, TushareEtfRtMinProvider, etf_minute_end_times, normalize_etf_rt_min_rows
from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteStore, EtfMinuteWindowProgress
from src.foundation.realtime.market_clock import CN_TIMEZONE, RealtimeMarketClock
from src.foundation.realtime.runtime_config import RealtimeEtfRtMinConfig
from src.foundation.realtime.state_store import RealtimeStateStore, RealtimeStateStoreUnavailable


@dataclass(frozen=True, slots=True)
class EtfRtMinCycleResult:
    next_due_at: datetime | None
    freq: str | None = None
    state: str | None = None
    fetched_rows: int = 0
    stored_rows: int = 0
    invalid_rows: int = 0
    minute_end: datetime | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class _WindowAction:
    freq: str
    minute_end: datetime
    due_at: datetime
    deadline_at: datetime
    attempt_id: int | None = None
    gap_reason: str | None = None


class _WindowNoLongerAvailable(Exception):
    pass


class EtfRtMinCollector:
    def __init__(
        self, *, config: RealtimeEtfRtMinConfig, store: EtfMinuteStore, health_store: RealtimeStateStore,
        provider: TushareEtfRtMinProvider | None = None, market_clock: RealtimeMarketClock | None = None,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._store = store
        self._health = health_store
        self._provider = provider
        self._market_clock = market_clock or RealtimeMarketClock()
        self._now_provider = now_provider or (lambda: datetime.now(CN_TIMEZONE))
        self._watchlist = load_realtime_etf_watchlist()

    def now(self) -> datetime:
        return self._now_provider().astimezone(CN_TIMEZONE)

    def run_cycle(self, session: Session) -> EtfRtMinCycleResult:
        if not self._config.enabled:
            return EtfRtMinCycleResult(None)
        now = self.now()
        day = self._market_clock.resolve(
            session, exchange=ETF_RT_MIN_CATALOG.exchange,
            collection_sessions=ETF_RT_MIN_CATALOG.collection_sessions, now=now,
        )
        if not day.is_trading_day:
            return EtfRtMinCycleResult(None)
        grid = {
            freq: etf_minute_end_times(now.date(), freq, is_trading_day=True)
            for freq in ETF_RT_MIN_COLLECTION_PERIODS
        }
        # Future windows have no progress to recover.
        elapsed = {freq: due for freq, ends in grid.items() if (due := tuple(end for end in ends if end <= now))}
        progress = self._store.read_day_progress(now.date(), elapsed) if elapsed else {}
        action = self._next_action(self.now(), grid, progress)
        if action is None:
            return EtfRtMinCycleResult(None)
        if action.due_at > self.now():
            return EtfRtMinCycleResult(action.due_at)
        if action.gap_reason:
            written = self._store.write_etf_minute_window(
                action.minute_end.date(), action.freq, action.minute_end, (),
                close_window=True, deadline_at=action.deadline_at, gap_reason=action.gap_reason,
            )
            return self._read_result(action) if written else EtfRtMinCycleResult(self.now())
        return self._collect(action)

    def _next_action(
        self, now: datetime, grid: dict[str, tuple[datetime, ...]],
        progress: dict[tuple[str, datetime], EtfMinuteWindowProgress],
    ) -> _WindowAction | None:
        first = self._config.first_request_delay_seconds
        retries = self._config.retry_offsets_seconds
        deadline = self._config.window_deadline_seconds
        timeout = self._config.source_timeout_seconds
        assert first is not None and retries is not None and deadline is not None and timeout is not None
        offsets = (first, *retries)
        requests, expired, future = [], [], []
        for freq, ends in grid.items():
            for end in ends:
                state = progress.get((freq, end), EtfMinuteWindowProgress())
                if state.state in {"complete", "gap", "expired"}:
                    continue
                cutoff = end + timedelta(seconds=deadline)
                lease_until = state.lease_until
                if lease_until is not None and now < lease_until and now < cutoff:
                    future.append(_WindowAction(freq, end, min(lease_until, cutoff), cutoff))
                    continue

                remaining = [
                    (sequence, end + timedelta(seconds=offset))
                    for sequence, offset in enumerate(offsets, 1) if sequence > state.last_attempt_id
                ]
                runnable = [(seq, due) for seq, due in remaining if due + timedelta(seconds=timeout) < cutoff]
                if now + timedelta(seconds=timeout) >= cutoff or not runnable:
                    reason = "deadline" if now >= cutoff else ("attempts_exhausted" if not remaining else "insufficient_time")
                    expired.append(_WindowAction(freq, end, now, cutoff, gap_reason=reason))
                    continue
                ready = [(seq, due) for seq, due in runnable if due <= now]
                if ready:
                    seq, due = ready[-1]
                    requests.append(_WindowAction(freq, end, due, cutoff, attempt_id=seq))
                else:
                    _, due = runnable[0]
                    future.append(_WindowAction(freq, end, due, cutoff))
        return min(
            requests or expired or future,
            default=None,
            key=lambda action: (action.due_at, action.minute_end),
        )

    def _collect(self, action: _WindowAction) -> EtfRtMinCycleResult:
        timeout = self._config.source_timeout_seconds
        maximum = self._config.max_response_bytes
        ttl = self._config.lease_ttl_seconds
        assert timeout is not None and maximum is not None and ttl is not None and action.attempt_id is not None
        trade_date = action.minute_end.date()
        window_key = (trade_date, action.freq, action.minute_end)
        before = self._store.read_etf_minute_window(*window_key)
        token = uuid4().hex
        started = None

        def check() -> None:
            now = self.now()
            if now >= action.deadline_at or (started is None and now + timedelta(seconds=timeout) >= action.deadline_at):
                raise _WindowNoLongerAvailable

        def before_request() -> None:
            nonlocal started
            check()
            current = self.now()
            pending = EtfMinuteAttempt(action.attempt_id, current, None, "unknown", 0)
            if not self._store.start_window_attempt(
                action.minute_end, action.freq, token=token, slot_at=action.due_at,
                deadline_at=action.deadline_at, timeout=timeout, lease_ttl=ttl, attempt=pending,
            ):
                raise _WindowNoLongerAvailable
            started = current

        if self._provider is None:
            self._provider = TushareEtfRtMinProvider(TushareHttpClient())
        try:
            rows = self._provider.fetch(
                action.freq, trade_date=trade_date, maximum=maximum, timeout=timeout,
                check=check, before_request=before_request,
            )
        except _WindowNoLongerAvailable:
            return EtfRtMinCycleResult(self.now())
        except (TushareApiError, BoundedTushareError) as exc:
            if started is None:
                raise
            transient = _retryable(exc)
            reason = None if transient else "source_contract_or_permission"
            error_code = getattr(exc, "code", None)
            attempt = EtfMinuteAttempt(
                action.attempt_id, started, self.now(), "request_failed", 0,
                error_code=str(error_code) if error_code is not None else type(exc).__name__,
            )
            return self._commit(action, token, attempt, (), 0, reason)

        assert started is not None
        returned = self.now()
        normalized = normalize_etf_rt_min_rows(
            rows, ts_codes=self._watchlist.codes_for(trade_date), freq=action.freq,
            minute_end=action.minute_end, received_at=returned,
        )
        remaining = set(before.missing_codes).difference(bar.ts_code for bar in normalized.bars)
        latest = {
            code: detail for previous in before.attempts for code, detail in previous.observations.items()
        }
        latest.update(normalized.observations)
        from_newer_bar = remaining and all(code in latest and latest[code].reason == "newer_bar" for code in remaining)
        attempt = EtfMinuteAttempt(
            action.attempt_id, started, returned, "response", len(rows), normalized.observations,
        )
        return self._commit(
            action, token, attempt, normalized.bars, normalized.invalid_rows,
            "source_ahead" if from_newer_bar else None,
        )

    def _commit(
        self, action: _WindowAction, token: str, attempt: EtfMinuteAttempt,
        bars: tuple[EtfMinuteBar, ...], invalid: int, gap_reason: str | None,
    ) -> EtfRtMinCycleResult:
        if gap_reason is None and attempt.attempt_id == 1 + len(self._config.retry_offsets_seconds or ()):
            gap_reason = "attempts_exhausted"
        written = self._store.write_etf_minute_window(
            action.minute_end.date(), action.freq, action.minute_end, bars, attempt=attempt,
            close_window=gap_reason is not None, lease_token=token, deadline_at=action.deadline_at, gap_reason=gap_reason,
        )
        if not written:
            return EtfRtMinCycleResult(self.now())
        return self._read_result(action, attempt, invalid)

    def _read_result(
        self, action: _WindowAction, attempt: EtfMinuteAttempt | None = None, invalid: int = 0,
    ) -> EtfRtMinCycleResult:
        view = self._store.read_etf_minute_window(action.minute_end.date(), action.freq, action.minute_end)
        error_code = attempt.error_code if attempt is not None else None
        health = {
            "trade_date": action.minute_end.date().isoformat(),
            "freq": action.freq,
            "state": view.state,
            "minute_end": action.minute_end.isoformat(),
            "latest_readable_minute": action.minute_end.isoformat() if view.bars else None,
            "stored_rows": len(view.bars),
            "missing_rows": len(view.missing_codes),
            "attempt_id": attempt.attempt_id if attempt else None,
            "request_started_at": attempt.started_at.isoformat() if attempt else None,
            "request_returned_at": attempt.returned_at.isoformat() if attempt and attempt.returned_at else None,
            "last_error": error_code,
            "gap_reason": view.gap_reason,
            "window_updated_at": view.window_updated_at.isoformat() if view.window_updated_at else None,
            "applied_version": self._config.version,
        }
        try:
            key = f"{ETF_RT_MIN_CATALOG.feed_key_prefix}_{action.freq}"
            previous = self._health.get_health(key) or {}
            latest = previous.get("latest_readable_minute")
            if isinstance(latest, str) and (not health["latest_readable_minute"] or latest > health["latest_readable_minute"]):
                health["latest_readable_minute"] = latest
            self._health.set_health(key, health)
        except RealtimeStateStoreUnavailable:
            pass
        reason = (
            f"minute_end={health['minute_end']} attempt_id={health['attempt_id']} "
            f"started_at={health['request_started_at']} returned_at={health['request_returned_at']} "
            f"missing={health['missing_rows']} gap={health['gap_reason']} error={error_code} "
            f"stored_at={health['window_updated_at']} version={health['applied_version']}"
        )
        return EtfRtMinCycleResult(
            self.now(), action.freq, view.state, attempt.source_row_count if attempt else 0,
            len(view.bars), invalid, action.minute_end, reason,
        )


def _retryable(exc: TushareApiError | BoundedTushareError) -> bool:
    if isinstance(exc, TushareRateLimitError):
        return True
    if isinstance(exc, BoundedTushareError):
        if exc.code == "source_connection_failed":
            status = exc.details.get("http_status")
            return status is None or status in {408, 429} or status >= 500
        return exc.code == "rt_etf_min.source_deadline_exceeded"
    return False
