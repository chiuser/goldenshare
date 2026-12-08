from dataclasses import replace
from datetime import datetime
import json
from hashlib import sha256
from types import SimpleNamespace
import time

import httpx
import pytest

from src.biz.services.wealth.news_intelligence import evidence_recovery as recovery
from src.biz.services.wealth.news_intelligence import importance_scoring as scoring
from src.biz.services.wealth.news_intelligence.window_screening import Article
from src.foundation.clients.public_news import PublicNewsReader
from src.scripts import news_intelligence_window_replay as replay


TITLE = "松桥大桥检修完成，交通恢复"
REPORT_URL = "https://www.news.cn/transport/bridge.html"
ORIGINAL_URL = "https://www.yicai.com/news/bridge.html"
REPORTED_FACT = "青山市交通运输局表示，松桥大桥检修已完成，已恢复通行。"


def article(*, original_url=None, body=None):
    return Article.from_row(1, {"id": "same-source-news", "source": "yicai", "title": TITLE,
                                "display": TITLE, "body": TITLE + "|" if body is None else body,
                                "published_at": "2026-12-06T15:00:00+08:00", "representative": True,
                                "original_url": original_url})


def assessed(points=4):
    return scoring.add_score({"kind": "OUTSIDE_IMPACT", "phase": "ANNOUNCED", "evidence": TITLE,
                              "event_key": TITLE, "refs": [1], "actor": None, "confirmation": "待补证"},
                             points, 3, 2, eligible=False)


def page(url, text=REPORTED_FACT):
    return {"url": url, "title": TITLE, "published": "2026-12-06", "paragraphs": [text]}


class Reader:
    def __init__(self, pages=(), *, hits=()):
        self.pages = {item["url"]: item for item in pages}
        self.hits = hits
        self.calls = []

    def prefetch(self, queries, _deadline):
        self.prefetched = list(queries)

    def article(self, url, _deadline):
        self.calls.append(("article", url))
        return self.pages.get(url)

    def search(self, query, _deadline):
        self.calls.append(("search", query))
        return self.hits


def confirms(_, prompt, grammar, __):
    assert TITLE in prompt and "青山市交通运输局" in prompt
    assert "ref-1" in grammar
    return [[1, "已确认", "关键设施", "完成", 1, 1, "青山市交通运输局"]]


@pytest.mark.parametrize(("score", "urgency"), [(2, "REGULAR"), (3, "IMPORTANT"), (5, "MUST_READ")])
def test_original_first_and_grade_uses_existing_points(score, urgency):
    reader = Reader([page(ORIGINAL_URL)])
    original = assessed(score)
    outcome = recovery.recover_event(article(original_url=ORIGINAL_URL), original, reader, confirms, 0)
    assert reader.calls == [("article", ORIGINAL_URL)]
    assert outcome["eligible"] and outcome["urgency"] == urgency
    assert outcome["actor"] == "青山市交通运输局" and outcome["phase"] == "COMPLETED"
    assert outcome["score_components"] == original["score_components"]
    assert outcome["score"] == original["score"]
    assert outcome["evidence_source"]["type"] == "原稿链接"


def test_empty_original_then_same_development_in_authoritative_report():
    reader = Reader([page(REPORT_URL)], hits=[(TITLE, REPORT_URL)])
    a = article(original_url=ORIGINAL_URL)
    result = recovery.recover_event(a, assessed(), reader, confirms, 0)
    assert reader.calls == [("article", ORIGINAL_URL), ("search", TITLE), ("article", REPORT_URL)]
    assert result["evidence_source"]["url"] == REPORT_URL and result["eligible"]
    assert recovery.recover_event(a, result, reader, confirms, 0) is result


