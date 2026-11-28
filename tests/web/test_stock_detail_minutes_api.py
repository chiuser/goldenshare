from __future__ import annotations

import base64
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.app.auth.dependencies import get_current_user_optional
from src.app.auth.dependencies import get_web_settings as auth_settings
from src.app.dependencies import get_db_session
from src.app.dependencies.stock_minute_technical_indicators import run_stock_minute_page
from src.app.exceptions import install_exception_handlers
from src.app.runtime.technical_indicators.composition import create_runtime
from src.biz.api.wealth.market import stock_detail_minute_nine_turn, stock_detail_minutes
from src.biz.queries.wealth.market.stock_detail_minutes.stock_minute_calculation_reader import StockMinuteCalculationReader
from src.biz.queries.wealth.market.stock_minute_nine_turn import stock_minute_nine_turn_query_service
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import NineTurnContractError
from src.foundation.config.settings import Settings
from tests.foundation.technical_indicators.test_stock_minutes_recent import CODE, _write_factor, _write_minutes, minute

PREFIX = "/wealth/market/stock-detail"
DAY = "2026-11-17"


@pytest.fixture
def minute_client(tmp_path):
    settings = Settings(
        _env_file=None, APP_ENV="local", WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED=True,
        GOLDENSHARE_LAKE_ROOT=str(tmp_path),
    )

    @asynccontextmanager
    async def lifespan(app):
        runtime = create_runtime(settings)
        app.state.technical_indicator_runtime = runtime
        try:
            yield
        finally:
            await runtime.aclose()

    app = FastAPI(lifespan=lifespan)
    install_exception_handlers(app)
    app.include_router(stock_detail_minutes.build_router(run_page=run_stock_minute_page))
    app.include_router(stock_detail_minute_nine_turn.build_router(run_page=run_stock_minute_page))
    app.dependency_overrides[get_current_user_optional] = lambda: SimpleNamespace(id=1)
    app.dependency_overrides[get_db_session] = lambda: SimpleNamespace(
        info={}, get=lambda _, code: SimpleNamespace(security_type="EQUITY") if code == CODE else None,
    )
    with TestClient(app) as client:
        yield client


def _sample(root):
    _write_minutes(root, 30, 17, [
        (minute(17, 9, 30), 7, 7, 7, 7, 1, 7),
        (minute(17, 10, 0), 8, 10, 8, 9, 2, 18),
        (minute(17, 10, 30), 9, 10, 8, 9, 3, 27),
        (minute(17, 11, 0), 9, 10, 8, 9, 4, 36),
        (minute(17, 11, 30), 10, 11, 9, 10, 5, 50),
        (minute(17, 13, 30), 10, 11, 9, 10, 6, 60),
        (minute(17, 14, 0), 11, 12, 10, 11, 7, 77),
        (minute(17, 14, 30), 11, 12, 10, 11, 8, 88),
        (minute(17, 15, 0), 11, 12, 10, 11, 9, 99),
    ])
    _write_factor(root, 17, 2)
    _write_factor(root, 18, 4)


def _get(client, path, **params):
    return client.get(f"{PREFIX}/{path}", params={"tsCode": CODE, "freq": 90, "endDate": DAY, **params})


def test_stock_minutes_chart_and_standalone_routes_match_one_calculation(minute_client, tmp_path):
    _sample(tmp_path)
    response = _get(minute_client, "minutes", debug=1)
    assert response.status_code == 200, response.text
    body = response.json()
    bars = body["bars"]
    times = [f"{DAY}T{clock}:00+08:00" for clock in ("11:00", "14:00", "15:00")]
    assert [bar["tradeTime"] for bar in bars] == times
    assert [item["tradeTime"] for item in body["indicators"]] == times
    assert (bars[0]["open"], bars[0]["close"], bars[0]["vol"], bars[0]["amount"]) == (3.5, 4.5, 10, 88)
    assert body["meta"]["limit"] == 500
    assert body["dataStatus"]["status"] == "READY"
    assert body["debugInfo"]["sourceDatasets"] == ["silver/quote/stk_mins", "silver/quote/adj_factor"]
    indicators = _get(minute_client, "minute-indicators")
    nine_turn = _get(minute_client, "minute-nine-turn", debug=1)
    assert indicators.status_code == nine_turn.status_code == 200
    assert indicators.json()["items"] == body["indicators"]
    standalone = nine_turn.json()
    assert standalone.pop("debugInfo")["sourceDatasets"] == body["debugInfo"]["sourceDatasets"]
    assert standalone == {key: value for key, value in body["nineTurn"].items() if key != "debugInfo"}
    assert body["nineTurn"]["meta"]["sourceRowCount"] == body["nineTurn"]["meta"]["matchedRowCount"] == 3
    assert body["nineTurn"]["meta"]["missingRowCount"] == 0


