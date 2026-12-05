from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import re

from .screening_agent import (EvidenceError, ModelReplyTruncated, evidence_sections,
                              evidence_text, load_skill, locate, normalize, policy_stage)


PROFILE_VERSION = "six-interests-v1"
FORMAL_FALLBACK = frozenset({"POLITICAL_DECISION", "DIPLOMATIC_AGREEMENT", "TRADE_TALKS", "TRADE_MEASURE",
                             "POLICY_ACTION", "RATE_DECISION", "MACRO_RELEASE", "INDUSTRY_OBSERVATION"})


@dataclass(frozen=True)
class Rule:
    topic: str
    reason: str
    checks: tuple[str, ...]
    must_read: bool = False


AUTHORITY = r"国务院|中共中央|国家.{0,8}(?:总局|委员会)|财政部|商务部|证监会|人民银行|央行|联储|交易所"
MAJOR_CENTRAL_BANK = r"(^|[，。；\s])央行|人民银行|美联储|欧洲央行|日本央行|英国央行|加拿大央行"
FORMAL = r"宣布|决定|正式发布|正式公布|通报|签署|达成一致|已生效|下发|审议通过"
INTEREST_RULES = {
    "POLITICAL_DECISION": Rule("政治", "重要会议决定、任免或查处", (
        r"中共中央政治局|全国人大常委会|中央纪委国家监委|国务院|议会|国会|选举委员会",
        r"决定.{0,48}(?:召开|提请|免去|任命)|提请.{0,32}审议|正式任命|立案审查调查|公布.{0,12}选举结果",
    )),
    "DIPLOMATIC_AGREEMENT": Rule("政治", "国际安全或外交协议已签署", (
        r"签署|达成", r"(?:安全|防务|外交|停战|双边合作).{0,10}(?:协议|协定|条约)|(?:协议|协定|条约).{0,10}(?:安全|防务|外交)",
    )),
    "CONFLICT_CHANGE": Rule("战争军事", "战事或停火出现实质变化", (
        r"停火协议.{0,6}(?:生效|破裂)|达成停火协议|开辟新战线|首次越境|封锁.{0,12}(?:航道|海峡)|(?:航道|海峡).{0,12}(?:关闭|停航)",
    )),
    "TRADE_TALKS": Rule("国际贸易", "双方公布重要经贸磋商安排或结果", (
        r"发言人|商务部|双方商定|正式宣布|联合声明|谈判代表", r"经贸磋商|贸易谈判|经贸谈判",
        r"决定|商定|举行|启动|达成|公布|结束",
    )),
    "TRADE_MEASURE": Rule("国际贸易", "关税、制裁或出口措施有具体变化", (
        r"关税|制裁|出口管制|出口禁令|贸易协定", FORMAL + r"|同意延长|达成协议",
        r"延长|取消|加征|下调|上调|实施|限制|扩大|签署|生效",
    )),
    "POLICY_ACTION": Rule("国家政策", "重要政策有可核对的正式进展", (
        AUTHORITY, r"条例|决定稿|法案|管理办法|规划|法律|政策",
    )),
    "RATE_DECISION": Rule("资本市场", "重要央行正式调整利率", (
        MAJOR_CENTRAL_BANK, r"宣布|决定|将政策利率从", r"(?:加息|降息)[：:\s]*\d+|(?:基准|政策|目标)利率.{0,24}(?:上调|下调|提高|降低)|(?:上调|下调|提高|降低).{0,14}利率",
        r"\d+(?:\.\d+)?\s*[%％]|\d+\s*个?基点",
    ), True),
    "MACRO_RELEASE": Rule("资本市场", "权威机构发布重要宏观数据", (
        AUTHORITY + r"|统计局", r"发布|公布|数据显示", r"国内生产总值|\bGDP\b|消费者价格指数|\bCPI\b|全国一般公共预算|全国.{0,8}就业",
        r"\d+(?:\.\d+)?\s*(?:[%％]|亿元|万人)",
    ), True),
    "MARKET_RULE": Rule("资本市场", "市场交易制度有实质变化", (
        r"证监会|交易所|监管机构", FORMAL, r"交易机制|交易制度|交易规则|交易费率|上市规则",
    )),
    "MARKET_DISRUPTION": Rule("资本市场", "异常事件直接影响市场交易", (
        r"熔断|暂停交易|临时停市|交易中断|紧急停盘", r"触发|发生|宣布|已|中断|决定",
    )),
    "COMPANY_MILESTONE": Rule("产业企业", "企业披露有规模或交易对象的实体进展", (
        r"公告|披露|确认|正式宣布|签署|公布", r"订单|交付|投产|收购|并购|批量供货|净利润|营业收入",
        r"\d+(?:\.\d+)?\s*(?:亿|万|台|套|[%％])|中标|交割完成|签署正式.{0,10}(?:合同|协议)",
    )),
    "INDUSTRY_REPORT": Rule("产业企业", "行业机构公布可核对的新行业数据", (
        r"行业协会|产业协会|研究院|统计局|研究机构", r"发布|公布", r"报告|统计|调查", r"\d+(?:\.\d+)?\s*(?:[%％]|亿元|万吨|万台)",
    )),
    "INDUSTRY_OBSERVATION": Rule("产业企业", "企业案例、行业估算或商业验证线索", (
        r"案例视频|实景案例|模式验证|市场规模.{0,32}(?:测算|估算)|(?:测算|估算).{0,32}市场规模",
    )),
    "BREAKING": Rule("突发", "当期发生意外变化并已造成实质影响", (
        r"突发|突然|紧急|首次越境|失控|爆炸|地震|火灾|决堤|大规模故障",
        r"人员伤亡|\d+人(?:遇难|死亡)|停航|港口关闭|大面积停电|交易中断|支付中断|关键设施停运",
    )),
    "OUTSIDE_IMPACT": Rule("范围外", "范围外事件已影响支付、交易或关键设施", (
        r"支付系统|金融交易|市场交易|电网|港口|航道|能源供应|关键设施|关键产业链",
        r"已经中断|服务中断|被迫停运|宣布关闭|.已停航|交易中断|停止运行",
    )),
}

