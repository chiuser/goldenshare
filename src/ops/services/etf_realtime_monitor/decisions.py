"""Advance ETF events and choose one notification from the frozen minute."""

from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from statistics import median

from .baseline import MonitorSpec
from .rules import Metric, MinuteEvaluation

ORDINARY = "普通单只异动"
SINGLE_FIRST = "单只首报"
INDEX_FIRST = "同指数首报"
INDEX_UPGRADE = "首次同指数升级"
TOTAL_FIRST = "总量首报"
TOTAL_UPGRADE = "首次总量升级"
TOTAL_REPEAT = "总量显著再放量"
_TOTAL_KINDS = {TOTAL_FIRST, TOTAL_UPGRADE, TOTAL_REPEAT}
_SINGLE_KINDS = {SINGLE_FIRST, ORDINARY}


@dataclass(frozen=True)
class Peak:
    minute: int
    metric: Metric


@dataclass(frozen=True)
class Peaks:
    multiple: Peak | None = None
    excess: Peak | None = None

    def include(self, minute: int, metric: Metric) -> "Peaks":
        ratio, excess = self.multiple, self.excess
        if metric.multiple is not None and (ratio is None or metric.multiple > ratio.metric.multiple):
            ratio = Peak(minute, metric)
        if metric.excess is not None and (excess is None or metric.excess > excess.metric.excess):
            excess = Peak(minute, metric)
        return Peaks(ratio, excess)


@dataclass(frozen=True)
class EtfRun:
    above: bool
    peaks: dict[int, Peaks] = field(default_factory=dict)


@dataclass(frozen=True)
class Event:
    order: tuple[int, int]
    seen_sync: frozenset[str] = frozenset()
    first_total: int | None = None
    last_total_notice: int | None = None
    peaks: Peaks = Peaks()


@dataclass(frozen=True)
class ActiveLink:
    event_id: str
    last_hit: int


@dataclass(frozen=True)
class EventState:
    day: date
    spec: MonitorSpec
    groups: dict[str, ActiveLink] = field(default_factory=dict)
    total: ActiveLink | None = None
    events: dict[str, Event] = field(default_factory=dict)
    runs: dict[tuple[str, str], dict[str, EtfRun]] = field(default_factory=dict)
    recent_total: tuple[tuple[int, Metric], ...] = ()


@dataclass(frozen=True)
class Signal:
    code: str
    window: int
    metric: Metric


@dataclass(frozen=True)
class Candidate:
    kind: str
    event_id: str
    groups: tuple[str, ...]
    codes: tuple[str, ...]
    signals: tuple[Signal, ...]


@dataclass(frozen=True)
class Candidates:
    evaluation: MinuteEvaluation
    spec: MonitorSpec
    items: tuple[Candidate, ...]
    group_events: dict[str, str]
    total_event: str | None
    single_reasons: dict[str, str]
    total_reason: str


def _active(link: ActiveLink | None, minute: int) -> str | None:
    if link is not None and minute - link.last_hit <= 4:
        return link.event_id
    return None


def _signals(evaluation: MinuteEvaluation, codes: tuple[str, ...]) -> tuple[Signal, ...]:
    return tuple(Signal(code, window, metric) for code in codes
                 for window, metric in evaluation.single[code].items() if metric.status == "hit")


def _repeat_reason(
    current: Metric, minute: int, event: Event, recent: tuple[tuple[int, Metric], ...],
) -> str:
    if tuple(slot for slot, _ in recent) != tuple(range(minute - 3, minute)):
        return "repeat_comparison_unavailable"
    ratios = [metric.multiple for _, metric in recent]
    excesses = [metric.excess for _, metric in recent]
    if None in ratios or None in excesses:
        return "repeat_comparison_unavailable"
    if minute - event.last_total_notice < 3:
        return "repeat_interval_below_three"
    if (current.multiple >= Fraction("1.50") * median(ratios)
            and current.excess >= Fraction("1.35") * median(excesses)):
        return "significant_repeat"
    return "repeat_below_thresholds"


