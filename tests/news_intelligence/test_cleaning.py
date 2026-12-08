import json
from datetime import datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
import time

import pytest

from src.app.runtime.news_intelligence.feishu_delivery import build_card, card_item
from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.services.wealth.news_intelligence import importance_scoring, scheduled_screening, window_screening
from src.biz.services.wealth.news_intelligence.cleaning import RawSpan, clean_article, source_display_name
from src.biz.services.wealth.news_intelligence.feishu_card import build_instant_card
from src.scripts import news_intelligence_scheduled_shadow as schedule
from src.scripts import news_intelligence_window_replay as replay


@pytest.mark.parametrize(("src", "name"), [
    ("sina", "新浪财经"), ("wallstreetcn", "华尔街见闻"), ("10jqka", "同花顺"),
    ("eastmoney", "东方财富"), ("yuncaijing", "云财经"), ("fenghuang", "凤凰新闻"),
    ("jinrongjie", "金融界"), ("cls", "财联社"), ("yicai", "第一财经"),
    ("同花顺", "同花顺"), ("外部媒体", "外部媒体"), ("", "来源未标注"),
])
def test_source_display_contract(src, name):
    assert source_display_name(src) == name


@pytest.mark.parametrize(("title", "body", "shown", "origin", "paragraphs"), [
    ("救治进展", "【救治进展】新一批患者病情稳定。", "救治进展", "original", ["新一批患者病情稳定。"]),
    ("救治进展", "救治进展。新一批患者病情稳定。", "救治进展", "original", ["新一批患者病情稳定。"]),
    ("救治进展", "救治进展，尚未确认出院时间。", "救治进展", "original", ["救治进展，尚未确认出院时间。"]),
    ("独立原标题", "【另有标题】情况更新。", "独立原标题", "original", ["【另有标题】情况更新。"]),
    ("【救治进展】新一批患者病情稳定。", "【救治进展】新一批患者病情稳定。",
     "救治进展", "bracket", ["新一批患者病情稳定。"]),
    ("", "【救治进展】情况更新。", "救治进展", "bracket", ["情况更新。"]),
    ("", "【快讯】情况更新。", None, "missing", ["【快讯】情况更新。"]),
    ("", "情况更新。", None, "missing", ["情况更新。"]),
    ("", "第一段\n第二段\n第三段", None, "missing", ["第一段", "第二段", "第三段"]),
    ("快讯", "<h1>正式题名</h1><p>事件正文。</p>", "正式题名", "html_h1", ["事件正文。"]),
    ("", "<strong>短段落</strong><p>事件正文。</p>", None, "missing", ["短段落", "事件正文。"]),
    ("", "<h1>栏目一</h1><h1>栏目二</h1><p>事件正文。</p>",
     None, "missing", ["栏目一", "栏目二", "事件正文。"]),
])
def test_title_rules_only_remove_complete_duplicates(title, body, shown, origin, paragraphs):
    result = clean_article(title, body, "cls")
    assert (result.display_title, result.title_origin) == (shown, origin)
    assert [item.text for item in result.sentences] == paragraphs


def test_recognized_datelines_align_only_matching_facts_and_retain_attribution():
    text = "当地时间6日，某机构尚未确认相关说法。"
    phoenix = clean_article("", f"【进展】 财联社12月7日电 {text}（新华社）", "fenghuang")
    eastmoney = clean_article("进展", f"【进展】萨那消息：{text}", "eastmoney")
    later = clean_article("进展", f"萨那消息：{text.replace('尚未确认', '已确认')}", "eastmoney")
    assert phoenix.compare_text == eastmoney.compare_text == text
    assert later.compare_text != text
    assert [(note.kind, note.name) for note in phoenix.source_notes] == [
        ("dateline", "财联社"), ("credit", "新华社"),
    ]
    assert clean_article("", "故乡消息：预计尚未生效。", "sina").compare_text == "故乡消息：预计尚未生效。"


def test_fuding_source_roles_stay_separate():
    body = "据福建省福鼎市医院消息，受伤人员正在接受治疗。（新华社）"
    result = clean_article("救治进展", body, "sina")
    assert result.source_display == "新浪财经"
    assert [(note.kind, note.name) for note in result.source_notes] == [
        ("speaker", "福建省福鼎市医院"), ("credit", "新华社"),
    ]
    assert result.sentences[0].text == "据福建省福鼎市医院消息，受伤人员正在接受治疗。"
    assert clean_article("", "据交易所数据显示，成交额上涨。", "sina").source_notes[0].name is None


