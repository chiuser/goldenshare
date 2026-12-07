"""Drive the pure monitor in minute order and record playback evidence."""

from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json

from src.foundation.realtime.etf_minute_history import DayAmounts

from .baseline import MINUTES, RULES_VERSION, Baseline
from .decisions import EventState, Peak, SentHistory, advance_events, select_message
from .rules import Metric, MinuteInput, evaluate_minute


def minute_text(minute: int) -> str:
    return f"{minute // 60:02}:{minute % 60:02}"


def _decimal_text(value: Fraction | None) -> str | None:
    if value is None:
        return None
    # Amounts are decimal inputs, sums, medians or decimal quantiles. A denominator
    # with only factors 2 and 5 needs at most its bit length in decimal places.
    with localcontext() as context:
        context.prec = len(str(abs(value.numerator))) + value.denominator.bit_length()
        return format(Decimal(value.numerator) / value.denominator, "f")


def _metric_evidence(metric: Metric) -> dict:
    amount, reference = _decimal_text(metric.amount), _decimal_text(metric.baseline)
    return {
        "status": metric.status,
        "reason": metric.reason,
        "amount_yuan": amount,
        "baseline_yuan": reference,
        "excess_yuan": _decimal_text(metric.excess),
        "limit_yuan": _decimal_text(metric.limit),
        "multiple": [amount, reference] if metric.multiple is not None else None,
    }


def _peak_evidence(peak: Peak | None) -> dict | None:
    if peak is not None:
        return {"minute": minute_text(peak.minute), **_metric_evidence(peak.metric)}
    return None


def summarize(minutes: list[dict]) -> dict:
    sent = [row["minute_of_day"] for row in minutes if row["message"] is not None]
    best_count, best_start = 0, None
    right = 0
    for left, start in enumerate(sent):
        while right < len(sent) and sent[right] < start + 30:
            right += 1
        if right - left > best_count:
            best_count, best_start = right - left, start
    return {
        "notification_count": len(sent),
        "peak_30m": best_count,
        "peak_30m_window": [minute_text(best_start), minute_text(best_start + 29)] if best_start is not None else None,
    }


def replay_day(day: date, bars: DayAmounts, baseline: Baseline) -> dict:
    spec = baseline.spec
    state = EventState(day, spec)
    sent = SentHistory()
    minutes = []
    recent = {}
    for minute in MINUTES:
        current = bars[minute]
        evaluation = evaluate_minute(MinuteInput(day, minute, current, recent), baseline)
        state, candidates = advance_events(state, evaluation)
        message, result = select_message(candidates, sent)
        replay_message = None
        for_message = [
            {"kind": item.kind, "event_id": item.event_id, "groups": item.groups, "codes": item.codes,
             "windows": [(signal.code, signal.window) for signal in item.signals]}
            for item in candidates.items
        ]
        if message is not None:
            sent = sent.confirmed(message)
            result = "sent_in_replay"
            replay_message = {
                "level": message.level,
                "kinds": sorted({item.kind for item in message.candidates}),
                "groups": [
                    {"name": group, "codes": codes, "synchronized": sync}
                    for group, codes, sync in message.signature[1]
                ],
                "main_contributors": message.contributors,
                "simulated_sent_at": minute_text(minute),
            }
        minutes.append({
            "minute": minute_text(minute),
            "minute_of_day": minute,
            "source_state": evaluation.input.source_state,
            "used_codes": evaluation.used_codes,
            "missing": evaluation.missing_details,
            "single": {
                code: {"status": evaluation.single_status(code),
                       "windows": {window: _metric_evidence(metric) for window, metric in windows.items()}}
                for code, windows in evaluation.single.items()
            },
            "groups": {
                name: {**_metric_evidence(metric), "synchronization": evaluation.synchronization[name].status,
                       "pairs": evaluation.synchronization[name].pairs}
                for name, metric in evaluation.groups.items()
            },
            "total": {**_metric_evidence(evaluation.total), "decision": candidates.total_reason},
            "group_events": candidates.group_events,
            "total_event": candidates.total_event,
            "single_decisions": candidates.single_reasons,
            "candidates": for_message,
            "message": replay_message,
            "result": result,
        })
        recent = {slot: bars[slot] for slot in (minute - 1, minute) if slot in bars}

    watchlist = {"codes": spec.codes, "groups": spec.groups}
    version = sha256(json.dumps(watchlist, ensure_ascii=False).encode()).hexdigest()
    return {
        "trade_date": day.isoformat(),
        "baseline_dates": [day.isoformat() for day in baseline.dates],
        "rules_version": RULES_VERSION,
        "watchlist_version": version,
        "watchlist": watchlist,
        "minutes": minutes,
        "events": {
            key: {
                "first_total": minute_text(event.first_total) if event.first_total is not None else None,
                "last_total_notice": minute_text(event.last_total_notice) if event.last_total_notice is not None else None,
                "total_peak_multiple": _peak_evidence(event.peaks.multiple),
                "total_peak_excess": _peak_evidence(event.peaks.excess),
                "single_peaks": {
                    code: {window: {"multiple": _peak_evidence(peak.multiple), "excess": _peak_evidence(peak.excess)}
                           for window, peak in run.peaks.items()}
                    for (event_id, _), runs in state.runs.items() if event_id == key
                    for code, run in runs.items()
                },
            }
            for key, event in state.events.items()
        },
        "summary": summarize(minutes),
    }