def _merge_runs(
    target: dict[str, EtfRun], incoming: dict[str, EtfRun],
) -> dict[str, EtfRun]:
    joined = target | incoming
    for code in target.keys() & incoming.keys():
        peaks = target[code].peaks.copy()
        for window, recent in incoming[code].peaks.items():
            combined = peaks.get(window, Peaks())
            if recent.multiple is not None:
                combined = combined.include(recent.multiple.minute, recent.multiple.metric)
            if recent.excess is not None:
                combined = combined.include(recent.excess.minute, recent.excess.metric)
            peaks[window] = combined
        joined[code] = replace(incoming[code], peaks=peaks)
    return joined


def advance_events(previous: EventState, evaluation: MinuteEvaluation) -> tuple[EventState, Candidates]:
    minute = evaluation.input.minute
    spec = previous.spec
    order = {group: index for index, (group, _) in enumerate(spec.groups)}
    active_groups = {group: _active(previous.groups.get(group), minute) for group in order}
    active_total = _active(previous.total, minute)
    hits = {group: tuple(code for code in codes if evaluation.single_status(code) == "hit")
            for group, codes in spec.groups}
    links = {}
    opened_groups = set()
    total_link = previous.total
    events, runs = previous.events.copy(), previous.runs.copy()
    candidates = []
    reasons = {}

    def new_event(group: str) -> str:
        session = "AM" if minute < 12 * 60 else "PM"
        event_id = f"{previous.day}/{session}/{minute // 60:02}:{minute % 60:02}/{group}"
        events[event_id] = Event((minute, order.get(group, -1)))
        return event_id

    def add(kind: str, event_id: str, groups: tuple[str, ...], codes: tuple[str, ...]) -> None:
        candidates.append(Candidate(kind, event_id, groups, codes, _signals(evaluation, codes)))

    total_reason = evaluation.total.reason
    if evaluation.total.status == "hit":
        participants = tuple(group for group in order if evaluation.groups[group].status == "hit")
        available = {active_groups[group] for group in participants} - {None}
        total_event = active_total
        is_new = total_event is None and not available
        if is_new:
            total_event = new_event(spec.total_name)
            opened_groups.update(participants)
        elif total_event is None:
            total_event = min(available, key=lambda event_id: events[event_id].order)
        event = events[total_event]
        codes = tuple(code for group in participants for code in hits[group])
        if event.first_total is None:
            add(TOTAL_FIRST if is_new else TOTAL_UPGRADE, total_event, participants, codes)
            event = replace(event, first_total=minute, last_total_notice=minute)
            total_reason = "first_total"
        else:
            total_reason = _repeat_reason(evaluation.total, minute, event, previous.recent_total)
            if total_reason == "significant_repeat":
                add(TOTAL_REPEAT, total_event, participants, codes)
                event = replace(event, last_total_notice=minute)
        events[total_event] = event
        for group in participants:
            former = active_groups[group]
            if former is not None and former != total_event:
                key = (total_event, group)
                runs[key] = _merge_runs(runs.get(key, {}), runs.get((former, group), {}))
            links[group] = total_event
        total_link = ActiveLink(total_event, minute)
        active_total = total_event

    if active_total is not None:
        event = events[active_total]
        events[active_total] = replace(event, peaks=event.peaks.include(minute, evaluation.total))

    for group, codes in hits.items():
        if codes and group not in links:
            event_id = active_groups[group]
            if event_id is None:
                event_id = new_event(group)
                opened_groups.add(group)
            links[group] = event_id

    for group, members in spec.groups:
        sync = evaluation.synchronization[group]
        if sync.status != "hit":
            continue
        event_id = links[group]
        event = events[event_id]
        if group not in event.seen_sync and event.first_total is None:
            paired = {code for pair in sync.pairs for code in pair}
            kind = INDEX_FIRST if group in opened_groups else INDEX_UPGRADE
            add(kind, event_id, (group,), tuple(code for code in members if code in paired))
        events[event_id] = replace(event, seen_sync=event.seen_sync | {group})

    for group, members in spec.groups:
        event_id = links.get(group, active_groups[group])
        if event_id is None:
            continue
        key = (event_id, group)
        group_runs = runs.get(key, {}).copy()
        eligible = []
        for code in members:
            status = evaluation.single_status(code)
            prior = group_runs.get(code)
            if status == "unknown":
                reasons[code] = "unknown"
            elif status == "miss":
                if prior is not None and prior.above:
                    group_runs[code] = replace(prior, above=False)
            else:
                if prior is None:
                    eligible.append(code)
                    reasons[code] = "new_event" if group in opened_groups else "first_in_event"
                else:
                    reasons[code] = "continuing" if prior.above else "returned_detail_only"
                peaks = prior.peaks.copy() if prior else {}
                for window, metric in evaluation.single[code].items():
                    if metric.status == "hit":
                        peaks[window] = peaks.get(window, Peaks()).include(minute, metric)
                group_runs[code] = EtfRun(True, peaks)
        runs[key] = group_runs
        if eligible:
            add(SINGLE_FIRST if group in opened_groups else ORDINARY, event_id, (group,), tuple(eligible))

    group_links = previous.groups | {group: ActiveLink(event_id, minute) for group, event_id in links.items()}
    recent = (*previous.recent_total[-2:], (minute, evaluation.total))
    next_state = EventState(previous.day, spec, group_links, total_link, events, runs, recent)
    active = {group: group_links[group].event_id for group in order
              if _active(group_links.get(group), minute) is not None}
    return next_state, Candidates(evaluation, spec, tuple(candidates), active, active_total, reasons, total_reason)


