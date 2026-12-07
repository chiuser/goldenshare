from datetime import datetime
from hashlib import sha256
import json
import time
from types import SimpleNamespace

import pytest

from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.services.wealth.news_intelligence import importance_scoring as score
from src.biz.services.wealth.news_intelligence import scheduled_screening as schedule
from src.biz.services.wealth.news_intelligence import window_screening as screen
from src.biz.services.wealth.news_intelligence.screening_agent import EvidenceError
from src.scripts import news_intelligence_window_replay as replay


def article(number, *sentences):
    return screen.Article(number, str(number), "2026-12-05T22:56:03+08:00", "转述媒体", "测试稿", True,
                          dict(enumerate(sentences, 1)))


@pytest.mark.parametrize(("values", "eligible", "urgency"), [
    ((3, 1, 2), False, "REGULAR"), ((4, 1, 2), True, "REGULAR"),
    ((4, 2, 2), True, "IMPORTANT"), ((4, 3, 2), True, "IMPORTANT"),
    ((5, 3, 2), True, "MUST_READ"), ((5, 0, 2), False, "REGULAR"),
])
def test_editorial_boundaries(values, eligible, urgency):
    event = score.add_score({}, *values)
    assert event["score"] == sum(values)
    assert (event["eligible"], event["urgency"]) == (eligible, urgency)


def test_verified_military_action_uses_the_original_attributed_fact():
    # Paraphrases the December 5 coalition spokesperson statement used in the approved baseline.
    report = article(1, "联军发言人图尔基·马利基5日说，联军已开始对也门胡塞武装实施军事反击。")
    fact = score.Candidate("CONFLICT_CHANGE", 4, 3, 2, "UNDERWAY", 1, 1, "图尔基·马利基")
    assert screen.verify_model_events(report, [("CONFLICT_CHANGE", 1)]) == []
    event = score.evidence_event(report, fact, checked=True)
    assert (event["score"], event["urgency"], event["actor"]) == (9, "IMPORTANT", "图尔基·马利基")
    assert event["refs"] == [1]


@pytest.mark.parametrize("sentence", [
    "胡塞武装发言人说，若沙特空袭萨那，将发动反击。",
    "据知情人士转述，胡塞武装发言人说，已开始军事行动。",
    "援助人员在检查另外一处设施，胡塞武装发言人也在现场。",
])
def test_higher_score_does_not_confirm_a_threat_or_anonymous_claim(sentence):
    fact = score.Candidate("CONFLICT_CHANGE", 4, 3, 2, "UNDERWAY", 1, 1, "胡塞武装发言人")
    event = score.evidence_event(article(1, sentence), fact, checked=True)
    row = score.conclusion([event], "qwen", "评分后复核")
    assert row["score"] == 9
    assert row["decision"] == "PENDING_EVIDENCE"
    assert row["events"] == []
    assert not row["unresolved"]


def test_preliminary_shipping_framework_preserves_committee_and_stage():
    # The IMO meeting summary confirms an outline for further discussion, not adopted regulations.
    report = article(1, "国际海事组织海上环境保护委员会第85届会议4日在伦敦闭幕。",
                     "各方初步形成全球航运减排方案概要，供后续磋商。")
    fact = score.Candidate("INDUSTRY_REPORT", 4, 1, 2, "PRELIMINARY", 2, 1, "国际海事组织")
    event = score.evidence_event(report, fact, checked=True)
    assert (event["score"], event["phase"], event["eligible"]) == (7, "PRELIMINARY", True)
    assert event["refs"] == [1, 2]


def test_an_article_cannot_use_another_events_source_or_a_forged_speaker():
    report = article(1, "张某宣布另一国的贸易政策。", "会议结束。", "据传某地已停火。")
    fact = score.Candidate("CONFLICT_CHANGE", 4, 3, 2, "UNDERWAY", 3, 1, "张某")
    assert not score.evidence_event(report, fact, checked=True)["eligible"]
    with pytest.raises(EvidenceError, match="引用无效"):
        score.validated([[1, [["战事", 4, 3, 2, "已开始", 3, 8]]]], {1: report.sections})


