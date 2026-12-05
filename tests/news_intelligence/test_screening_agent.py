from collections import deque

import pytest

from src.biz.services.wealth.news_intelligence import screening_agent as agent


def test_exact_source_mismatch_blocks_an_existing_evidence_reference():
    source = {1: "某通讯社援引知情人士称材料下月提交。"}
    claim = {"event_id": 1, "actor": "公司董事会", "speaker": "公司董事会", "via": "某通讯社", "statement": "材料下月提交",
             "status": "REPORTED", "refs": [1]}
    with pytest.raises(agent.EvidenceError, match="未出现在所引证据"):
        agent.validate_trace({"claims": [claim]}, source, [{"id": 1, "refs": [1]}])


def test_repeated_same_claim_does_not_create_independent_confirmation():
    evidence = {1: "媒体甲援引知情人士称计划延期。", 2: "媒体乙转述同一消息，知情人士称计划延期。"}
    claim = {"event_id": 1, "actor": "知情人士", "speaker": "知情人士", "via": "媒体甲", "statement": "计划延期",
             "status": "REPORTED", "refs": [1]}
    repeat = dict(claim, via="媒体乙", refs=[2])
    events = [{"id": 1, "kind": "PRODUCT_PLAN", "subject": "知情人士", "refs": [1, 2]}]
    claims = agent.validate_trace({"claims": [claim, repeat]}, evidence, events)
    assert len(claims) == 1
    brief = agent.render(claims, events)
    assert "原报道未引述当事方确认" in brief["headline"]
    assert not brief["must_read"]


def test_review_can_reject_a_plausible_quote_that_omits_the_other_party():
    event = {"kind": "SECURITY", "label": "双方消息", "refs": [2, 3]}
    checked = dict(event, id=1, decision="KEEP", subject="甲方", reason="双方发布了不同的说法")
    attack = {"event_id": 1, "actor": "甲方", "speaker": "甲方", "via": "", "statement": "击中码头",
              "status": "PARTY_CLAIM", "refs": [2]}
    intercept = {"event_id": 1, "actor": "乙方", "speaker": "乙方", "via": "", "statement": "拦截来袭目标",
                 "status": "PARTY_CLAIM", "refs": [3]}
    replies = deque([
        ("selection", {"decision": "KEEP", "reason": "冲突进展", "events": [event]}),
        ("event_review", {"events": [checked]}),
        ("trace", {"claims": [attack]}),
        ("review", {"issue": "漏掉乙方所称拦截"}),
        ("trace", {"claims": [attack, intercept]}),
        ("review", {"issue": ""}),
    ])

    def model(stage, skill, request):
        expected, response = replies.popleft()
        assert stage == expected
        assert "乙方称拦截来袭目标" in request
        return response

    result = agent.screen("最新冲突报道", "甲方称击中码头。乙方称拦截来袭目标。", model)
    assert result["decision"] == "KEEP"
    assert all("未独立证实" in sentence for sentence in result["summary"])
    assert len(result["claims"]) == 2
    assert not replies


def test_long_body_reaches_later_sections_before_deciding():
    ordinary = {"decision": "ORDINARY", "reason": "旧股价信息", "events": []}
    replies = deque([None, ordinary, ordinary])
    seen = []

    def model(stage, skill, request):
        assert stage == "selection"
        seen.append(request)
        return replies.popleft()

    result = agent.screen("股价简讯", "此前上涨。另附旧公告。", model)
    assert "另附旧公告" in seen[-1]
    assert result["decision"] == "ORDINARY"


def test_truncated_selection_retries_both_ranges_without_losing_sections():
    ordinary = {"decision": "ORDINARY", "reason": "例行行情", "events": []}
    seen = []

    def model(stage, skill, request):
        seen.append(request)
        if len(seen) == 1:
            raise agent.ModelReplyTruncated("回复受限")
        return ordinary

    result = agent.screen("行情综述", "日常行情。旧闻回顾。", model)
    assert result["decision"] == "ORDINARY"
    assert result["cases"][0]["reason"] == "初筛回复截断"
    assert [ref for case in result["cases"][1:] for ref in case["refs"]] == [1, 2, 3]


def test_single_section_with_truncated_reply_stays_pending():
    def model(stage, skill, request):
        raise agent.ModelReplyTruncated("回复受限")

    result = agent.screen("", "一段新闻。", model)
    assert result["decision"] == "VERIFY"
    assert "单段仍无法完成" in result["reason"]


def test_schema_failure_is_reported_without_retrying_all_paragraphs():
    seen = []

    def model(stage, skill, request):
        seen.append(request)
        raise agent.EvidenceError("输出无法解析")

    result = agent.screen("一则报道", "第一段。第二段。", model)
    assert result["decision"] == "VERIFY"
    assert len(seen) == 1


