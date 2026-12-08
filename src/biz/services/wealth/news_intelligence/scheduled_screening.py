"""Beijing news schedule and fixed-slot content rules."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import json
from zoneinfo import ZoneInfo

from .digest_grouping import event_category, group_ranked_items
from .window_screening import pending_key


BEIJING = ZoneInfo("Asia/Shanghai")
QUARTER = timedelta(minutes=15)
_SLOTS = (
    ("morning", "昨夜今晨重点新闻", time(8, 15), time(22), time(8)),
    ("midday", "午间重点新闻播报", time(12, 10), time(8), time(12)),
    ("evening", "晚间重点新闻播报", time(18, 40), time(12), time(18, 30)),
    ("cctv", "新闻联播要点", time(20), None, None),
    ("night", "午夜重点新闻", time(22, 10), time(18, 30), time(22)),
)
_URGENCY = {"MUST_READ": 0, "IMPORTANT": 1, "REGULAR": 2}
_MAX_WEBHOOK_BYTES = 20 * 1024


@dataclass(frozen=True)
class DigestSlot:
    name: str
    title: str
    due: datetime
    start: datetime | None
    end: datetime | None

    @property
    def key(self) -> str:
        return f"{self.due.date().isoformat()}:{self.name}"


def beijing(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("新闻计划时点必须包含时区")
    return value.astimezone(BEIJING)


def batch_ends(after: datetime, through: datetime):
    """Yield the scheduled quarter ends in (after, through]."""
    after, through = beijing(after), beijing(through)
    at = after.replace(minute=after.minute // 15 * 15, second=0, microsecond=0) + QUARTER
    while at <= through:
        yield at
        at += QUARTER


def slots_on(day: date):
    for name, title, due, start, end in _SLOTS:
        due_at = datetime.combine(day, due, BEIJING)
        if start is None:
            yield DigestSlot(name, title, due_at, None, None)
            continue
        start_day = day - timedelta(days=1) if start > end else day
        yield DigestSlot(name, title, due_at, datetime.combine(start_day, start, BEIJING),
                         datetime.combine(day, end, BEIJING))


def digest_slots(after: datetime, through: datetime):
    after, through = beijing(after), beijing(through)
    day = after.date()
    while day <= through.date():
        yield from (slot for slot in slots_on(day) if after < slot.due <= through)
        day += timedelta(days=1)


def event_identity(event: dict) -> str:
    return json.dumps(pending_key(event), ensure_ascii=False, separators=(",", ":"))


def digest_rank(item):
    return (_URGENCY[item["urgency"]], -item.get("score", 0), item["published_at"],
            item["event_id"] if "score" in item else "")


def digest_items(rows, slot: DigestSlot, accepted_instant: set[str]) -> list[dict]:
    unique = {}
    for row in rows:
        published = beijing(datetime.fromisoformat(row["published_at"]))
        if not slot.start <= published < slot.end or row["decision"] != "KEEP" or row["unresolved"]:
            continue
        for event in row["events"]:
            key = event_identity(event)
            entry = {"event_id": key, "title": row["title"], "published_at": row["published_at"],
                     "source": row["source"], "urgency": event["urgency"],
                     "instant_accepted": key in accepted_instant}
            if row.get("source_display"):
                entry["source_display"] = row["source_display"]
            if "score" in event:
                entry.update(score=event["score"], actor=event["actor"], phase=event["phase"],
                             confirmation=event["confirmation"], category=event_category(event),
                             subject=event.get("subject") or event["actor"] or "")
            evidence_source = event.get("evidence_source")
            if evidence_source:
                entry["evidence_source"] = evidence_source
            original_url = (evidence_source or {}).get("url") or row.get("original_url")
            if original_url:
                entry["original_url"] = original_url
            if key not in accepted_instant or not row["title"]:
                entry["evidence"] = event["evidence"]
            if key not in unique or (
                digest_rank(entry) < digest_rank(unique[key]) if "score" in entry
                else _URGENCY[event["urgency"]] < _URGENCY[unique[key]["urgency"]]
            ):
                unique[key] = entry
    return sorted(unique.values(), key=digest_rank)[:15]


def digest_sections(items):
    groups = group_ranked_items(items, lambda item: (item.get("category", ""), item.get("subject", "")))
    return [
        {"category": category, "subjects": [
            {"subject": subject, "event_ids": [item["event_id"] for item in entries]}
            for subject, entries in subjects.items()
        ]}
        for category, subjects in groups.items()
    ]


def cctv_parts(title: str, sections: list[dict]) -> list[dict]:
    """Preserve ordered text, including Unicode characters, within signed webhook limits."""
    def payload(lines):
        return {"msg_type": "post", "content": {"post": {"zh_cn": {"title": title, "content": [
            [{"tag": "text", "text": line}] for line in lines
        ]}}}}

    def fits(lines):
        # Reserve the documented Unix timestamp and a base64-encoded HMAC-SHA256 signature.
        signed = {**payload(lines), "timestamp": "9" * 10, "sign": "A" * 44}
        return len(json.dumps(signed, ensure_ascii=False, separators=(",", ":")).encode()) <= _MAX_WEBHOOK_BYTES

    parts, current = [], []
    for line in (value for section in sections for value in (section["title"], section["content"])):
        while not fits([*current, line]):
            low, high = 0, len(line)
            while high - low > 1:
                mid = (low + high) // 2
                if fits([*current, line[:mid]]):
                    low = mid
                else:
                    high = mid
            if not low and not current:
                raise ValueError("新闻联播卡片标题超过可用空间")
            parts.append(payload([*current, line[:low]] if low else current))
            line = line[low:]
            current = []
        current.append(line)
    if current:
        parts.append(payload(current))
    return parts
