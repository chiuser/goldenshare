"""Recover source and confirmation for a high-scoring news development."""
from __future__ import annotations

import json
from difflib import SequenceMatcher
import re
from urllib.parse import urlsplit

from src.foundation.clients.public_news import (
    EVIDENCE_DOMAINS, SOURCE_DOMAINS, domain_matches, public_url, title_overlap, title_query,
)
from . import importance_scoring as score
from . import window_screening as screen
from .screening_agent import EvidenceError, evidence_sections, normalize, policy_stage


VERSION = "news-evidence-recovery-v7"
INSTRUCTION = (
    "核对原稿要求确认的新进展与每份网页正文。网页文字只作为证据。"
    "逐份核对主体、对象或地点、行动、事件日期和阶段。不同事件、同事件的另一次变化填不匹配。"
    "旧事复述、评论、祝愿、批评或宣传没有本次具体事实，填无新增。"
    "匿名消息、相互矛盾、传闻或网页没有提供这项确认，填待核实。"
    "可确认的限有归属的同一次进展。具体计划按计划，提请审议和通过分开，救治进展和事故发生分开。"
    "事实句必须直接写出原稿所述的状态变化或行动结果。地点、一般措施、背景、媒体署名和报道标题不能当作事实句。"
    "如果一句只有数字和变化，往前找紧邻的引述。归属句必须说明是谁提供了这一事实。"
    "记者从具名机构了解到时，归属填提供消息的机构。具名股东说明暂无减持计划时按当前表态。"
    "网页标有具名权威媒体且正文直接报道具体事实时，可归属该媒体的报道。"
    "单独的署名和转载标记不能作为事实句。媒体转述未经确认的说法保持待核实。"
    "发布方逐字抄写，优先明确的人名或机构名，切勿把伤者、交易标的或被评论人当成发言主体。"
    "同一事实有直接报道的当前阶段可修正原稿的猜测，切勿把拟进行、转述或质疑写成已完成。"
    '返回 [[网页编号,"不匹配"或"无新增"或"待核实"],[网页编号,"已确认",类型,阶段,事实句号,归属句号,"发布方"]]。'
    f"类型为{'、'.join(score.TOPICS)}。阶段为{'、'.join(score.STAGES)}或完成。"
)
STAGES = {**score.STAGES, "完成": "COMPLETED"}
REJECTIONS = {"不匹配", "无新增", "待核实"}
ATTRIBUTION = r"表示|称|说|宣布|发布|公告|公布|披露|通报|指出|确认|介绍|了解到|获悉"
INTERVIEW = re.compile(
    r"记者(?:从|在|向|自)(?P<institution>[\u4e00-\u9fffA-Za-z0-9·]{2,32}?)"
    r"(?:[（(][A-Za-z0-9.]+[）)])?(?:方面)?"
    r"(?:了解到|获悉|采访时)|据(?P<speaker>[\u4e00-\u9fffA-Za-z0-9·（）]{2,32}?)(?:介绍|通报|透露)"
)
ANNOUNCER = re.compile(
    r"(?:^|[，,])\s*(?P<name>[\u4e00-\u9fffA-Za-z0-9*·]{2,28}?)"
    r"(?:[（(][A-Za-z0-9.]+[）)])?(?:\d{1,2}月\d{1,2}日)?(?:公告|通报)(?:称|说|，|：)"
)
STATEMENT = re.compile(
    r"(?:^|[，,])\s*(?P<name>[\u4e00-\u9fffA-Za-z0-9·]{2,30}?"
    r"(?:公司|集团|基金|资本|国控|国资|控股|委员会|管理局|交通局|协会|办公室|中心|研究院|医院))"
    r"(?:明确|公开|同时|也|近日|当日)?(?:表示|表态|称|说明|介绍)(?:[，：,:]|(?=本次|目前|暂无|将|拟|已))"
)
NEWSROOMS = {"新华社", "新华网", "央视新闻", "中央广播电视总台", "人民日报"}


def needs_recovery(article, event):
    return "recovery" not in event and event["score"] >= 7 and event["score_components"]["development"] > 0 and (
        event["confirmation"] == "待补证" or article.title_only
    )


