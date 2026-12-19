"""Public exchange request contracts and fund daily close evidence."""

import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from decimal import Decimal

from orchestrator.defs.confirmed_business_facts import SHANGHAI

SSE_DAYK = "sse_dayk"
SZSE_REPORT = "szse_report"
SZSE_SNAPSHOT = "szse_snapshot"
BEIJING_CLOSE = time(15, 30)
REGULAR_CLOSE = time(15)
RULE_EFFECTIVE_DATE = date(2026, 7, 6)
SZSE_CLOSE_RULE = "szse_code_range_202603"
_LOF_MARKER = re.compile(r"(?<![A-Z0-9])LOF(?![A-Z0-9])", re.IGNORECASE)


@dataclass(frozen=True)
class FundBasicNames:
    reference_fingerprint: str
    cname: str | None
    csname: str | None
    extname: str | None

    def close(self) -> time:
        return (
            REGULAR_CLOSE
            if any(_LOF_MARKER.search(name or "") for name in (self.cname, self.csname, self.extname))
            else BEIJING_CLOSE
        )


def _snapshot_close(
    ts_code: str, exchange_name: str, basic_names: FundBasicNames | None, rule: str | None,
) -> time:
    if rule == SZSE_CLOSE_RULE:
        # SZSE code table (March 2026). 16xxxx funds do not trade after hours.
        return REGULAR_CLOSE if re.fullmatch(r"16[0-9]{4}\.SZ", ts_code) else BEIJING_CLOSE
    if rule is not None:
        raise ValueError("unknown_snapshot_close_rule")
    # Only unversioned archives used names to infer the session.
    if basic_names is not None:
        return basic_names.close()
    return REGULAR_CLOSE if "LOF" in exchange_name.upper() else BEIJING_CLOSE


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
    return _sse_trade(volume, amount)


def _sse_trade(volume, amount) -> Finding:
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
    return _sz_report_trade(row["cjgs"], row["cjje"])


def _sz_report_trade(volume, amount) -> Finding:
    volume, amount = _number(volume), _number(amount)
    if volume or amount:
        return Finding("traded", "positive_daily_volume_or_amount")
    return Finding("unverified", "needs_exact_szse_snapshot")


def _matching_sz_snapshot(
    data: dict, ts_code: str, day: date, evidence: dict, basic_names: FundBasicNames | None,
    snapshot_close_rule: str | None,
) -> Finding:
    if data["code"] != "0":
        return Finding("unverified", "snapshot_unavailable")
    row = data["data"]
    if row["code"] != ts_code[:6]:
        return Finding("unverified", "wrong_security")
    market_time = datetime.fromisoformat(row["marketTime"]).replace(tzinfo=SHANGHAI)
    evidence["official_date_or_time"] = market_time.isoformat()
    if market_time.date() != day:
        return Finding("unverified", "target_day_missing")
    market_close = _snapshot_close(ts_code, row["name"], basic_names, snapshot_close_rule)
    if snapshot_close_rule is not None:
        evidence["close_proof"]["snapshot_close_rule"] = snapshot_close_rule
    if basic_names is not None:
        evidence["close_proof"]["fund_basic_names"] = asdict(basic_names)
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
    return _sz_snapshot_trade(row)


def _sz_snapshot_trade(row: dict) -> Finding:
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


def _stored_row(entry: dict) -> dict:
    fields = entry["source_fields"]
    result = {}
    for name, field in fields.items():
        value = field["value"]
        kind = field["type"]
        if kind == "number":
            result[name] = _number(value)
        elif (
            kind == "null" and value is None or kind == "string" and type(value) is str
        ):
            result[name] = value
        else:
            raise ValueError("invalid_source_field")
    return result


