"""Stage 5 HTTP checks using only a new temporary PostgreSQL cluster."""

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from functools import partial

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
from src.biz.api.wealth.market import index_detail as index_detail_api
from src.biz.api.wealth.market.index_detail import build_router
from src.biz.api.wealth.market.index_detail_debug import build_router as build_debug_router
from src.biz.api.wealth.market.index_detail_nine_turn import build_router as build_legacy_router
from src.biz.queries.wealth.market.index_detail import index_detail_kline_query_service
from src.foundation.config.settings import Settings
from src.foundation.models.core.index_basic import IndexBasic
from src.foundation.models.core.index_factor_pro import IndexFactorPro
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.models.core_serving.index_nineturn_daily import IndexNineTurnDaily
from tests.wealth_watchlist_postgres_support import isolated_postgres


BASE = "/wealth/market/index-detail"
SSE = "000001.SH"
CSI300 = "000300.SH"


def calendar_rows():
    day = date(2010, 1, 4)
    previous = None
    open_count = 0
    while open_count < 2001:
        is_open = day.weekday() < 5
        yield dict(exchange="SSE", trade_date=day, is_open=is_open, pretrade_date=previous)
        if is_open:
            open_count += 1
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
    counts = reference_nine_turn(closes)
    timestamp = datetime(2020, 1, 2, 12, tzinfo=timezone.utc)
    with isolated_postgres(postgres) as engine:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE SCHEMA core_serving")
            for model in (IndexBasic, TradeCalendar, IndexDailyServing, IndexFactorPro, IndexNineTurnDaily):
                model.__table__.create(conn)
            conn.execute(IndexBasic.__table__.insert(), [
                dict(ts_code=code, name=code, market="SSE") for code in (SSE, CSI300)
            ])
            conn.execute(TradeCalendar.__table__.insert(), calendar)
            conn.execute(IndexDailyServing.__table__.insert(), [
                dict(ts_code=SSE, trade_date=day, open=close, high=close + 2, low=close - 1,
                     close=close, pre_close=close, change_amount=0, pct_chg=0, vol=1250, amount=3125)
                for day, close in zip(days, closes, strict=True)
            ])
            # A real gap in the selected factor dates distinguishes exact-date matching from BETWEEN.
            conn.execute(IndexFactorPro.__table__.insert(), [
                dict(ts_code=code, trade_date=day, open=close, high=close + 2, low=close - 1,
                     close=close, pre_close=close, change=0, pct_change=0, vol=2520, amount=3030, source="tushare")
                for code in (SSE, CSI300) for day, close in zip(days, closes, strict=True)
                if code == SSE or day != days[-2]
            ])
            conn.execute(IndexNineTurnDaily.__table__.insert(), [
                dict(ts_code=code, trade_date=day, close=close, up_count=up, down_count=down,
                     formula_version=1, published_at=timestamp)
                for code in (SSE, CSI300)
                for day, close, (up, down) in zip(days, closes, counts, strict=True)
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
        restored_timeouts = []

        def session():
            with sessions() as active:
                connection = active.connection()
                connection.exec_driver_sql("SET LOCAL statement_timeout = '200ms'")
                yield active
                if not connection.invalidated:
                    restored_timeouts.append(connection.exec_driver_sql("SHOW statement_timeout").scalar_one())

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
        app.include_router(build_router(run_sse_kline=runner))
        app.include_router(build_debug_router(run_sse_kline=runner))
        app.include_router(build_legacy_router())
        with TestClient(app) as client:
            yield client, engine, days, requests, restored_timeouts


def request_page(client, endpoint, *, code, end, limit):
    response = client.get(BASE + endpoint, params={"tsCode": code, "endDate": str(end), "limit": limit})
    assert response.status_code == 200, response.text
    return response.json()


def assert_daily_schema(endpoint, page):
    from src.biz.schemas.wealth.market.index_detail import (
        IndexDetailDailyKlineResponseDto, IndexDetailKlineResponseDto, IndexDetailSseDailyKlineResponseDto,
    )
    from src.biz.schemas.wealth.market.index_detail_debug import (
        IndexDetailDailyKlineDebugResponseDto, IndexDetailKlineDebugResponseDto, IndexDetailSseDailyKlineDebugResponseDto,
    )

    response_type = (
        IndexDetailSseDailyKlineDebugResponseDto | IndexDetailDailyKlineDebugResponseDto
        | IndexDetailKlineDebugResponseDto if endpoint == "/debug/kline" else
        IndexDetailSseDailyKlineResponseDto | IndexDetailDailyKlineResponseDto | IndexDetailKlineResponseDto
    )
    validator = TypeAdapter(response_type)
    assert validator.validate_python(page).model_dump(mode="json") == page
    for omitted in ("nineTurnMarkers", "nineTurnDataStatus"):
        with pytest.raises(ValidationError):
            validator.validate_python({key: value for key, value in page.items() if key != omitted})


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


def test_factor_pages_query_only_selected_dates_and_keep_legacy_markers(prod):
    client, engine, days, requests, _restored_timeouts = prod
    sql = []

    def capture(_conn, _cursor, statement, parameters, *_):
        if "index_nineturn_daily" in statement:
            sql.append((statement, parameters))

    event.listen(engine, "before_cursor_execute", capture)
    try:
        for endpoint in ("/kline", "/debug/kline"):
            first = request_page(client, endpoint, code=CSI300, end=days[-1], limit=3)
            assert_daily_schema(endpoint, first)
            assert [bar["tradeDate"] for bar in first["bars"]] == list(map(str, (*days[-4:-2], days[-1])))
            assert "nextEndDate" not in first["meta"]
            statement, bindings = sql[-1]
            assert "index_factor_pro" not in statement and ".close" not in statement
            assert {value for value in bindings.values() if isinstance(value, date)} == {*days[-4:-2], days[-1]}
            assert CSI300 in bindings.values()
            assert first["nineTurnDataStatus"]["status"] == "READY"
            sse = request_page(client, endpoint, code=SSE, end=days[-1], limit=501)
            assert len(sse["bars"]) == 501 and "nextEndDate" not in sse["meta"]
            assert "trendChannel" not in sse["bars"][-1]["factors"]
            large = request_page(client, endpoint, code=CSI300, end=days[-1], limit=2000)
            assert len(large["bars"]) == 2000 and "nextEndDate" not in large["meta"]
            empty = request_page(client, endpoint, code=CSI300, end=days[0] - timedelta(days=1), limit=500)
            assert empty["bars"] == empty["nineTurnMarkers"] == []
            assert empty["nineTurnDataStatus"]["status"] == "EMPTY"
            invalid = client.get(BASE + endpoint, params={"tsCode": CSI300, "endDate": str(days[-1]), "limit": 2001})
            assert (invalid.status_code, invalid.json()["code"]) == (400, "ID_REQUEST_INVALID")
        assert len(sql) == 6 and not requests
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    old = client.get(BASE + "/nine-turn", params={
        "tsCode": CSI300, "startDate": str(days[-4]), "endDate": str(days[-1]), "limit": 3,
    })
    assert old.status_code == 200
    assert old.json()["markers"] == first["nineTurnMarkers"]
    assert old.json()["dataStatus"] == first["nineTurnDataStatus"]
    assert old.json()["meta"]["matchedRowCount"] == 3


def test_factor_status_and_savepoint_recover_after_real_timeout(prod, monkeypatch):
    client, engine, days, _requests, restored_timeouts = prod
    table = IndexNineTurnDaily.__table__
    target = table.c.ts_code == CSI300
    end = days[-1]
    selected = [days[-4], days[-3], end]
    params = dict(code=CSI300, end=end, limit=3)
    with engine.begin() as conn:
        for day, (up, down) in zip(selected, [(0, 0), (0, 13), (0, 0)], strict=True):
            conn.execute(table.update().where(target, table.c.trade_date == day).values(up_count=up, down_count=down))
    ready = request_page(client, "/kline", **params)
    assert ready["nineTurnMarkers"] == []
    assert ready["nineTurnDataStatus"]["status"] == "READY"
    assert ready["nineTurnDataStatus"]["observedEndDate"] == str(end)
    delayed = request_page(client, "/kline", code=CSI300, end=days[-2], limit=1)
    assert delayed["nineTurnDataStatus"]["status"] == "DELAYED"
    assert delayed["nineTurnDataStatus"]["observedEndDate"] == str(days[-3])

    def slow_query(_connection, cursor, statement, bindings, *_):
        if "FROM core_serving.index_nineturn_daily" in statement:
            cursor.execute("SHOW statement_timeout")
            assert cursor.fetchone()[0] == "200ms"
            return "SELECT pg_sleep(0.5)", ()
        return statement, bindings

    event.listen(engine, "before_cursor_execute", slow_query, retval=True)
    try:
        failed = request_page(client, "/debug/kline", **params)
        assert failed["bars"] == ready["bars"] and failed["dataStatus"] == ready["dataStatus"]
        assert failed["nineTurnMarkers"] == []
        assert failed["nineTurnDataStatus"]["status"] == "ERROR"
        assert failed["nineTurnDataStatus"]["code"] == "NT_QUERY_FAILED"
        assert failed["nineTurnDataStatus"]["observedEndDate"] is None
        assert restored_timeouts[-1] == "200ms" and engine.pool.checkedout() == 0
    finally:
        event.remove(engine, "before_cursor_execute", slow_query)
    retried = request_page(client, "/debug/kline", **params)
    assert retried["bars"] == ready["bars"] and retried["nineTurnDataStatus"] == ready["nineTurnDataStatus"]

    effective_timeouts = []

    def observe_timeout(_connection, cursor, statement, _params, *_):
        if "FROM core_serving.index_nineturn_daily" in statement:
            cursor.execute("SHOW statement_timeout")
            effective_timeouts.append(cursor.fetchone()[0])

    event.listen(engine, "before_cursor_execute", observe_timeout)
    try:
        with monkeypatch.context() as clock:
            clock.setattr(index_detail_kline_query_service, "get_settings", lambda: Settings(
                _env_file=None, TECHNICAL_INDICATOR_TOTAL_TARGET_MS=8000,
                TECHNICAL_INDICATOR_CLEANUP_RESERVE_MS=2000,
            ))
            clock.setattr(index_detail_api, "monotonic", lambda: 100.0)
            clock.setattr(index_detail_kline_query_service, "monotonic", lambda: 105.875)
            capped = request_page(client, "/kline", **params)
            assert capped["nineTurnDataStatus"] == ready["nineTurnDataStatus"]
            assert effective_timeouts == ["125ms"] and restored_timeouts[-1] == "200ms"

            clock.setattr(index_detail_kline_query_service, "monotonic", lambda: 106.0)
            expired = request_page(client, "/kline", **params)
            assert expired["bars"] == ready["bars"]
            assert expired["nineTurnDataStatus"]["code"] == "NT_QUERY_FAILED"
            assert effective_timeouts == ["125ms"] and restored_timeouts[-1] == "200ms"
    finally:
        event.remove(engine, "before_cursor_execute", observe_timeout)

    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE core_serving.index_nineturn_daily "
                             "DROP CONSTRAINT ck_index_nineturn_daily_formula_version, "
                             "DROP CONSTRAINT ck_index_nineturn_daily_counts_non_negative")
        conn.execute(table.update().where(target, table.c.trade_date == end).values(formula_version=2))
    for fix in (dict(formula_version=1, up_count=-1), dict(up_count=0)):
        malformed = request_page(client, "/kline", **params)
        assert malformed["nineTurnDataStatus"]["code"] == "NT_SOURCE_CONTRACT_INVALID"
        assert malformed["bars"] == ready["bars"] and malformed["nineTurnMarkers"] == []
        assert restored_timeouts[-1] == "200ms"
        with engine.begin() as conn:
            conn.execute(table.update().where(target, table.c.trade_date == end).values(**fix))

    with engine.begin() as conn:
        conn.execute(table.delete().where(target, table.c.trade_date == end))
        conn.execute(table.update().where(target, table.c.trade_date == selected[0]).values(up_count=9))
    partial_page = request_page(client, "/debug/kline", **params)
    assert partial_page["nineTurnDataStatus"]["status"] == "PARTIAL"
    assert partial_page["nineTurnDataStatus"]["code"] == "NT_ALIGNMENT_PARTIAL"
    assert partial_page["nineTurnDataStatus"]["observedEndDate"] == str(selected[1])
    assert partial_page["nineTurnMarkers"] == expected_markers(selected[:1], [(9, 0)])
    with engine.begin() as conn:
        conn.execute(table.delete().where(target, table.c.trade_date.in_(selected)))
    missing = request_page(client, "/kline", **params)
    assert missing["bars"] == ready["bars"] and missing["nineTurnMarkers"] == []
    assert missing["nineTurnDataStatus"]["status"] == "EMPTY"
    assert engine.pool.checkedout() == 0


def test_factor_nine_turn_connection_loss_does_not_discard_the_page(prod):
    client, engine, days, _requests, _restored_timeouts = prod
    params = dict(code=CSI300, end=days[-1], limit=3)
    ready = request_page(client, "/kline", **params)

    def disconnect(_connection, _cursor, statement, bindings, *_):
        if "FROM core_serving.index_nineturn_daily" in statement:
            return "SELECT pg_terminate_backend(pg_backend_pid())", ()
        return statement, bindings

    event.listen(engine, "before_cursor_execute", disconnect, retval=True)
    try:
        failed = request_page(client, "/kline", **params)
        assert failed["bars"] == ready["bars"]
        assert failed["nineTurnDataStatus"]["code"] == "NT_QUERY_FAILED"
        assert engine.pool.checkedout() == 0
    finally:
        event.remove(engine, "before_cursor_execute", disconnect)
    retried = request_page(client, "/kline", **params)
    assert retried["nineTurnDataStatus"] == ready["nineTurnDataStatus"]
    assert retried["nineTurnMarkers"] == ready["nineTurnMarkers"]