def test_official_lng_forecast_does_not_become_an_action_already_underway():
    report = article(1, "卡塔尔能源大臣表示，该国将把受损设施的出口不可抗力声明延长。")
    fact = score.Candidate("SUPPLY_CHANGE", 3, 3, 2, "UNDERWAY", 1, 1, "卡塔尔能源大臣")
    event = score.evidence_event(report, fact, checked=True)
    assert (event["phase"], event["score"], event["urgency"], event["eligible"]) == ("PLANNED", 7, "REGULAR", True)


def test_zero_score_and_technical_failure_are_distinct():
    assert score.conclusion([], "qwen", "评分结束")["score"] == 0
    failed = score.conclusion([], "qwen", "消息缺项", unresolved=True)
    assert (failed["score"], failed["decision"], failed["unresolved"]) == (None, "VERIFY", True)


def test_digest_uses_verified_score_and_dedup_does_not_depend_on_score():
    slots = schedule.slots_on(datetime(2026, 12, 6).date())
    morning = next(slots)
    events = [score.add_score(screen.make_event("SUPPLY_CHANGE", "事实", [1], "REGULAR", "ANNOUNCED", "发布方", key),
                              *values) for key, values in (("一", (4, 2, 2)), ("二", (4, 3, 2)), ("三", (4, 1, 2)))]
    rescored = {**events[1], "score": 8, "kind": "INDUSTRY_REPORT"}
    assert schedule.event_identity(events[1]) == schedule.event_identity(rescored)
    rows = [{"published_at": "2026-12-05T22:56:03+08:00", "decision": "KEEP", "unresolved": False,
             "title": "标题", "source": "来源", "events": events + [rescored]}]
    assert [entry["score"] for entry in schedule.digest_items(rows, morning, set())] == [9, 8, 7]


def test_scored_window_records_only_verified_instant_and_reuses_completed_results(tmp_path, monkeypatch):
    snapshot = tmp_path / "input.json"
    snapshot.write_text(json.dumps([{
        "id": "1", "source": "报道媒体", "title": "联军开始行动", "display": "联军开始行动",
        "body": "联军发言人图尔基·马利基说，联军已开始对也门胡塞武装军事反击。",
        "published_at": "2026-12-05T22:56:03+08:00", "representative": True,
    }]))
    binding = {"snapshot_sha256": sha256(snapshot.read_bytes()).hexdigest(), "score_version": score.VERSION}
    replies = iter([[[1, [["战事", 4, 3, 2, "已开始", 1, 1]]]],
                    [[1, [["战事", 4, 3, 2, "已开始", 1, 1, "图尔基·马利基"]]]]])
    monkeypatch.setattr(replay, "inference", lambda *_: lambda *_: next(replies))
    runtime = SimpleNamespace(write_json=lambda path, value: path.write_text(json.dumps(value)),
                              load_json=lambda path: json.loads(path.read_text()), ModelProcessError=RuntimeError)
    started = time.time()
    run_dir = tmp_path / "run"
    ledger = ShadowLedger(tmp_path / "shadow.sqlite3")
    summary = replay.run_round(runtime, None, run_dir, snapshot, binding, started, started,
                               on_pending=ledger.record_instant)
    row = runtime.load_json(run_dir / "results.json")["1"]
    pending = runtime.load_json(run_dir / "pending.json")
    assert summary["scores"] == {"9": 1}
    assert row["events"][0]["actor"] == "图尔基·马利基"
    assert len(pending) == 1
    assert replay.run_round(runtime, None, run_dir, snapshot, binding, started, started,
                            on_pending=ledger.record_instant)["pending"] == 1
    assert runtime.load_json(run_dir / "pending.json") == pending
    assert len(ledger.report()["outbox"]) == 1
    assert ledger.report()["attempts"] == []
