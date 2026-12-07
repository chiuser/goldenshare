"""Drive one trading day against live Redis snapshots without external delivery."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable

from .baseline import Baseline
from .runner import MonitorRunner, WindowReader, _end_time
from .state_store import MonitorStateStore


@dataclass(frozen=True)
class ShadowTiming:
    wait: timedelta
    source_window: timedelta
    poll: timedelta
    lease: timedelta

    def __post_init__(self) -> None:
        if min(self.wait, self.source_window, self.poll) <= timedelta() or self.lease <= self.poll:
            raise ValueError("旁路等待、源采集截止和轮询间隔须为正，消费者领取期须长于轮询间隔")


def run_shadow_day(
    store: MonitorStateStore,
    read_window: WindowReader,
    *,
    load_baseline: Callable[[], Baseline],
    timing: ShadowTiming,
    clock: Callable[[], datetime],
    pause: Callable[[float], bool],
    stopped: Callable[[], bool],
    emit: Callable[[dict], None],
) -> str:
    """`pause` returns true when stopping interrupts the scheduled wait."""
    day = store.day
    next_day = _end_time(day + timedelta(days=1), 0)
    if clock().date() != day:
        raise ValueError("真实行情旁路仅处理北京时间当日")
    token = uuid4().hex
    now = clock()
    if not store.acquire(token, now, now + timing.lease):
        return "already_running"
    try:
        baseline = None if store.has_checkpoint() else load_baseline()
        if stopped():
            return "stopped"
        now = clock()
        if now.date() != day:
            return "day_ended"
        if not store.acquire(token, now, now + timing.lease):
            return "lease_lost"
        first_read: set[datetime] = set()
        full_read: set[datetime] = set()

        def report(kind: str, **fields) -> None:
            emit({"kind": kind, "trade_date": day.isoformat(), "run_id": token, **fields})

        def observe(trade_day, freq, end):
            snapshot = read_window(trade_day, freq, end)
            read_at = clock()
            roots = [bar.published_at for bar in snapshot.bars if bar.published_at is not None]
            observations = []
            if roots and end not in first_read:
                first_read.add(end)
                observations.append(("first_read", min(roots)))
            if len(roots) == len(store.spec.codes) and end not in full_read:
                full_read.add(end)
                observations.append(("all_read", max(roots)))
            for kind, published_at in observations:
                returned = next((attempt.returned_at for attempt in snapshot.attempts
                                 if published_at == attempt.recorded_at), None)
                report(kind, minute_end=end.isoformat(), read_at=read_at.isoformat(),
                       published_at=published_at.isoformat(), source_returned_at=returned.isoformat() if returned else None,
                       coverage=len(roots))
            return snapshot

        runner = MonitorRunner(
            store, observe, clock=clock, wait=timing.wait, delivery_age=timing.wait + timing.poll,
            baseline=baseline, simulate_delivery=True,
        )
        report("ready", ready_at=clock().isoformat(), resumed=baseline is None)
        due_late = {minute: _end_time(day, minute) + timing.source_window
                    for minute in store.read_late_candidates()}

        while not stopped():
            now = clock()
            if now.date() != day:
                return "day_ended"
            if not store.acquire(token, now, now + timing.lease):
                return "lease_lost"
            for minute, when in tuple(due_late.items()):
                if when > now:
                    continue
                try:
                    runner.reconcile_late(minute, final_check=True)
                except RealtimeStateStoreUnavailable:
                    due_late[minute] = now + timing.poll
                    continue
                record = store.read_minute(minute)
                # A competing record-only update can abort the Redis transaction.
                if record.get("late_checked_at") is not None:
                    del due_late[minute]
                    report("late_reconciled", minute=minute, checked_at=record["late_checked_at"], late=record["late"])
                else:
                    due_late[minute] = now + timing.poll

            minute = store.read_state().next_minute
            wake_up = min(due_late.values(), default=None)
            if minute is not None:
                end = _end_time(day, minute)
                if end <= now:
                    outcome = runner.run_once(token)
                    if outcome == "committed":
                        record = store.read_minute(minute)
                        report(
                            "settled", minute_end=end.isoformat(), deadline_at=record["deadline_at"],
                            decided_at=record["decided_at"], committed_at=clock().isoformat(),
                            used=len(record["used_codes"]), missing_codes=record["missing_codes"],
                            missing_details=record["missing_details"], notification=record["notification"],
                        )
                        if record["missing_codes"] != []:
                            due_late[minute] = end + timing.source_window
                        continue
                    end = now + timing.poll
                wake_up = min(wake_up, end) if wake_up is not None else end

            if wake_up is None:
                return "completed"
            if pause(max(0, (min(wake_up, next_day) - clock()).total_seconds())):
                break
        return "stopped"
    finally:
        store.release(token)
