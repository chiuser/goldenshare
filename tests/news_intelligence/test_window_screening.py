import pytest

from src.biz.services.wealth.news_intelligence import window_screening as screen
from src.biz.services.wealth.news_intelligence.screening_agent import ModelReplyTruncated


def item(number, body, title="新闻", *, published_at="2026-12-02T17:15:00+08:00"):
    return screen.Article.from_row(number, {
        "id": str(number), "source": "测试稿", "title": title, "display": title,
        "body": body, "published_at": published_at, "representative": True,
    })


def test_ordinary_stock_movement_does_not_mask_another_event():
    routine = item(1, "甲公司盘前跌4%，成交量增加。", "甲公司盘前跌4%")
    compound = item(2, "甲公司盘前跌4%。央行宣布利率下调25个基点。", "甲公司盘前跌4%")
    assert screen.candidates_for_review(routine, [])[0] == "rule"
    assert screen.candidates_for_review(compound, [])[0] == "qwen"


def test_published_policy_and_submission_have_different_pending_keys():
    title = "基础防灾新规"
    published = item(1, "国务院正式发布《关于完善基础防灾的条例》。", title)
    submitted = item(2, "国务院将《关于完善基础防灾的条例》提请有关部门审议。", title)
    alternatives = item(3, "国务院尚未发布《关于完善基础防灾的条例》。", title)
    official, = screen.formal_events(published)
    proposal, = screen.formal_events(submitted)
    assert (official["urgency"], official["phase"]) == ("MUST_READ", "PUBLISHED")
    assert (proposal["urgency"], proposal["phase"]) == ("REGULAR", "SUBMITTED")
    assert official["event_key"] == proposal["event_key"]
    assert screen.pending_key(official) != screen.pending_key(proposal)
    assert not screen.formal_events(alternatives)


def test_tribute_title_is_checked_against_company_announcement():
    article = item(1, "12月2日，甲投资公司宣布，公司荣誉董事长李某于昨日离世。"
                      "协会致敬这位传奇投资人。", "投资界悼念李某")
    assert screen.candidates_for_review(article, [])[0] == "qwen"
    event, = screen.verify_model_events(article, [("LEADERSHIP_LOSS", 1)])
    assert event["urgency"] == "IMPORTANT"
    assert event["actor"] == "甲投资公司"
    assert event["phase"] == "ANNOUNCED"
    rumor = item(2, "匿名消息人士称，该投资公司荣誉董事长李某已离世。同行称其是传奇投资人。")
    assert not screen.verify_model_events(rumor, [("LEADERSHIP_LOSS", 1)])


def test_new_rescue_is_important_and_retelling_is_not_breaking():
    timely = item(1, "货船当天在海港附近沉没。12名船员失踪。报道援引港口负责人消息说，当地正在进行救援。")
    historical = item(2, "货船11月13日在海港附近沉没。12名船员当时失踪。报道援引港口负责人消息说，当时正在进行救援。")
    event, = screen.verify_model_events(timely, [("PUBLIC_INCIDENT", 1)])
    assert (event["urgency"], event["phase"]) == ("IMPORTANT", "RESCUE_ONGOING")
    assert not screen.verify_model_events(historical, [("PUBLIC_INCIDENT", 1)])


def tunnel_report(deaths=26):
    # Rephrased from the official Dec 5 timeline: notice, fire, toll, then the investigation.
    return (
        "宁德市吉坑隧道应急处置指挥部发布沈海高速吉坑隧道事故通报。"
        "12月5日0时，沈海高速宁鼎段吉坑隧道内一辆牵引车起火。"
        f"截至14时，事故造成{deaths}人死亡、10人受伤。"
        "受伤人员在医院治疗，事故原因正在调查。"
    )


def tunnel_item(body, number=15):
    return item(number, body, "沈海高速隧道事故5人被公安机关控制", published_at="2026-12-05T18:48:33+08:00")


@pytest.mark.parametrize("deaths", [10, 26])
def test_official_road_casualty_confirmation_is_important_after_rescue(deaths):
    article = tunnel_item(tunnel_report(deaths))
    event, = screen.verify_model_events(article, [("PUBLIC_INCIDENT", 2)])
    assert (event["urgency"], event["phase"]) == ("IMPORTANT", "CASUALTIES_CONFIRMED")
    assert event["actor"] == "宁德市吉坑隧道应急处置指挥部"
    assert event["refs"] == [1, 2, 3]
    assert f"{deaths}人死亡、10人受伤" in event["evidence"]
    assert "责任" not in event["evidence"]
    assert screen.verify_model_events(article, [("PUBLIC_INCIDENT", 3)]) == [event]
    assert not screen.verify_model_events(article, [("PUBLIC_INCIDENT", 4)])
    direct, = screen.formal_events(article)
    assert screen.pending_key(direct) == screen.pending_key(event)


