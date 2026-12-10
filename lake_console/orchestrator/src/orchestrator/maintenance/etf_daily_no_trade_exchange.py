"""Only the three exchange requests used by the fund-daily coverage audit."""

import json
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from urllib.parse import urlencode

from orchestrator.defs.confirmed_business_facts import SHANGHAI

SSE_DAYK = "sse_dayk"
SZSE_REPORT = "szse_report"
SZSE_SNAPSHOT = "szse_snapshot"
BEIJING_CLOSE = time(15, 30)
REGULAR_CLOSE = time(15)
RULE_EFFECTIVE_DATE = date(2026, 7, 6)


@dataclass(frozen=True)
class ExchangeRequest:
    source: str
    ts_code: str
    trade_date: date
    url: str
    params: dict
    referer: str
    publisher: str


@dataclass(frozen=True)
class ReceivedResponse:
    body: bytes
    queried_at: datetime
    received_at: datetime


@dataclass(frozen=True)
class Finding:
    status: str
    reason: str


class ExchangeRequestError(RuntimeError):
    """A bounded source request did not return a usable HTTP response."""


def exchange_request(
    source: str, ts_code: str, day: date, lookback: int
) -> ExchangeRequest:
    code, _ = ts_code.split(".")
    if source == SSE_DAYK:
        return ExchangeRequest(
            source,
            ts_code,
            day,
            f"https://yunhq.sse.com.cn:32042/v1/sh1/dayk/{code}",
            {"begin": -lookback, "end": -1, "select": "date,close,volume,amount"},
            "https://star.sse.com.cn/assortment/fund/lof/market/",
            "上海证券交易所",
        )
    if source == SZSE_REPORT:
        path = "/api/report/ShowReport/data"
        params = {
            "SHOWTYPE": "JSON",
            "CATALOGID": "1815_stock_snapshot",
            "TABKEY": "tab2",
            "PAGENO": 1,
            "txtDMorJC": code,
            "txtBeginDate": day.isoformat(),
            "txtEndDate": day.isoformat(),
        }
    elif source == SZSE_SNAPSHOT:
        path = "/api/market/ssjjhq/getTimeData"
        params = {"marketId": 1, "code": code}
    else:
        raise ValueError(f"未知行情请求类型 {source}")
    return ExchangeRequest(
        source,
        ts_code,
        day,
        f"https://www.szse.cn{path}",
        params,
        "https://www.szse.cn/market/trend/index.html",
        "深圳证券交易所",
    )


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


def _number(value) -> Decimal:
    if type(value) not in (str, int, Decimal):
        raise ValueError("invalid_number")
    number = Decimal(str(value).replace(",", ""))
    if not number.is_finite() or number < 0:
        raise ValueError("invalid_number")
    return number


def _source_fields(row: dict, units: dict) -> dict:
    return {
        name: {
            "value": str(row[name]) if isinstance(row[name], Decimal) else row[name],
            "type": "number"
            if type(row[name]) in (int, Decimal)
            else "null"
            if row[name] is None
            else "string",
            "unit": units[name],
        }
        for name in units
    }


def _matching_sse(data: dict, code: str, day: date, evidence: dict) -> Finding:
    if data["code"] != code:
        return Finding("unverified", "wrong_security")
    compact = int(day.strftime("%Y%m%d"))
    rows = [row for row in data["kline"] if row[0] == compact]
    if len(rows) != 1:
        return Finding(
            "unverified", "target_day_missing" if not rows else "duplicate_source_day"
        )
    _, close, volume, amount = rows[0]
    evidence["official_date_or_time"] = day.isoformat()
    evidence["source_fields"] = _source_fields(
        {"close": close, "volume": volume, "amount": amount},
        {"close": "元", "volume": "份", "amount": "元"},
    )
    volume, amount = _number(volume), _number(amount)
    if volume or amount:
        return Finding("traded", "positive_daily_volume_or_amount")
    return Finding("no_trade", "zero_sse_daily_bar")