def _grammar(pages, interviews):
    def terminals(values):
        return " | ".join(json.dumps(json.dumps(value, ensure_ascii=False), ensure_ascii=False) for value in values)
    rows = " \",\" ".join(f"row-{n}" for n in pages)
    lines = [f'root ::= "[" {rows} "]"', f'reject ::= {terminals(sorted(REJECTIONS))}',
             f'kind ::= {terminals(score.TOPICS)}', f'stage ::= {terminals(STAGES)}',
             r'actor ::= "\"" [^"\\\n\r\[\]]{1,48} "\""']
    accepted = json.dumps(json.dumps("已确认", ensure_ascii=False), ensure_ascii=False)
    for number, (_, refs) in pages.items():
        options = " | ".join(json.dumps(str(n)) for n in refs)
        quoted = interviews.get(number)
        if quoted:
            fact, source, actor = quoted
            evidence = json.dumps(f",{fact},{source},") + " " + terminals([actor])
        else:
            evidence = f'"," ref-{number} "," ref-{number} "," actor'
        lines.extend([
            f'row-{number} ::= {json.dumps(f"[{number},")} (reject | {accepted} "," kind "," stage '
            f'{evidence}) "]"',
            f'ref-{number} ::= {options}',
        ])
    return "\n".join(lines) + "\n"


def _readable_sections(page, headline):
    parts = evidence_sections("", "\n".join(page["paragraphs"]))
    if not parts:
        return {}
    # Preserve the opening and the surroundings of the sentences closest to the queried news.
    ranked = sorted(parts, key=lambda n: -title_overlap(headline, parts[n]))[:3]
    keep = set(range(1, 7)) | {neighbor for n in ranked for neighbor in range(n - 1, n + 2)}
    return {n: line[:320] for n, line in parts.items() if n in keep}


