"""Exact JSON representation of the ETF monitor's resumable calculation state."""

from datetime import date
from fractions import Fraction
import json

from .baseline import Baseline, MonitorSpec
from .decisions import ActiveLink, Candidate, EtfRun, Event, EventState, Message, Peak, Peaks, SentHistory, Signal
from .rules import Metric


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _pack_metric(metric: Metric) -> list:
    return [metric.status, metric.reason, *(
        str(value) if value is not None else None
        for value in (metric.amount, metric.baseline, metric.limit)
    )]


def _unpack_metric(value: list) -> Metric:
    status, reason, *amounts = value
    return Metric(status, reason, *(Fraction(amount) if amount is not None else None for amount in amounts))


def _pack_peaks(peaks: Peaks) -> list:
    return [
        [peak.minute, _pack_metric(peak.metric)] if peak else None
        for peak in (peaks.multiple, peaks.excess)
    ]


def _unpack_peaks(value: list) -> Peaks:
    return Peaks(*(Peak(peak[0], _unpack_metric(peak[1])) if peak else None for peak in value))


def pack_baseline(baseline: Baseline) -> str:
    return dumps({
        "dates": [day.isoformat() for day in baseline.dates],
        "medians": [[*key, str(value)] for key, value in sorted(baseline.medians.items())],
        "minute_p90": [[*key, str(value)] for key, value in sorted(baseline.minute_p90.items())],
        "excess_limits": [[*key, str(value)] for key, value in sorted(baseline.excess_limits.items())],
    })


def unpack_baseline(raw: str, spec: MonitorSpec) -> Baseline:
    value = json.loads(raw)
    return Baseline(
        tuple(map(date.fromisoformat, value["dates"])), spec,
        {(name, window, minute): Fraction(amount) for name, window, minute, amount in value["medians"]},
        {(code, minute): Fraction(amount) for code, minute, amount in value["minute_p90"]},
        {(name, window): Fraction(amount) for name, window, amount in value["excess_limits"]},
    )


def pack_events(state: EventState) -> str:
    return dumps({
        "groups": {group: [link.event_id, link.last_hit] for group, link in state.groups.items()},
        "total": [state.total.event_id, state.total.last_hit] if state.total else None,
        "events": {
            key: [event.order, sorted(event.seen_sync), event.first_total, event.last_total_notice,
                  _pack_peaks(event.peaks)]
            for key, event in state.events.items()
        },
        "runs": [
            [event_id, group, {
                code: [run.above, {window: _pack_peaks(peaks) for window, peaks in run.peaks.items()}]
                for code, run in runs.items()
            }]
            for (event_id, group), runs in sorted(state.runs.items())
        ],
        "recent_total": [[minute, _pack_metric(metric)] for minute, metric in state.recent_total],
    })


def unpack_events(raw: str, day: date, spec: MonitorSpec) -> EventState:
    value = json.loads(raw)
    return EventState(
        day, spec,
        {group: ActiveLink(*link) for group, link in value["groups"].items()},
        ActiveLink(*value["total"]) if value["total"] else None,
        {
            key: Event(tuple(order), frozenset(sync), first, last, _unpack_peaks(peaks))
            for key, (order, sync, first, last, peaks) in value["events"].items()
        },
        {
            (event_id, group): {
                code: EtfRun(above, {int(window): _unpack_peaks(peak) for window, peak in peaks.items()})
                for code, (above, peaks) in runs.items()
            }
            for event_id, group, runs in value["runs"]
        },
        tuple((minute, _unpack_metric(metric)) for minute, metric in value["recent_total"]),
    )


def unpack_signature(value):
    level, groups = value
    return level, tuple((group, tuple(codes), sync) for group, codes, sync in groups)


def pack_sent(history: SentHistory) -> str:
    return dumps({
        "signatures": list(history.signatures.items()),
        "singles": [[code, window, minute, _pack_metric(metric)]
                    for (code, window), (minute, metric) in history.singles.items()],
    })


def unpack_sent(raw: str) -> SentHistory:
    value = json.loads(raw)
    return SentHistory(
        {unpack_signature(signature): minute for signature, minute in value["signatures"]},
        {(code, window): (minute, _unpack_metric(metric)) for code, window, minute, metric in value["singles"]},
    )


def pack_message(message: Message) -> dict:
    return {
        "minute": message.minute,
        "signature": message.signature,
        "contributors": message.contributors,
        "candidates": [
            [item.kind, item.event_id, item.groups, item.codes,
             [[signal.code, signal.window, _pack_metric(signal.metric)] for signal in item.signals]]
            for item in message.candidates
        ],
    }


def unpack_message(value: dict) -> Message:
    return Message(
        value["minute"], unpack_signature(value["signature"]),
        tuple(
            Candidate(kind, event_id, tuple(groups), tuple(codes),
                      tuple(Signal(code, window, _unpack_metric(metric)) for code, window, metric in signals))
            for kind, event_id, groups, codes, signals in value["candidates"]
        ),
        value["contributors"],
    )
