from __future__ import annotations

import json
from pathlib import Path
import re
import unicodedata


SKILLS = Path(__file__).with_name("skills")
EVENT_REASONS = {
    "MACRO_DATA": "全国性宏观数据更新",
    "MAJOR_POLICY": "重要政策进展",
    "GLOBAL_MARKET": "国际市场或宏观进展",
    "PRODUCT_PLAN": "重要技术产品发布计划",
    "SECTOR_MATERIAL": "行业或公司实质进展",
    "DIPLOMACY": "重要对外交往进展",
    "SECURITY": "国际安全局势进展",
}
ATTRIBUTIONS = {
    "OFFICIAL": ("据原报道，", "", "。原报道记载的正式行为"),
    "ATTRIBUTED": ("", "表示，", ""),
    "REPORTED": ("", "提到，", "。原报道未引述当事方确认"),
    "PARTY_CLAIM": ("", "称，", "。现有材料未独立证实所称结果"),
}

_GRAMMAR = r'''
ws ::= [ \t\n\r]*
string ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F]))* "\""
nums ::= "[" ws num (ws "," ws num)* ws "]"
num ::= [1-9] [0-9]*
'''
GRAMMARS = {
    "selection": r'''
root ::= "{\"decision\":" (keep | skip) "}"
keep ::= "\"KEEP\",\"reason\":" string ",\"events\":[" event ("," event)* "]"
skip ::= ("\"ORDINARY\"" | "\"VERIFY\"") ",\"reason\":" string ",\"events\":[]"
event ::= "{" ws "\"kind\"" ws ":" ws string ws "," ws "\"label\"" ws ":" ws string ws "," ws "\"refs\"" ws ":" ws nums ws "}"
''',
    "event_review": r'''
root ::= "{" ws "\"events\"" ws ":" ws "[" ws event (ws "," ws event)* ws "]" ws "}"
event ::= "{" ws "\"id\"" ws ":" ws num ws "," ws "\"decision\"" ws ":" ws ("\"KEEP\"" | "\"ORDINARY\"" | "\"VERIFY\"") ws "," ws "\"kind\"" ws ":" ws string ws "," ws "\"subject\"" ws ":" ws string ws "," ws "\"label\"" ws ":" ws string ws "," ws "\"refs\"" ws ":" ws ids ws "," ws "\"policy_action\"" ws ":" ws string ws "," ws "\"reason\"" ws ":" ws string ws "}"
ids ::= "[" ws (num (ws "," ws num)*)? ws "]"
''',
    "trace": r'''
root ::= "{" ws "\"claims\"" ws ":" ws "[" ws (claim (ws "," ws claim)*)? ws "]" ws "}"
claim ::= "{" ws "\"event_id\"" ws ":" ws num ws "," ws "\"actor\"" ws ":" ws string ws "," ws "\"speaker\"" ws ":" ws string ws "," ws "\"via\"" ws ":" ws string ws "," ws "\"statement\"" ws ":" ws string ws "," ws "\"status\"" ws ":" ws string ws "," ws "\"refs\"" ws ":" ws nums ws "}"
''',
    "review": r'''
root ::= "{" ws "\"issue\"" ws ":" ws string ws "}"
''',
}
GRAMMARS = {stage: grammar + _GRAMMAR for stage, grammar in GRAMMARS.items()}
GRAMMARS["selection"] = GRAMMARS["selection"].replace(" ws", "")


class EvidenceError(ValueError):
    pass


class SubjectMismatch(EvidenceError):
    pass


class ModelReplyTruncated(EvidenceError):
    pass


class PolicyActionMismatch(EvidenceError):
    pass


def load_skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[2].strip()


def evidence_sections(title: str, body: str) -> dict[int, str]:
    # IDs follow the original text order. Newline and full-stop boundaries leave the text intact.
    sections = [title] if title else []
    sections.extend(piece.strip() for piece in re.findall(r"[^。！？\n]+[。！？]*", body) if piece.strip())
    return dict(enumerate(sections, 1))