def test_stock_minutes_read_a_legacy_cursor_and_preserve_earlier_same_day_bars(minute_client, tmp_path):
    _sample(tmp_path)
    # This is the v1 wire format, with the old bars route's effective endDate.
    cursor = base64.urlsafe_b64encode(json.dumps({
        "v": 1, "dataset": "bars", "tsCode": CODE, "freq": 90, "startDate": None, "endDate": DAY,
        "beforeTradeDate": DAY, "beforeTradeTime": "15:00:00.000000",
    }).encode()).decode().rstrip("=")
    first = _get(minute_client, "minutes", limit=1).json()
    assert first["bars"][0]["tradeTime"] == f"{DAY}T15:00:00+08:00"
    assert first["meta"]["hasMore"]
    page = _get(minute_client, "minutes", limit=1, cursor=cursor)
    assert page.status_code == 200, page.text
    assert page.json()["bars"][0]["tradeTime"] == f"{DAY}T14:00:00+08:00"
    assert page.json()["meta"]["hasMore"]
    assert _get(minute_client, "minutes", cursor=first["meta"]["nextCursor"]).json()["meta"]["count"] == 2
    assert _get(minute_client, "minute-indicators", cursor=cursor).status_code == 400
    nine_cursor = first["nineTurn"]["meta"]["nextCursor"]
    assert _get(minute_client, "minute-nine-turn", cursor=nine_cursor).json()["meta"]["sourceRowCount"] == 2


def test_stock_minutes_short_period_has_no_nine_turn_and_large_limit_returns_actual_count(minute_client, tmp_path):
    _write_minutes(tmp_path, 1, 17, [(minute(17, 9, 30), 8, 9, 7, 8, 2, 16)])
    _write_factor(tmp_path, 17, 2)
    response = _get(minute_client, "minutes", freq=1, limit=500)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["limit"] == 500
    assert body["meta"]["count"] == 1
    assert len(body["indicators"]) == 1
    assert body["nineTurn"] is None


def test_stock_minutes_empty_delayed_and_source_contract_failure(minute_client, tmp_path):
    folder = tmp_path / "silver/quote/stk_mins/freq=30"
    folder.mkdir(parents=True)
    assert _get(minute_client, "minutes").json()["dataStatus"]["status"] == "DELAYED"
    assert minute_client.get(f"{PREFIX}/minutes", params={"tsCode": CODE, "freq": 90}).json()["dataStatus"]["status"] == "EMPTY"
    _write_minutes(tmp_path, 30, 17, [
        (minute(17, h, m), 8, 8, 8, 8, 2, 16) for h, m in ((14, 30), (15, 0))
    ])
    _write_factor(tmp_path, 18, 2)
    empty = _get(minute_client, "minutes", tsCode="000001.SZ", debug=1).json()
    assert empty["dataStatus"]["status"] == "DELAYED"
    assert empty["debugInfo"]["scannedFileCount"] == 1
    assert empty["debugInfo"]["elapsedMs"] > 0
    response = _get(minute_client, "minutes")
    assert response.status_code == 503
    assert response.json()["code"] == "SM_SOURCE_CONTRACT_INVALID"
    nine_turn = _get(minute_client, "minute-nine-turn")
    assert nine_turn.status_code == 500
    assert nine_turn.json()["code"] == "NT_SOURCE_CONTRACT_INVALID"


@pytest.mark.parametrize("security", [None, SimpleNamespace(security_type="INDEX")], ids=["missing", "not-stock"])
def test_minute_nine_turn_checks_stock_identity_before_reading(minute_client, monkeypatch, security):
    monkeypatch.setitem(minute_client.app.dependency_overrides, get_db_session,
                        lambda: SimpleNamespace(info={}, get=lambda *_: security))

    def unexpected_read(*args, **kwargs):
        pytest.fail("An unsupported stock identity reached the minute reader")

    monkeypatch.setattr(StockMinuteCalculationReader, "read", unexpected_read)
    response = _get(minute_client, "minute-nine-turn", tsCode="600999.SH")
    assert response.status_code == 404
    assert response.json()["code"] == "NT_NOT_FOUND"
    assert response.json()["message"] == "未找到股票标的：600999.SH"