def test_confirmed_release_is_required_for_must_read():
    claim = {"event_id": 1, "speaker": "财政部门", "via": "", "statement": "发布全国财政数据", "refs": [1]}
    events = [{"id": 1, "kind": "MACRO_DATA", "refs": [1]}]
    assert agent.render([dict(claim, status="OFFICIAL")], events)["must_read"]
    assert not agent.render([dict(claim, status="ATTRIBUTED")], events)["must_read"]


def test_event_review_replaces_wrong_category_and_subject_before_rendering():
    initial = {"kind": "SECURITY", "label": "服务商获准进入临床", "refs": [2, 3]}
    checked = {"id": 1, "decision": "KEEP", "kind": "SECTOR_MATERIAL", "subject": "甲药企",
               "label": "甲药企候选药获准进入临床", "refs": [2], "reason": "新增临床进展"}
    claim = {"event_id": 1, "actor": "甲药企", "speaker": "甲药企", "via": "", "statement": "候选药获准进入临床",
             "status": "ATTRIBUTED", "refs": [2]}
    replies = iter([
        ("selection", {"decision": "KEEP", "reason": "初筛", "events": [initial]}),
        ("event_review", {"events": [checked]}),
        ("trace", {"claims": [claim]}),
        ("review", {"issue": ""}),
    ])

    def model(stage, skill, request):
        expected, response = next(replies)
        assert stage == expected
        if stage == "event_review":
            assert '"kind":"SECURITY"' not in request
        if stage == "trace":
            assert '"subject":"甲药企"' not in request
        if stage == "review":
            assert '"subject":"甲药企"' in request
        return response

    result = agent.screen("药物进展", "甲药企称候选药获准临床。乙服务商提供样品。", model)
    assert result["decision"] == "KEEP"
    assert result["reason"] == "行业或公司实质进展"
    assert result["events"][0]["subject"] == "甲药企"


def test_event_review_rejects_subject_unsupported_by_exact_reference():
    event = {"id": 1, "decision": "KEEP", "kind": "SECTOR_MATERIAL", "subject": "乙服务商",
             "label": "乙服务商候选药获准临床", "refs": [2], "reason": "新增临床进展"}
    evidence = {2: "甲药企称候选药获准临床。", 3: "乙服务商提供样品。"}
    with pytest.raises(agent.EvidenceError, match="主体未出现在复核证据"):
        agent.validate_event_review({"events": [event]}, evidence, {1})


def test_unreviewed_event_cannot_reuse_a_reviewed_quote():
    claim = {"event_id": 2, "refs": [2], "speaker": "甲药企", "via": "", "statement": "获准临床",
             "status": "ATTRIBUTED"}
    with pytest.raises(agent.EvidenceError, match="已复核事件证据范围外"):
        agent.validate_trace({"claims": [claim]}, {2: "甲药企称候选药获准临床。"}, [{"id": 1, "refs": [2]}])


def test_approval_subject_conflict_blocks_the_event_even_when_both_names_are_in_one_quote():
    source = {2: "乙服务商的合作伙伴甲药企宣布，其候选药获准进入临床。"}
    event = {"id": 1, "decision": "KEEP", "kind": "SECTOR_MATERIAL", "subject": "乙服务商",
             "label": "候选药获准进入临床", "refs": [2], "reason": "临床进展"}
    checked = agent.validate_event_review({"events": [event]}, source, {1})
    trace = {"event_id": 1, "actor": "甲药企", "speaker": "甲药企", "via": "", "statement": "其候选药获准进入临床",
             "status": "ATTRIBUTED", "refs": [2]}
    with pytest.raises(agent.SubjectMismatch, match="乙服务商 与独立溯源主体 甲药企"):
        agent.validate_trace({"claims": [trace]}, source, checked)