_JSON_KIND = " | ".join(json.dumps(json.dumps(kind)) for kind in INTEREST_RULES)
GRAMMAR = r'''
root ::= "{\"facts\":[" (fact ("," fact)*)? "]}"
fact ::= "{\"kind\":" kind ",\"refs\":[" num ("," num)* "]}"
num ::= [1-9] [0-9]*
''' + f"kind ::= {_JSON_KIND}\n"


def current_change(text: str, published_at: str | None) -> bool:
    if not published_at:
        return False
    day = date.fromisoformat(published_at[:10])
    tagged = re.findall(r"(?:(\d{1,2})月)?(\d{1,2})日", text)
    if tagged:
        date_hits = {(int(month) if month else day.month, int(number)) for month, number in tagged}
        return date_hits == {(day.month, day.day)}
    return bool(re.search(r"刚刚|今日|今天|今晨|当日", text))


def check_evidence(kind: str, text: str, published_at: str | None) -> dict | None:
    rule = INTEREST_RULES[kind]
    if not all(re.search(check, text, re.I) for check in rule.checks):
        return None
    if re.match(r"(?:此前|原定|回顾|早在)", text) and kind != "INDUSTRY_OBSERVATION":
        return None
    attributed = bool(re.search(r"(?:据悉|据传|据报道|消息人士|知情人士|媒体称|尚待确认|未获确认)", text))
    if attributed and kind in {"RATE_DECISION", "MACRO_RELEASE", "POLICY_ACTION", "DIPLOMATIC_AGREEMENT",
                              "TRADE_MEASURE", "BREAKING", "OUTSIDE_IMPACT"}:
        return None
    if kind == "DIPLOMATIC_AGREEMENT" and re.search(r"(?:拟|有望|或将|预计|计划|将与)[^。；]*?签署", text):
        return None
    if kind == "RATE_DECISION" and re.search(r"(?:可能|预计|尚不|有望|提议)[^。；]*?(?:加息|降息|调整利率)", text):
        return None
    if kind == "BREAKING" and (not current_change(text, published_at) or "持续发生" in text):
        return None
    stage = policy_stage(text) if kind in {"POLITICAL_DECISION", "POLICY_ACTION"} else None
    if kind == "POLICY_ACTION" and not stage:
        return None
    must_read = rule.must_read or (kind == "POLICY_ACTION" and stage in {"APPROVED", "PUBLISHED"})
    return {"kind": kind, "topic": rule.topic, "reason": rule.reason, "evidence": text, "policy_stage": stage,
            "must_read": must_read, "breaking": kind == "BREAKING", "observed": kind == "INDUSTRY_OBSERVATION"}