@pytest.mark.parametrize("original_url", [None, ORIGINAL_URL])
def test_no_title_keeps_fact_hint_local_and_only_verifies_the_allowed_original(original_url):
    reader = Reader([page(ORIGINAL_URL)])
    row = {"id": "body-only", "source": "yicai", "title": "", "display": TITLE, "body": TITLE + "。",
           "published_at": "2026-12-06T15:00:00+08:00", "representative": True, "original_url": original_url}
    original = Article.from_row(1, row)

    def infer(*args):
        assert "原稿事实线索 " + TITLE in args[1]
        assert "具名候选" not in args[1]
        return confirms(*args)

    recovery.prefetch_evidence([(original, [assessed()])], reader, 0)
    result = recovery.recover_event(original, assessed(), reader, infer, 0)
    assert reader.prefetched == []
    if original_url:
        assert reader.calls == [("article", ORIGINAL_URL)]
        assert result["eligible"] and result["evidence_source"]["url"] == ORIGINAL_URL
    else:
        assert reader.calls == [] and not result["eligible"]
        assert result["recovery"]["reason"] == "缺可用标题或原稿链接"


def test_origin_search_hit_without_body_leaves_room_for_next_readable_report():
    first_authority = "https://www.jiemian.com/article/bridge.html"
    reader = Reader([page(first_authority, "松桥大桥有一项待查的施工消息。"), page(REPORT_URL)],
                    hits=[(TITLE, ORIGINAL_URL), (TITLE, first_authority), (TITLE, REPORT_URL)])

    def infer(_, prompt, __, members):
        assert members == 2 and "青山市交通运输局表示" in prompt
        return [[1, "待核实"], [2, "已确认", "关键设施", "完成", 1, 1, "青山市交通运输局"]]

    outcome = recovery.recover_event(article(), assessed(), reader, infer, 0)
    assert outcome["eligible"] and outcome["evidence_source"]["url"] == REPORT_URL
    assert reader.calls == [
        ("search", TITLE), ("article", ORIGINAL_URL), ("article", first_authority), ("article", REPORT_URL),
    ]


def test_interview_pins_named_institution_and_the_next_sentence_about_the_update():
    headline = "滨河图书馆受损书库已恢复开放"
    source = replace(article(), display=headline)
    news = {**page(REPORT_URL), "title": headline + " · 城市新闻", "paragraphs": [
        "记者从青云市文化馆了解到，滨河图书馆受损书库已经完成清洁。",
        "其中经修整的两间书库已恢复开放，可正常借阅馆藏。",
        "后勤部门已经更新馆外标牌。",
    ]}
    reader = Reader([news], hits=[(headline, REPORT_URL)])

    def confirm(_, prompt, grammar, __):
        assert "事实 S2，归属 S1，消息来源 青云市文化馆" in prompt
        assert "后勤部门" not in prompt and '",2,1,"' in grammar
        return [[1, "已确认", "关键设施", "完成", 2, 1, "青云市文化馆"]]

    event = {**assessed(), "evidence": headline}
    result = recovery.recover_event(source, event, reader, confirm, 0)
    assert result["eligible"] and result["actor"] == "青云市文化馆"
    assert result["evidence"].splitlines()[0] == news["paragraphs"][1]


@pytest.mark.parametrize("text,answer", [
    ("关于松桥，另一事故地点尚未启用。", [1, "不匹配"]),
    ("青山市交通运输局事前表示，欢迎社会各界关注，重申未来展望。", [1, "无新增"]),
    ("据知情人士透露，青山市交通运输局确认道路恢复。", [1, "已确认", "关键设施", "完成", 1, 1, "青山市交通运输局"]),
    (REPORTED_FACT, [1, "已确认", "关键设施", "完成", 1, 1, "松桥大桥"]),
])
def test_different_old_anonymous_or_forged_attribution_does_not_publish(text, answer):
    reader = Reader([page(REPORT_URL, text)], hits=[(TITLE, REPORT_URL)])
    result = recovery.recover_event(article(), assessed(), reader, lambda *_: [answer], 0)
    assert not result["eligible"] and result["confirmation"] == "待补证"
    assert result["score"] == 9 and "evidence_source" not in result


def test_plan_is_not_marked_as_executed():
    announcement = "青山市交通运输局宣布，拟于明日恢复松桥大桥通行。"
    reader = Reader([page(REPORT_URL, announcement)], hits=[(TITLE, REPORT_URL)])
    result = recovery.recover_event(article(), assessed(), reader, confirms, 0)
    assert result["score"] == 9 and result["phase"] == "PLANNED"


