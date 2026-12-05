"""Render reviewed news into Feishu 2.0 card bodies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape
import re
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo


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
    original_url: str
    urgency: str
    link_label: str = "查看原文"
    summary: str = ""
    attribution: str = ""

    def __post_init__(self) -> None:
        _beijing(self.published_at)
        if self.urgency not in _DIGEST_ORDER:
            raise ValueError("无效的新闻重要度")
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


def build_instant_card(item: NewsCardItem, *, historical_test: bool = False) -> dict:
    if item.urgency not in _URGENT_STYLES:
        raise ValueError("即时播报只接收必看或重要的新闻")
    label, color = _URGENT_STYLES[item.urgency]
    elements = [_markdown(f"**{_text(item.title)}**", "heading")]
    if item.summary:
        elements.append(_markdown(_text(item.summary)))
    byline = " · ".join(_text(value) for value in (item.source, item.attribution) if value)
    elements.extend([
        _markdown(byline, "notation"),
        {
            "tag": "button",
            "text": _plain(item.link_label),
            "type": "default",
            "size": "medium",
            "width": "default",
            "behaviors": [{"type": "open_url", "default_url": item.original_url}],
        },
    ])
    timestamp = _beijing(item.published_at).strftime("%Y-%m-%d %H:%M:%S")
    return _card(f"即时播报｜{label}新闻", f"{timestamp} · 北京时间", color, elements, historical_test)


def build_digest_card(
    items: Sequence[NewsCardItem], *, title: str, start_at: datetime, end_at: datetime,
    historical_test: bool = False,
) -> dict:
    start, end = _beijing(start_at), _beijing(end_at)
    if start >= end:
        raise ValueError("简报窗口的起点必须早于终点")
    if start.date() == end.date():
        subtitle = f"{start.month} 月 {start.day} 日 · {start:%H:%M}–{end:%H:%M} · 北京时间"
    else:
        subtitle = f"{start:%Y-%m-%d %H:%M}–{end:%Y-%m-%d %H:%M} · 北京时间"

    elements = []
    ranked_items = sorted(items, key=lambda news: _DIGEST_ORDER[news.urgency])
    for item in ranked_items[:_DIGEST_EVENT_LIMIT]:
        published_at = _beijing(item.published_at)
        if not start <= published_at < end:
            raise ValueError("新闻发布时间超出简报窗口")
        if elements:
            elements.append({"tag": "hr"})
        headline = f"**{_text(item.title)}**"
        if item.urgency in _URGENT_STYLES:
            label, color = _URGENT_STYLES[item.urgency]
            headline = f"<text_tag color='{color}'>{label}</text_tag> {headline}"
        url = quote(item.original_url, safe=":/?#[]@!$&'*+,;=%~-._")
        elements.append(_markdown(
            f"{headline}<br>{published_at:%Y-%m-%d %H:%M:%S}"
            f"<br>{_text(item.source)} · [{_text(item.link_label)}]({url})"
        ))
    return _card(title, subtitle, "blue", elements, historical_test)
