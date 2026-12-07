"""Drain the official news delivery ledger independently of model inference."""

import argparse
from datetime import datetime
import fcntl
import os
from pathlib import Path
from time import sleep

from src.app.runtime.news_intelligence.feishu_delivery import send_one
from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.services.wealth.market.trading_assistant.feishu_protocol import validate_webhook
from src.biz.services.wealth.market.trading_assistant.feishu_transport import FeishuTransport
from src.biz.services.wealth.market.trading_assistant.notification_policy import TradingAssistantNotificationPolicyV1
from src.biz.services.wealth.news_intelligence.scheduled_screening import BEIJING


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    path = args.output / "schedule.sqlite3"
    if not path.is_file():
        raise SystemExit("正式新闻发送账本尚未初始化")
    webhook = validate_webhook(os.environ.get("GOLDENSHARE_NEWS_FEISHU_WEBHOOK", ""))
    secret = os.environ.get("GOLDENSHARE_NEWS_FEISHU_SECRET", "")
    if not secret:
        raise SystemExit("新闻飞书签名未配置")
    policy = TradingAssistantNotificationPolicyV1()
    transport = FeishuTransport(policy)
    with (args.output / "delivery.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger = ShadowLedger(path)
        ledger.recover_interrupted_sends(datetime.now(BEIJING))
        print("news_feishu ready", flush=True)
        while True:
            key = send_one(ledger, datetime.now(BEIJING), transport, webhook, secret)
            sleep(policy.min_robot_interval_ms / 1000 if key is not None else 2)


if __name__ == "__main__":
    main()
