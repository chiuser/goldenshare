from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json

from src.app.runtime.news_intelligence import feishu_delivery as delivery
from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.services.wealth.market.trading_assistant.feishu_protocol import classify_response, text_payload


AT = datetime.fromisoformat("2026-12-07T00:15:00+08:00")


@dataclass
class Transport:
    replies: list
    bodies: list = field(default_factory=list)

    async def send(self, webhook, body):
        self.bodies.append(json.loads(body))
        return classify_response(*self.replies.pop(0))


def notice():
    return {
        "title": "甲机构发布正式公告", "source": "新华社", "published_at": AT.isoformat(),
        "event": {"kind": "POLICY_ACTION", "evidence": "甲机构发布公告。", "urgency": "IMPORTANT",
                  "phase": "ANNOUNCED", "actor": "甲机构", "event_key": "本次公告", "confirmation": "原文载明"},
    }


def test_live_retries_explicit_limit_with_same_card_and_ledger_deduplicates(tmp_path, monkeypatch):
    ledger = ShadowLedger(tmp_path / "live.sqlite3")
    ledger.record_instant(notice())
    ledger.record_instant(notice())
    transport = Transport([(200, b'{"code":11232}'), (200, b'{"code":0}')])
    monkeypatch.setattr(delivery, "time", lambda: 1_800_000_000)
    assert delivery.send_one(ledger, AT, transport, "hook", "secret")
    assert not delivery.send_one(ledger, AT + timedelta(seconds=14), transport, "hook", "secret")
    monkeypatch.setattr(delivery, "time", lambda: 1_800_000_015)
    assert delivery.send_one(ledger, AT + timedelta(seconds=15), transport, "hook", "secret")
    assert not delivery.send_one(ledger, AT + timedelta(seconds=30), transport, "hook", "secret")
    first, second = transport.bodies
    assert first["card"] == second["card"]
    assert "text_tag_list" not in first["card"]["header"]
    assert all(part["tag"] != "button" for part in first["card"]["body"]["elements"])
    assert first["sign"] != second["sign"]
    assert first["sign"] == json.loads(text_payload("example", keywords=(), signing_secret="secret",
                                                     timestamp=1_800_000_000))["sign"]
    assert [row["outcome"] for row in ledger.report()["attempts"]] == ["RETRY", "ACCEPTED"]


def test_unclear_response_cannot_be_sent_again(tmp_path):
    ledger = ShadowLedger(tmp_path / "live.sqlite3")
    ledger.record_instant(notice())
    transport = Transport([(502, b"unavailable")])
    assert delivery.send_one(ledger, AT, transport, "hook", "secret")
    ledger.recover_interrupted_sends(AT + timedelta(minutes=1))
    assert not delivery.send_one(ledger, AT + timedelta(minutes=5), transport, "hook", "secret")
    assert ledger.report()["outbox"][0]["status"] == "UNKNOWN"


def test_production_skips_first_partial_morning(tmp_path):
    ledger = ShadowLedger(tmp_path / "live.sqlite3")
    ledger.live_start(AT)
    ledger.tick(AT, AT.replace(hour=8))
    assert ledger.report()["digests"][0]["status"] == "SKIPPED"


def test_live_uses_verified_public_link_and_preserves_card_grouping():
    row = notice()
    row["event"]["evidence_source"] = {"url": "https://www.news.cn/news/example", "credit": "新华网"}
    instant = delivery.build_card(row)
    button = instant["card"]["body"]["elements"][-1]
    assert button["behaviors"][0]["default_url"] == "https://www.news.cn/news/example"
    report = delivery.build_card({
        "title": "重点新闻", "start_at": AT.isoformat(), "end_at": (AT + timedelta(hours=1)).isoformat(),
        "items": [{"title": row["title"], "published_at": row["published_at"], "source": "新华社",
                   "urgency": "IMPORTANT", "category": "国家政策", "actor": "甲机构"}],
    })
    assert [part["content"] for part in report["card"]["body"]["elements"]][:2] == ["**国家政策**", "**甲机构**"]