def test_press_report_keeps_the_named_issuer_of_an_announcement():
    headline = "长林股份拟收购碧水公司55%股权"
    original = replace(article(), display=headline)
    text = "新闻社12月6日电，长林股份(000001)12月6日公告，公司拟收购碧水公司55%股权。"
    reader = Reader([{**page(REPORT_URL, text), "title": headline}], hits=[(headline, REPORT_URL)])

    def confirm(_, prompt, grammar, __):
        assert "消息来源 长林股份" in prompt and "长林股份" in grammar
        return [[1, "已确认", "企业", "宣布", 1, 1, "长林股份"]]

    event = {**assessed(), "evidence": headline}
    result = recovery.recover_event(original, event, reader, confirm, 0)
    assert result["actor"] == "长林股份" and result["phase"] == "PLANNED"
    assert result["score"] == event["score"]


@pytest.mark.parametrize(("fact", "model_phase", "expected"), [
    ("公司实控人计划自公告披露之日起六个月内增持。", "ANNOUNCED", "PLANNED"),
    ("主管部门公示了核发《生产许可证》事项。", "EFFECTIVE", "APPROVED"),
    ("主管部门公示了核发《生产许可证》事项。", "ANNOUNCED", "APPROVED"),
    ("公司已取得相关注册证书。", "UNDERWAY", "APPROVED"),
    ("院方表示，三名重症伤者病情趋稳。", "UNDERWAY", "UNDERWAY"),
])
def test_explicit_phase_keeps_one_stage_for_the_same_proof(fact, model_phase, expected):
    assert recovery.evidenced_phase(fact, model_phase) == expected


def test_unchanged_or_below_line_do_not_search_and_no_body_never_publishes():
    reader = Reader(hits=[(TITLE, REPORT_URL)])
    a = article(body=REPORTED_FACT)
    original = assessed(1)
    ready = {**assessed(), "confirmation": "原文可归属", "eligible": True}
    assert recovery.recover_event(a, original, reader, confirms, 0) is original
    assert recovery.recover_event(a, ready, reader, confirms, 0) is ready
    assert not reader.calls
    result = recovery.recover_event(article(), ready, reader, confirms, 0)
    assert not result["eligible"] and not result.get("evidence_source")
    assert result["recovery"]["checked"][0]["verdict"] == "无法读取正文"


def test_public_reader_uses_real_response_shape_and_rejects_offsite_redirect():
    requested = []

    def fetch(request):
        requested.append((request.url.host, request.url.path))
        if request.url.host == "www.bing.com":
            return httpx.Response(200, headers={"content-type": "application/rss+xml"},
                                  text=f"<rss><channel><item><title>{TITLE}</title>"
                                       f"<link>{REPORT_URL}</link></item></channel></rss>")
        if request.url.host == "search-api-web.eastmoney.com":
            payload = json.loads(request.url.params["param"])
            assert payload["keyword"] == TITLE
            value = {"result": {"cmsArticleWebOld": [{"title": TITLE, "url": ORIGINAL_URL}]}}
            return httpx.Response(200, text=f"cb({json.dumps(value)});")
        if request.url.path == "/unsafe":
            return httpx.Response(302, headers={"location": "https://127.0.0.1/root"})
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              text=f'<meta property="article:published_time" content="2026-12-06">'
                                   f"<title>{TITLE}</title><p>{REPORTED_FACT}</p>")

    with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
        reader = PublicNewsReader(client)
        deadline = time.time() + 20
        assert reader.search(TITLE, deadline) == [(TITLE, REPORT_URL), (TITLE, ORIGINAL_URL)]
        assert reader.article(REPORT_URL, deadline) == page(REPORT_URL)
        assert reader.article(REPORT_URL, deadline) == page(REPORT_URL)
        assert reader.article("https://www.news.cn/unsafe", deadline) is None
    assert requested == [("www.bing.com", "/search"), ("search-api-web.eastmoney.com", "/search/jsonp"),
                         ("www.news.cn", "/transport/bridge.html"),
                         ("www.news.cn", "/unsafe")]


def test_article_body_date_is_not_its_publication_date():
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, headers={"content-type": "text/html; charset=utf-8"},
        text="<title>最新公告</title><p>设备于2026年12月4日完成安装。</p>",
    ))
    with httpx.Client(transport=transport) as client:
        page = PublicNewsReader(client).article(REPORT_URL, time.time() + 20)
    assert page["published"] == ""