Signature = tuple[str, tuple[tuple[str, tuple[str, ...], bool], ...]]


@dataclass(frozen=True)
class Message:
    minute: int
    signature: Signature
    candidates: tuple[Candidate, ...]
    contributors: dict[str, str]

    @property
    def level(self) -> str:
        return self.signature[0]


@dataclass(frozen=True)
class SentHistory:
    """An index belonging to a single trading date and one audience."""

    signatures: dict[Signature, int] = field(default_factory=dict)
    singles: dict[tuple[str, int], tuple[int, Metric]] = field(default_factory=dict)

    def confirmed(self, message: Message) -> "SentHistory":
        last = self.signatures.get(message.signature, -1)
        singles = self.singles | {
            (signal.code, signal.window): (message.minute, signal.metric)
            for candidate in message.candidates if candidate.kind in _SINGLE_KINDS
            for signal in candidate.signals
            if message.minute > self.singles.get((signal.code, signal.window), (-1, None))[0]
        }
        return SentHistory(self.signatures | {message.signature: max(last, message.minute)}, singles)


def _weaker(signal: Signal, minute: int, history: SentHistory) -> bool:
    previous = history.singles.get((signal.code, signal.window))
    if previous is None:
        return False
    prev_minute, prior = previous
    return (0 < minute - prev_minute < 30 and signal.metric.multiple < prior.multiple
            and signal.metric.excess < prior.excess)


def select_message(
    candidates: Candidates, sent_history: SentHistory, *,
    pending_signatures: frozenset[Signature] = frozenset(),
) -> tuple[Message | None, str]:
    items = candidates.items
    if not items:
        return None, "no_candidate"
    minute = candidates.evaluation.input.minute
    ordinary = all(item.kind == ORDINARY for item in items)
    if ordinary and all(_weaker(signal, minute, sent_history) for item in items for signal in item.signals):
        return None, "weaker_repeat"

    groups = {group: set() for item in items for group in item.groups}
    codes = {code for item in items for code in item.codes}
    for group, members in candidates.spec.groups:
        included = codes.intersection(members)
        if included:
            groups.setdefault(group, set()).update(included)
    total = next((item for item in items if item.kind in _TOTAL_KINDS), None)
    if total:
        level = "总量异动"
    elif any(item.kind in (INDEX_FIRST, INDEX_UPGRADE) for item in items) or any(
        len(codes) >= 2 for codes in groups.values()
    ):
        level = "指数异动"
    else:
        level = "单只异动"
    signature = (level, tuple(
        (group, tuple(sorted(groups[group])), candidates.evaluation.synchronization[group].status == "hit")
        for group, _ in candidates.spec.groups if group in groups
    ))
    last = sent_history.signatures.get(signature)
    if ordinary and last is not None and 1 <= minute - last <= 3:
        return None, "same_signature"
    if ordinary and signature in pending_signatures:
        return None, "pending_signature"
    contributors = {}
    if total:
        for group, members in candidates.spec.groups:
            if group in total.groups and not groups[group]:
                excess = {code: candidates.evaluation.single[code][1].excess for code in members}
                comparable = [code for code in members if excess[code] is not None]
                if comparable:
                    contributors[group] = max(comparable, key=excess.__getitem__)
    return Message(minute, signature, items, contributors), "selected"