def evidence_text(sections: dict[int, str]) -> str:
    return "\n".join(f"[{number}] {text}" for number, text in sections.items())


def locate(refs: list[int], sections: dict[int, str]) -> str:
    if not refs or len(set(refs)) != len(refs) or any(ref not in sections for ref in refs):
        raise EvidenceError("证据片段编号为空、重复或超出实际输入范围")
    return "\n".join(sections[ref] for ref in refs)


def normalize(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split()).casefold()


def validate_selection(result: dict, sections: dict[int, str]) -> None:
    if bool(result["events"]) != (result["decision"] == "KEEP") or not result["reason"].strip():
        raise EvidenceError("筛选结论、候选事件或理由不一致")
    for event in result["events"]:
        if event["kind"] not in EVENT_REASONS or not event["label"].strip():
            raise EvidenceError("事件类型或事件内容无效")
        locate(event["refs"], sections)


def policy_stage(text: str) -> str | None:
    text = normalize(text)
    if re.search(r"(?:提请|提交|报请)[^。；;]*?审议|(?:拟|计划|将|尚未|未能)审议(?:并)?通过|未审议通过", text):
        return "SUBMITTED"
    if re.search(r"(?:审议|表决)(?:并)?通过", text):
        return "APPROVED"
    if re.search(r"(?:拟|计划|将|尚未|未)(?:正式)?(?:发布|公布|印发|颁布)", text):
        return None
    if re.search(r"发布|公布|印发|颁布", text):
        return "PUBLISHED"
    return None


def validate_event_review(result: dict, sections: dict[int, str], expected_ids: set[int]) -> list[dict]:
    events = result["events"]
    ids = [event["id"] for event in events]
    if len(ids) != len(expected_ids) or set(ids) != expected_ids:
        raise EvidenceError("事件复核遗漏或重复了候选编号")
    checked = []
    for event in events:
        if not event["reason"].strip():
            raise EvidenceError("事件复核缺少判断理由")
        evidence = locate(event["refs"], sections) if event["refs"] else ""
        if event["decision"] != "KEEP":
            checked.append(event)
            continue
        if event["kind"] not in EVENT_REASONS or not event["label"].strip():
            raise EvidenceError("复核后的事件类型或内容无效")
        subject = normalize(event["subject"])
        if not subject or subject not in normalize(evidence):
            raise EvidenceError(f"第 {event['id']} 个事件的主体未出现在复核证据中")
        if event["kind"] == "MAJOR_POLICY":
            action = event["policy_action"].strip()
            stage = policy_stage(action)
            if not stage or not any(normalize(action) in normalize(sections[ref]) for ref in event["refs"]):
                raise PolicyActionMismatch("政策动作必须逐字取自所引原文，写清提请审议、已审议通过或正式发布")
            if stage != policy_stage(event["label"]):
                raise PolicyActionMismatch(f"事件表述与原文政策动作「{action}」不一致")
            event = {**event, "policy_stage": stage}
        checked.append(event)
    return checked