def test_html_boundaries_and_raw_offsets_are_independently_reconstructible():
    body = "<p data-raw='不进正文'>当日<span>尚未</span>&#x901A;过。</p>\n<p>3.5% &amp; <INR=IN> A|B</p>"
    result = clean_article("", body, "10jqka")
    assert [sentence.text for sentence in result.sentences] == ["当日尚未通过。", "3.5% & <INR=IN> A|B"]
    first = result.sentences[0]
    assert [body[s.start:s.end] for s in first.spans] == ["当日", "尚未", "&#x901A;过。"]
    assert first.spans[0] == RawSpan("body", body.index("当日"), body.index("当日") + 2)
    assert [s.block_number for s in result.sentences] == [1, 2]


def test_ths_container_promotion_and_headings_need_structural_evidence():
    promotion = '<p class="bottomSign politics-hide">关注同花顺财经</p>'
    body = (
        '<div id="contentApp"><p>证券之星消息，融资余额4919.62万元。</p>'
        '<p><img src="photo.png"></p><p><strong>小知识</strong></p>'
        '<p>本文数据来源于深圳证券交易所融资融券交易明细，仅供参考。</p></div>'
    )
    result = clean_article("融资报告", body + promotion, "同花顺")
    assert [(b.role, b.heading_number) for b in result.blocks] == [("body", None), ("heading", 1), ("body", None)]
    assert [s.number for s in result.sentences] == [1, 2]
    assert result.source_notes[-1].name == "深圳证券交易所融资融券交易明细"
    removed = result.removed_spans[0].spans[0]
    assert (body + promotion)[removed.start:removed.end] == promotion
    for doubtful in (body[:-6] + promotion, body[:-6] + promotion + "</div>", body + body + promotion,
                     '<div id="contentApp" />' + promotion):
        assert "关注同花顺财经" in clean_article("", doubtful, "同花顺").compare_text
    assert "关注同花顺财经" in clean_article("", body + promotion, "凤凰新闻").compare_text


@pytest.mark.parametrize(("title", "body", "state"), [
    ("救治进展", "救治进展|", "TITLE_ONLY"),
    ("", "【救治进展】 |", "TITLE_ONLY"),
    ("只有标题", "", "TITLE_ONLY"),
    ("", "<script>fake()</script><!-- 注释 --><template>隐藏文案</template>", "NO_VISIBLE_TEXT"),
    ("", "|", "NO_VISIBLE_TEXT"),
])
def test_only_title_and_no_visible_text_have_no_evidence(title, body, state):
    result = clean_article(title, body, "cls")
    assert result.body_state == state
    assert not result.sentences and not result.compare_text


def test_model_heading_is_context_and_never_an_evidence_reference():
    members = {1: {2: "第一事实", 3: "第二事实"}, 2: {1: "另一篇"}}
    headings = {1: {2: (1, "监管表态"), 3: (1, "监管表态")}}
    calls = []

    def model(_, payload, grammar, count):
        calls.append(payload)
        if count == 2:
            return None
        if payload.startswith("#1"):
            assert "H1" not in grammar
            return [[1, [[8, 2]]]]
        return [[2, []]]

    results = list(window_screening.extract_batches(members, model, headings=headings))
    assert calls[0].count("H1 监管表态") == 1
    assert calls[1] == "#1\nH1 监管表态\nS2 第一事实\nS3 第二事实"
    assert calls[2] == "#2\nS1 另一篇"
    assert not any(bad for _, bad, _ in results)


def _row(id, title, body, *, source="cls"):
    # Required fields follow live_shadow_query.read_new_articles. Historical 'display' may be the entire body.
    return {"id": id, "source": source, "title": title, "body": body,
            "display": title or body, "representative": True,
            "published_at": "2026-12-07T08:09:00+08:00"}


def _snapshot(tmp_path, rows):
    snapshot = tmp_path / "input.json"
    snapshot.write_text(json.dumps(rows))
    return snapshot, sha256(snapshot.read_bytes()).hexdigest()


def _runtime():
    return SimpleNamespace(write_json=lambda path, value: path.write_text(json.dumps(value)),
                           load_json=lambda path: json.loads(path.read_text()), ModelProcessError=RuntimeError)