def _matching_sz_report(data: list, code: str, day: date, evidence: dict) -> Finding:
    blocks = [
        block
        for block in data
        if block["metadata"]["catalogid"] == "1815_stock_snapshot"
        and block["metadata"]["tabkey"] == "tab2"
    ]
    (block,) = blocks
    rows = block["data"]
    if not rows:
        return Finding("unverified", "target_day_missing")
    if (
        block.get("error")
        or block["metadata"]["pagecount"] != 1
        or block["metadata"]["recordcount"] != 1
        or len(rows) != 1
    ):
        return Finding("unverified", "invalid_report_scope")
    row = rows[0]
    if row["zqdm"] != code or row["jyrq"] != day.isoformat():
        return Finding("unverified", "wrong_security_or_date")
    evidence["official_date_or_time"] = row["jyrq"]
    evidence["source_fields"] = _source_fields(
        row, {"zqjc": None, "cjgs": "万份", "cjje": "万元"}
    )
    volume, amount = _number(row["cjgs"]), _number(row["cjje"])
    if volume or amount:
        return Finding("traded", "positive_daily_volume_or_amount")
    return Finding("unverified", "needs_exact_szse_snapshot")


def _matching_sz_snapshot(data: dict, code: str, day: date, evidence: dict) -> Finding:
    if data["code"] != "0":
        return Finding("unverified", "snapshot_unavailable")
    row = data["data"]
    if row["code"] != code:
        return Finding("unverified", "wrong_security")
    market_time = datetime.fromisoformat(row["marketTime"]).replace(tzinfo=SHANGHAI)
    evidence["official_date_or_time"] = market_time.isoformat()
    if market_time.date() != day:
        return Finding("unverified", "target_day_missing")
    market_close = REGULAR_CLOSE if "LOF" in row["name"].upper() else BEIJING_CLOSE
    evidence["close_proof"]["snapshot_session_ends_at"] = market_close.isoformat()
    if market_time.time() < market_close:
        return Finding("unverified", "snapshot_before_close")
    evidence["source_fields"] = _source_fields(
        row,
        {
            "name": None,
            "amount": "元",
            "volume": "源快照单位",
            "now": "元",
            "amountAhT": "元",
            "volumeAhT": "源快照单位",
        },
    )
    volume = None if row["volume"] is None else _number(row["volume"])
    amount = _number(row["amount"])
    after_volume, after_amount = _number(row["volumeAhT"]), _number(row["amountAhT"])
    if amount + after_amount >= 100:
        # The report's smallest displayed amount is 0.01 万元.
        return Finding("unverified", "conflicting_exchange_evidence")
    if volume or amount or after_volume or after_amount:
        return Finding("traded", "positive_exact_snapshot")
    if row["now"] is not None:
        return Finding("unverified", "conflicting_exchange_evidence")
    return Finding("no_trade", "zero_exact_szse_snapshot")


def classify_response(
    request: ExchangeRequest,
    response: ReceivedResponse,
    evidence: dict,
) -> Finding:
    day = request.trade_date
    captured = response.queried_at.astimezone(SHANGHAI)
    session_end = datetime.combine(day, BEIJING_CLOSE, tzinfo=SHANGHAI)
    evidence["close_proof"] = {
        "session_ends_at": session_end.isoformat(),
        "queried_at": captured.isoformat(),
        "received_at": response.received_at.isoformat(),
    }
    if day < RULE_EFFECTIVE_DATE:
        return Finding("unverified", "historical_session_unverified")
    if captured <= session_end:
        return Finding("unverified", "request_before_close")
    parsers = {
        SSE_DAYK: _matching_sse,
        SZSE_REPORT: _matching_sz_report,
        SZSE_SNAPSHOT: _matching_sz_snapshot,
    }
    try:
        data = json.loads(response.body, parse_float=Decimal)
        return parsers[request.source](data, request.ts_code[:6], day, evidence)
    except (
        ArithmeticError,
        AttributeError,
        IndexError,
        KeyError,
        TypeError,
        ValueError,
    ):
        return Finding("unverified", "invalid_exchange_response")
