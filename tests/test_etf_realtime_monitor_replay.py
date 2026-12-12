from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
import json
from time import monotonic

import duckdb
import pytest

from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader
from src.foundation.realtime.etf_minute_history import prior_trade_dates, read_etf_minute_amounts
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline, quantile
from src.ops.services.etf_realtime_monitor.decisions import (
    INDEX_UPGRADE,
    ORDINARY,
    SINGLE_FIRST,
    TOTAL_REPEAT,
    TOTAL_UPGRADE,
    Candidate,
    EventState,
    SentHistory,
    Signal,
    advance_events,
    select_message,
)
from src.ops.services.etf_realtime_monitor.replay import replay_day, summarize
from src.ops.services.etf_realtime_monitor.rules import Metric, MinuteInput, evaluate_minute
from src.scripts.etf_minute_monitor_replay import _publish_day
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, configure_realtime_watchlist

_DAY = date(2026, 11, 25)
_A, _B, _C = "510300.SH", "510310.SH", "510330.SH"
_GROUP = "沪深300"


@pytest.fixture(scope="module")
def baseline():
    # All single amounts are 100 before the target day, so the exact reference
    # is 100, rolling reference 300, and every historical excess is zero.
    spec = MonitorSpec.load(_DAY)
    history_day = {m: dict.fromkeys(spec.codes, Decimal(100)) for m in MINUTES}
    history = {_DAY - timedelta(days=i): history_day for i in range(1, 21)}
    with pytest.raises(ValueError, match="20"):
        build_baseline({day: amounts for day, amounts in history.items()
                        if day != _DAY - timedelta(days=1)}, spec)
    return build_baseline(history, spec)


def _evaluate(baseline, minute=600, amounts=None, recent=None, remove=()):
    values = dict.fromkeys(baseline.spec.codes, Decimal(100))
    values.update({code: Decimal(value) for code, value in (amounts or {}).items()})
    for code in remove:
        del values[code]
    return evaluate_minute(MinuteInput(_DAY, minute, values, recent or {}), baseline)


def test_exact_baseline_and_thresholds(baseline):
    assert quantile([Fraction(0), Fraction(10)], Fraction("0.95")) == Fraction("9.5")
    assert baseline.medians[_A, 1, 600] == 100
    assert baseline.medians[_GROUP, 1, 600] == 400
    assert baseline.medians[_A, 3, 600] == 300
    assert baseline.minute_p90[_A, 600] == 100
    assert baseline.excess_limits[_A, 1] == 0
    assert _evaluate(baseline, amounts={_A: "400", _B: "800"}).synchronization[_GROUP].pairs == ((_A, _B),)
    strict = _evaluate(baseline, amounts={_A: "400", _B: "800.00000000000000001"})
    assert strict.synchronization[_GROUP].status == "miss"
    assert _evaluate(baseline, amounts={_A: "399.99999999999999999"}).single[_A][1].status == "miss"
    threshold = replace(baseline, excess_limits=baseline.excess_limits | {(_A, 1): Fraction("300.25")})
    assert _evaluate(threshold, amounts={_A: "400.25"}).single[_A][1].status == "hit"
    assert _evaluate(threshold, amounts={_A: "400.249"}).single[_A][1].status == "miss"


def test_group_baseline_medians_the_daily_member_sum():
    spec = MonitorSpec.load(_DAY)
    ordinary = {m: dict.fromkeys(spec.codes, Decimal(100)) for m in MINUTES}
    history = {}
    for index in range(20):
        day = _DAY - timedelta(days=index + 1)
        amounts = ordinary[600] | {
            _A: Decimal(100 if index < 8 else 0),
            _B: Decimal(100 if 8 <= index < 16 else 0),
        }
        history[day] = ordinary | {600: amounts}
    baseline = build_baseline(history, spec)
    assert baseline.medians[_A, 1, 600] == baseline.medians[_B, 1, 600] == 0
    # 16 out of 20 daily sums are 300, while the four all-low days total 200.
    assert baseline.medians[_GROUP, 1, 600] == 300


