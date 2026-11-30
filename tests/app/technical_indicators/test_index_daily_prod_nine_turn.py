"""Stage 5 HTTP checks using only a new temporary PostgreSQL cluster."""

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from functools import partial
from statistics import mean, pstdev

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import index_daily_technical_indicators as execution
from src.app.dependencies.db import get_db_session
from src.app.exceptions.web import install_exception_handlers
from src.app.runtime.technical_indicators.composition import create_runtime
from src.biz.api.wealth.market.index_detail import build_router
from src.biz.api.wealth.market.index_detail_debug import build_router as build_debug_router
from src.biz.queries.wealth.market.context import market_page_context_query
from src.foundation.clients.technical_indicator_postgres import _PostgresPriceLocator
from src.foundation.config.settings import Settings
from src.foundation.models.core.index_basic import IndexBasic
from src.foundation.models.core.index_daily_basic import IndexDailyBasic
from src.foundation.models.core.index_weight import IndexWeight
from src.foundation.models.core.index_factor_pro import IndexFactorPro
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.models.core_serving.index_nineturn_daily import IndexNineTurnDaily
from tests.app.technical_indicators.index_daily_trend_reference import reference_rails
from tests.wealth_watchlist_postgres_support import isolated_postgres


BASE = "/wealth/market/index-detail"
SSE = "000001.SH"
SZ = "399001.SZ"
# Literal dates from LLD §13.10.1 and the saved Prod start-of-history audit.
ORIGINS = {
    SSE: date(2010, 1, 4),
    "000016.SH": date(2010, 1, 4),
    "000300.SH": date(2010, 1, 4),
    "000905.SH": date(2010, 1, 4),
    "000852.SH": date(2010, 1, 4),
    SZ: date(2010, 1, 4),
    "399006.SZ": date(2010, 6, 1),
    "000688.SH": date(2020, 1, 2),
    "899050.BJ": date(2022, 12, 19),
    "000510.SH": date(2024, 9, 23),
}
BEFORE = date(2009, 12, 31)


def calendar_rows():
    day = BEFORE
    previous = None
    while day <= date(2026, 11, 27):
        is_open = day.weekday() < 5 and day != date(2010, 1, 1)
        yield dict(exchange="SSE", trade_date=day, is_open=is_open, pretrade_date=previous)
        if is_open:
            previous = day
        day += timedelta(days=1)


def reference_nine_turn(closes):
    direction = count = 0
    result = []
    for index, close in enumerate(closes):
        previous = closes[index - 4] if index >= 4 else close
        current_direction = (close > previous) - (close < previous)
        count = min(13, count + 1) if current_direction and direction == current_direction else int(bool(current_direction))
        direction = current_direction
        result.append((count if direction > 0 else 0, count if direction < 0 else 0))
    return result


def expected_markers(days, counts):
    return [
        dict(tradeDate=day.isoformat(), tradeTime=None, direction="UP" if up else "DOWN",
             sequenceNumber=up or down, completed=(up or down) == 9)
        for day, (up, down) in zip(days, counts, strict=True) if 1 <= (up or down) <= 9
    ]


