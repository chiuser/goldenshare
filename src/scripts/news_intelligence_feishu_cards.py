"""Write the two Feishu card drafts from an isolated replay's pending.json to stdout."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path

from src.biz.services.wealth.news_intelligence.digest_grouping import event_category
from src.biz.services.wealth.news_intelligence.feishu_card import (
    NewsCardItem,
    build_digest_card,
    build_instant_card,
)


# Display names for the src values in the Tushare news flash contract.
_SOURCES = {
    "sina": "新浪财经",
    "wallstreetcn": "华尔街见闻",
    "10jqka": "同花顺",
    "eastmoney": "东方财富",
    "yuncaijing": "云财经",
    "fenghuang": "凤凰新闻",
    "jinrongjie": "金融界",
    "cls": "财联社",
    "yicai": "第一财经",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pending", required=True, type=Path, help="existing isolated replay pending.json")
    parser.add_argument("--request", required=True, type=Path, help="reviewed titles, links and digest window")
    args = parser.parse_args()

    pending = json.loads(args.pending.read_text(encoding="utf-8"))
    request = json.loads(args.request.read_text(encoding="utf-8"))
    items = {}
    for details in request["items"]:
        key = details["event_key"]
        if key in items:
            parser.error("卡片请求重复使用同一待发事件")
        if key not in pending or pending[key]["status"] != "PENDING_ONLY":
            parser.error("卡片请求含未匹配的待发事件")
        row = pending[key]
        event = row["event"]
        items[key] = NewsCardItem(
            title=details["title"],
            published_at=datetime.fromisoformat(row["published_at"]),
            source=_SOURCES.get(row["source"], row["source"]),
            original_url=details["original_url"],
            urgency=event["urgency"],
            link_label=details.get("link_label", "查看原文"),
            summary=details.get("summary", ""),
            attribution=details.get("attribution", event.get("confirmation", "")),
            category=details.get("category") or (event_category(event) if "score" in event else ""),
            subject=details.get("subject", event.get("subject", "")),
        )
    instant_key = request["instant_event_key"]
    if instant_key not in items:
        parser.error("即时播报事件须包含在本次卡片请求中")
    result = {
        "instant": build_instant_card(items[instant_key], historical_test=True),
        "digest": build_digest_card(
            list(items.values()), title=request["digest_title"],
            start_at=datetime.fromisoformat(request["start_at"]), end_at=datetime.fromisoformat(request["end_at"]),
            historical_test=True,
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
