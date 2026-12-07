"""Encode a signed Feishu request and classify its receipt without sending it."""

import json
from dataclasses import dataclass
from typing import Literal

from src.ops.services.feishu_task_notification_service import build_feishu_signature

WEBHOOK_BODY_LIMIT = 20_000
_REJECTED = frozenset({9499, 19021, 19022, 19024})
_RATE_LIMITED = 11232


@dataclass(frozen=True)
class DeliveryReceipt:
    status: Literal["accepted", "known_failure", "unknown"]
    code: int | None = None
    retryable: bool = False


def build_webhook_body(card: dict, *, timestamp: int, secret: str) -> bytes:
    body = json.dumps({
        "timestamp": str(timestamp),
        "sign": build_feishu_signature(timestamp, secret),
        "msg_type": "interactive",
        "card": card,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > WEBHOOK_BODY_LIMIT:
        raise ValueError(f"飞书 Webhook 请求体为 {len(body)} 字节，超过 {WEBHOOK_BODY_LIMIT} 字节")
    return body


def classify_webhook_receipt(http_status: int | None, body: bytes) -> DeliveryReceipt:
    if http_status is None or not 200 <= http_status < 300:
        return DeliveryReceipt("unknown")
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return DeliveryReceipt("unknown")
    code = payload.get("code") if isinstance(payload, dict) else None
    if type(code) is not int:
        return DeliveryReceipt("unknown")
    if code == 0:
        return DeliveryReceipt("accepted", code)
    if code in _REJECTED or code == _RATE_LIMITED:
        return DeliveryReceipt("known_failure", code, retryable=code == _RATE_LIMITED)
    return DeliveryReceipt("unknown", code)