def test_expanded_watchlist_rebuilds_single_group_and_total_calculations(tmp_path, monkeypatch):
    configure_realtime_watchlist(monkeypatch, tmp_path, start=_DAY)
    spec = MonitorSpec.load(_DAY)
    assert spec.codes == EXPANDED_WATCHLIST and len(spec.groups) == 7
    history_day = {minute: dict.fromkeys(EXPANDED_WATCHLIST, Decimal(100)) for minute in MINUTES}
    history = {_DAY - timedelta(days=days): history_day for days in range(1, 21)}
    baseline = build_baseline(history, spec)
    assert baseline.medians["科创50", 1, 600] == 200
    assert baseline.medians["上证180", 1, 600] == 100
    assert baseline.medians["16 只总量", 1, 600] == 1600

    only_180 = _evaluate(baseline, amounts={"510180.SH": "4200"})
    assert only_180.single_status("510180.SH") == "hit"
    assert only_180.synchronization["上证180"].status == "miss"
    assert only_180.total.reason == "fewer_than_two_groups"
    total = _evaluate(baseline, amounts={"510180.SH": "4200", "510050.SH": "220"})
    assert total.total.status == "hit" and total.total.amount == 5820
    _, events = advance_events(EventState(_DAY, spec), total)
    assert events.total_event.endswith("/16 只总量")

    pair = _evaluate(baseline, amounts={"588000.SH": "400", "588080.SH": "550"}, remove=("510180.SH",))
    assert pair.single_status("588080.SH") == "hit"
    assert pair.synchronization["科创50"].pairs == (("588000.SH", "588080.SH"),)
    assert pair.total.status == "unknown" and pair.total.amount is None
    assert pair.missing_details == {"510180.SH": "missing_bar"}


def test_missing_zero_and_rolling_p90(baseline):
    partial = _evaluate(baseline, amounts={_A: "400", _B: "800"}, remove=(_C,))
    assert partial.total.status == "unknown"
    assert partial.groups[_GROUP].status == "unknown"
    assert partial.synchronization[_GROUP].pairs == ((_A, _B),)
    no_pair = _evaluate(baseline, amounts={_A: "400", _B: "801"}, remove=(_C,))
    assert no_pair.synchronization[_GROUP].status == "unknown"
    no_possible_pair = _evaluate(baseline, remove=(_C,))
    assert no_possible_pair.synchronization[_GROUP].status == "miss"
    zero = _evaluate(baseline, minute=571, amounts={_A: "0"})
    assert zero.single[_A][1].amount == 0 and zero.single_status(_A) == "miss"
    assert 3 not in _evaluate(baseline, minute=781, recent={690: {_A: Decimal(1000)}}).single[_A]
    rolling = _evaluate(baseline, amounts={_A: "200"}, recent={598: {_A: Decimal(300)}, 599: {_A: Decimal(100)}})
    assert rolling.single[_A][3].multiple == 2 and rolling.single[_A][3].status == "hit"
    p90_equal = _evaluate(baseline, amounts={_A: "100"}, recent={598: {_A: Decimal(400)}, 599: {_A: Decimal(100)}})
    assert p90_equal.single[_A][3].multiple == 2 and p90_equal.single[_A][3].status == "miss"
    assert _evaluate(baseline, recent={598: {_A: Decimal(300)}}).single[_A][3].status == "unknown"
    zero_base = replace(baseline, medians=baseline.medians | {(_A, 1, 600): Fraction(0)})
    assert _evaluate(zero_base, amounts={_A: "400"}).single[_A][1].reason == "zero_baseline"


def _frozen(baseline, minute, *, singles=(), groups=(), basket=None, missing=()):
    sample = _evaluate(baseline, minute, remove=missing)
    single = {
        code: {1: Metric("hit", "fixture", Fraction(400), Fraction(100), Fraction(0))}
        if code in singles else {1: sample.single[code][1]}
        for code in baseline.spec.codes
    }
    group_amounts = {name: replace(value, status="hit") if name in groups else value
                     for name, value in sample.groups.items()}
    total = sample.total if basket is None else Metric(
        "hit", "fixture", Fraction(basket), Fraction(100), Fraction(0),
    )
    return replace(sample, single=single, groups=group_amounts, total=total)