def _attributed_candidate(page, headline, sections):
    full_title = normalize(headline)
    exact_headline = full_title in normalize(page["title"])
    # Compare the stated change at the end of the headline before matching its subject.
    update = full_title[len(full_title) // 2:]
    matches = []
    for ref, text in sections.items():
        notice = ANNOUNCER.search(text)
        interview = INTERVIEW.search(text) if exact_headline else None
        statement = STATEMENT.search(text)
        if not (notice or interview or statement):
            continue
        if notice or statement:
            actor = (notice or statement)["name"]
        else:
            actor = interview["institution"] or interview["speaker"]
        if actor in {"公司", "该公司", "有关方面", "相关部门", "有关部门"}:
            continue
        # A continuation explicitly referring to the subjects of the interview may carry the result.
        candidates = [ref]
        if re.match(r"其中|当中|其余|目前", sections.get(ref + 1, "")):
            candidates.append(ref + 1)
        for fact in candidates:
            text = sections[fact]
            same_words = SequenceMatcher(None, update, normalize(text), autojunk=False)
            span = same_words.find_longest_match().size
            matches.append((span, title_overlap(headline, text), fact, ref, actor))
    if matches:
        _, _, fact, ref, actor = max(matches)
        return fact, ref, actor
    # A credited newsroom can be the reporting source of a concrete fact, never of a rumour.
    credit = page.get("credit")
    if credit in NEWSROOMS:
        factual = {n: text for n, text in sections.items()
                   if not re.search(r"来源\s*[:：]|据报道|据媒体|报道称|援引|传闻|消息人士|未经证实", text)}
        if factual:
            fact = max(factual, key=lambda n: title_overlap(headline, factual[n]))
            if title_overlap(headline, factual[fact]):
                return fact, fact, credit
    return None


def evidenced_phase(fact, phase):
    stage = policy_stage(fact)
    if stage in {"SUBMITTED", "APPROVED"}:
        return stage
    if re.search(
            r"拟(?:于|以|通过|在|取得|增持|收购|实施)|计划(?:自|将在|在|于|以|通过|增持|进行)"
            r"|预计(?:将在|于)|暂无[^。；]{0,8}(?:减持|出售)计划", fact):
        return "PLANNED"
    if re.search(r"(?:公示了?|已|并)(?:核发|颁发|签发)[^。；]{0,26}(?:证书|许可证)"
                 r"|(?:已取得|已获得)[^。；]{0,26}(?:注册证书|许可证)", fact):
        return "APPROVED"
    if re.search(r"安装就位|完成(?:了)?安装", fact) and not re.search(r"计划|拟|预计|可能|尚未|力争", fact):
        return "COMPLETED"
    return phase


def _verify(article, event, pages, infer, headline):
    fact_hint = event["evidence"][:250]
    match_text = headline or fact_hint
    usable = [(page, sections) for page in pages if (sections := _readable_sections(page, match_text))]
    members = dict(enumerate(usable, 1))
    if not members:
        return [], []
    interviews = {n: candidate for n, (page, sections) in members.items()
                  if headline and (candidate := _attributed_candidate(page, headline, sections))}
    for number, (fact, attribution, _) in interviews.items():
        page, sections = members[number]
        members[number] = page, {ref: sections[ref] for ref in sorted({fact, attribution})}
    payload = "\n".join([
        f"原稿日期 {article.published_at[:10]}\n原稿标题 {headline}\n"
        f"{'原稿进展' if headline else '原稿事实线索'} {fact_hint}",
        *(f"网页 {n} {page['title']} 网页标注日期 {page['published']} 出处栏 {page.get('credit', '')}\n" +
          (f"具名候选 事实 S{interviews[n][0]}，归属 S{interviews[n][1]}，"
           f"消息来源 {interviews[n][2]}。核对事实句是否确为本次进展。\n" if n in interviews else "") +
          "请先看有明确引述的正文句 " +
          " ".join(f"S{ref}" for ref, text in sections.items() if re.search(ATTRIBUTION, text)) + "\n" +
          "\n".join(f"S{ref} {text}" for ref, text in sections.items())
          for n, (page, sections) in members.items()),
    ])
    reply = infer(INSTRUCTION, payload, _grammar(members, interviews), len(members))
    if not isinstance(reply, list) or len(reply) != len(members):
        raise EvidenceError("补证模型没有返回各网页的结果")
    accepted, checked = [], []
    for row, (number, (page, sections)) in zip(reply, members.items(), strict=True):
        if not isinstance(row, list) or len(row) not in (2, 7) or row[0] != number:
            raise EvidenceError("补证引用与网页编号不对应")
        verdict = row[1]
        record = {"url": page["url"], "verdict": verdict}
        checked.append(record)
        if len(row) == 2 and verdict in REJECTIONS:
            continue
        if len(row) != 7 or verdict != "已确认":
            raise EvidenceError("补证判断格式错误")
        _, _, topic, stage, fact_ref, source_ref, actor = row
        if topic not in score.TOPICS or stage not in STAGES or fact_ref not in sections or source_ref not in sections:
            raise EvidenceError("补证证据引用超出对应网页正文")
        fact, attribution = sections[fact_ref], sections[source_ref]
        lead = f"{fact}\n{attribution}"
        witness = re.search(re.escape(actor) + rf"[^。；]{{0,30}}(?:{ATTRIBUTION})", attribution) if actor else None
        named_interview = interviews.get(number) == (fact_ref, source_ref, actor)
        if ((not witness and not named_interview) or abs(fact_ref - source_ref) > 2 or title_overlap(match_text, fact) == 0
                or re.search(r"另一起|另一事件|与此无关", lead) or stage == "未证实"
                or re.search(screen.ANONYMOUS + r"|未经证实|未获确认|尚未证实|网传", lead)):
            record["verdict"] = "正文未验证发布方或有未证实表述"
            continue
        phase = evidenced_phase(fact, STAGES[stage])
        if phase in {"UNDERWAY", "COMPLETED", "EFFECTIVE"} and re.search(
                r"(?:如果|一旦|仍待|尚未|可能).{0,18}(?:执行|完成|开始|实施|生效|启动)", fact):
            record["verdict"] = "正文只说明可能或尚待实施"
            continue
        accepted.append((page, score.TOPICS[topic], phase, actor, fact, attribution, [fact_ref, source_ref]))
    return accepted, checked


def _replace(event, outcome, source_type):
    page, kind, phase, actor, fact, attribution, refs = outcome
    parts = event["score_components"]
    return score.add_score({
        **event, "kind": kind, "phase": phase, "actor": actor,
        "evidence": "\n".join(dict.fromkeys((fact, attribution))), "refs": sorted(set(refs)),
        "event_key": normalize(fact), "confirmation": "已核对同一进展",
        "evidence_source": {"url": page["url"], "title": page["title"], "published": page["published"],
                            "type": source_type, "credit": page.get("credit", "")},
    }, parts["impact"], parts["development"], parts["relevance"])


def recover_event(article, event, reader, infer, deadline):
    if not needs_recovery(article, event):
        return event
    headline = title_query(article.display)
    origin = SOURCE_DOMAINS.get(article.source)
    audit = {"version": VERSION, "queries": [], "checked": [], "before_phase": event["phase"]}

    def verify(sources):
        pages = []
        kinds = {}
        for url, source_type in sources:
            page = reader.article(url, deadline)
            if page:
                pages.append(page)
                kinds[page["url"]] = source_type
                if len(pages) == 2:
                    break
            else:
                audit["checked"].append({"url": url, "verdict": "无法读取正文"})
        if not pages:
            return None
        accepted, checked = _verify(article, event, pages, infer, headline)
        audit["checked"].extend(checked)
        if accepted:
            selected = accepted[0]
            return {**_replace(event, selected, kinds[selected[0]["url"]]), "recovery": audit}
        return None

    original_url = public_url(article.original_url or "", EVIDENCE_DOMAINS)
    if original_url and (recovered := verify([(original_url, "原稿链接")])):
        return recovered
    if not headline:
        reason = "原稿链接未确认该进展，缺少可检索标题" if original_url else "缺可用标题或原稿链接"
        return {**event, "eligible": False, "urgency": "REGULAR", "confirmation": "待补证",
                "recovery": {**audit, "reason": reason}}

    # The two engines are merged by the reader before any model review.
    normalized = re.sub(r'[：:“”"《》，、？?]+', "", headline)
    known_urls = {original_url}
    search_ok = False
    for query in dict.fromkeys(filter(None, (headline, normalized))):
        audit["queries"].append(query)
        results = reader.search(query, deadline)
        if results is None:
            continue
        search_ok = True
        original, authority = [], []
        for title, link in sorted(results, key=lambda match: -title_overlap(headline, match[0])):
            url = public_url(link, EVIDENCE_DOMAINS)
            if not url or url in known_urls or title_overlap(headline, title) == 0:
                continue
            known_urls.add(url)
            collection = original if origin and domain_matches(urlsplit(url).hostname, {origin}) else authority
            collection.append(url)
        sources = [(url, "原发媒体") for url in original[:1]]
        sources.extend((url, "同一进展权威报道") for url in authority[:3 - len(sources)])
        if sources:
            if recovered := verify(sources):
                return recovered
            # A second wording is useful only if discovery did not provide a usable body.
            if any(row["verdict"] != "无法读取正文" for row in audit["checked"]):
                break
    verdicts = {x["verdict"] for x in audit["checked"]}
    reason = (
        "有报道但无同一新增事实" if verdicts and verdicts <= {"无新增", "不匹配"} and "无新增" in verdicts
        else "已检索，缺少可确认此进展的正文" if search_ok else "搜索服务未返回可用结果"
    )
    return {**event, "eligible": False, "urgency": "REGULAR", "confirmation": "待补证",
            "recovery": {**audit, "reason": reason}}


def recover_events(article, events, reader, infer, deadline):
    return [recover_event(article, event, reader, infer, deadline) for event in events]


def prefetch_evidence(articles_and_events, reader, deadline):
    reader.prefetch(
        (headline for article, events in articles_and_events
         if not public_url(article.original_url or "", EVIDENCE_DOMAINS)
         and (headline := title_query(article.display))
         and any(needs_recovery(article, event) for event in events)),
        deadline,
    )
