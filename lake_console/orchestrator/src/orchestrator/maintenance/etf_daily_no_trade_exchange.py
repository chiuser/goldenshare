"""Bounded network transport for the fund daily coverage audit."""

import subprocess
from datetime import datetime
from urllib.parse import urlencode

from orchestrator.defs.confirmed_business_facts import SHANGHAI
from orchestrator.defs.fund_daily_exchange_evidence import (
    ExchangeRequest,
    ReceivedResponse,
)


class ExchangeRequestError(RuntimeError):
    """A bounded source request did not return a usable HTTP response."""


def fetch_exchange(request: ExchangeRequest, timeout: float) -> ReceivedResponse:
    queried_at = datetime.now(SHANGHAI)
    result = subprocess.run(
        [
            "curl",
            "--disable",
            "--silent",
            "--show-error",
            "--fail",
            "--max-time",
            str(timeout),
            "--referer",
            request.referer,
            "--write-out",
            "\n%{http_code}",
            "--url",
            f"{request.url}?{urlencode(request.params)}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode == 28:
        raise ExchangeRequestError("request_timeout")
    body, _, status = result.stdout.rpartition(b"\n")
    if result.returncode or status != b"200":
        raise ExchangeRequestError("request_failed")
    return ReceivedResponse(body, queried_at, datetime.now(SHANGHAI))
