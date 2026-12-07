"""Sign an ETF card, send one bounded webhook request and classify its receipt."""

import asyncio
import json
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

import httpx

from src.ops.services.feishu_task_notification_service import build_feishu_signature

WEBHOOK_BODY_LIMIT = 20_000
_RESPONSE_LIMIT = 65_536
_ENDPOINT = re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9_-]+")
_REJECTED = frozenset({9499, 19021, 19022, 19024})
_RATE_LIMITED = 11232
_private_io = ContextVar("etf_feishu_private_io", default=False)


class _PrivateWebhookLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _private_io.get()


@dataclass(frozen=True)
class DeliveryReceipt:
    status: Literal["accepted", "known_failure", "unknown"]
    code: int | None = None
    retryable: bool = False
    reason: Literal["card_too_large", "send_window_closed", "response_too_large", "transport_error"] | None = None


def validate_webhook(webhook: str) -> None:
    if not _ENDPOINT.fullmatch(webhook):
        raise ValueError("ETF 试发需要有效的飞书机器人地址")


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
    except (ValueError, RecursionError):
        return DeliveryReceipt("unknown")
    code = payload.get("code") if isinstance(payload, dict) else None
    if type(code) is not int:
        return DeliveryReceipt("unknown")
    if code == 0:
        return DeliveryReceipt("accepted", code)
    if code in _REJECTED or code == _RATE_LIMITED:
        return DeliveryReceipt("known_failure", code, retryable=code == _RATE_LIMITED)
    return DeliveryReceipt("unknown", code)


async def post_webhook(
    transport: httpx.AsyncBaseTransport, webhook: str, body: bytes, *, timeout_seconds: float,
) -> DeliveryReceipt:
    for name in ("httpcore.connection", "httpcore.http11", "httpx"):
        logger = logging.getLogger(name)
        if not any(isinstance(item, _PrivateWebhookLogFilter) for item in logger.filters):
            logger.addFilter(_PrivateWebhookLogFilter())
    scope = _private_io.set(True)
    try:
        async with asyncio.timeout(timeout_seconds):
            response = await transport.handle_async_request(httpx.Request(
                "POST", webhook, content=body,
                headers={"Content-Type": "application/json; charset=utf-8", "Accept-Encoding": "identity"},
            ))
            try:
                content = bytearray()
                async for chunk in response.aiter_raw():
                    if len(content) + len(chunk) > _RESPONSE_LIMIT:
                        return DeliveryReceipt("unknown", reason="response_too_large")
                    content.extend(chunk)
                return classify_webhook_receipt(response.status_code, bytes(content))
            finally:
                await response.aclose()
    except (TimeoutError, httpx.HTTPError, OSError):
        return DeliveryReceipt("unknown", reason="transport_error")
    finally:
        _private_io.reset(scope)