def test_subject_conflict_excludes_only_the_affected_candidate():
    early = {"kind": "SECTOR_MATERIAL", "label": "临床申请获批", "refs": [2]}
    later = {"kind": "SECTOR_MATERIAL", "label": "进入商业化", "refs": [3]}
    wrong = dict(early, id=1, decision="KEEP", subject="乙服务商", reason="临床进展")
    right = dict(later, id=2, decision="KEEP", subject="丙公司", reason="商业化进展")
    approval = {"event_id": 1, "actor": "甲药企", "speaker": "甲药企", "via": "",
                "statement": "候选药进入临床", "status": "ATTRIBUTED", "refs": [2]}
    commerce = {"event_id": 2, "actor": "丙公司", "speaker": "丙公司", "via": "",
                "statement": "另一药物进入商业化", "status": "ATTRIBUTED", "refs": [3]}
    replies = iter([
        ("selection", {"decision": "KEEP", "reason": "新进展", "events": [early, later]}),
        ("event_review", {"events": [wrong]}),
        ("event_review", {"events": [right]}),
        ("trace", {"claims": [approval]}),
        ("trace", {"claims": [commerce]}),
        ("review", {"issue": ""}),
    ])

    def model(stage, skill, request):
        expected, response = next(replies)
        assert stage == expected
        return response

    result = agent.screen("医药进展", "乙服务商合作的甲药企称候选药进入临床。丙公司称另一药物进入商业化。", model)
    assert result["decision"] == "KEEP"
    assert [event["id"] for event in result["events"]] == [2]
    assert [event["id"] for event in result["held_events"]] == [1]
    assert result["reason"] == "行业或公司实质进展"


def test_state_council_policy_approval_is_must_read_with_accurate_wording():
    # The user's accepted decision for second batch #2. The cited action is the recorded meeting approval.
    evidence = {2: "国务院常务会议审议通过《中医药传统知识保护条例》。"}
    event = {"id": 1, "decision": "KEEP", "kind": "MAJOR_POLICY", "subject": "国务院常务会议",
             "label": "审议通过中医药传统知识保护条例", "refs": [2], "policy_action": "审议通过",
             "reason": "重要政策审议通过"}
    checked = agent.validate_event_review({"events": [event]}, evidence, {1})
    claim = {"event_id": 1, "actor": "国务院常务会议", "speaker": "国务院常务会议", "via": "",
             "statement": "审议通过《中医药传统知识保护条例》",
             "status": "OFFICIAL", "refs": [2]}
    result = agent.render(agent.validate_trace({"claims": [claim]}, evidence, checked), checked)
    assert result["must_read"]
    assert result["reason"] == "重要政策进展"
    assert "审议通过" in result["headline"]
    assert "正式发布" not in result["headline"]


def test_submission_cannot_be_written_as_approval_or_trigger_must_read():
    # Third batch #2: the body says the Politburo decided to submit a revised draft to the plenum.
    evidence = {2: "中共中央政治局决定修改文件稿后提请二十届五中全会审议。"}
    event = {"id": 1, "decision": "KEEP", "kind": "MAJOR_POLICY", "subject": "中共中央政治局",
             "label": "审议通过文件稿", "refs": [2], "policy_action": "提请二十届五中全会审议",
             "reason": "重要会议进展"}
    with pytest.raises(agent.PolicyActionMismatch, match="事件表述.*不一致"):
        agent.validate_event_review({"events": [event]}, evidence, {1})
    checked = agent.validate_event_review({"events": [dict(event, label="提请二十届五中全会审议")]}, evidence, {1})
    claim = {"event_id": 1, "actor": "中共中央政治局", "speaker": "中共中央政治局", "via": "",
             "statement": "审议通过文件稿", "status": "OFFICIAL", "refs": [2]}
    with pytest.raises(agent.PolicyActionMismatch, match="溯源表述.*不一致"):
        agent.validate_trace({"claims": [claim]}, evidence, checked)
    claim["statement"] = "决定修改文件稿后提请二十届五中全会审议"
    draft = agent.render(agent.validate_trace({"claims": [claim]}, evidence, checked), checked)
    assert checked[0]["policy_stage"] == "SUBMITTED"
    assert "提请" in draft["headline"]
    assert not draft["must_read"]


def test_trace_is_limited_to_one_event_even_when_an_adjacent_source_is_known():
    evidence = {2: "甲公司发布机器人案例视频。", 3: "乙部门此前启动培训行动。"}
    event = {"id": 1, "kind": "SECTOR_MATERIAL", "subject": "甲公司", "label": "发布案例视频", "refs": [2]}
    claim = {"event_id": 1, "actor": "甲公司", "speaker": "甲公司", "via": "原文 [2]",
             "statement": "发布机器人案例视频", "status": "ATTRIBUTED", "refs": [2]}
    with pytest.raises(agent.EvidenceError, match="已复核事件证据范围外"):
        agent.validate_trace({"claims": [dict(claim, refs=[2, 3])]}, evidence, [event])
    with pytest.raises(agent.EvidenceError, match="转述出处未出现在"):
        agent.validate_trace({"claims": [dict(claim, via="乙部门")]}, evidence, [event])

    def model(stage, skill, request):
        assert "乙部门" not in request
        return {"claims": [claim]} if stage == "trace" else {"issue": ""}

    result = agent.trace_event(event, evidence, model, "", "", [])
    assert result == [dict(claim, via="")]
