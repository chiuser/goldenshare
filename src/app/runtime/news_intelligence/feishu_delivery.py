"""Send persisted, reviewed news cards with the dedicated Feishu robot."""

from __future__ import annotations

import asyncio
from base64 import b64encode
from datetime import datetime, timedelta
import hashlib
import hmac
import json
from time import time

from src.app.runtime.news_intelligence.scheduled_shadow import SimulatedReceipt
from src.biz.services.wealth.market.trading_assistant.feishu_protocol import MAX_MESSAGE_BYTES
from src.biz.services.wealth.news_intelligence.cleaning import source_display_name
from src.biz.services.wealth.news_intelligence.digest_grouping import event_category
from src.biz.services.wealth.news_intelligence.feishu_card import NewsCardItem, build_digest_card, build_instant_card
from src.foundation.clients.public_news import EVIDENCE_DOMAINS, public_url


def card_item(row, event):
    evidence_source = event.get("evidence_source") or {}
    url = public_url(evidence_source.get("url") or row.get("original_url") or "", EVIDENCE_DOMAINS)
    actor, confirmation = event.get("actor"), event.get("confirmation")
    return NewsCardItem(
        title=row["title"], published_at=datetime.fromisoformat(row["published_at"]),
        source=evidence_source.get("credit") or row.get("source_display") or source_display_name(row["source"]),
        original_url=url, urgency=event["urgency"],
        summary=event.get("evidence", ""), summary_limit=350,
        attribution=" · ".join(filter(None, (actor, confirmation))),
        category=event_category(event) if "kind" in event else event.get("category", ""),
        subject=event.get("subject") or actor or "",
    )


def build_card(row):
    if "msg_type" in row:
        return row  # The complete CCTV edition is already rendered and split by the ledger.
    if "event" in row:
        return build_instant_card(card_item(row, row["event"]), allow_missing_url=True)
    return build_digest_card(
        [card_item(item, item) for item in row["items"]], title=row["title"],
        start_at=datetime.fromisoformat(row["start_at"]), end_at=datetime.fromisoformat(row["end_at"]),
        allow_missing_url=True,
    )


def sign_card(card: dict, secret: str, timestamp: int) -> bytes:
    key = f"{timestamp}\n{secret}".encode()
    sign = b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode("ascii")
    return json.dumps({**card, "timestamp": str(timestamp), "sign": sign},
                      ensure_ascii=False, separators=(",", ":")).encode()


def send_one(ledger, now, transport, webhook, secret):
    def send(key, row):
        try:
            body = sign_card(ledger.frozen_card(key, lambda: build_card(row)), secret, int(time()))
        except ValueError:
            print("news_feishu result=REJECTED invalid_card", flush=True)
            return SimulatedReceipt("REJECTED")
        if len(body) > MAX_MESSAGE_BYTES:
            print("news_feishu result=REJECTED card_too_large", flush=True)
            return SimulatedReceipt("REJECTED")
        outcome = asyncio.run(transport.send(webhook, body))
        if outcome.state == "SUCCEEDED":
            status = "ACCEPTED"
        elif outcome.state == "FAILED":
            status = "RETRY" if outcome.response_code in (None, 11232) else "REJECTED"
        else:
            status = "UNKNOWN"
        print(f"news_feishu result={status} code={outcome.response_code}", flush=True)
        return SimulatedReceipt(status)

    return ledger.attempt_next(now, send, delay=timedelta(seconds=15), max_attempts=3)
