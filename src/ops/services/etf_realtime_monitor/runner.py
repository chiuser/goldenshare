"""Settle the next frozen ETF minute and prepare the selected notification."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteWindowSnapshot
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable

from .baseline import Baseline
from .card import render_card
from .decisions import advance_events, select_message
from .replay import _metric_evidence
from .rules import MinuteInput, evaluate_minute
from .state_codec import pack_message
from .state_store import MonitorStateStore

WindowReader = Callable[[date, str, datetime], EtfMinuteWindowSnapshot]


def _end_time(day: date, minute: int) -> datetime:
    return datetime.combine(day, time(*divmod(minute, 60)), CN_TIMEZONE)


def _late_arrivals(snapshot: EtfMinuteWindowSnapshot, deadline: datetime, missing: set[str]) -> dict[str, str]:
    return {bar.ts_code: bar.published_at.isoformat() for bar in snapshot.bars
            if bar.ts_code in missing and bar.published_at is not None and bar.published_at > deadline}


def _missing_detail(code: str, attempts: tuple[EtfMinuteAttempt, ...], deadline: datetime) -> dict:
    known = [attempt for attempt in attempts
             if attempt.recorded_at is not None and attempt.recorded_at <= deadline]
    latest = known[-1] if known else None
    observation = latest.observations.get(code) if latest else None
    if observation is not None:
        reason = observation.reason
    elif latest is not None:
        reason = {"response": "no_code_returned", "unknown": "result_not_recorded_by_deadline"}.get(
            latest.outcome, latest.outcome,
        )
    else:
        reason = "not_requested"
    attempt_id = latest.attempt_id if latest else None
    # A completed attempt replaces its in-flight record upstream. A late result
    # can establish that it started earlier, but cannot establish a price at cutoff.
    for attempt in reversed(attempts):
        if (attempt.started_at <= deadline and attempt.recorded_at is not None
                and attempt.recorded_at > deadline and (latest is None or attempt.attempt_id > latest.attempt_id)):
            reason, attempt_id = "result_not_recorded_by_deadline", attempt.attempt_id
            break

    source_time = source_attempt_id = None
    for attempt in reversed(known):
        source = attempt.observations.get(code)
        if source is not None and source.source_minute_end is not None:
            source_time, source_attempt_id = source.source_minute_end.isoformat(), attempt.attempt_id
            break
    return {"reason": reason, "source_minute_end": source_time,
            "attempt_id": attempt_id, "source_attempt_id": source_attempt_id}


class MonitorRunner:
    def __init__(
        self, store: MonitorStateStore, read_window: WindowReader, *, clock: Callable[[], datetime],
        wait: timedelta, delivery_age: timedelta, baseline: Baseline | None = None,
        first_delivery_end: datetime | None = None, replay: bool = False, simulate_delivery: bool = False,
    ) -> None:
        if not timedelta() < wait < delivery_age:
            raise ValueError("合并等待须为正数，且短于消息有效期")
        self.store = store
        self._read_window = read_window
        self._clock = clock
        self._wait = wait
        self._delivery_age = delivery_age
        self._first_delivery_end = first_delivery_end
        self._replay = replay
        self._simulate_delivery = simulate_delivery
        self._baseline_id, self._baseline = store.open_baseline(baseline)

    def run_once(self, token: str) -> str:
        state = self.store.read_state()
        minute = state.next_minute
        if minute is None:
            return "done"
        day = self.store.day
        end = _end_time(day, minute)
        if self._clock() < end:
            return "waiting"
        deadline = end + self._wait
        send_before = min(end + self._delivery_age, _end_time(day + timedelta(days=1), 0))

        try:
            snapshot = self._read_window(day, "1min", end)
            source_state = snapshot.state
        except RealtimeStateStoreUnavailable:
            snapshot = None
            source_state = "read_failed"
        now = self._clock()
        known = snapshot is not None and snapshot.state != "expired"
        amounts = {
            bar.ts_code: bar.amount_yuan for bar in snapshot.bars
            if bar.published_at is not None and bar.published_at <= min(now, deadline)
        } if known else {}
        complete = len(amounts) == len(self.store.spec.codes)
        if not complete and now < deadline:
            return "waiting"
        if not known:
            settlement = "coverage_unknown"
        elif complete:
            settlement = "complete"
        else:
            settlement = "cutoff_partial" if amounts else "cutoff_empty"

        evaluation = evaluate_minute(MinuteInput(day, minute, amounts, state.recent, source_state), self._baseline)
        events, candidates = advance_events(state.events, evaluation)
        message, reason = select_message(
            candidates, state.sent, pending_signatures=self.store.pending_signatures(minute, now),
        )
        missing = [code for code in self.store.spec.codes if code not in amounts] if known else None
        record = {
            "minute": minute, "deadline_at": deadline.isoformat(), "decided_at": now.isoformat(),
            "baseline_id": self._baseline_id, "source_state": source_state, "settlement": settlement,
            "expected_codes": self.store.spec.codes, "used_codes": evaluation.used_codes,
            "amounts": {code: str(amount) for code, amount in amounts.items()},
            "missing_codes": missing,
            "missing_details": {code: _missing_detail(code, snapshot.attempts, deadline) for code in missing}
            if missing is not None else None,
            "late": _late_arrivals(snapshot, deadline, set(missing)) if missing else {},
            "single": {code: {window: _metric_evidence(metric) for window, metric in windows.items()}
                       for code, windows in evaluation.single.items()},
            "groups": {name: {**_metric_evidence(metric),
                              "synchronization": evaluation.synchronization[name].status,
                              "pairs": evaluation.synchronization[name].pairs}
                       for name, metric in evaluation.groups.items()},
            "total": _metric_evidence(evaluation.total), "total_reason": candidates.total_reason,
            "single_reasons": candidates.single_reasons,
            "group_events": candidates.group_events, "total_event": candidates.total_event,
            "candidates": [{"kind": item.kind, "event_id": item.event_id, "groups": item.groups,
                            "codes": item.codes, "windows": [(signal.code, signal.window) for signal in item.signals]}
                           for item in candidates.items],
            "decision": reason, "selected": pack_message(message) if message else None,
        }
        delivery = None
        may_enqueue = self._first_delivery_end is not None and end >= self._first_delivery_end
        simulated = message if self._simulate_delivery else None
        if message is not None and (simulated is not None or (may_enqueue and now < send_before)):
            delivery = {
                "target": self.store.target, "send_before": send_before.isoformat(),
                "status": "simulated_accepted" if simulated is not None else "pending",
                "message": record["selected"], "attempts": [],
                "card": render_card(message, evaluation, previous_totals=state.events.recent_total, replay=self._replay),
            }
            if simulated is not None:
                delivery["attempts"].append({"status": "simulated_accepted", "recorded_at": now.isoformat()})
        record["notification"] = delivery["status"] if delivery is not None else (
            "expired" if message is not None and may_enqueue else "record_only"
        )
        recent = {slot: values for slot, values in state.recent.items() if slot == minute - 1}
        recent[minute] = amounts
        committed = self.store.commit_minute(
            state, token, self._clock(), self._baseline_id, minute, events, recent, record, delivery,
            simulated=simulated,
        )
        return "committed" if committed else "conflict"

    def reconcile_late(self, minute: int, *, final_check: bool = False) -> bool:
        record = self.store.read_minute(minute)
        if not record or record["missing_codes"] == []:
            return False
        day = self.store.day
        snapshot = self._read_window(day, "1min", _end_time(day, minute))
        deadline = datetime.fromisoformat(record["deadline_at"])
        missing = (set(self.store.spec.codes) if record["missing_codes"] is None else set(record["missing_codes"]))
        return self.store.record_late(
            minute, _late_arrivals(snapshot, deadline, missing), checked_at=self._clock() if final_check else None,
        )
