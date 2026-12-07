from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
from threading import Event

import pytest

from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger, SimulatedReceipt
from src.biz.services.wealth.news_intelligence import scheduled_screening as schedule
from src.scripts.news_intelligence_shadow_clock import advance


def when(t):
    return datetime.fromisoformat(t + "+08:00")


def pending(stage="CASUALTIES_CONFIRMED", title="吉坑隧道起火通报"):
    return {
        "title": title, "source": "云财经", "published_at": "2026-12-05T18:48:33+08:00",
        "event": {"kind": "PUBLIC_INCIDENT", "phase": stage, "event_key": "吉坑隧道当日事故",
                  "urgency": "IMPORTANT", "evidence": "属地指挥部通报确认伤亡。"},
    }


def finish(ledger, through, records=()):
    assert ledger.begin_batch(through, "frozen-test-input")
    ledger.finish_batch(through, list(records), {"expected": len(records), "failure": None})


def test_beijing_slots_and_quarters_are_inclusive_only_at_planned_end():
    start, now = when("2026-12-04T21:59"), when("2026-12-05T22:10")
    slots = list(schedule.digest_slots(start, now))
    assert [slot.due.strftime("%H:%M") for slot in slots] == [
        "22:10", "08:15", "12:10", "18:40", "20:00", "22:10",
    ]
    assert slots[1].start == when("2026-12-04T22:00")
    assert [(s.start.hour, s.end.hour, s.end.minute) for s in slots[2:] if s.start] == [
        (8, 12, 0), (12, 18, 30), (18, 22, 0),
    ]
    assert list(schedule.batch_ends(when("2026-12-05T11:45"), when("2026-12-05T12:00"))) == [
        when("2026-12-05T12:00")
    ]
    assert len(list(schedule.batch_ends(start, now))) == 97
    with pytest.raises(ValueError, match="时区"):
        list(schedule.batch_ends(datetime(2026, 12, 5), now))