def validate_trace(result: dict, sections: dict[int, str], events: list[dict]) -> list[dict]:
    claims = []
    seen = set()
    by_id = {event["id"]: event for event in events}
    for claim in result["claims"]:
        event = by_id.get(claim["event_id"])
        if event is None or not set(claim["refs"]).issubset(event["refs"]):
            raise EvidenceError("说法引用了该已复核事件证据范围外的片段")
        evidence = normalize(locate(claim["refs"], sections))
        source_ref = re.fullmatch(r"(?:原文|证据|片段|段落)?\s*\[(\d+)\]", claim["via"].strip())
        if source_ref and int(source_ref[1]) in claim["refs"]:
            claim = {**claim, "via": ""}
        names = [normalize(claim[key]) for key in ("speaker", "via") if claim[key]]
        statement = claim["statement"].strip().rstrip("。；;")
        if not names or not claim["speaker"].strip() or not statement or claim["status"] not in ATTRIBUTIONS:
            raise EvidenceError("说话人、说法或消息确认状态无效")
        if any(name not in evidence for name in names):
            raise EvidenceError("说话人或转述出处未出现在所引证据中")
        actor = normalize(claim["actor"])
        if not actor or actor not in evidence:
            raise EvidenceError("溯源认定的主体未出现在所引证据中")
        if event.get("policy_stage") and policy_stage(statement) != event["policy_stage"]:
            raise PolicyActionMismatch(f"溯源表述与原文政策动作「{event['policy_action']}」不一致")
        signature = (claim["event_id"], actor, names[0], normalize(statement), claim["status"])
        if signature not in seen:
            seen.add(signature)
            claims.append({**claim, "statement": statement})
    if not claims:
        raise EvidenceError("没有可追溯的关键说法")
    for event in events:
        actors = [claim["actor"] for claim in claims if claim["event_id"] == event["id"]]
        if normalize(event["subject"]) not in {normalize(actor) for actor in actors}:
            raise SubjectMismatch(f"事件复核主体 {event['subject']} 与独立溯源主体 {'、'.join(actors)} 不一致")
    return claims


def render(claims: list[dict], events: list[dict]) -> dict:
    lines = []
    for claim in claims:
        lead, verb, note = ATTRIBUTIONS[claim["status"]]
        via = f"据{claim['via']}转述，" if claim["via"] and claim["via"] != claim["speaker"] else ""
        lines.append(f"{via}{lead}{claim['speaker']}{verb}{claim['statement']}{note}。")
    supported_ids = {claim["event_id"] for claim in claims}
    supported = [event for event in events if event["id"] in supported_ids]
    if not supported:
        raise EvidenceError("已核对的说法缺少与保留事件的证据关联")
    must_read = any((event["kind"] == "MACRO_DATA" or event.get("policy_stage") in {"APPROVED", "PUBLISHED"}) and any(
        claim["status"] == "OFFICIAL" and event["id"] == claim["event_id"]
        for claim in claims
    ) for event in supported)
    reasons = "、".join(dict.fromkeys(EVENT_REASONS[event["kind"]] for event in supported))
    return {"headline": lines[0], "summary": lines, "reason": reasons, "must_read": must_read}


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def nearby_sections(sections: dict[int, str], events: list[dict]) -> dict[int, str]:
    nearby = {ref + offset for event in events for ref in event["refs"] for offset in (-1, 0, 1)} | {1}
    return {ref: value for ref, value in sections.items() if ref in nearby}


def trace_event(event: dict, sections: dict[int, str], model, trace_instruction: str,
                review_instruction: str, audits: list[dict]) -> list[dict]:
    used = {ref: sections[ref] for ref in sorted(event["refs"])}
    material = evidence_text(used)
    issue = ""
    for _ in range(2):
        request = (f"事件编号：{event['id']}。证据编号：{compact(event['refs'])}。"
                   f"待补查：{issue}\n该事件原文：\n{material}")
        try:
            result = model("trace", trace_instruction, request)
            if result is None:
                raise EvidenceError("溯源所需的证据超出上下文")
            audits.append({"stage": "trace", "refs": list(used), "result": result})
            claims = validate_trace(result, used, [event])
            draft = render(claims, [event])
            check = f"已复核事件：{compact(event)}\n简报：{compact(draft)}\n说法：{compact(claims)}\n原文：\n{material}"
            checked = model("review", review_instruction, check)
            if checked is None:
                raise EvidenceError("简报复核所需的证据超出上下文")
            audits.append({"stage": "review", "refs": list(used), "result": checked})
            issue = checked["issue"].strip()
            if not issue:
                return claims
        except SubjectMismatch:
            raise
        except EvidenceError as error:
            issue = str(error)
    raise EvidenceError(issue)


