import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from http.client import HTTPException
from typing import Literal
from urllib import error, request

import dagster as dg

FEISHU_WEBHOOK_URL_ENV_VAR = "GOLDENSHARE_FEISHU_WEBHOOK_URL"
FEISHU_WEBHOOK_SECRET_ENV_VAR = "GOLDENSHARE_FEISHU_WEBHOOK_SECRET"
DAGSTER_WEB_URL_ENV_VAR = "GOLDENSHARE_DAGSTER_WEB_URL"
DEFAULT_WEBHOOK_TIMEOUT_SECONDS = 5.0
DEFAULT_TEXT_MAX_LENGTH = 3500
WEBHOOK_BODY_LIMIT = 20_000
_RECEIPT_LIMIT = 65_536
_WEBHOOK = re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9_-]+")


def build_feishu_signature(timestamp: int, secret: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}".encode()
    digest = hmac.new(string_to_sign, digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def truncate_text(text: str, max_length: int) -> str:
    if max_length <= 0:
        return ""
    if len(text) <= max_length:
        return text

    suffix = "\n...[truncated]"
    if max_length <= len(suffix):
        return text[:max_length]
    return text[: max_length - len(suffix)] + suffix


@dataclass(frozen=True)
class CardReceipt:
    status: Literal["accepted", "retryable", "rejected", "indeterminate"]
    code: int | None = None
    sub_code: str | None = None


def validate_card_webhook(webhook: str) -> None:
    if not _WEBHOOK.fullmatch(webhook):
        raise ValueError("Invalid Feishu audit webhook configuration")


def signed_card_body(card: dict, timestamp: int, secret: str) -> bytes:
    return json.dumps({
        "timestamp": str(timestamp),
        "sign": build_feishu_signature(timestamp, secret),
        "msg_type": "interactive",
        "card": card,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def classify_card_receipt(status: int, body: bytes) -> CardReceipt:
    if not 200 <= status < 300 or len(body) > _RECEIPT_LIMIT:
        return CardReceipt("indeterminate")
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):
        return CardReceipt("indeterminate")
    code = result.get("code") if isinstance(result, dict) else None
    if type(code) is not int:
        return CardReceipt("indeterminate")
    if code == 0:
        return CardReceipt("accepted", code)
    if code == 11232:
        return CardReceipt("retryable", code)
    # Keep only the numeric card diagnostic. ErrorValue may include message content.
    message = result.get("msg")
    match = None
    if isinstance(message, str):
        match = re.search(r"(?:^|\bext=)ErrCode:\s*([0-9]+)(?=\s*(?:;|$))", message.partition("ErrorValue:")[0])
    outcome = "rejected" if code in {9499, 19021, 19022, 19024} else "indeterminate"
    return CardReceipt(outcome, code, match[1] if match else None)


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_signed_card(webhook: str, body: bytes) -> CardReceipt:
    validate_card_webhook(webhook)
    if len(body) > WEBHOOK_BODY_LIMIT:
        raise ValueError("Feishu audit card exceeds the body limit")
    call = request.Request(
        webhook, data=body, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST",
    )
    try:
        with request.build_opener(_NoRedirect()).open(call, timeout=DEFAULT_WEBHOOK_TIMEOUT_SECONDS) as response:
            return classify_card_receipt(response.status, response.read(_RECEIPT_LIMIT + 1))
    except (OSError, HTTPException, ValueError):
        return CardReceipt("indeterminate")


class FeishuWebhookResource(dg.ConfigurableResource):
    webhook_url_env_var: str = FEISHU_WEBHOOK_URL_ENV_VAR
    webhook_secret_env_var: str = FEISHU_WEBHOOK_SECRET_ENV_VAR
    dagster_web_url_env_var: str = DAGSTER_WEB_URL_ENV_VAR
    timeout_seconds: float = DEFAULT_WEBHOOK_TIMEOUT_SECONDS
    text_max_length: int = DEFAULT_TEXT_MAX_LENGTH

    def run_url(self, run_id: str) -> str | None:
        base_url = (dg.EnvVar(self.dagster_web_url_env_var).get_value(default="") or "").strip()
        if not base_url:
            return None
        return f"{base_url.rstrip('/')}/runs/{run_id}"

    def send_text(self, text: str) -> None:
        webhook_url = (dg.EnvVar(self.webhook_url_env_var).get_value(default="") or "").strip()
        if not webhook_url:
            raise RuntimeError(f"Missing {self.webhook_url_env_var}; cannot send Feishu alert.")

        payload: dict[str, object] = {
            "msg_type": "text",
            "content": {"text": truncate_text(text, self.text_max_length)},
        }
        secret = (dg.EnvVar(self.webhook_secret_env_var).get_value(default="") or "").strip()
        if secret:
            timestamp = int(time.time())
            payload["timestamp"] = str(timestamp)
            payload["sign"] = build_feishu_signature(timestamp, secret)

        request_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        webhook_request = request.Request(
            webhook_url,
            data=request_body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )

        try:
            with request.urlopen(webhook_request, timeout=self.timeout_seconds) as response:
                response_status = response.status
                response_body = response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            response_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Feishu webhook returned HTTP {exc.code}: {truncate_text(response_body, 500)}"
            ) from exc
        except error.URLError as exc:
            raise RuntimeError(f"Feishu webhook request failed: {exc.reason}") from exc

        if response_status < 200 or response_status >= 300:
            raise RuntimeError(
                f"Feishu webhook returned HTTP {response_status}: "
                f"{truncate_text(response_body, 500)}"
            )
        self._raise_for_feishu_error(response_body)

    @staticmethod
    def _raise_for_feishu_error(response_body: str) -> None:
        if not response_body.strip():
            return

        try:
            body = json.loads(response_body)
        except json.JSONDecodeError:
            return

        code = body.get("code", body.get("StatusCode"))
        if code in (None, 0, "0"):
            return

        message = body.get("msg", body.get("StatusMessage", response_body))
        raise RuntimeError(f"Feishu webhook rejected message: code={code}, message={message}")
