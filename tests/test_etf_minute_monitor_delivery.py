import asyncio
import json
import logging
from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from redis.exceptions import ConnectionError

from test_etf_realtime_monitor_runtime import (
    DAY, END, FIRST, SPEC, Clock, bars, history, monitor_redis, snapshot, synthetic_baseline,
)

from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.services.etf_realtime_monitor.delivery import deliver_next_card
from src.ops.services.etf_realtime_monitor.runner import MonitorRunner
from src.ops.services.etf_realtime_monitor.state_store import MonitorStateStore

WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/isolated-etf-trial"
SECRET = "isolated-signing-secret"


def new_store(client, *, day=DAY, prefix=None, target="live"):
    return MonitorStateStore(client, prefix=prefix or f"test:etf-delivery:{uuid4().hex}", target=target,
                             day=day, spec=SPEC, expires_at=datetime.now(CN_TIMEZONE) + timedelta(hours=1))


def queue_first_card(store, history, clock):
    end = clock.value.replace(second=0, microsecond=0)
    runner = MonitorRunner(
        store, lambda day, freq, minute_end: snapshot(bars(minute_end, overrides={"510300.SH": 500})),
        clock=clock, wait=timedelta(seconds=10), delivery_age=timedelta(seconds=30),
        baseline=synthetic_baseline(history, store.day), first_delivery_end=end, replay=True,
    )
    assert store.acquire("producer", clock(), clock() + timedelta(minutes=1))
    assert runner.run_once("producer") == "committed"
    assert runner.run_once("producer") == "waiting"
    assert store.read_minute(FIRST)["notification"] == "pending"


@pytest.fixture
def queued(monitor_redis, history):
    store = new_store(monitor_redis)
    clock = Clock(END + timedelta(seconds=1))
    queue_first_card(store, history, clock)
    return store, clock


def response(status, content):
    return httpx.Response(status, stream=httpx.ByteStream(content))


async def deliver(store, clock, exchange, *, timeout=1):
    async with httpx.MockTransport(exchange) as transport:
        return await deliver_next_card(store, transport, webhook=WEBHOOK, secret=SECRET,
                                             clock=clock, timeout_seconds=timeout, lease_seconds=5)


def test_sender_uses_frozen_card_once_and_does_not_log_webhook(queued, caplog):
    store, clock = queued
    card = store.read_delivery(FIRST)["card"]

    def bot(request):
        logging.getLogger("httpcore.http11").debug("private request %s %s", request.url, SECRET)
        return response(200, b'{"code":0}')

    exchange = Mock(side_effect=bot)
    with caplog.at_level(logging.DEBUG, logger="httpcore.http11"):
        assert asyncio.run(deliver(store, clock, exchange)) == "accepted"
        assert asyncio.run(deliver(store, clock, exchange)) == "no_due_card"
        logging.getLogger("httpcore.http11").debug("unrelated HTTP diagnostics still work")

    exchange.assert_called_once()
    request = exchange.call_args.args[0]
    assert (request.method, str(request.url)) == ("POST", WEBHOOK)
    assert request.headers["content-type"] == "application/json; charset=utf-8"
    payload = json.loads(request.content)
    assert payload["timestamp"] == str(int(clock().timestamp()))
    assert payload["msg_type"] == "interactive" and payload["card"] == card
    assert payload["sign"] and SECRET not in request.content.decode()
    assert "unrelated HTTP diagnostics still work" in caplog.text
    record = store.read_delivery(FIRST)
    assert record["status"] == "accepted" and len(record["attempts"]) == 1
    assert list(store.read_state().sent.signatures.values()) == [FIRST]
    assert WEBHOOK not in caplog.text + json.dumps(record)
    assert SECRET not in caplog.text + json.dumps(record)


@pytest.mark.parametrize(("status", "body", "result", "code"), [
    (200, b'{"code":9499}', "known_failure", 9499),
    (200, b'{"code":11232}', "known_failure", 11232),
    (302, b'{"code":0}', "unknown", None),
    (503, b'{"code":0}', "unknown", None),
    (200, b'{"code":"0"}', "unknown", None),
    (200, b"x" * 65_537, "unknown", None),
])
def test_only_confirmed_acceptance_can_update_sent_index(queued, status, body, result, code):
    store, clock = queued
    exchange = Mock(side_effect=lambda request: response(status, body))
    assert asyncio.run(deliver(store, clock, exchange)) == result
    clock.value += timedelta(seconds=6)
    assert asyncio.run(deliver(store, clock, exchange)) == "no_due_card"
    exchange.assert_called_once()
    record = store.read_delivery(FIRST)
    assert record["status"] == result and record["attempts"][0]["code"] == code
    assert not store.read_state().sent.signatures