def test_rewritten_title_uses_named_shareholder_statement_and_keeps_the_limit():
    headline = "新港科技解禁前两家股东表态不减持"
    text = (
        "记者自新港科技方面获悉，有多家机构关注公司。"
        "其中，北岭产业基金明确表示本次解禁暂无减持计划。"
    )
    news = {**page(REPORT_URL, text), "title": "多家机构表示将继续持有新港科技股份"}
    reader = Reader([news], hits=[(headline, REPORT_URL)])

    def infer(_, prompt, grammar, count):
        assert count == 1 and "事实 S2，归属 S2，消息来源 北岭产业基金" in prompt
        assert "新港科技方面获悉" not in prompt and "北岭产业基金" in grammar
        return [[1, "已确认", "企业", "宣布", 2, 2, "北岭产业基金"]]

    result = recovery.recover_event(replace(article(), display=headline), assessed(2), reader, infer, 0)
    assert result["actor"] == "北岭产业基金" and result["phase"] == "PLANNED"
    assert result["eligible"] and result["urgency"] == "REGULAR"


@pytest.mark.parametrize("body,expected", [
    ("海桥配电设备已完成安装，具备调试条件。", True),
    ("据报道，海桥配电设备可能已完成安装。", False),
    ("有消息人士称，海桥配电设备已完成安装。", False),
])
def test_credited_newsroom_needs_direct_body_even_when_headline_matches(body, expected):
    title = "海桥配电设备完成安装"
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, headers={"content-type": "text/html; charset=utf-8"},
        text=f"<title>{title}</title><span>来源：新华社</span><p>{body}</p>",
    ))
    with httpx.Client(transport=transport) as client:
        news = PublicNewsReader(client).article(REPORT_URL, time.time() + 20)
    assert news["credit"] == "新华社"
    reader = Reader([news], hits=[(title, REPORT_URL)])
    result = recovery.recover_event(replace(article(), display=title), assessed(), reader,
                                    lambda *_: [[1, "已确认", "关键设施", "完成", 1, 1, "新华社"]], 0)
    assert result["eligible"] is expected
    if expected:
        assert result["phase"] == "COMPLETED" and result["evidence_source"]["credit"] == "新华社"


def test_scored_window_recovers_before_pending_and_resumes_without_search(tmp_path, monkeypatch):
    snapshot = tmp_path / "input.json"
    snapshot.write_text(json.dumps([{"id": "a", "source": "yicai", "title": TITLE, "display": TITLE,
                                     "body": TITLE + "|", "representative": True,
                                     "published_at": datetime.fromisoformat("2026-12-06T15:00:00+08:00").isoformat()}]))
    binding = {"score_version": scoring.VERSION, "snapshot_sha256": sha256(snapshot.read_bytes()).hexdigest()}
    runtime = SimpleNamespace(load_json=lambda path: json.loads(path.read_text()),
                              write_json=lambda path, value: path.write_text(json.dumps(value)),
                              ModelProcessError=RuntimeError)
    replies = iter([[[1, [["关键设施", 4, 3, 2, "宣布", 1, 1]]]],
                    [[1, [["关键设施", 4, 3, 2, "宣布", 1, 1, "松桥大桥"]]]]])

    def infer(instruction, *args):
        return confirms(instruction, *args) if instruction == recovery.INSTRUCTION else next(replies)

    monkeypatch.setattr(replay, "inference", lambda *_: infer)
    reader = Reader([page(REPORT_URL)], hits=[(TITLE, REPORT_URL)])
    started = time.time()
    outcome = replay.run_round(runtime, None, tmp_path / "run", snapshot, binding, started, started,
                               news_reader=reader)
    assert outcome["pending"] == 1 and outcome["evidence_pending"] == 0
    cleaned = runtime.load_json(tmp_path / "run" / "results.json")["a"]["cleaning"]
    assert cleaned["body_state"] == "TITLE_ONLY" and cleaned["sentences"] == []
    items = runtime.load_json(tmp_path / "run" / "pending.json")
    assert next(iter(items.values()))["event"]["evidence_source"]["url"] == REPORT_URL
    assert replay.run_round(runtime, None, tmp_path / "run", snapshot, binding, started, started,
                            news_reader=Reader())["pending"] == 1
