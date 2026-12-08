"""Render reviewed news into Feishu 2.0 card bodies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape
import re
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from .cleaning import duplicate_title_end
from .digest_grouping import group_ranked_items


_BEIJING = ZoneInfo("Asia/Shanghai")
_URGENT_STYLES = {"MUST_READ": ("必看", "red"), "IMPORTANT": ("重要", "orange")}
_DIGEST_ORDER = {"MUST_READ": 0, "IMPORTANT": 1, "REGULAR": 2}
_DIGEST_EVENT_LIMIT = 15


def _beijing(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("新闻发布时间和简报窗口必须包含时区")
    return value.astimezone(_BEIJING)


@dataclass(frozen=True, slots=True)
class NewsCardItem:
    title: str
    published_at: datetime
    source: str
    original_url: str | None
    urgency: str
    link_label: str = "查看原文"
    summary: str = ""
    attribution: str = ""
    category: str = ""
    subject: str = ""
    summary_limit: int | None = None

    def __post_init__(self) -> None:
        _beijing(self.published_at)
        if self.urgency not in _DIGEST_ORDER:
            raise ValueError("无效的新闻重要度")
        if self.original_url is not None:
            url = urlsplit(self.original_url)
            if url.scheme != "https" or not url.hostname or url.username is not None:
                raise ValueError("原文链接必须是已核对的 HTTPS 地址")


def _plain(text: str) -> dict:
    return {"tag": "plain_text", "content": text}


def _text(value: str) -> str:
    # Keep title and source as literal text inside the surrounding Feishu Markdown.
    line = " ".join(value.split())
    return re.sub(r"([\\`*_\[\]()~])", r"\\\1", escape(line, quote=False))


def _markdown(content: str, size: str = "normal") -> dict:
    return {"tag": "markdown", "content": content, "text_size": size, "text_align": "left"}


def _card(title: str, subtitle: str, color: str, elements: list[dict], historical_test: bool) -> dict:
    padding = "12px 12px 12px 12px"
    header = {"template": color, "title": _plain(title), "subtitle": _plain(subtitle), "padding": padding}
    if historical_test:
        header["text_tag_list"] = [
            {"tag": "text_tag", "text": _plain("历史样本测试"), "color": "neutral"}
        ]
    return {
        "msg_type": "interactive",
        "card": {
            "schema": "2.0",
            "config": {"update_multi": True},
            "header": header,
            "body": {"direction": "vertical", "padding": padding, "elements": elements},
        },
    }


def build_instant_card(item: NewsCardItem, *, historical_test: bool = False, allow_missing_url: bool = False) -> dict:
    if item.urgency not in _URGENT_STYLES:
        raise ValueError("即时播报只接收必看或重要的新闻")
    if item.original_url is None and not allow_missing_url:
        raise ValueError("即时播报需要已核对的 HTTPS 原文链接")
    label, color = _URGENT_STYLES[item.urgency]
    elements = []
    if item.title:
        elements.append(_markdown(f"**{_text(item.title)}**", "heading"))
    summary = item.summary.strip()
    summary = summary[duplicate_title_end(item.title, summary):].lstrip()
    if summary:
        elements.append(_markdown(_text(summary[:item.summary_limit])))
    byline = " · ".join(_text(value) for value in (item.source, item.attribution) if value)
    elements.append(_markdown(byline, "notation"))
    if item.original_url is not None:
        elements.append({
            "tag": "button",
            "text": _plain(item.link_label),
            "type": "default",
            "size": "medium",
            "width": "default",
            "behaviors": [{"type": "open_url", "default_url": item.original_url}],
        })
    timestamp = _beijing(item.published_at).strftime("%Y-%m-%d %H:%M:%S")
    return _card(f"即时播报｜{label}新闻", f"{timestamp} · 北京时间", color, elements, historical_test)


def _digest_element(item: NewsCardItem, start, end, *, grouped, allow_missing_url):
    published_at = _beijing(item.published_at)
    if not start <= published_at < end:
        raise ValueError("新闻发布时间超出简报窗口")
    headline = f"**{_text(item.title)}**" if item.title else _text(item.summary[:item.summary_limit])
    if item.urgency in _URGENT_STYLES:
        label, color = _URGENT_STYLES[item.urgency]
        headline = f"<text_tag color='{color}'>{label}</text_tag> {headline}"
    byline = _text(item.source)
    if item.original_url is not None:
        url = quote(item.original_url, safe=":/?#[]@!$&'*+,;=%~-._")
        byline += f" · [{_text(item.link_label)}]({url})"
    elif not allow_missing_url:
        raise ValueError("固定档正式卡片需要已核对的 HTTPS 原文链接")
    if grouped and item.attribution:
        byline += f" · {_text(item.attribution)}"
    return _markdown(f"{headline}<br>{published_at:%Y-%m-%d %H:%M:%S}<br>{byline}")


def build_digest_card(
    items: Sequence[NewsCardItem], *, title: str, start_at: datetime, end_at: datetime,
    historical_test: bool = False, allow_missing_url: bool = False,
) -> dict:
    start, end = _beijing(start_at), _beijing(end_at)
    if start >= end:
        raise ValueError("简报窗口的起点必须早于终点")
    if start.date() == end.date():
        subtitle = f"{start.month} 月 {start.day} 日 · {start:%H:%M}–{end:%H:%M} · 北京时间"
    else:
        subtitle = f"{start:%Y-%m-%d %H:%M}–{end:%Y-%m-%d %H:%M} · 北京时间"

    elements = []
    allow_missing_url = allow_missing_url or historical_test
    ranked_items = sorted(items, key=lambda news: _DIGEST_ORDER[news.urgency])[:_DIGEST_EVENT_LIMIT]
    if any(item.category or item.subject for item in ranked_items):
        groups = group_ranked_items(ranked_items, lambda item: (item.category, item.subject))
        for category, subjects in groups.items():
            if elements:
                elements.append({"tag": "hr"})
            elements.append(_markdown(f"**{_text(category)}**", "heading"))
            for subject, entries in subjects.items():
                if subject:
                    elements.append(_markdown(f"**{_text(subject)}**"))
                elements.extend(_digest_element(item, start, end, grouped=True, allow_missing_url=allow_missing_url)
                                for item in entries)
    else:
        for item in ranked_items:
            if elements:
                elements.append({"tag": "hr"})
            elements.append(_digest_element(item, start, end, grouped=False, allow_missing_url=allow_missing_url))
    return _card(title, subtitle, "blue", elements, historical_test)