def test_timeout_and_crash_never_resend(queued):
    store, clock = queued

    async def crash(request):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(deliver(store, clock, crash))
    assert store.read_delivery(FIRST)["status"] == "inflight"
    clock.value += timedelta(seconds=5)
    forbidden = Mock(side_effect=AssertionError("must not resend an orphaned claim"))
    assert asyncio.run(deliver(store, clock, forbidden)) == "no_due_card"
    record = store.read_delivery(FIRST)
    assert record["status"] == "unknown" and len(record["attempts"]) == 1
    assert asyncio.run(deliver(store, clock, forbidden)) == "no_due_card"
    forbidden.assert_not_called()


def test_competing_senders_cannot_post_the_same_frozen_card(queued):
    store, clock = queued

    async def compete():
        posted = asyncio.Event()
        release = asyncio.Event()

        async def bot(request):
            posted.set()
            await release.wait()
            return response(200, b'{"code":0}')

        first = asyncio.create_task(deliver(store, clock, bot))
        await posted.wait()
        try:
            assert store.read_delivery(FIRST)["status"] == "inflight"
            forbidden = Mock(side_effect=AssertionError("the second sender must not post"))
            assert await deliver(store, clock, forbidden) == "no_due_card"
            forbidden.assert_not_called()
        finally:
            release.set()
        assert await first == "accepted"

    asyncio.run(compete())
    assert len(store.read_delivery(FIRST)["attempts"]) == 1


def test_total_http_deadline_leaves_unknown(queued):
    store, clock = queued

    async def wait_for_response(request):
        await asyncio.Event().wait()

    assert asyncio.run(deliver(store, clock, wait_for_response, timeout=0.01)) == "unknown"
    record = store.read_delivery(FIRST)
    assert record["attempts"][0]["reason"] == "transport_error"


def test_receipt_write_conflict_and_lost_ack_do_not_post_again(queued, monkeypatch):
    store, clock = queued
    finish = store.finish_delivery

    def commit_then_disconnect(*args):
        assert finish(*args)
        raise ConnectionError("isolated lost acknowledgment")

    finish_with_conflict = Mock(side_effect=[False, None])

    def finish_with_lost_ack(*args):
        if finish_with_conflict(*args) is False:
            return False
        return commit_then_disconnect(*args)

    monkeypatch.setattr(store, "finish_delivery", finish_with_lost_ack)
    exchange = Mock(side_effect=lambda request: response(200, b'{"code":0}'))
    assert asyncio.run(deliver(store, clock, exchange)) == "accepted"
    assert finish_with_conflict.call_count == 2
    assert asyncio.run(deliver(store, clock, exchange)) == "no_due_card"
    exchange.assert_called_once()
    assert store.read_delivery(FIRST)["status"] == "accepted"


def test_expired_card_never_reaches_transport(queued):
    store, clock = queued
    clock.value = END + timedelta(seconds=30)
    forbidden = Mock(side_effect=AssertionError("expired card must not be sent"))
    assert asyncio.run(deliver(store, clock, forbidden)) == "no_due_card"
    assert store.read_delivery(FIRST)["status"] == "expired"
    forbidden.assert_not_called()


def test_card_that_expires_after_the_claim_is_not_posted(queued):
    store, clock = queued
    closes = END + timedelta(seconds=30)
    moments = iter((closes - timedelta(milliseconds=100), closes, closes, closes))
    forbidden = Mock(side_effect=AssertionError("send window closed while preparing the request"))
    assert asyncio.run(deliver(store, lambda: next(moments), forbidden)) == "known_failure"
    assert store.read_delivery(FIRST)["attempts"][0]["reason"] == "send_window_closed"
    forbidden.assert_not_called()


def test_oversized_frozen_card_is_rejected_before_post(monitor_redis, history, monkeypatch):
    store = new_store(monitor_redis)
    clock = Clock(END + timedelta(seconds=1))
    monkeypatch.setattr("src.ops.services.etf_realtime_monitor.runner.render_card",
                        lambda *args, **kwargs: {"content": "数" * 7_000})
    queue_first_card(store, history, clock)
    forbidden = Mock(side_effect=AssertionError("oversized payload must not be sent"))
    assert asyncio.run(deliver(store, clock, forbidden)) == "known_failure"
    assert store.read_delivery(FIRST)["attempts"][0]["reason"] == "card_too_large"
    forbidden.assert_not_called()


def test_retired_target_cannot_be_used_for_delivery(monitor_redis):
    store = new_store(monitor_redis, target="shadow")
    forbidden = Mock(side_effect=AssertionError("shadow state cannot be claimed or sent"))
    store.claim_delivery = forbidden
    with pytest.raises(ValueError, match="live"):
        asyncio.run(deliver(store, Clock(END), forbidden))
    forbidden.assert_not_called()