def screen(title: str, body: str, model, *, published_at: str | None = None) -> dict:
    sections = evidence_sections(title, body)
    if not sections:
        return {"decision": "VERIFY", "reason": "可见原文为空", "cases": []}
    selection = load_skill("news-selection").split("\n## 关注规则事实提取\n", 1)[0]
    common, event_review, provenance, review = load_skill("news-provenance").split("\n## ")
    audits = []
    events = []

    def select(part: dict[int, str]) -> None:
        split_reason = "初筛输入超出上下文"
        try:
            result = model("selection", selection, evidence_text(part))
        except ModelReplyTruncated:
            split_reason = "初筛回复截断"
            result = None
        if result is None:
            items = list(part.items())
            middle = len(items) // 2
            if not middle:
                raise EvidenceError(f"单段仍无法完成：{split_reason}")
            audits.append({"stage": "selection_split", "refs": list(part), "reason": split_reason})
            select(dict(items[:middle]))
            select(dict(items[middle:]))
            return
        audits.append({"stage": "selection", "refs": list(part), "result": result})
        validate_selection(result, part)
        events.extend(result["events"])

    try:
        select(sections)
    except EvidenceError as error:
        return {"decision": "VERIFY", "reason": str(error), "cases": audits, "evidence": sections}
    if not events:
        decisions = [audit["result"] for audit in audits if audit["stage"] == "selection"]
        disposition = "VERIFY" if any(item["decision"] == "VERIFY" for item in decisions) else "ORDINARY"
        return {"decision": disposition, "reason": "；".join(dict.fromkeys(r["reason"] for r in decisions)),
                "cases": audits, "evidence": sections}

    grouped = {}
    for event in events:
        key = (event["kind"], normalize(event["label"]))
        if key in grouped:
            grouped[key]["refs"] = sorted(set(grouped[key]["refs"]) | set(event["refs"]))
        else:
            grouped[key] = dict(event)
    candidates = [{"id": number, "label": event["label"], "refs": event["refs"]}
                  for number, event in enumerate(grouped.values(), 1)]
    checked = []
    try:
        for candidate in candidates:
            used = nearby_sections(sections, [candidate])
            pending = (f"文章发布时间：{published_at or '原记录缺失'}\n候选编号：{candidate['id']}\n"
                       f"候选证据编号：{compact(candidate['refs'])}。其他片段仅提供上下文。\n")
            issue = ""
            for _ in range(2):
                request = pending + f"待纠正：{issue}\n原文：\n" + evidence_text(used)
                reviewed_events = model("event_review", common + "\n" + event_review, request)
                if reviewed_events is None:
                    raise EvidenceError(f"第 {candidate['id']} 个事件的复核原文超出上下文")
                audits.append({"stage": "event_review", "refs": list(used), "result": reviewed_events})
                try:
                    checked.extend(validate_event_review(reviewed_events, used, {candidate["id"]}))
                except PolicyActionMismatch as error:
                    issue = str(error)
                else:
                    break
            else:
                checked.append({"id": candidate["id"], "decision": "VERIFY", "reason": issue})
    except EvidenceError as error:
        return {"decision": "VERIFY", "reason": str(error), "cases": audits, "evidence": sections}
    events = [event for event in checked if event["decision"] == "KEEP"]
    if not events:
        decision = "VERIFY" if any(event["decision"] == "VERIFY" for event in checked) else "ORDINARY"
        return {"decision": decision, "reason": "；".join(event["reason"] for event in checked),
                "cases": audits, "evidence": sections}

    accepted = []
    claims = []
    held = []
    for event in events:
        try:
            claims.extend(trace_event(event, sections, model, common + "\n" + provenance,
                                      common + "\n" + review, audits))
        except EvidenceError as error:
            held.append({"id": event["id"], "label": event["label"], "reason": str(error)})
        else:
            accepted.append(event)
    if not accepted:
        return {"decision": "VERIFY", "reason": "；".join(event["reason"] for event in held),
                "held_events": held, "cases": audits, "evidence": sections}
    return {"decision": "KEEP", **render(claims, accepted), "claims": claims, "events": accepted,
            "held_events": held, "cases": audits, "evidence": sections}