def test_shadow_clock_dispatches_only_due_frozen_batches_and_keeps_fixed_time_while_busy(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    start, due = when("2026-12-05T11:45"), when("2026-12-05T12:00")
    future = when("2026-12-05T12:15")
    allowed = {due, future}
    assert advance(ledger, start, when("2026-12-05T11:59"), allowed, False) is None
    assert advance(ledger, start, due, allowed, False) == due
    assert advance(ledger, due, when("2026-12-05T12:10"), allowed, True) is None
    assert ledger.report()["digests"][0]["status"] == "WAITING"
    assert advance(ledger, due, when("2026-12-05T12:10"), allowed, False) == due
    assert advance(ledger, due, future, allowed, False) == future
    finish(ledger, future)
    assert advance(ledger, future, future, allowed, False) is None


def test_fixed_slot_waits_for_tail_then_freezes_once_and_keeps_half_open_time(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    start, due = when("2026-12-05T08:00"), when("2026-12-05T12:10")
    ledger.tick(start, due)
    ends = list(schedule.batch_ends(start, due))
    for end in ends[:-1]:
        finish(ledger, end)
    ledger.tick(start, due)
    report = ledger.report()
    assert report["outbox"] == []
    midday = next(slot for slot in report["digests"] if slot["key"] == "2026-12-05:midday")
    assert json.loads(midday["detail"]) == ["2026-12-05T12:00:00+08:00"]
    event = pending()["event"]
    inside = {"title": "尾段重要事项", "source": "云财经", "published_at": "2026-12-05T11:59:59+08:00",
              "decision": "KEEP", "unresolved": False, "events": [event]}
    outside = {**inside, "published_at": "2026-12-05T12:00:00+08:00",
               "events": [{**event, "event_key": "边界外事项"}]}
    finish(ledger, ends[-1], (inside, outside))
    assert not ledger.begin_batch(ends[-1], "frozen-test-input")
    with pytest.raises(ValueError, match="哈希"):
        ledger.begin_batch(ends[-1], "different-input")
    for _ in range(2):
        ledger.tick(start, due)
    [message] = ledger.report()["outbox"]
    assert message["key"] == "digest:2026-12-05:midday:1"
    assert [item["title"] for item in message["payload"]["items"]] == ["尾段重要事项"]


def test_fixed_slot_records_sections_without_changing_rank_or_event_identity(tmp_path):
    ledger = ShadowLedger(tmp_path / "grouped.sqlite")
    start, due = when("2026-12-05T08:00"), when("2026-12-05T12:10")
    ledger.tick(start, due)
    ends = list(schedule.batch_ends(start, due))
    for end in ends[:-1]:
        finish(ledger, end)
    rows = []
    for title, score, minute, actor in (
        ("沙特方面宣布开始行动", 9, "11:55", "联军发言人"),
        ("胡塞武装称一处设施遭沙特空袭", 8, "11:56", "胡塞武装"),
    ):
        event = {"kind": "CONFLICT_CHANGE", "phase": "UNDERWAY", "event_key": title, "urgency": "IMPORTANT",
                 "evidence": title, "actor": actor, "confirmation": "报道载明", "score": score,
                 "score_version": "importance-10-v1", "subject": "沙特方面"}
        rows.append({"title": title, "source": "测试新闻", "published_at": when(f"2026-12-05T{minute}").isoformat(),
                     "events": [event], "decision": "KEEP", "unresolved": False})
    finish(ledger, ends[-1], rows)
    ledger.tick(start, due)
    payload = ledger.report()["outbox"][0]["payload"]
    ids = [schedule.event_identity(row["events"][0]) for row in rows]
    assert [item["event_id"] for item in payload["items"]] == ids
    assert [item["actor"] for item in payload["items"]] == ["联军发言人", "胡塞武装"]
    assert payload["sections"] == [{"category": "战争军事", "subjects": [{"subject": "沙特方面", "event_ids": ids}]}]


def test_all_four_empty_summaries_are_silent_and_cctv_waits_without_ordered_input(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    first, last = when("2026-12-04T22:00"), when("2026-12-05T22:10")
    ledger.tick(first, last)
    for end in schedule.batch_ends(first, last):
        finish(ledger, end)
    ledger.tick(first, last)
    five = [row for row in ledger.report()["digests"] if row["due"].startswith("2026-12-05")]
    assert [slot["status"] for slot in five] == ["EMPTY", "EMPTY", "EMPTY", "WAITING", "EMPTY"]
    assert not ledger.report()["outbox"]


def test_mock_feishu_retry_keeps_payload_and_unknown_does_not_send_again(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    at = when("2026-12-05T18:51")
    ledger.record_instant(pending())
    ledger.record_instant(pending(title="另一报道的同一事实"))
    attempts = []

    def simulated_feishu(key, payload):
        attempts.append((key, payload))
        return (SimulatedReceipt("RETRY", timedelta(seconds=12)) if len(attempts) == 1
                else SimulatedReceipt("ACCEPTED"))

    delay = timedelta(seconds=10)
    retry_at = at + timedelta(seconds=12)
    assert ledger.attempt_next(at, simulated_feishu, delay=delay, max_attempts=3)
    assert ledger.attempt_next(at + delay, simulated_feishu, delay=delay, max_attempts=3) is None
    assert ledger.attempt_next(retry_at, simulated_feishu, delay=delay, max_attempts=3)
    assert attempts[0] == attempts[1]
    assert len(ledger.report()["outbox"]) == 1
    assert ledger.report()["outbox"][0]["status"] == "ACCEPTED"
    ledger.record_instant(pending(stage="INVESTIGATION_CONFIRMED"))

    def accepted_but_response_lost(key, payload):
        attempts.append((key, payload))
        raise TimeoutError

    assert ledger.attempt_next(retry_at, accepted_but_response_lost, delay=delay, max_attempts=3)
    assert ledger.attempt_next(at + delay * 10, simulated_feishu, delay=delay, max_attempts=3) is None
    assert [row["outcome"] for row in ledger.report()["attempts"]] == ["RETRY", "ACCEPTED", "UNKNOWN"]
    assert len(attempts) == 3


def test_mock_repeated_rejection_is_bounded_and_definite_refusal_is_not_retried(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    at, delay = when("2026-12-05T18:51"), timedelta(seconds=10)
    ledger.record_instant(pending())
    ledger.record_instant(pending(stage="INVESTIGATION_CONFIRMED"))
    attempts = []

    def refuse(key, _):
        attempts.append(key)
        return SimulatedReceipt("RETRY" if key == attempts[0] else "REJECTED")

    for now in (at, at, at + delay, at + 3 * delay):
        assert ledger.attempt_next(now, refuse, delay=delay, max_attempts=3)
    assert ledger.attempt_next(at + 10 * delay, pytest.fail, delay=delay, max_attempts=3) is None
    assert attempts[0] == attempts[2] == attempts[3] != attempts[1]
    assert [row["attempts"] for row in ledger.report()["outbox"]] == [3, 1]


def test_concurrent_claim_and_interrupted_send_do_not_repeat_request(tmp_path):
    path = tmp_path / "state.sqlite"
    ledger = ShadowLedger(path)
    ledger.record_instant(pending())
    at, delay = when("2026-12-05T18:51"), timedelta(seconds=10)
    claimed, finish_attempt = Event(), Event()

    def stop_after_request(*_):
        claimed.set()
        assert finish_attempt.wait(5)
        raise KeyboardInterrupt

    with ThreadPoolExecutor() as pool:
        first = pool.submit(ledger.attempt_next, at, stop_after_request, delay=delay, max_attempts=3)
        assert claimed.wait(5)
        second = ShadowLedger(path)
        try:
            assert second.attempt_next(at, pytest.fail, delay=delay, max_attempts=3) is None
        finally:
            finish_attempt.set()
        with pytest.raises(KeyboardInterrupt):
            first.result()
    second.recover_interrupted_sends(at + delay)
    assert second.attempt_next(at + delay, pytest.fail, delay=delay, max_attempts=3) is None
    [message] = second.report()["outbox"]
    assert (message["status"], message["attempts"]) == ("UNKNOWN", 1)


def test_cctv_partly_delivered_edition_preserves_text_and_only_retries_failed_part(tmp_path):
    ledger = ShadowLedger(tmp_path / "state.sqlite")
    start, at = when("2026-12-05T19:59"), when("2026-12-05T20:00")
    sections = [{"title": "第一栏目", "content": "甲" * 9000}, {"title": "第二栏目", "content": "原文\n乙"}]
    ledger.freeze_cctv(date(2026, 12, 5), sections)
    ledger.tick(start, at)
    messages = ledger.report()["outbox"]
    assert len(messages) > 1
    text = ""
    for row in messages:
        payload = row["payload"]
        assert len(json.dumps({**payload, "timestamp": "1234567890", "sign": "x" * 44},
                              ensure_ascii=False, separators=(",", ":")).encode()) <= 20 * 1024
        text += "".join(node["text"] for line in payload["content"]["post"]["zh_cn"]["content"] for node in line)
    assert text == "第一栏目" + "甲" * 9000 + "第二栏目原文\n乙"
    attempted = []

    def simulated_feishu(key, _):
        attempted.append(key)
        return SimulatedReceipt("RETRY" if len(attempted) == 2 else "ACCEPTED")
    delay = timedelta(seconds=10)
    for _ in range(2):
        assert ledger.attempt_next(at, simulated_feishu, delay=delay, max_attempts=3)
    assert ledger.attempt_next(at, pytest.fail, delay=delay, max_attempts=3) is None
    assert ledger.attempt_next(at + delay, simulated_feishu, delay=delay, max_attempts=3)
    assert attempted[1] == attempted[2] != attempted[0]
    assert all(row["status"] == "ACCEPTED" for row in ledger.report()["outbox"])