def test_stock_minute_routes_keep_their_contract_error_responses(minute_client, tmp_path, monkeypatch):
    _sample(tmp_path)

    def invalid_marker(**kwargs):
        raise NineTurnContractError("Invalid marker input to the shared assembler")

    monkeypatch.setattr(stock_minute_nine_turn_query_service, "build_nine_turn_response", invalid_marker)
    for path, status, code, message in (
        ("minutes", 503, "SM_SOURCE_CONTRACT_INVALID", "分钟源数据合同校验失败。"),
        ("minute-nine-turn", 500, "NT_SOURCE_CONTRACT_INVALID", "股票分钟九转源数据合同校验失败。"),
    ):
        response = _get(minute_client, path)
        assert response.status_code == status
        assert response.json()["code"] == code
        assert response.json()["message"] == message


@pytest.mark.parametrize("params", [{"freq": 2}, {"startDate": "2023-12-31"}, {"startDate": "2026-11-18"}])
def test_stock_minutes_rejects_invalid_frequency_or_date_window(minute_client, params):
    response = _get(minute_client, "minutes", **params)
    assert response.status_code == 400
    assert response.json()["code"] == "SM_REQUEST_INVALID"


def test_stock_minutes_use_existing_auth_and_reject_oversized_final_body(minute_client, tmp_path, monkeypatch):
    from src.app.dependencies import stock_minute_technical_indicators

    monkeypatch.setattr(
        auth_settings(), "quote_api_auth_required", True,
    )
    minute_client.app.dependency_overrides[get_current_user_optional] = lambda: None
    assert _get(minute_client, "minutes").status_code == 401
    minute_client.app.dependency_overrides[get_current_user_optional] = lambda: SimpleNamespace(id=1)
    _sample(tmp_path)
    full = _get(minute_client, "minutes").content
    monkeypatch.setattr(stock_minute_technical_indicators, "MAX_RESPONSE_BYTES", len(full) - 1)
    response = _get(minute_client, "minutes")
    assert response.status_code == 400
    assert response.json()["code"] == "SM_REQUEST_INVALID"


@pytest.mark.parametrize("route", ("minutes", "minute-indicators", "minute-nine-turn"))
@pytest.mark.parametrize("limit", (None, "1", "300", "500", "501", "0", "1.5"))
def test_stock_minute_page_request_size(minute_client, tmp_path, monkeypatch, route, limit):
    from goldenshare_technical_indicators.service import TechnicalIndicatorService
    from src.app.dependencies import stock_minute_technical_indicators as dependency

    _sample(tmp_path)
    submitted, calculated = [], []
    original_execute = dependency._execute
    original_calculate = TechnicalIndicatorService.calculate_with_source

    async def execute(*args, **kwargs):
        submitted.append(True)
        return await original_execute(*args, **kwargs)

    def calculate(service, request, **kwargs):
        assert request.start is None
        calculated.append(request.latest_rows)
        return original_calculate(service, request, **kwargs)

    monkeypatch.setattr(dependency, "_execute", execute)
    monkeypatch.setattr(TechnicalIndicatorService, "calculate_with_source", calculate)
    if limit is None:
        spec = minute_client.get("/openapi.json").json()["paths"][f"{PREFIX}/{route}"]["get"]
        assert all(item["name"] != "startDate" for item in spec["parameters"])
        parameter = next(param for param in spec["parameters"] if param["name"] == "limit")
        if route == "minute-nine-turn":
            assert "默认 500，范围 1–500" in parameter["description"]
        else:
            schema = parameter["schema"]
            assert (schema["minimum"], schema["maximum"], schema["default"]) == (1, 500, 500)
    response = _get(minute_client, route, **({"limit": limit} if limit is not None else {}))
    if limit in {"501", "0", "1.5"}:
        expected = (400, "NT_REQUEST_INVALID") if route == "minute-nine-turn" else (422, "validation_error")
        assert (response.status_code, response.json()["code"]) == expected
        assert submitted == calculated == []
    else:
        assert response.status_code == 200, response.text
        assert submitted == [True]
        assert calculated == [int(limit) if limit is not None else 500]