def test_road_toll_word_order_does_not_create_two_alerts_for_the_same_fact():
    first, = screen.formal_events(tunnel_item(tunnel_report()))
    second, = screen.formal_events(tunnel_item(tunnel_report().replace("26人死亡", "死亡26人"), number=16))
    assert screen.pending_key(first) == screen.pending_key(second)


@pytest.mark.parametrize(("old", "new"), [
    ("吉坑隧道事故通报", "另一隧道事故通报"),
    ("吉坑隧道应急处置指挥部发布", "吉坑隧道网民转述"),
    ("事故造成26人死亡", "网传事故造成26人死亡"),
    ("牵引车起火", "牵引车起火演练"),
    ("事故造成26人死亡", "另一起事故造成26人死亡"),
    ("12月5日0时", "12月1日0时"),
    ("12月5日0时", "2025年12月5日0时"),
    ("事故造成26人死亡", "事故造成9人死亡"),
])
def test_road_casualty_gate_keeps_official_attribution_date_and_event_link(old, new):
    article = tunnel_item(tunnel_report().replace(old, new))
    assert not screen.verify_model_events(article, [("PUBLIC_INCIDENT", 2)])
    assert not screen.formal_events(article)


def test_batch_refuses_cross_item_ref_and_retains_each_valid_retry():
    members = {5: {1: "新闻甲"}, 8: {4: "新闻乙"}}
    replies = iter([[[5, [[16, 4]]], [8, []]], [[5, []]], [[8, [[11, 4]]]]])
    output = list(screen.extract_batches(members, lambda *_: next(replies)))
    assert output == [({5: []}, [], {5: {1: "新闻甲"}}),
                      ({8: [("COMPANY_MILESTONE", 4)]}, [], {8: {4: "新闻乙"}})]


def test_single_article_split_preserves_sections_and_reports_unresolved():
    calls = 0

    def infer(*_):
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        if calls == 2:
            return [[1, [[1, 1]]]]
        raise ModelReplyTruncated("reply exceeded")

    items = list(screen.extract_batches({1: {1: "新闻甲", 3: "新闻乙"}}, infer))
    assert items == [({1: [("POLITICAL_DECISION", 1)]}, [], {1: {1: "新闻甲"}}),
                     ({}, [(1, [3])], {1: {3: "新闻乙"}})]


def test_single_fund_halt_stays_ordinary_with_normal_resumption():
    article = item(1, "纳斯达克ETF因溢价将于开市停牌，10:30起复牌，停牌期间赎回业务照常办理。",
                   "纳斯达克ETF因高溢价临时停牌")
    assert screen.candidates_for_review(article, [])[0] == "rule"
    assert not screen.verify_model_events(article, [("MARKET_DISRUPTION", 1)])


def test_direct_policy_preserves_previous_state_council_must_read():
    article = item(1, "国务院常务会议审议通过《中医药传统知识保护条例》。")
    event, = screen.formal_events(article)
    assert (event["urgency"], event["phase"]) == ("MUST_READ", "APPROVED")


def test_rescue_with_number_after_missing_keeps_named_source_and_partial_status():
    article = item(1, "一艘散货船当天在安扎利港附近沉没。此前据报失踪的15名船员中，已有部分船员获救。"
                      "报道援引吉兰省港口与海事组织负责人消息说，继续搜救失踪船员。")
    event, = screen.formal_events(article)
    assert (event["urgency"], event["phase"], event["actor"]) == (
        "IMPORTANT", "RESCUE_ONGOING", "吉兰省港口与海事组织",
    )


def test_batch_grammar_limits_refs_for_each_article():
    wire = screen.grammar({81: {2: "正文"}, 82: {1: "正文", 3: "后文"}})
    assert 'ref-81 ::= "2"\n' in wire
    assert 'ref-82 ::= "1" | "3"\n' in wire
    assert 'fact-82 ::= "[" kind "," ref-82 "]"' in wire