def test_mixed_batch_round_trip_preserves_each_raw_source_and_evidence_identity(tmp_path):
    fact = "国务院正式发布《关于完善基础防灾的条例》。"
    snapshot, digest = _snapshot(tmp_path, [
        _row("empty", "", "<script>hidden</script>"), _row("title", "", "【交通恢复】 |"),
        _row("first", "", f"【防灾条例】财联社12月7日电 {fact}", source="fenghuang"),
        _row("second", "防灾条例", f"【防灾条例】萨那消息：{fact}", source="eastmoney"),
    ])
    binding = {"snapshot_sha256": digest, "score_version": importance_scoring.VERSION}
    started = time.time()
    ledger = ShadowLedger(tmp_path / "shadow.sqlite3")
    run_dir = tmp_path / "run"
    loaded = replay.load_articles(snapshot, digest)
    outcome = replay.run_round(_runtime(), None, run_dir, snapshot, binding, started, started,
                               loaded=loaded, on_pending=ledger.record_instant)
    rows = json.loads((run_dir / "results.json").read_text())
    assert outcome["recorded"] == 4 and outcome["requests"] == 0 and outcome["pending"] == 1
    assert outcome["no_visible_text"] == 1 and "None" not in outcome["scores"]
    assert rows["empty"]["decision"] == "NO_VISIBLE_TEXT" and rows["empty"]["unresolved"] is False
    assert rows["title"]["decision"] == "PENDING_EVIDENCE" and not rows["title"]["cleaning"]["sentences"]
    assert rows["second"]["evidence_input_id"] == "first"
    assert rows["second"]["source_display"] == "东方财富"
    assert rows["second"]["cleaning"]["source_notes"][0]["text"] == "萨那消息："
    retry = replay.run_round(_runtime(), None, run_dir, snapshot, binding, started, started,
                             loaded=loaded, on_pending=ledger.record_instant)
    assert retry["pending"] == 1 and len(ledger.report()["outbox"]) == 1
    with pytest.raises(ValueError, match="恢复制品不一致"):
        replay.run_round(_runtime(), None, run_dir, snapshot, {**binding, "cleaning_version": "other"},
                         started, started, loaded=loaded)
    assert json.loads((run_dir / "results.json").read_text()) == rows


def test_interrupted_later_model_call_can_resume_without_new_pending(tmp_path, monkeypatch):
    snapshot, digest = _snapshot(tmp_path, [
        _row("policy", "防灾条例", "国务院正式发布《关于完善基础防灾的条例》。"),
        _row("needs-model", "企业事项", "甲公司称规划新生产线。计划日期尚未确定。"),
    ])
    binding = {"snapshot_sha256": digest, "score_version": importance_scoring.VERSION}
    started = time.time()
    run_dir = tmp_path / "run"
    ledger = ShadowLedger(tmp_path / "shadow.sqlite3")

    def interrupt(*_):
        raise TimeoutError("隔离测试在模型请求前中断")

    monkeypatch.setattr(replay, "inference", lambda *_: interrupt)
    first = replay.run_round(_runtime(), None, run_dir, snapshot, binding, started, started,
                             on_pending=ledger.record_instant)
    assert (first["recorded"], first["pending"], first["failure"]) == (1, 1, "TimeoutError")
    old_pending = json.loads((run_dir / "pending.json").read_text())

    def otherwise_ordinary(_, payload, __, members):
        assert payload.startswith("#2\n") and members == 1
        return [[2, []]]

    monkeypatch.setattr(replay, "inference", lambda *_: otherwise_ordinary)
    last = replay.run_round(_runtime(), None, run_dir, snapshot, binding, started, started,
                            on_pending=ledger.record_instant)
    assert (last["recorded"], last["pending"], last["failure"]) == (2, 1, None)
    assert old_pending == json.loads((run_dir / "pending.json").read_text())
    assert len(ledger.report()["outbox"]) == 1


@pytest.mark.parametrize("rows", [
    {"id": "not-a-list"},
    [_row("a", "标", "文"), _row("a", "另一个标题", "另一段正文")],
    [{**_row("a", "标", "文"), "body": None}],
    [{key: value for key, value in _row("a", "标", "文").items() if key != "body"}],
])
def test_corrupt_frozen_contract_is_not_an_empty_article(tmp_path, rows):
    snapshot, digest = _snapshot(tmp_path, rows)
    with pytest.raises(ValueError):
        replay.load_articles(snapshot, digest)
    with pytest.raises(ValueError, match="哈希"):
        replay.load_articles(snapshot, "bad")