@pytest.fixture()
def prod(tmp_path, monkeypatch):
    postgres = tmp_path / "postgres"
    postgres.mkdir()
    calendar = list(calendar_rows())
    days = [row["trade_date"] for row in calendar if row["is_open"]]
    closes = [100 + (index % 42 if index % 42 <= 21 else 42 - index % 42) for index in range(len(days))]
    timestamp = datetime(2020, 1, 2, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(
        market_page_context_query, "_now_cn", lambda: datetime.fromisoformat("2026-11-27T18:00:00+08:00"),
    )
    with isolated_postgres(postgres) as engine:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE SCHEMA core_serving")
            for model in (IndexBasic, TradeCalendar, IndexDailyServing, IndexDailyBasic,
                          IndexWeight, IndexFactorPro, IndexNineTurnDaily):
                model.__table__.create(conn)
            conn.execute(IndexBasic.__table__.insert(), [
                dict(ts_code=code, name=code, market=code.split(".")[1]) for code in ORIGINS
            ])
            conn.execute(TradeCalendar.__table__.insert(), calendar)
            for code, origin in ORIGINS.items():
                first = days.index(origin)
                conn.execute(IndexDailyServing.__table__.insert(), [
                    dict(ts_code=code, trade_date=day, open=close, high=close + 2, low=close - 1,
                         close=close, pre_close=close, change_amount=0, pct_chg=0, vol=1250, amount=3125)
                    for day, close in zip(days[first - 1:], closes[first - 1:], strict=True)
                ])
            # Distinct legacy prices, quantity, and markers expose any accidental dependency.
            conn.execute(IndexFactorPro.__table__.insert(), [
                dict(ts_code=code, trade_date=days[-1], open=999, high=1000, low=998, close=999,
                     pre_close=998, change=1, pct_change=1, vol=2520, amount=3030, source="tushare")
                for code in ORIGINS
            ])
            conn.execute(IndexNineTurnDaily.__table__.insert(), [
                dict(ts_code=SZ, trade_date=days[-1], close=999, up_count=9, down_count=0,
                     formula_version=1, published_at=timestamp)
            ])
        sessions = sessionmaker(engine)
        monkeypatch.setattr(execution, "get_session_factory", lambda: sessions)
        settings = Settings(_env_file=None, APP_ENV="prod")
        requests = []
        calculate = execution.TechnicalIndicatorService.calculate_with_source

        def record_calculation(service, request):
            result = calculate(service, request)
            requests.append((request, result))
            return result

        monkeypatch.setattr(execution.TechnicalIndicatorService, "calculate_with_source", record_calculation)
        statements = []

        @event.listens_for(engine, "before_cursor_execute")
        def observe(_conn, _cursor, statement, parameters, *_):
            statements.append((statement, parameters))

        def session():
            with sessions() as active:
                yield active

        @asynccontextmanager
        async def lifespan(app):
            runtime = create_runtime(settings, session_factory=sessions)
            app.state.technical_indicator_runtime = runtime
            try:
                yield
            finally:
                await runtime.aclose()

        app = FastAPI(lifespan=lifespan)
        app.dependency_overrides[get_db_session] = session
        app.dependency_overrides[require_quote_access] = lambda: None
        install_exception_handlers(app)
        runner = partial(execution.run_index_daily_kline, daily_lake=None)
        app.include_router(build_router(run_daily_kline=runner))
        app.include_router(build_debug_router(run_daily_kline=runner))
        with TestClient(app) as client:
            yield client, engine, days, requests, statements


def request_page(client, endpoint, *, code, end, limit):
    response = client.get(BASE + endpoint, params={"tsCode": code, "endDate": str(end), "limit": limit})
    assert response.status_code == 200, response.text
    return response.json()


def assert_daily_schema(endpoint, page):
    from src.biz.schemas.wealth.market.index_detail import (
        IndexDetailDailyKlineResponseDto, IndexDetailKlineResponseDto,
    )
    from src.biz.schemas.wealth.market.index_detail_debug import (
        IndexDetailDailyKlineDebugResponseDto, IndexDetailKlineDebugResponseDto,
    )

    response_type = (
        IndexDetailDailyKlineDebugResponseDto | IndexDetailKlineDebugResponseDto if endpoint == "/debug/kline" else
        IndexDetailDailyKlineResponseDto | IndexDetailKlineResponseDto
    )
    validator = TypeAdapter(response_type)
    assert validator.validate_python(page).model_dump(mode="json") == page
    with pytest.raises(ValidationError):
        validator.validate_python({**page, "meta": {k: v for k, v in page["meta"].items() if k != "nextEndDate"}})
    for omitted in ("nineTurnMarkers", "nineTurnDataStatus"):
        with pytest.raises(ValidationError):
            validator.validate_python({key: value for key, value in page.items() if key != omitted})
    bar = page["bars"][0]
    with pytest.raises(ValidationError):
        validator.validate_python({**page, "bars": [
            {**bar, "factors": {k: v for k, v in bar["factors"].items() if k != "trendChannel"}},
        ]})


def test_sse_first_and_history_pages_use_one_calculation_and_the_same_closes(prod):
    client, engine, days, requests, _restored_timeouts = prod
    for endpoint in ("/kline", "/debug/kline"):
        first = request_page(client, endpoint, code=SSE, end=days[-1], limit=500)
        assert_daily_schema(endpoint, first)
        prior = request_page(client, endpoint, code=SSE, end=first["meta"]["nextEndDate"], limit=500)
        for page, expected_days in ((first, days[-500:]), (prior, days[-1000:-500])):
            assert [bar["tradeDate"] for bar in page["bars"]] == list(map(str, expected_days))
            assert page["nineTurnDataStatus"]["status"] == "READY"
            assert page["nineTurnDataStatus"]["observedEndDate"] == str(expected_days[-1])
        assert first["meta"]["nextEndDate"] == str(days[-501])
        assert prior["meta"]["nextEndDate"] == str(days[-1001])
        for page, (request, computed) in zip((first, prior), requests[-2:], strict=True):
            assert request.latest_rows == 500
            assert computed.selection.preceding_rows == 500
            selected = computed.source_facts.target_bars
            first_index = days.index(selected[0].trade_date)
            assert first_index >= 16
            fixture_closes = [100 + min(index % 42, 42 - index % 42)
                              for index in range(first_index - 16, first_index + len(selected))]
            assert [bar["close"] for bar in page["bars"]] == fixture_closes[16:]
            expected = reference_nine_turn(fixture_closes)[16:]
            values = next(item for item in computed.result.calculations if item.calculation_id == "nineturn")
            fields = dict(values.fields)
            assert list(zip(fields["up_count"], fields["down_count"], strict=True)) == expected
            assert page["nineTurnMarkers"] == expected_markers([bar.trade_date for bar in selected], expected)
            assert any(marker["completed"] for marker in page["nineTurnMarkers"])
            assert all("trendChannel" in bar["factors"] for bar in page["bars"])
    assert len(requests) == 4 and engine.pool.checkedout() == 0


def test_all_supported_indices_page_from_base_and_never_query_legacy_tables(prod):
    client, engine, days, requests, statements = prod
    for code, origin in ORIGINS.items():
        supported = [day for day in days if day >= origin]
        ordinary = None
        for endpoint in ("/kline", "/debug/kline"):
            before = len(statements)
            first = request_page(client, endpoint, code=code, end=days[-1], limit=500)
            assert_daily_schema(endpoint, first)
            assert [bar["tradeDate"] for bar in first["bars"]] == list(map(str, supported[-500:]))
            assert first["meta"]["nextEndDate"] == str(supported[-501])
            assert first["bars"][-1]["vol"] == 1250 and first["bars"][-1]["amount"] == 3125
            assert first["bars"][-1]["close"] != 999
            prior = request_page(client, endpoint, code=code, end=first["meta"]["nextEndDate"], limit=500)
            assert [bar["tradeDate"] for bar in prior["bars"]] == list(map(str, supported[-1000:-500]))
            assert prior["meta"]["nextEndDate"] == (str(supported[-1001]) if len(supported) > 1000 else None)
            assert sum("index_daily_serving" in sql for sql, _ in statements[before:]) == 4
            for page, (request, computed) in zip((first, prior), requests[-2:], strict=True):
                start = days.index(date.fromisoformat(page["bars"][0]["tradeDate"]))
                origin_index = 0 if code == SSE else days.index(origin)
                warmup = min(500, start - origin_index)
                assert computed.selection.preceding_rows == warmup
                assert request.calculations[-1] == {"calculation_id": "trend_channel", "parameters": {}}
                prices = [100 + min(i % 42, 42 - i % 42) for i in range(start - warmup, start + len(page["bars"]))]
                expected = list(reference_rails((value + 2 for value in prices), (value - 1 for value in prices)))
                for bar, rails in zip(page["bars"], expected[warmup:], strict=True):
                    assert bar["factors"]["trendChannel"] == pytest.approx(rails, abs=1e-9, rel=0)
            pages = [{key: value for key, value in page.items() if key != "debugInfo"}
                     for page in (first, prior)]
            if ordinary is None:
                ordinary = pages
            else:
                assert pages == ordinary
    assert len(requests) == 40
    assert all(req.latest_rows == 500 and not hasattr(req, "start") for req, _ in requests)
    assert not any("index_factor_pro" in sql or "index_nineturn_daily" in sql for sql, _ in statements)
    assert engine.pool.checkedout() == 0


def reference_factors(closes):
    """Independent calculation from the known earliest bar. No production helpers."""
    fast = slow = closes[0]
    dea = 0.0
    k = d = 50.0
    for i, close in enumerate(closes):
        fast += (close - fast) * (2 / 13)
        slow += (close - slow) * (2 / 27)
        dif = fast - slow
        dea += (dif - dea) * (2 / 10)
        window = closes[max(0, i - 8):i + 1]
        high, low = max(window) + 2, min(window) - 1
        rsv = (close - low) / (high - low) * 100
        k = (2 * k + rsv) / 3
        d = (2 * d + k) / 3
    middle = mean(closes[-20:])
    spread = 2 * pstdev(closes[-20:])
    return {
        "ma": {f"ma{n}": mean(closes[-n:]) for n in (5, 10, 20, 30, 60, 90, 250)},
        "boll": {"upper": middle + spread, "middle": middle, "lower": middle - spread},
        "macd": {"dif": dif, "dea": dea, "macd": 2 * (dif - dea)},
        "kdj": {"k": k, "d": d, "j": 3 * k - 2 * d},
    }


def test_full_terminal_page_and_quote_share_one_origin(prod):
    client, _, days, requests, statements = prod
    start = days.index(ORIGINS[SZ])
    end = days[start + 499]
    for prefix in ("", "/debug"):
        page = request_page(client, prefix + "/kline", code=SZ, end=end, limit=500)
        assert_daily_schema(prefix + "/kline", page)
        assert len(page["bars"]) == 500 and page["meta"]["nextEndDate"] is None
        assert page["bars"][0]["tradeDate"] == str(ORIGINS[SZ])
        assert requests[-1][1].selection.preceding_rows == 0
        prices = [100 + min(i % 42, 42 - i % 42) for i in range(start, start + 500)]
        assert [bar["close"] for bar in page["bars"]] == prices
        for factor, expected in reference_factors(prices).items():
            assert page["bars"][-1]["factors"][factor] == pytest.approx(expected, abs=1e-9)
        assert page["nineTurnMarkers"] == expected_markers(days[start:start + 500], reference_nine_turn(prices))
        assert page["nineTurnDataStatus"]["status"] == "READY"
        quote = client.get(BASE + prefix + "/page-init", params={"tsCode": SZ, "tradeDate": str(ORIGINS[SZ])})
        assert quote.status_code == 200, quote.text
        assert quote.json()["asOfTradeDate"] == page["bars"][0]["tradeDate"]
        assert quote.json()["quote"]["point"] == page["bars"][0]["close"]
        assert quote.json()["quote"]["vol"] == page["bars"][0]["vol"] == 1250
        assert quote.json()["quote"]["amount"] == page["bars"][0]["amount"] == 3125
        short = request_page(client, prefix + "/kline", code=SZ, end=days[start + 6], limit=500)
        assert len(short["bars"]) == 7 and short["meta"]["nextEndDate"] is None
        before = len(statements)
        empty = request_page(client, prefix + "/kline", code=SZ, end=BEFORE, limit=500)
        assert empty["bars"] == empty["nineTurnMarkers"] == []
        assert empty["dataStatus"]["status"] == empty["nineTurnDataStatus"]["status"] == "EMPTY"
        assert empty["meta"]["nextEndDate"] is None
        quote = client.get(BASE + prefix + "/page-init", params={"tsCode": SZ, "tradeDate": str(BEFORE)})
        assert quote.status_code == 200, quote.text
        assert quote.json()["quote"] is quote.json()["asOfTradeDate"] is None
        assert quote.json()["dataStatus"]["status"] == "EMPTY"
        assert not any("index_daily_serving" in sql for sql, _ in statements[before:])
    assert not any("index_factor_pro" in sql or "index_nineturn_daily" in sql for sql, _ in statements)


def test_sse_retains_prewarm_before_origin_without_exposing_an_earlier_cursor(prod):
    client, _, days, requests, _ = prod
    day = ORIGINS[SSE]
    page = request_page(client, "/kline", code=SSE, end=day, limit=1)
    assert page["bars"][0]["tradeDate"] == str(day)
    assert page["meta"]["nextEndDate"] is None
    assert requests[-1][1].selection.preceding_rows == 1
    assert requests[-1][1].selection.read_start == days[0] == BEFORE


def test_limit_and_start_date_validation_precede_price_reads(prod):
    client, _, days, requests, statements = prod
    for prefix in ("", "/debug"):
        endpoint = BASE + prefix + "/kline"
        params = {"tsCode": SZ, "endDate": str(days[-1])}
        for invalid in ({"limit": 501}, {"limit": 2000}, {"limit": 2001}, {"startDate": str(ORIGINS[SZ])}):
            response = client.get(endpoint, params={**params, **invalid})
            assert (response.status_code, response.json()["code"]) == (400, "ID_REQUEST_INVALID")
        response = client.get(endpoint, params={**params, "tsCode": "999999.SH"})
        assert (response.status_code, response.json()["code"]) == (404, "ID_NOT_FOUND")
        assert not statements
    response = client.get(BASE + "/kline", params={"tsCode": SZ, "endDate": str(days[-1])})
    assert response.status_code == 200, response.text
    assert len(response.json()["bars"]) == response.json()["meta"]["limit"] == requests[-1][0].latest_rows == 300
    openapi = client.get("/openapi.json").json()
    for endpoint, dto in (("/kline", "IndexDetailDailyKlineResponseDto"),
                          ("/debug/kline", "IndexDetailDailyKlineDebugResponseDto")):
        schema = openapi["paths"][BASE + endpoint]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert f"#/components/schemas/{dto}" in {option["$ref"] for option in schema["anyOf"]}


def test_missing_target_or_warmup_rejects_instead_of_shortening(prod):
    client, engine, days, _, _ = prod
    start = days.index(ORIGINS[SZ])
    endpoint = BASE + "/kline"
    for missing in (days[start], days[start + 2]):
        row = IndexDailyServing.__table__
        with engine.begin() as conn:
            stored = conn.execute(row.delete().where(row.c.ts_code == SZ, row.c.trade_date == missing).returning(row)).mappings().one()
        response = client.get(endpoint, params={"tsCode": SZ, "endDate": str(days[start + 2]), "limit": 1})
        assert (response.status_code, response.json()["code"]) == (500, "ID_QUERY_FAILED")
        assert engine.pool.checkedout() == 0
        with engine.begin() as conn:
            conn.execute(row.insert(), dict(stored))
    assert request_page(client, "/kline", code=SZ, end=days[start + 2], limit=1)["meta"]["count"] == 1


def test_cancel_after_price_selection_releases_resources_and_same_page_retries(prod, monkeypatch):
    client, engine, days, requests, _ = prod
    expected = request_page(client, "/kline", code=SZ, end=days[-1], limit=500)
    original = _PostgresPriceLocator._describe_recent_daily

    def select_then_cancel(locator, connection):
        page = original(locator, connection)
        locator._control.request_stop("cancel")
        return page

    with monkeypatch.context() as patch:
        patch.setattr(_PostgresPriceLocator, "_describe_recent_daily", select_then_cancel)
        response = client.get(BASE + "/kline", params={"tsCode": SZ, "endDate": str(days[-1]), "limit": 500})
        assert (response.status_code, response.json()["code"]) == (500, "ID_QUERY_FAILED")
    assert len(requests) == 1 and engine.pool.checkedout() == 0
    assert not client.app.state.technical_indicator_runtime.admission.active_leases
    retry = request_page(client, "/kline", code=SZ, end=days[-1], limit=500)
    for field in ("bars", "meta", "dataStatus", "nineTurnMarkers", "nineTurnDataStatus"):
        assert retry[field] == expected[field]
    assert len(requests) == 2 and engine.pool.checkedout() == 0
