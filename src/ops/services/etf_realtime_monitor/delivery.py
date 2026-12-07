"""Deliver one frozen ETF trial card using its persisted Redis claim."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

import httpx
from redis.exceptions import ConnectionError, TimeoutError as RedisTimeoutError

from .feishu import DeliveryReceipt, build_webhook_body, post_webhook
from .state_store import MonitorStateStore


async def deliver_next_trial_card(
    store: MonitorStateStore, transport: httpx.AsyncBaseTransport, *, webhook: str, secret: str,
    clock: Callable[[], datetime], timeout_seconds: float, lease_seconds: float,
) -> str:
    if store.target != "trial":
        raise ValueError("ETF 试发只能领取 trial 目标的卡片")

    now = clock()
    claim_until = now + timedelta(seconds=lease_seconds)
    token = uuid4().hex
    record = store.claim_delivery(now, token, claim_until)
    if record is None:
        return "no_due_card"

    send_before = min(datetime.fromisoformat(record["send_before"]), claim_until)
    try:
        body = build_webhook_body(record["card"], timestamp=int(clock().timestamp()), secret=secret)
    except ValueError:
        receipt = DeliveryReceipt("known_failure", reason="card_too_large")
    else:
        budget = min(timeout_seconds, (send_before - clock()).total_seconds())
        if budget > 0:
            receipt = await post_webhook(transport, webhook, body, timeout_seconds=budget)
        else:
            receipt = DeliveryReceipt("known_failure", reason="send_window_closed")

    minute = record["message"]["minute"]
    finished_at = clock()
    for _ in range(2):
        try:
            if store.finish_delivery(minute, token, receipt, finished_at):
                return receipt.status
        except (ConnectionError, RedisTimeoutError):
            pass
        try:
            saved = store.read_delivery(minute)
        except (ConnectionError, RedisTimeoutError):
            continue
        if saved is None or saved.get("token") != token:
            break
        if saved["status"] == receipt.status:
            return receipt.status
    return "receipt_unconfirmed"