@pytest.mark.parametrize("route,dataset,error", (
    ("minutes", "bars", "SM_REQUEST_INVALID"),
    ("minute-indicators", "indicators", "SM_REQUEST_INVALID"),
    ("minute-nine-turn", "stock_minute_nine_turn", "NT_REQUEST_INVALID"),
))
def test_stock_minute_retired_start_date_and_v1_cursor(minute_client, tmp_path, monkeypatch, route, dataset, error):
    from goldenshare_technical_indicators.service import TechnicalIndicatorService
    from src.app.dependencies import stock_minute_technical_indicators as dependency

    _sample(tmp_path)
    submitted, calculated = [], []
    execute = dependency._execute
    calculate = TechnicalIndicatorService.calculate_with_source

    async def observe_execute(*args, **kwargs):
        submitted.append(True)
        return await execute(*args, **kwargs)

    def observe_calculate(service, request, **kwargs):
        calculated.append((request.start, request.latest_rows))
        return calculate(service, request, **kwargs)

    monkeypatch.setattr(dependency, "_execute", observe_execute)
    monkeypatch.setattr(TechnicalIndicatorService, "calculate_with_source", observe_calculate)
    params = [("tsCode", CODE), ("freq", "90"), ("endDate", DAY), ("limit", "2")]
    path = f"{PREFIX}/{route}"
    for values in ((DAY,), ("",), ("bad",), (DAY, DAY)):
        response = minute_client.get(path, params=[*params, *(("startDate", value) for value in values)])
        assert (response.status_code, response.json()["code"]) == (400, error)
    assert submitted == calculated == []

    def cursor(start):
        payload = {"v": 1, "dataset": dataset, "tsCode": CODE, "freq": 90, "startDate": start, "endDate": DAY,
                   "beforeTradeDate": DAY, "beforeTradeTime": "14:00:00.000000"}
        if route == "minute-nine-turn":
            payload["subjectType"] = "stock"
        return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")

    rejected = _get(minute_client, route, limit=2, cursor=cursor(DAY))
    assert (rejected.status_code, rejected.json()["code"]) == (400, error)
    assert calculated == []
    first = _get(minute_client, route, limit=2)
    assert first.status_code == 200
    meta = first.json()["meta"]
    assert meta["startDate"] is None
    encoded = meta["nextCursor"]
    assert json.loads(base64.urlsafe_b64decode(encoded+"="*(-len(encoded)%4))) == json.loads(
        base64.urlsafe_b64decode(cursor(None)+"="*(-len(cursor(None))%4))
    )
    continued = _get(minute_client, route, limit=2, cursor=cursor(None))
    assert continued.status_code == 200, continued.text
    assert continued.json()["meta"]["nextCursor"] is None
    if route != "minute-nine-turn":
        field = "bars" if route == "minutes" else "items"
        assert continued.json()[field][-1]["tradeTime"] < first.json()[field][0]["tradeTime"]
    assert calculated == [(None, 2), (None, 2)]


def test_stock_minute_page_can_fill_from_before_the_former_three_year_boundary(minute_client, tmp_path):
    from datetime import date, timedelta

    import pyarrow as pa
    import pyarrow.parquet as pq

    for day, count in ((16, 240), (17, 240), (18, 19)):
        timestamps = [minute(day, h, m) + timedelta(minutes=offset)
                      for h, m in ((9, 31), (13, 1)) for offset in range(120)][:count]
        _write_minutes(tmp_path, 1, day, [(stamp, 10, 10, 10, 10, 2, 20) for stamp in timestamps])
        _write_factor(tmp_path, day, 2)
    old_stamp = minute(29, 15, 0).replace(year=2023, month=12)
    old = tmp_path / "silver/quote/stk_mins/freq=1/trade_date=2023-12-29/part-000.parquet"
    old.parent.mkdir()
    _write_minutes(tmp_path, 1, 29, [(old_stamp, 20, 20, 20, 20, 3, 60)]).rename(old)
    factor = tmp_path / "silver/quote/adj_factor/trade_date=2023-12-29/part-000.parquet"
    factor.parent.mkdir()
    pq.write_table(pa.table({"ts_code": [CODE], "trade_date": [date(2023, 12, 29)], "adj_factor": [1.0]}), factor)

    response = _get(minute_client, "minutes", freq=1, endDate="2026-11-18", limit=500)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["bars"]) == len(payload["indicators"]) == 500
    assert payload["bars"][0]["tradeTime"] == old_stamp.isoformat()
    assert payload["bars"][0]["close"] == 10
    assert payload["meta"]["nextCursor"] is None