def test_total_participation_extends_group_and_carries_prior_single_state(baseline):
    state, first = advance_events(EventState(_DAY, baseline.spec), _frozen(baseline, 600, singles=(_A,)))
    event_id = first.group_events[_GROUP]
    advanced, total = advance_events(state, _frozen(baseline, 603, groups=(_GROUP, "上证50"), basket=400))
    assert total.total_event == event_id and total.items[0].kind == TOTAL_UPGRADE
    assert state.groups[_GROUP].last_hit == 600 and advanced.groups[_GROUP].last_hit == 603
    _, continued = advance_events(advanced, _frozen(baseline, 607, singles=(_A, _B)))
    assert continued.group_events[_GROUP] == event_id
    assert continued.single_reasons[_A] == "returned_detail_only"
    assert [(item.kind, item.codes) for item in continued.items] == [(ORDINARY, (_B,))]
    _, expired = advance_events(advanced, _frozen(baseline, 608, singles=(_A,)))
    assert expired.group_events[_GROUP] != event_id and expired.items[0].kind == SINGLE_FIRST
    _, afternoon = advance_events(advanced, _frozen(baseline, 781, singles=(_A,)))
    assert afternoon.items[0].kind == SINGLE_FIRST and "/PM/" in afternoon.group_events[_GROUP]


def test_unknown_does_not_reset_continuing_and_return_can_support_upgrade(baseline):
    state, _ = advance_events(EventState(_DAY, baseline.spec), _frozen(baseline, 600, singles=(_A,)))
    unknown, _ = advance_events(state, _frozen(baseline, 601, missing=(_A,)))
    _, continuation = advance_events(unknown, _frozen(baseline, 602, singles=(_A,)))
    assert continuation.single_reasons[_A] == "continuing" and not continuation.items
    missed, _ = advance_events(unknown, _frozen(baseline, 602))
    # Two actual one-minute hits form a pair even though only B is an eligible single.
    _, upgrade = advance_events(missed, _evaluate(baseline, 603, amounts={_A: "400", _B: "800"}))
    assert upgrade.single_reasons[_A] == "returned_detail_only"
    assert [(item.kind, item.codes) for item in upgrade.items] == [
        (INDEX_UPGRADE, (_A, _B)), (ORDINARY, (_B,)),
    ]


def test_total_repeat_bypasses_same_signature_at_three_minutes(baseline):
    state = EventState(_DAY, baseline.spec)
    history = SentHistory()
    result = {}
    for minute, amount in ((600, 400), (601, 400), (602, 400), (603, 600)):
        state, candidates = advance_events(state, _frozen(baseline, minute, groups=(_GROUP, "上证50"), basket=amount))
        message, _ = select_message(candidates, history)
        if message:
            history = history.confirmed(message)
            result[minute] = message
    assert list(result) == [600, 603]
    assert result[603].candidates[0].kind == TOTAL_REPEAT
    assert result[600].signature == result[603].signature


def test_dedup_uses_actual_confirmation_exact_amounts_and_window(baseline):
    _, empty = advance_events(EventState(_DAY, baseline.spec), _frozen(baseline, 600))

    def candidate(minute, code, amount, *, window=1, kind=ORDINARY):
        metric = Metric("hit", "fixture", Fraction(amount), Fraction(100), Fraction(0))
        evaluation = replace(empty.evaluation, input=replace(empty.evaluation.input, minute=minute))
        item = Candidate(kind, "event", (_GROUP,), (code,), (Signal(code, window, metric),))
        return replace(empty, evaluation=evaluation, items=(item,))

    first, _ = select_message(candidate(600, _A, 700, kind=SINGLE_FIRST), SentHistory())
    other, _ = select_message(candidate(601, _B, 700, kind=SINGLE_FIRST), SentHistory())
    history = SentHistory().confirmed(first).confirmed(other)
    assert select_message(candidate(603, _A, 700), history) == (None, "same_signature")
    assert select_message(candidate(604, _A, 699), history) == (None, "weaker_repeat")
    assert select_message(candidate(604, _A, 700), history)[0] is not None
    assert select_message(candidate(604, _A, 650, window=3), history)[0] is not None
    assert select_message(candidate(630, _A, 650), history)[0] is not None
    assert select_message(candidate(603, _A, 650, kind=SINGLE_FIRST), history)[0] is not None
    pending = frozenset({first.signature})
    assert select_message(candidate(603, _A, 700), SentHistory(),
                          pending_signatures=pending) == (None, "pending_signature")
    assert select_message(candidate(603, _A, 700, kind=SINGLE_FIRST), SentHistory(),
                          pending_signatures=pending)[0] is not None


