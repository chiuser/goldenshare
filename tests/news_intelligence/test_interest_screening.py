from src.biz.services.wealth.news_intelligence import interest_screening as agent


def no_model_facts(stage, instructions, material):
    assert stage == "interest_facts"
    return {"facts": []}


def test_formal_rate_decision_is_must_read_even_when_model_did_not_propose_it():
    news = "日本央行今日宣布，将政策利率从1.0%上调至1.25%。"
    result = agent.screen("国际快讯", news, no_model_facts, published_at="2026-09-18")

    assert result["decision"] == "KEEP"
    assert result["must_read"]
    assert [(event["kind"], event["origin"], event["evidence"]) for event in result["events"]] == [
        ("RATE_DECISION", "evidence_check", news)
    ]


def test_rate_opinion_and_unconfirmed_rate_report_do_not_trigger_must_read():
    model = lambda *_: {"facts": [{"kind": "RATE_DECISION", "refs": [1, 2]}]}
    result = agent.screen("", "美联储官员表示可能还需加息。消息人士称美联储将宣布将政策利率从2%上调至2.25%。", model)

    assert result["decision"] == "ORDINARY"
    assert not result["must_read"]


def test_policy_submission_and_approval_remain_distinct():
    submission = agent.screen("", "中共中央政治局决定修改决定稿后提请全会审议。", no_model_facts)
    approval = agent.screen("", "国务院常务会议审议通过《公共安全管理条例》。", no_model_facts)

    assert submission["decision"] == approval["decision"] == "KEEP"
    assert submission["events"][0]["policy_stage"] == "SUBMITTED"
    assert not submission["must_read"]
    assert approval["events"][0]["policy_stage"] == "APPROVED"
    assert approval["must_read"]


def test_confirmed_talks_are_extracted_from_calendar_roundup():
    result = agent.screen("假期日程", "交易所公布假期休市安排。商务部发言人表示，经双方商定，代表团将赴对方国家举行经贸磋商。",
                          no_model_facts)

    assert [(event["kind"], event["refs"]) for event in result["events"]] == [("TRADE_TALKS", [3])]


def test_repeated_headline_is_not_evidence_but_body_statement_keeps_original_number():
    headline = "两国签署安全协议"
    body = "【两国签署安全协议】两国领导人分别发言。两国在联合发布会上签署防务合作协议。"

    def model(stage, instructions, material):
        assert "【两国签署安全协议】" in material
        return {"facts": [{"kind": "DIPLOMATIC_AGREEMENT", "refs": [2, 3]}]}

    result = agent.screen(headline, body, model)
    assert [(event["refs"], event["evidence"]) for event in result["events"]] == [
        ([3], "两国在联合发布会上签署防务合作协议。"),
    ]


def test_repeated_headline_preserves_same_paragraph_actual_news():
    body = "【政策快讯】国务院常务会议审议通过《公共安全管理条例》。"
    result = agent.screen("政策快讯", body, no_model_facts)
    alternate = agent.screen("会议快讯", body, no_model_facts)

    assert result["events"][0]["evidence"] == "国务院常务会议审议通过《公共安全管理条例》。"
    assert alternate["events"][0]["evidence"] == body


def test_industry_demo_and_sector_estimate_are_observations():
    result = agent.screen("机器人商业化", "某公司发布人形机器人实景案例视频。券商估算市场规模未来可达百亿元。",
                          no_model_facts)

    assert result["decision"] == "WATCH"
    assert not result["events"]


def test_sources_from_different_facts_do_not_combine_to_invent_an_order():
    model = lambda *_: {"facts": [{"kind": "COMPANY_MILESTONE", "refs": [1, 2]}]}
    result = agent.screen("", "某企业正式宣布开门营业。另一企业的行业预估称未来订单可能达到2亿元。", model)

    assert result["decision"] == "ORDINARY"


def test_breaking_is_model_detected_but_requires_current_change_and_consequence():
    model = lambda *_: {"facts": [{"kind": "BREAKING", "refs": [1]}]}
    news = "9月17日当地突发山火，造成大面积停电。"
    current = agent.screen("", news, model, published_at="2026-09-17")
    stale = agent.screen("", news, model, published_at="2026-09-18")
    vague = agent.screen("", "今天网传突发新情况。", model, published_at="2026-09-17")

    assert current["events"][0]["breaking"]
    assert current["events"][0]["origin"] == "model_and_evidence"
    assert stale["decision"] == vague["decision"] == "ORDINARY"


def test_cross_topic_event_has_established_impact_on_payments():
    model = lambda *_: {"facts": [{"kind": "OUTSIDE_IMPACT", "refs": [1]}]}
    result = agent.screen("", "当地线路故障导致全国支付系统服务中断。", model)
    possible = agent.screen("", "暴雨可能影响支付系统。", model)

    assert result["events"][0]["topic"] == "范围外"
    assert possible["decision"] == "ORDINARY"