def screen(title: str, body: str, model, *, published_at: str | None = None, source: str = "") -> dict:
    sections = evidence_sections(title, body)
    materials = {ref: value for ref, value in sections.items() if not title or ref != 1}
    repeated = re.match(r"^【([^】]+)】\s*", materials.get(2, "")) if title else None
    if repeated and normalize(repeated[1]) == normalize(title):
        lead = materials.pop(2)[repeated.end():].strip()
        if lead:
            materials[2] = lead
    instruction = load_skill("news-selection").split("\n## 关注规则事实提取\n", 1)[1].strip()
    audits = []
    selected_by_model = set()
    errors = []

    def scan(part: dict[int, str]) -> None:
        try:
            result = model("interest_facts", instruction, evidence_text(part))
        except ModelReplyTruncated:
            result = None
        except EvidenceError as error:
            errors.append(str(error))
            return
        if result is None:
            ids = list(part)
            middle = len(ids) // 2
            if not middle:
                errors.append("单个片段的事实提取未完成")
                return
            audits.append({"stage": "interest_split", "refs": ids})
            scan({ref: part[ref] for ref in ids[:middle]})
            scan({ref: part[ref] for ref in ids[middle:]})
            return
        audits.append({"stage": "interest_facts", "refs": list(part), "result": result})
        for fact in result["facts"]:
            try:
                locate(fact["refs"], part)
            except EvidenceError as error:
                errors.append(str(error))
            else:
                selected_by_model.add((fact["kind"], tuple(sorted(fact["refs"]))))

    if sections:
        scan(sections)
    proposed = {(kind, ref) for kind, refs in selected_by_model for ref in refs if ref in materials}
    checks = proposed | {(kind, ref) for kind in FORMAL_FALLBACK for ref in materials}
    events = []
    seen = set()
    for kind, ref in sorted(checks, key=lambda pair: (pair[1], pair[0])):
        if ref in seen:
            continue
        event = check_evidence(kind, materials[ref], published_at)
        if event is None:
            continue
        if event["observed"]:
            events.append({**event, "refs": [ref], "source": source, "origin": "evidence_check"})
            continue
        origin = "model_and_evidence" if (kind, ref) in proposed else "evidence_check"
        events.append({**event, "refs": [ref], "source": source, "origin": origin})
        seen.add(ref)
    kept = [event for event in events if not event["observed"]]
    kept.sort(key=lambda event: (not event["must_read"], not event["breaking"], event["refs"]))
    observed = [event for event in events if event["observed"]][:1]
    if kept:
        decision, reason = "KEEP", kept[0]["reason"]
    elif observed:
        decision, reason = "WATCH", observed[0]["reason"]
    elif errors or not materials:
        decision, reason = "VERIFY", errors[0] if errors else "未取得可核对正文"
    else:
        decision, reason = "ORDINARY", "正文未出现满足关注、突发或范围外规则的变化"
    return {"decision": decision, "reason": reason, "must_read": any(event["must_read"] for event in kept),
            "events": kept, "observed_events": observed, "extraction_errors": errors,
            "profile_version": PROFILE_VERSION, "cases": audits, "evidence": sections}