def test_same_minute_two_indexes_merge_and_total_has_priority(baseline):
    _, groups = advance_events(EventState(_DAY, baseline.spec), _evaluate(
        baseline, amounts={_A: "400", _B: "400", "510500.SH": "400", "512500.SH": "400"},
    ))
    message, _ = select_message(groups, SentHistory())
    assert message.level == "指数异动"
    assert message.signature[1] == (
        (_GROUP, (_A, _B), True), ("中证500", ("510500.SH", "512500.SH"), True),
    )
    _, total = advance_events(EventState(_DAY, baseline.spec), _evaluate(
        baseline, amounts=dict.fromkeys(baseline.spec.codes, "500"),
    ))
    message, _ = select_message(total, SentHistory())
    assert message.level == "总量异动" and len(message.signature[1]) == 6


def test_local_dg_reader_bounds_dates_codes_and_rejects_duplicate(tmp_path):
    # The DG producer projects VARCHAR code/frequency, naive TIMESTAMP and DOUBLE.
    root = tmp_path.resolve()
    day = date(2026, 11, 13)
    dates = tuple(date(2026, 10, 16) + timedelta(days=i) for i in range(29)
                  if (date(2026, 10, 16) + timedelta(days=i)).weekday() < 5)
    calendar = root / "silver/calendar/trade_calendar/full/part-000.parquet"
    calendar.parent.mkdir(parents=True)
    file = root / f"silver/quote/etf_mins/freq=1min/trade_date={day}/part-000.parquet"
    file.parent.mkdir(parents=True)
    codes = MonitorSpec.load(day).codes
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TABLE cal(exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE)")
        db.executemany("INSERT INTO cal VALUES ('SSE', ?, true, NULL)", [(value,) for value in dates])
        db.execute("COPY cal TO ? (FORMAT PARQUET)", [str(calendar)])
        db.execute("""CREATE TABLE bars AS
            SELECT code AS ts_code, '1min'::VARCHAR AS freq,
                   DATE '2026-11-13' + (CASE WHEN slot <= 120 THEN 570+slot ELSE 660+slot END)
                     * INTERVAL '1 minute' AS trade_time, 100.01::DOUBLE AS amount
            FROM unnest(?::VARCHAR[]) AS list(code) CROSS JOIN range(241) AS grid(slot)
        """, [list(codes) + ["511360.SH"]])
        db.execute("COPY bars TO ? (FORMAT PARQUET)", [str(file)])
        reader = EtfMinuteVolumeLakeReader(root)
        hist, errors = prior_trade_dates(reader, [day, date(2026, 11, 14)], deadline=monotonic() + 5)
        assert hist[day] == dates[:20] and date(2026, 11, 14) in errors
        source = read_etf_minute_amounts(reader, [day], codes, deadline=monotonic() + 5)
        assert source.row_counts == {day: 14 * 241} and not source.failures
        assert tuple(source.days[day][570]) == codes
        assert source.days[day][570][_A] == Decimal("100.01")
        db.execute("INSERT INTO bars SELECT * FROM bars WHERE ts_code = ? LIMIT 1", [_A])
        duplicate = file.with_suffix(".tmp")
        db.execute("COPY bars TO ? (FORMAT PARQUET)", [str(duplicate)])
        duplicate.replace(file)
        bad = read_etf_minute_amounts(reader, [day, date(2026, 11, 12)], codes, deadline=monotonic() + 5)
        assert bad.days == {} and "重复" in bad.failures[day] and "缺失" in bad.failures[date(2026, 11, 12)]


def test_report_atomic_rerun_and_independent_rolling_window(tmp_path, baseline):
    rows = [{"minute_of_day": minute, "message": {}} for minute in (600, 629, 630, 650)]
    assert summarize(rows) == {
        "notification_count": 4, "peak_30m": 3, "peak_30m_window": ["10:29", "10:58"],
    }
    bars = {minute: dict.fromkeys(baseline.spec.codes, Decimal(100)) for minute in MINUTES}
    bars[893][_A] = Decimal(400)
    report = replay_day(_DAY, bars, baseline)
    target = tmp_path / f"{_DAY}.json"
    _publish_day(target, report)
    data = target.read_bytes()
    assert json.loads(data)["summary"]["notification_count"] == 1
    with pytest.raises(ValueError, match="不一致"):
        _publish_day(target, {**report, "minutes": report["minutes"][:-1]})
    assert target.read_bytes() == data
    _publish_day(target, replay_day(_DAY, bars, baseline))
    assert target.read_bytes() == data