def _stored_finding(
    entry: dict, *, day: date, code: str, source: str, basic_reference_fingerprint: str | None = None
) -> Finding:
    params = entry["request_params"]
    lookback = -params["begin"] if source == SSE_DAYK else 0
    request = exchange_request(source, code, day, lookback)
    proof = entry["close_proof"]
    observed = datetime.fromisoformat(entry["queried_at"])
    received = datetime.fromisoformat(proof["received_at"])
    session_end = datetime.combine(day, BEIJING_CLOSE, tzinfo=SHANGHAI)
    if (
        entry["schema_version"] != 1
        or entry["source"] != source
        or entry["ts_code"] != code
        or entry["trade_date"] != day.isoformat()
        or entry["url"] != request.url
        or entry["publisher"] != request.publisher
        or params != request.params
        or (source == SSE_DAYK and (type(lookback) is not int or lookback <= 0))
        or not all(
            re.fullmatch(r"[0-9a-f]{64}", entry[name])
            for name in ("response_sha256", "report_sha256")
        )
        or received < observed
        or datetime.fromisoformat(proof["queried_at"]) != observed
        or datetime.fromisoformat(proof["session_ends_at"]) != session_end
        or observed <= session_end
        or day < RULE_EFFECTIVE_DATE
    ):
        raise ValueError("invalid_stored_evidence")
    row = _stored_row(entry)
    official = entry["official_date_or_time"]
    if source == SZSE_SNAPSHOT:
        market_time = datetime.fromisoformat(official).astimezone(SHANGHAI)
        basic_names = None
        if "fund_basic_names" in proof:
            basic_names = FundBasicNames(**proof["fund_basic_names"])
            if basic_reference_fingerprint is None or basic_names.reference_fingerprint != basic_reference_fingerprint:
                raise ValueError("invalid_stored_basic_reference")
        if "snapshot_close_rule" in proof and (basic_names is None or proof["snapshot_close_rule"] is None):
            raise ValueError("invalid_stored_close")
        close = _snapshot_close(code, row["name"], basic_names, proof.get("snapshot_close_rule"))
        if (
            datetime.fromisoformat(official).utcoffset() is None
            or market_time.date() != day
            or market_time.time() < close
            or proof["snapshot_session_ends_at"] != close.isoformat()
        ):
            raise ValueError("invalid_stored_close")
        return _sz_snapshot_trade(row)
    if official != day.isoformat():
        raise ValueError("invalid_stored_date")
    if source == SSE_DAYK:
        return _sse_trade(row["volume"], row["amount"])
    return _sz_report_trade(row["cjgs"], row["cjje"])


def registered_trade_status(
    entries: tuple[dict, ...], day: date, code: str, *, basic_reference_fingerprint: str | None = None
) -> str | None:
    """Check the persisted exchange fields without a file or network read."""
    try:
        primary, *remaining = entries
        source = SSE_DAYK if code.endswith(".SH") else SZSE_REPORT
        result = _stored_finding(primary, day=day, code=code, source=source)
        if result.reason == "needs_exact_szse_snapshot":
            (snapshot,) = remaining
            result = _stored_finding(
                snapshot, day=day, code=code, source=SZSE_SNAPSHOT,
                basic_reference_fingerprint=basic_reference_fingerprint,
            )
            if snapshot["report_sha256"] != primary["report_sha256"]:
                return None
        elif remaining:
            return None
        if result.status in {"traded", "no_trade"} and all(
            entry["trade_status"] == result.status for entry in entries
        ):
            return result.status
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
        return None
    return None


def classify_response(
    request: ExchangeRequest,
    response: ReceivedResponse,
    evidence: dict,
    *,
    basic_names: FundBasicNames | None = None,
    snapshot_close_rule: str | None = SZSE_CLOSE_RULE,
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
    }
    try:
        data = json.loads(response.body, parse_float=Decimal)
        if request.source == SZSE_SNAPSHOT:
            return _matching_sz_snapshot(
                data, request.ts_code, day, evidence, basic_names, snapshot_close_rule,
            )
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
