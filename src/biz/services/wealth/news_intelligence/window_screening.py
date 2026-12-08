"""Rule-first screening for a bounded window of news briefs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import re

from .cleaning import CleanedArticle, clean_article
from .interest_screening import INTEREST_RULES, check_evidence
from .screening_agent import EvidenceError, normalize, policy_stage


POLICY_ACTOR = r"中共中央办公厅[、，和及]国务院办公厅|中办[、，和及]国办|国务院(?:办公厅)?|全国人大常委会|最高人民法院|最高人民检察院"
POLICY_DOCUMENT = (
    r"《([^《》]+(?:意见|条例|办法|规划|决定|方案|司法解释|法律|指引|规则))》"
    r"|(关于[^《》。，；：,;\n]+?(?:意见|条例|办法|规划|决定|方案|司法解释))"
)
BENCHMARK = r"富时(?:罗素|中国)|MSCI|明晟|标普道琼斯|中证指数|恒生指数公司"
DEFENSE = r"国防部|国防军|国防研究发展局|导弹防御组织"
ACCIDENT = r"沉没|倾覆|坠毁|地震|火灾|爆炸|决堤"
ROAD_ACCIDENT = rf"{ACCIDENT}|起火|着火|相撞|碰撞|追尾|侧翻|翻车"
ROAD_LOCATION = re.compile(
    r"(?P<road>[\u4e00-\u9fff]{2,8}(?:高速|[国省]道))(?:公路)?"
    r"(?:[\u4e00-\u9fff]{1,8}段)?(?P<tunnel>[\u4e00-\u9fff]{2,8}隧道)?"
)
CASUALTY_NOTICE = re.compile(
    r"(?P<actor>[^，。；：\n]+?(?:应急处置指挥部|应急管理局|公安局|消防救援[总支]队))"
    r"(?:发布[^。；]*通报|通报)"
)
ROAD_DEATHS = re.compile(
    r"(?:造成|导致|致)[^。；]{0,35}?"
    r"(?:(?P<count>[1-9]\d*)\s*人(?:死亡|遇难)|(?:死亡|遇难)\s*(?P<count_after>[1-9]\d*)\s*人)"
)
# Editorial trigger derived from article 3 of the production-safety accident regulation.
MAJOR_ROAD_DEATH_TOLL = 10
CASUALTIES = (r"(?:[1-9]\d*名|多名|多人|数十人)[^。]{0,20}(?:失踪|遇难|死亡|被困)"
              r"|(?:失踪|遇难|死亡|被困)的[1-9]\d*名[^，。]{1,12}|大范围(?:停运|中断)")
PUBLIC_REPORT = r"通报|援引[^。]{0,45}(?:负责|组织|部门)|海事组织|据[^。]{0,22}(?:消防|警察|海事|港口|应急)"
STAKEHOLDER = r"董事(?:会)?长|创始人|首席执行官|实控人"
DEATH = r"去世|离世|逝世|不幸身亡"
ANONYMOUS = r"消息人士|据传|传闻|匿名|知情人士|交易员称|知情交易|尚未确认"
MATERIAL_SIGNALS = re.compile(
    rf"{POLICY_ACTOR}|{BENCHMARK}|{DEFENSE}|{ACCIDENT}|{DEATH}|{ANONYMOUS}|"
    r"航班.{0,16}停飞|航道.{0,16}(?:关闭|停航)|关键设施|停火|封锁|撤军|"
    r"出口管制|关税|制裁|发布.{0,20}(?:条例|法案|政策|司法解释)|"
    r"央行|联储|GDP|消费者价格指数|熔断|交易系统|支付系统|"
    r"签署|拟收购|收购.{0,12}股权|重大资产重组.{0,6}(?:获批|通过)|"
    r"上调.{0,22}(?:指引|预期)|下调.{0,22}(?:指引|预期)|"
    r"实控人.{0,9}(?:变更|易主|被查)|明确(?:扩产|投产)|投产|产能|"
    r"立案告知书|立案调查|补助|核准|获批|首次.{0,8}(?:飞行|试验)",
    re.I,
)
ROUTINE = (
    (r"回购|增持公司股份|增持不低于|累计增持", "常规回购或增持"),
    (r"股票交易异常波动.{0,16}(?:无|不存在)应披露", "异动例行披露"),
    (r"涨幅榜|跌幅榜|创下52周|盘前(?:股价)?(?:涨|跌)|股价盘前", "例行行情"),
    (r"交易所信息显示.{0,45}持股比例", "例行持股变动"),
    (r"基金.{0,36}(?:溢价|净值|持有人大会)|(?:ETF|LOF).{0,32}(?:溢价|停牌)", "单只基金交易安排"),
    (r"目标价|使用.{0,24}闲置募集资金购买|获得.{0,24}集体.{0,10}嘉奖", "常规点评、理财或内部表彰"),
)
OLD_DATE = r"(?:此前|去年|原定|回顾|早在)|\d{1,2}月\d{1,2}日发生的"
MARKET_RANKING = r"盘前|截至收盘|涨幅榜|跌幅榜|52周"

KINDS = (
    "POLITICAL_DECISION", "DIPLOMATIC_AGREEMENT", "CONFLICT_CHANGE", "TRADE_TALKS",
    "TRADE_MEASURE", "POLICY_ACTION", "RATE_DECISION", "MACRO_RELEASE", "MARKET_RULE",
    "MARKET_DISRUPTION", "COMPANY_MILESTONE", "INDUSTRY_REPORT", "BREAKING",
    "OUTSIDE_IMPACT", "PUBLIC_INCIDENT", "LEADERSHIP_LOSS",
)
INSTRUCTION = (
    "逐条找新事实。#是新闻号，S是正文句号，两者不要混用。"
    "每条都输出[新闻号,[[类型号,句号],...]]，无新事实用空数组。"
    "例：#81的S2是正式政策，#82全是普通行情，输出[[81,[[6,2]]],[82,[]]]。\n"
    "1政治决定 2外交协议 3战事停火或军事里程碑 4正式经贸磋商 5关税制裁管制 "
    "6正式政策 7央行利率 8重要宏观数据 9交易制度或指数调整 10交易实质中断 "
    "11企业完成或披露重大经营变化 12产业数据 13突发实质冲击 14跨领域基础服务受损 "
    "15已确认重大伤亡或正在搜救的人员事故 16企业正式公布重要领导人身故。\n"
    "行情、回购、单基金临停、宣传、旧闻、预测通常用空数组。"
    "找真正的变化，引用写有该事实的S句号。"
)


@dataclass(frozen=True)
class Article:
    number: int
    id: str
    published_at: str
    source: str
    display: str
    representative: bool
    sections: dict[int, str]
    original_url: str | None = None
    title_only: bool = False
    cleaned: CleanedArticle | None = None

    @classmethod
    def from_row(cls, number: int, row: dict) -> Article:
        cleaned = clean_article(row["title"], row["body"], row["source"] or "")
        return cls(number, row["id"], row["published_at"], row["source"] or "",
                   cleaned.display_title or "", row["representative"],
                   {sentence.number: sentence.text for sentence in cleaned.sentences},
                   row.get("original_url"), cleaned.body_state == "TITLE_ONLY", cleaned)

    @property
    def section_headings(self):
        headings = {block.number + 1: (block.heading_number, block.text)
                    for block in self.cleaned.blocks if block.heading_number is not None}
        return {sentence.number: headings[sentence.block_number] for sentence in self.cleaned.sentences
                if sentence.block_number in headings}

    @property
    def byline(self) -> str:
        return "\n".join(self.sections.values())


def make_event(kind, evidence, refs, urgency, phase, actor=None, key=None, confirmation="报道载明"):
    return {"kind": kind, "evidence": evidence, "refs": refs, "urgency": urgency,
            "phase": phase, "actor": actor, "event_key": key, "confirmation": confirmation}


def formal_events(article: Article) -> list[dict]:
    events = {}
    for ref, sentence in article.sections.items():
        actor = re.search(POLICY_ACTOR, sentence)
        document = re.search(POLICY_DOCUMENT, sentence)
        stage = policy_stage(sentence)
        if actor and document and stage and actor.start() < document.start() and not re.search(ANONYMOUS, sentence):
            broad = re.match(r"中共中央办公厅|中办|国务院|全国人大常委会|最高人民法院|最高人民检察院", actor[0])
            urgency = "MUST_READ" if broad and stage in {"APPROVED", "PUBLISHED"} else "REGULAR"
            key = normalize(document[1] or document[2])
            events[key] = make_event("POLICY_ACTION", sentence, [ref], urgency, stage, actor[0], key,
                                     "报道载明正式动作")
            continue
        if re.search(BENCHMARK, sentence, re.I) and re.search(
            r"公布.{0,45}(?:指数.{0,24}调整|指数.{0,24}审核|指数系列)|指数.{0,12}纳入.{0,130}剔除", sentence
        ) and not re.search(ANONYMOUS, sentence):
            provider = re.search(BENCHMARK, sentence, re.I)[0]
            if re.search(r"富时中国(?:A50|指数系列)", sentence):
                provider = "富时罗素"
                key = "富时中国指数系列调整:" + article.published_at[:10]
                events[key] = make_event("BENCHMARK_CHANGE", sentence, [ref], "IMPORTANT", "ANNOUNCED",
                                         provider, key, "指数供应商公布")
                continue
        military = re.search(r"“([^”]+)”[^。]{0,25}(?:首次飞行测试|首飞试验|第一次飞行测试)", sentence)
        if military and re.search(DEFENSE, sentence) and re.search(r"宣布[^。]{0,60}(?:成功|完成)", sentence):
            actor_name = re.search(r"[\u4e00-\u9fff]{1,8}国防部", sentence)
            key = f"首飞:{normalize(military[1])}"
            events[key] = make_event("MILITARY_MILESTONE", sentence, [ref], "IMPORTANT", "TEST_COMPLETED",
                                     actor_name[0] if actor_name else "国防部门", key, "国防部门宣布")
            continue
        for kind in ("POLITICAL_DECISION", "DIPLOMATIC_AGREEMENT", "TRADE_TALKS",
                     "TRADE_MEASURE", "RATE_DECISION", "MACRO_RELEASE"):
            if re.search(OLD_DATE, sentence) or re.search(ANONYMOUS, sentence):
                continue
            event = checked_interest(kind, sentence, ref, article)
            if event and (event["urgency"] != "REGULAR" or kind in {
                "POLITICAL_DECISION", "DIPLOMATIC_AGREEMENT", "TRADE_TALKS", "TRADE_MEASURE",
            }):
                events[(kind, ref)] = event
    # These two sensitive types require attributed, traceable text even if the model omits them.
    independent = [(kind, ref) for ref, sentence in article.sections.items()
                   for kind, pattern in (("PUBLIC_INCIDENT", ROAD_ACCIDENT), ("LEADERSHIP_LOSS", DEATH))
                   if re.search(pattern, sentence)]
    for event in verify_model_events(article, independent):
        events[event["event_key"]] = event
    return [{**event, "origin": "rule"} for event in events.values()]


def checked_interest(kind, sentence, ref, article):
    checked = check_evidence(kind, sentence, article.published_at)
    if not checked or checked["observed"]:
        return None
    stage = checked["policy_stage"] or "REPORTED"
    urgency = "REGULAR"
    actor = None
    if kind in {"RATE_DECISION", "MACRO_RELEASE"}:
        named = re.search(r"[^，。、；：\s]{0,8}(?:央行|人民银行|美联储|联储|统计局|财政部)", sentence)
        if (not named or re.search(r"预计|预期|市场人士|可能|假设|上一次|或将|尚待|维持|此前", sentence)
                or not re.search(r"公布|发布|宣布|决议|决定", sentence)):
            return None
        urgency, stage, actor = "MUST_READ", "ANNOUNCED", named[0]
    elif kind in {"BREAKING", "OUTSIDE_IMPACT", "MARKET_DISRUPTION", "CONFLICT_CHANGE", "TRADE_MEASURE"}:
        if re.search(r"有权申请|溢价|临停|拟|若|假如|可能|将考虑|否认", sentence):
            return None
        if re.search(r"通报|宣布|航道.{0,8}关闭|停火协议.{0,6}(?:生效|破裂)|正式实施|已生效|双方.{0,8}达成", sentence):
            urgency, stage = "IMPORTANT", "CONFIRMED_CHANGE"
    elif kind == "POLICY_ACTION" and checked["must_read"]:
        # Formal nationwide directives are accepted by formal_events with a named issuer and document.
        return None
    return make_event(kind, sentence, [ref], urgency, stage, actor)


def candidates_for_review(article: Article, events: list[dict]) -> tuple[str, str]:
    body, title = article.byline, article.display
    if not body:
        return "rule", "无可核对正文"
    if events:
        # The same policy text may contain many detailed provisions; retain it as one dated act.
        if (len(events) == 1 and events[0]["kind"] == "POLICY_ACTION"
                and normalize(events[0]["event_key"]) in normalize(body)
                and not re.search(rf"{DEATH}|{ACCIDENT}|{BENCHMARK}|{DEFENSE}|熔断|停火", title)):
            return "rule", "原文明确具名机关、文件和动作"
        if len(article.sections) == 1:
            return "rule", "原文只有一个可核对的正式动作"
        return "qwen", "正式动作已取证，复核正文有无其他事件"
    if re.search(r"单只|基金|ETF|LOF", title, re.I) and re.search(r"正常|10[:：]30起复牌|照常办理", body):
        if not MATERIAL_SIGNALS.search(body):
            return "rule", "具备正常复牌或赎回信息的单只基金例行安排"
    for pattern, reason in ROUTINE:
        if re.search(pattern, f"{title}\n{body}", re.I):
            review_text = re.sub(r"(?:不|未)(?:存在|筹划|发生)[^。；\n]{0,20}重大资产重组", "", body)
            if not MATERIAL_SIGNALS.search(review_text):
                return "rule", reason
    return "qwen", "检查其他变化或来源、阶段存疑的候选"


def priority(article: Article) -> int:
    body = article.byline
    if re.search(rf"{DEATH}|{ACCIDENT}|{PUBLIC_REPORT}|{DEFENSE}|{BENCHMARK}|航班.{0,16}停飞|熔断|停火|央行", body):
        return 0
    return 1 if MATERIAL_SIGNALS.search(body) else 2


def result(events, route, reason, unresolved=False):
    if events:
        decision = "KEEP"
    elif unresolved or reason == "无可核对正文":
        decision = "VERIFY"
    else:
        decision = "ORDINARY"
    return {"route": route, "decision": decision, "reason": reason,
            "events": events, "unresolved": unresolved}


def grammar(members: dict[int, dict[int, str]]) -> str:
    root = [f'{json.dumps(f"[{number},")} facts-{number} "]"' for number in members]
    lines = ['root ::= "[" ' + ' "," '.join(root) + ' "]"',
             f'kind ::= {" | ".join(json.dumps(str(i)) for i in range(1, len(KINDS) + 1))}']
    for number, sections in members.items():
        choices = " | ".join(json.dumps(str(ref)) for ref in sections)
        max_facts = max(2, len(sections))
        lines.extend((
            f'facts-{number} ::= "[" (fact-{number} ("," fact-{number}){{0,{max_facts - 1}}})? "]"',
            f'fact-{number} ::= "[" kind "," ref-{number} "]"',
            f'ref-{number} ::= {choices}',
        ))
    return "\n".join(lines) + "\n"


def validated(response, members):
    if not isinstance(response, list) or len(response) != len(members):
        raise EvidenceError("合批新闻有缺项")
    checked = {}
    for row, (number, sections) in zip(response, members.items(), strict=True):
        if not isinstance(row, list) or len(row) != 2 or type(row[0]) is not int or row[0] != number or not isinstance(row[1], list):
            raise EvidenceError("合批新闻编号有误")
        if any(not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int
               or type(pair[1]) is not int or not 1 <= pair[0] <= len(KINDS) or pair[1] not in sections
               for pair in row[1]):
            raise EvidenceError("模型引用无效或超出同一条新闻")
        checked[number] = list(dict.fromkeys((KINDS[kind - 1], ref) for kind, ref in row[1]))
    return checked


def extract_batches(members, infer, *, instruction=INSTRUCTION, encode=grammar, decode=validated, headings=None):
    """Yield completed chunks, including explicit failures at the smallest input."""
    lines = []
    for number, sections in members.items():
        lines.append(f"#{number}")
        included = set()
        for ref, line in sections.items():
            if heading := (headings or {}).get(number, {}).get(ref):
                heading_number, title = heading
                if heading_number not in included:
                    lines.append(f"H{heading_number} {title}")
                    included.add(heading_number)
            lines.append(f"S{ref} {line}")
    payload = "\n".join(lines)
    try:
        response = infer(instruction, payload, encode(members), len(members))
        if response is not None:
            yield decode(response, members), [], members
            return
    except EvidenceError:
        pass
    items = list(members.items())
    config = {"instruction": instruction, "encode": encode, "decode": decode, "headings": headings}
    if len(items) > 1:
        middle = len(items) // 2
        yield from extract_batches(dict(items[:middle]), infer, **config)
        yield from extract_batches(dict(items[middle:]), infer, **config)
    elif len(items[0][1]) > 1:
        number, sections = items[0]
        pairs = list(sections.items())
        middle = len(pairs) // 2
        yield from extract_batches({number: dict(pairs[:middle])}, infer, **config)
        yield from extract_batches({number: dict(pairs[middle:])}, infer, **config)
    else:
        yield {}, [(items[0][0], list(items[0][1]))], members


def is_today(text: str, published_at: str) -> bool:
    day = date.fromisoformat(published_at[:10])
    if re.search(r"当天|今日|今晨|今天|刚刚", text):
        return True
    return any(int(number) == day.day and (not month or int(month) == day.month)
               for month, number in re.findall(r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日", text))


def confirmed_road_casualties(article: Article, ref: int) -> dict | None:
    incident = article.sections[ref]
    road = ROAD_LOCATION.search(incident)
    if not road or not re.search(ROAD_ACCIDENT, incident) or not is_today(incident, article.published_at):
        return None
    date_year = re.search(r"(\d{4})年", incident)
    if date_year and date_year[1] != article.published_at[:4]:
        return None

    location = road["tunnel"] or road["road"]
    for notice_ref in (ref - 1, ref):
        notice = article.sections.get(notice_ref, "")
        authority = CASUALTY_NOTICE.search(notice)
        if authority and location in notice[authority.end("actor"):]:
            break
    else:
        return None

    toll_ref = ref
    toll = ROAD_DEATHS.search(incident)
    if toll is None:
        following = article.sections.get(ref + 1, "")
        if re.match(r"(?:截至[^，。]+[，,]\s*)?(?:这起|该起|该|本次|上述)?事故(?:已|共|累计)?造成", following):
            toll_ref = ref + 1
            toll = ROAD_DEATHS.search(following)
    if not toll:
        return None
    death_count = int(toll["count"] or toll["count_after"])
    if death_count < MAJOR_ROAD_DEATH_TOLL:
        return None

    refs = sorted({notice_ref, ref, toll_ref})
    evidence = "\n".join(article.sections[number] for number in refs)
    if re.search(rf"{ANONYMOUS}|网传|未证实|未经证实|不实|可能|预计|否认|演习|模拟|演练|另一起|另一处", evidence):
        return None
    key = f"道路事故:{article.published_at[:10]}:{normalize(location)}:{death_count}"
    return make_event("PUBLIC_INCIDENT", evidence, refs, "IMPORTANT", "CASUALTIES_CONFIRMED",
                      authority["actor"], key, "属地主管机构正式通报已确认伤亡")


def verify_model_events(article: Article, findings: list[tuple[str, int]]) -> list[dict]:
    events = {}
    for kind, ref in findings:
        sentence = article.sections[ref]
        if kind == "LEADERSHIP_LOSS":
            appointment = re.search(STAKEHOLDER, sentence)
            if (appointment and re.search(r"公司.{0,6}宣布", sentence) and re.search(DEATH, sentence)
                    and re.search(r"传奇投资人|传奇投资者|知名投资人|投资界|全球.{0,8}(?:企业|行业)", article.byline)
                    and not re.search(ANONYMOUS, sentence)):
                actor = re.split(r"宣布", sentence, maxsplit=1)[0].split("，")[-1].strip()
                person = re.search(rf"(?:{STAKEHOLDER})\s*(.+?)(?:于|在|已|{DEATH})", sentence)
                if person:
                    key = "身故:" + normalize(person[1])
                    events[key] = make_event(kind, sentence, [ref], "IMPORTANT", "ANNOUNCED",
                                             actor, key, "报道引述当事公司正式公告")
            continue
        if kind == "PUBLIC_INCIDENT":
            confirmed = confirmed_road_casualties(article, ref)
            if confirmed is None and ref - 1 in article.sections:
                preceding = confirmed_road_casualties(article, ref - 1)
                if preceding and ref in preceding["refs"]:
                    confirmed = preceding
            if confirmed:
                events[confirmed["event_key"]] = confirmed
                continue
            nearby = {n: article.sections[n] for n in range(max(1, ref - 1), ref + 3) if n in article.sections}
            report = "\n".join(nearby.values())
            # Require an actual accident and an active casualty/rescue report within its own story.
            reporter = re.search(r"援引([^。]{2,40}?)(?:负责人|方面|部门|发言人|消息|通报)", report)
            linked_casualties = re.search(CASUALTIES, report)
            ship_incident = re.search(r"船.{0,30}(?:沉没|倾覆)", sentence)
            if (re.search(ACCIDENT, sentence) and linked_casualties
                    and (not ship_incident or "船员" in linked_casualties[0])
                    and re.search(PUBLIC_REPORT, report) and is_today(sentence, article.published_at)
                    and re.search(r"继续搜救|部分.{0,8}获救|正在.{0,8}(?:救援|搜救)|仍有.{0,12}(?:失踪|被困)", report)
                    and not re.search(r"演习|模拟|演练", sentence)):
                place = re.search(r"[\u4e00-\u9fff]{2,8}港", sentence)
                vessel = re.search(r"名为[“\"]([^”\"]+)", report)
                identity = vessel[1] if vessel else (place[0] if place else sentence)
                key = "人员事故:" + normalize(identity)
                events[key] = make_event(kind, report, list(nearby), "IMPORTANT", "RESCUE_ONGOING",
                                         reporter[1] if reporter else None, key, "报道引述当地负责机构，救援仍在进行")
            continue
        if re.search(OLD_DATE, sentence):
            continue
        event = checked_interest(kind, sentence, ref, article)
        if event:
            events[(kind, ref)] = event
    return list(events.values())


def pending_key(event):
    evidence = re.sub(r"^.{0,16}(?:\d{1,2}月\d{1,2}日电[：，\s]*|讯[：，\s]*)", "", event["evidence"])
    kind = "scored" if "score_version" in event else event["kind"]
    return kind, event["phase"], event["event_key"] or normalize(evidence)