def test_scheduled_all_invisible_reuses_loaded_window_without_model(tmp_path, monkeypatch):
    snapshot, digest = _snapshot(tmp_path, [_row("empty", "", "<template>隐藏</template>")])
    runtime_path = tmp_path / "experiment.py"
    runtime = _runtime()
    runtime.MODEL_SHA = "model-fingerprint"
    runtime.ROOT = tmp_path
    runtime.sha = lambda path: path.name
    runtime.verify_port = lambda: None
    runtime.host_status = lambda: {"services": [], "llama_pids": []}
    runtime.QwenLoopbackServer = lambda **_: pytest.fail("空稿批不应构造模型服务")
    monkeypatch.setattr(replay, "archived_runtime", lambda _: runtime)
    load = replay.load_articles
    calls = []

    def load_once(*args):
        calls.append(args)
        return load(*args)

    monkeypatch.setattr(replay, "load_articles", load_once)
    now = datetime.fromisoformat("2026-12-07T08:15:00+08:00")
    args = SimpleNamespace(snapshot=snapshot, snapshot_sha256=digest, output=tmp_path / "run",
                           runtime=runtime_path, window_end=now, timeout_after=None, importance_scoring=True)
    args.output.mkdir()
    ledger = ShadowLedger(tmp_path / "shadow.sqlite3")
    ledger.tick(now - timedelta(minutes=15), now)
    summary = schedule.run_frozen(args, ledger, time.time())
    assert len(calls) == 1 and summary["recorded"] == 1 and summary["no_visible_text"] == 1
    assert summary["pending"] == 0 and summary["requests"] == 0 and summary["within_target"]


def test_standalone_cold_and_warm_all_invisible_skip_the_model(tmp_path, monkeypatch):
    snapshot, digest = _snapshot(tmp_path, [_row("empty", "", "|")])
    runtime = _runtime()
    runtime.MODEL_SHA = "model-fingerprint"
    runtime.ROOT = tmp_path
    runtime.sha = lambda path: path.name
    runtime.verify_port = lambda: None
    runtime.host_status = lambda: {"services": [], "llama_pids": []}
    runtime.QwenLoopbackServer = lambda **_: pytest.fail("空稿批不应构造模型服务")
    monkeypatch.setattr(replay, "archived_runtime", lambda _: runtime)
    monkeypatch.setattr("sys.argv", ["replay", "--runtime", str(tmp_path / "experiment.py"),
                                    "--snapshot", str(snapshot), "--snapshot-sha256", digest,
                                    "--output", str(tmp_path / "run"), "--importance-scoring"])
    replay.main()
    receipt = json.loads((tmp_path / "run" / "receipt.json").read_text())
    assert receipt["binding"]["cleaning_version"] == "news-cleaning-v1"
    for name in ("cold", "warm"):
        summary = receipt["rounds"][name]
        assert (summary["recorded"], summary["no_visible_text"], summary["requests"]) == (1, 1, 0)


def test_feishu_removes_leading_duplicate_but_keeps_new_fact_and_old_source_mapping():
    row = {"title": "港口作业恢复", "source": "fenghuang", "published_at": "2026-12-07T08:06:00+08:00"}
    event = {"urgency": "IMPORTANT", "evidence": "【港口作业恢复】还有两条航线尚未恢复。"}
    card = build_instant_card(card_item(row, event), allow_missing_url=True)
    markdown = [el["content"] for el in card["card"]["body"]["elements"]]
    assert markdown == ["**港口作业恢复**", "还有两条航线尚未恢复。", "凤凰新闻"]
    same = build_instant_card(card_item(row, {**event, "evidence": "港口作业恢复。"}), allow_missing_url=True)
    assert len(same["card"]["body"]["elements"]) == 2
    new = build_instant_card(card_item(row, {**event, "evidence": "港口作业恢复，但北侧仍封闭。"}),
                             allow_missing_url=True)
    assert new["card"]["body"]["elements"][1]["content"] == "港口作业恢复，但北侧仍封闭。"


def test_digest_keeps_one_body_line_for_untitled_instant_already_accepted():
    day = datetime.fromisoformat("2026-12-07T09:00:00+08:00")
    slot = next(slot for slot in scheduled_screening.slots_on(day.date()) if slot.name == "midday")
    event = {"urgency": "IMPORTANT", "kind": "POLICY_ACTION", "phase": "PUBLISHED", "evidence": "政策正文",
             "event_key": "政策", "evidence_source": {"credit": "新华社"}}
    row = {"title": "", "source": "cls", "published_at": day.isoformat(),
           "decision": "KEEP", "unresolved": False, "events": [event]}
    items = scheduled_screening.digest_items([row], slot, {scheduled_screening.event_identity(event)})
    payload = build_card({"title": slot.title, "start_at": slot.start.isoformat(), "end_at": slot.end.isoformat(),
                          "items": items})
    text = payload["card"]["body"]["elements"][0]["content"]
    assert items[0]["instant_accepted"] and items[0]["title"] == ""
    assert text.count("政策正文") == 1 and "**政策正文**" not in text and "新华社" in text
