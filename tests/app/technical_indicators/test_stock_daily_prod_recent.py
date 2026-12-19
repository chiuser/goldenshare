"""Stock detail through the real kernel and a disposable PostgreSQL database."""

from contextlib import asynccontextmanager
from datetime import date, datetime, time
from time import monotonic
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.contracts import CalculationRequest
from goldenshare_technical_indicators.errors import SourceContractError
from goldenshare_technical_indicators.service import TechnicalIndicatorService
from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import get_db_session
from src.app.dependencies import stock_daily_technical_indicators as wiring
from src.app.exceptions import install_exception_handlers
from src.app.runtime.technical_indicators.composition import build_runtime_config
from src.app.web.middleware.access_log import AccessLogMiddleware
from src.biz.api.wealth.market.stock_detail import build_router
from src.foundation.clients.technical_indicator_postgres import PostgresTechnicalIndicatorPriceSource, _PostgresPriceLocator
from src.foundation.config.settings import Settings
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.equity_adj_factor import EquityAdjFactor
from src.foundation.models.core_serving.equity_daily_bar import EquityDailyBar
from src.foundation.models.core_serving.equity_daily_basic import EquityDailyBasic
from src.foundation.models.core_serving.security_serving import Security
from src.foundation.models.raw.raw_suspend_d import RawSuspendD
from tests.wealth_watchlist_postgres_support import isolated_postgres


CODE = "600000.SH"
DAYS = tuple(date(2026, 9, day) for day in (7, 8, 9, 10, 11))
PATH = "/api/v1/wealth/market/stock-detail/kline"
INIT_PATH = "/api/v1/wealth/market/stock-detail/page-init"


def seed_stock(engine):
    # Serving column names and types come from the models below and migration 20260828_000155.
    monday, tuesday, suspended, thursday, _ = DAYS
    with engine.begin() as connection:
        for schema in ("core_serving", "core", "raw_tushare"):
            connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        for model in (TradeCalendar, Security, EquityDailyBar, EquityDailyBasic, EquityAdjFactor, RawSuspendD):
            model.__table__.create(connection)
        connection.exec_driver_sql(
            "CREATE VIEW core_serving.equity_suspend_d AS "
            "SELECT ts_code, trade_date, suspend_type, suspend_timing FROM raw_tushare.suspend_d"
        )
        connection.execute(TradeCalendar.__table__.insert(), [
            dict(exchange="SSE", trade_date=day, is_open=True, pretrade_date=previous)
            for day, previous in zip(DAYS, (None, *DAYS[:-1]), strict=True)
        ])
        connection.execute(Security.__table__.insert(),
                           dict(ts_code=CODE, security_type="EQUITY", name="浦发银行", list_date=monday))
        connection.execute(RawSuspendD.__table__.insert(),
                           dict(ts_code=CODE, trade_date=suspended, suspend_type="S", row_key_hash="suspended"))
        days = (monday, tuesday, thursday)
        connection.execute(EquityDailyBar.__table__.insert(), [
            dict(ts_code=CODE, trade_date=day, open=20, high=25, low=19, close=20, pre_close=20,
                 change_amount=0, pct_chg=0, vol=100, amount=1000)
            for day in days
        ])
        connection.execute(EquityAdjFactor.__table__.insert(), [
            dict(ts_code=CODE, trade_date=day, adj_factor=factor)
            for day, factor in zip(days, (1, 1, 2), strict=True)
        ])
        connection.execute(EquityDailyBasic.__table__.insert(),
                           dict(ts_code=CODE, trade_date=thursday, turnover_rate=2.5, volume_ratio=1.25))


def prod_stock_app(engine):
    sessions = sessionmaker(engine)
    settings = Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2)

    @asynccontextmanager
    async def lifespan(app):
        async with wiring.stock_daily_technical_indicators_lifespan(
            app, settings_provider=lambda: settings, session_factory_provider=lambda: sessions,
        ):
            yield

    def temporary_session():
        with sessions() as session:
            yield session

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(AccessLogMiddleware)
    app.include_router(build_router(local=False), prefix="/api/v1")
    app.dependency_overrides[require_quote_access] = lambda: None
    app.dependency_overrides[get_db_session] = temporary_session
    install_exception_handlers(app)
    wiring.install_stock_daily_technical_indicators(app)
    return app


def test_prod_stock_fourth_batch_uses_actual_close_sequence_and_adjustment(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        calculations = (
            ("bias", {"period": 2}), ("bbi", {"period1": 1, "period2": 2, "period3": 2, "period4": 3}),
            ("roc", {"period": 1, "signal": 2}), ("mtm", {"period": 1, "signal": 2}),
            ("dfma", {"fast": 1, "slow": 2, "signal": 2}),
        )
        # Unadjusted closes are 20, 20, 20. With factors 1, 1, 2 they
        # become 10, 10, 20. The suspended date has no sequence position.
        for mode, expected in (
            ("none", ((None, 0, 0), (None, None, 20), (None, 0, 0), (None, None, 0),
                      (None, 0, 0), (None, None, 0), (None, 0, 0), (None, None, 0))),
            ("qfq", ((None, 0, 100 / 3), (None, None, 95 / 6), (None, 0, 100), (None, None, 50),
                     (None, 0, 10), (None, None, 5), (None, 0, 5), (None, None, 2.5))),
        ):
            result = service.calculate(CalculationRequest(
                security_type="stock", ts_code=CODE, period="day", adjustment=mode, latest_rows=3,
                end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
                calculations=tuple({"calculation_id": name, "parameters": params} for name, params in calculations),
            ))
            assert result.times == (DAYS[0], DAYS[1], DAYS[3])
            assert result.statistics.source_rows == 3
            fields = [values for series in result.calculations for _, values in series.fields]
            for actual, reference in zip(fields, expected, strict=True):
                assert actual == tuple(None if value is None else pytest.approx(value) for value in reference)
            assert engine.pool.checkedout() == 0


@pytest.mark.parametrize(("mode", "expected"), [
    ("none", ((None, 0, 0), (None, None, 0), (500, 500, 500), (None, 500, 500))),
    ("qfq", ((None, 0, 100), (None, None, 50), (500, 500, 500), (None, 500, None))),
])
def test_prod_stock_fifth_batch_uses_actual_close_sequence_and_adjustment(tmp_path, mode, expected):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        result = service.calculate(CalculationRequest(
            security_type="stock", ts_code=CODE, period="day", adjustment=mode, latest_rows=3,
            end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
            calculations=(
                {"calculation_id": "psy", "parameters": {"period": 1, "signal": 2}},
                {"calculation_id": "brar", "parameters": {"period": 1}},
            ),
        ))
        # Section 5 of the fifth LLD derives these literals from OHLC and factors (1, 1, 2).
        assert result.times == (DAYS[0], DAYS[1], DAYS[3])
        assert result.statistics.source_rows == 3
        fields = tuple(values for series in result.calculations for _, values in series.fields)
        assert fields == expected
        assert engine.pool.checkedout() == 0


def test_prod_stock_trix_uses_actual_close_sequence_and_adjustment(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        # With factors 1, 1, 2, qfq closes become 10, 10, 20 and the third EMA
        # becomes 10, 10, 11.25. The suspended day contributes no slot.
        for mode, last_rate in (("none", 0), ("qfq", 12.5)):
            result = service.calculate(CalculationRequest(
                security_type="stock", ts_code=CODE, period="day", adjustment=mode, latest_rows=3,
                end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
                calculations=({"calculation_id": "trix", "parameters": {"period": 3, "signal": 2}},),
            ))
            assert result.times == (DAYS[0], DAYS[1], DAYS[3])
            assert result.statistics.source_rows == 3
            assert dict(result.calculations[0].fields) == {
                "value": (None, 0, last_rate), "signal": (None, None, last_rate / 2),
            }
            assert engine.pool.checkedout() == 0


def test_prod_stock_emv_and_asi_share_adjusted_prices_across_suspension(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        for mode, emv, asi in (("none", 0, 0), ("qfq", 660_000, 4800 / 31)):
            result = service.calculate(CalculationRequest(
                security_type="stock", ts_code=CODE, period="day", adjustment=mode, latest_rows=3,
                end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
                calculations=tuple({"calculation_id": name, "parameters": {"period": 1, "signal": 2}}
                                   for name in ("emv", "asi")),
            ))
            assert result.times == (DAYS[0], DAYS[1], DAYS[3])
            assert result.statistics.source_rows == 3
            assert dict(result.calculations[0].fields) == {"value": (None, 0, emv), "signal": (None, None, emv / 2)}
            assert dict(result.calculations[1].fields) == {
                "value": (None, 0, pytest.approx(asi)), "signal": (None, None, pytest.approx(asi / 2)),
            }
            assert engine.pool.checkedout() == 0


def test_prod_stock_page_counts_and_xsii_share_adjusted_prices_across_suspension(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        for mode, closes in (("none", (20, 20, 20)), ("qfq", (10, 10, 20))):
            result = service.calculate(CalculationRequest(
                security_type="stock", ts_code=CODE, period="day", adjustment=mode, latest_rows=3,
                end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
                calculations=tuple({"calculation_id": name, "parameters": {}}
                                   for name in ("streak", "extreme_days", "xsii")),
            ))
            assert result.times == (DAYS[0], DAYS[1], DAYS[3])
            assert result.statistics.source_rows == 3
            adjusted = mode == "qfq"
            assert dict(result.calculations[0].fields) == {
                "updays": (None, 0, int(adjusted)), "downdays": (None, 0, 0),
                "updays_exact": (None, 1, 1), "downdays_exact": (None, 1, 1),
            }
            assert dict(result.calculations[1].fields) == {
                "topdays": (1, 1, 3 if adjusted else 1), "lowdays": (1, 1, 1),
                "topdays_exact": (0, 1, 0 if adjusted else 1), "lowdays_exact": (0, 1, 1),
            }
            assert dict(result.calculations[2].fields) == {
                "td1": (None,)*3, "td2": (None,)*3,
                "td3": tuple(pytest.approx(value*1.07) for value in closes),
                "td4": tuple(pytest.approx(value*0.93) for value in closes),
            }
            assert engine.pool.checkedout() == 0


@pytest.mark.parametrize(("cutoff", "limit", "expected", "warmup"), [
    (DAYS[3], 2, (DAYS[1], DAYS[3]), 1),
    (DAYS[3], 500, (DAYS[0], DAYS[1], DAYS[3]), 0),
    (DAYS[0], 500, (DAYS[0],), 0),
    (date(2026, 9, 4), 500, (), 0),
])
def test_prod_stock_excludes_prelisting_prices_from_page_and_warmup(tmp_path, cutoff, limit, expected, warmup):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        # Reproduce 920023.BJ with synthetic dates. Friday has a real price and factor
        # in the source, but this fixture's security lists the following Monday.
        friday = date(2026, 9, 4)
        with engine.begin() as connection:
            connection.execute(TradeCalendar.__table__.insert(), [
                dict(exchange="SSE", trade_date=date(2026, 9, day), is_open=(day == 4))
                for day in (4, 5, 6)
            ])
            connection.execute(EquityDailyBar.__table__.insert(), dict(
                ts_code=CODE, trade_date=friday, open=80, high=81, low=79, close=80,
                pre_close=80, change_amount=0, pct_chg=0, vol=100, amount=1000,
            ))
            connection.execute(EquityAdjFactor.__table__.insert(),
                               dict(ts_code=CODE, trade_date=friday, adj_factor=1))

        reads = []

        @event.listens_for(engine, "after_cursor_execute")
        def collect(conn, cursor, statement, parameters, context, executemany):
            sql = " ".join(statement.lower().replace('"', '').split())
            if sql.startswith("select list_date, delist_date") or "from core_serving.equity_daily_bar " in sql:
                reads.append((sql, cursor.rowcount))

        with TestClient(prod_stock_app(engine)) as client:
            response = client.get(PATH, params=dict(tsCode=CODE, tradeDate=str(cutoff),
                                                    endDate=str(cutoff), limit=limit))
            assert response.status_code == 200, response.text
            body = response.json()
            assert [bar["tradeDate"] for bar in body["bars"]] == list(map(str, expected))
            assert body["dataStatus"]["status"] == ("READY" if expected else "EMPTY")
            if expected:
                assert body["quote"]["tradeDate"] == str(cutoff)
                assert body["bars"][0]["factors"]["ma"]["ma5"] is None
            else:
                assert body["quote"] is None
            assert reads[0][0].startswith("select list_date, delist_date")
            assert [count for _, count in reads] == ([1, len(expected), warmup] if expected else [1, 0])
        assert engine.pool.checkedout() == 0


def test_prod_stock_rejects_missing_listing_date_before_calculation(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        with engine.begin() as connection:
            connection.execute(Security.__table__.update().where(Security.ts_code == CODE).values(list_date=None))
        config = build_runtime_config(Settings(_env_file=None, APP_ENV="prod"))
        service = TechnicalIndicatorService(config=config, registry=create_builtin_registry(),
            source=PostgresTechnicalIndicatorPriceSource(config, sessionmaker(engine)))
        with pytest.raises(SourceContractError, match="Stock lifecycle"):
            service.calculate(CalculationRequest(
                security_type="stock", ts_code=CODE, period="day", adjustment="none", latest_rows=2,
                end=datetime.combine(DAYS[3], time(18), ZoneInfo("Asia/Shanghai")),
                calculations=({"calculation_id": "ma", "parameters": {"period": 2}},),
            ))
        assert engine.pool.checkedout() == 0


def test_prod_stock_reads_one_snapshot_and_preserves_delay_empty_and_missing_day(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        queries = []
        updated = False

        @event.listens_for(engine, "after_cursor_execute")
        def after_read(conn, cursor, statement, parameters, context, executemany):
            nonlocal updated
            sql = " ".join(statement.lower().replace('"', '').split())
            if not sql.startswith("select"):
                return
            if "equity_daily_bar" in sql or "equity_daily_basic" in sql:
                queries.append((id(conn.connection.driver_connection), sql))
            if not updated and "equity_daily_bar" in sql and "b.trade_date <=" in sql:
                updated = True
                with engine.begin() as other:
                    other.execute(EquityDailyBar.__table__.update().where(
                        EquityDailyBar.ts_code == CODE, EquityDailyBar.trade_date == DAYS[3],
                    ).values(close=21))
                    other.execute(EquityDailyBasic.__table__.update().where(
                        EquityDailyBasic.ts_code == CODE, EquityDailyBasic.trade_date == DAYS[3],
                    ).values(turnover_rate=3.5))

        with TestClient(prod_stock_app(engine), raise_server_exceptions=False) as client:
            params = dict(tsCode=CODE, endDate=DAYS[-1].isoformat(), limit=2, debug=1)
            response = client.get(PATH, params=params)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["dataStatus"]["status"] == "DELAYED"
            assert "nextEndDate" not in body["meta"] and body["meta"]["startDate"] is None
            assert [bar["tradeDate"] for bar in body["bars"]] == [DAYS[1].isoformat(), DAYS[3].isoformat()]
            assert [bar["close"] for bar in body["bars"]] == [10, 20]
            assert body["bars"][0]["turnoverRate"] is None
            assert body["bars"][-1]["turnoverRate"] == 2.5 and body["bars"][-1]["volumeRatio"] == 1.25
            assert len(queries) == 3 and len({conn for conn, _ in queries}) == 1
            target, history, basics = (sql for _, sql in queries)
            assert "b.trade_date <=" in target and "b.trade_date <" in history and "equity_daily_basic" in basics
            assert body["nineTurnMarkers"] == []

            ready = client.get(PATH, params={**params, "endDate": DAYS[3].isoformat()}).json()
            assert ready["dataStatus"]["status"] == "READY"
            assert ready["bars"][-1]["close"] == 21 and ready["bars"][-1]["turnoverRate"] == 3.5
            earlier = client.get(PATH, params={**params, "endDate": DAYS[0].isoformat()}).json()
            assert [bar["tradeDate"] for bar in earlier["bars"]] == [DAYS[0].isoformat()]
            assert earlier["dataStatus"]["status"] == "READY"
            empty = client.get(PATH, params={**params, "endDate": "2026-09-06"}).json()
            assert empty["dataStatus"]["status"] == "EMPTY" and empty["bars"] == []
            with engine.begin() as connection:
                connection.execute(EquityDailyBar.__table__.delete().where(
                    EquityDailyBar.ts_code == CODE, EquityDailyBar.trade_date == DAYS[1],
                ))
            missing = client.get(PATH, params=params)
            assert missing.status_code == 500
        assert engine.pool.checkedout() == 0


def test_prod_page_init_and_daily_first_quote_without_technical_factor_table(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        queries = []

        @event.listens_for(engine, "after_cursor_execute")
        def collect_sql(conn, cursor, statement, parameters, context, executemany):
            sql = " ".join(statement.lower().split())
            if sql.startswith(("select", "with")) and ("core_serving." in sql or "core." in sql):
                queries.append((sql, parameters))

        with TestClient(prod_stock_app(engine)) as client:
            init = client.get(INIT_PATH, params={"tsCode": CODE, "tradeDate": str(DAYS[-1]), "debug": 1})
            assert init.status_code == 200, init.text
            assert set(init.json()) == {"pageContext", "stock", "chartDefaults", "capabilities", "debugInfo"}
            assert init.json()["stock"]["tsCode"] == CODE
            assert init.json()["capabilities"]["supportsNineTurn"] is True
            assert init.json()["debugInfo"]["sourceTables"] == [
                "core_serving.security_serving", "core_serving.trade_calendar",
            ]
            assert len(queries) == 2
            assert "core_serving.trade_calendar" in queries[0][0]
            assert "core_serving.security_serving" in queries[1][0]
            assert engine.pool.checkedout() == 0

            # The latest adjustment factor is 2 on Thursday. Wednesday is
            # suspended, so Tuesday's factor of 1 halves its four prices.
            for cutoff, observed, status, prices, basics in (
                (DAYS[3], DAYS[3], "READY", (20, 25, 19, 20), (2.5, 1.25)),
                (DAYS[4], DAYS[3], "DELAYED", (20, 25, 19, 20), (2.5, 1.25)),
                (DAYS[2], DAYS[1], "DELAYED", (10, 12.5, 9.5, 10), (None, None)),
                (date(2026, 9, 6), None, "EMPTY", None, None),
            ):
                params = {"tsCode": CODE, "endDate": str(cutoff), "limit": 2,
                          "debug": int(cutoff != DAYS[3])}
                queries.clear()
                ordinary = client.get(PATH, params=params)
                assert ordinary.status_code == 200, ordinary.text
                ordinary_reads = queries.copy()
                queries.clear()
                first = client.get(PATH, params={**params, "tradeDate": str(cutoff)})
                assert first.status_code == 200, first.text
                assert queries == ordinary_reads
                assert all("equity_factor_pro" not in sql for sql, _ in queries)
                body = first.json()
                quote = body.pop("quote")
                original = ordinary.json()
                for payload in (body, original):
                    payload["pageContext"].pop("generatedAt")
                assert body == original
                assert "nextEndDate" not in body["meta"]
                assert body["dataStatus"]["status"] == status
                assert body["dataStatus"]["observedTradeDate"] == (str(observed) if observed else None)
                if observed is None:
                    assert body["bars"] == [] and quote is None
                    continue
                bar = body["bars"][-1]
                assert quote == {
                    "tradeDate": str(observed), "price": prices[3], "direction": "FLAT",
                    "open": prices[0], "high": prices[1], "low": prices[2], "close": prices[3],
                    "preClose": 20, "change": 0, "changePct": 0,
                    "vol": 100, "volDisplay": "0.01万", "amount": 1000,
                    "turnoverRate": basics[0], "volumeRatio": basics[1],
                }
                for field in quote.keys() - {"price", "direction"}:
                    assert quote[field] == bar[field]
                if cutoff == DAYS[3]:
                    assert [item["close"] for item in body["bars"]] == [10, 20]

            unequal = client.get(PATH, params={"tsCode": CODE, "tradeDate": str(DAYS[4]),
                                               "endDate": str(DAYS[3]), "limit": 2})
            assert unequal.status_code == 200, unequal.text
            assert "quote" not in unequal.json() and "nextEndDate" not in unequal.json()["meta"]
        assert engine.pool.checkedout() == 0


def test_prod_first_daily_cancel_after_selection_releases_resources_and_retries(tmp_path, monkeypatch, record_property):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        app = prod_stock_app(engine)
        params = {"tsCode": CODE, "tradeDate": str(DAYS[-1]), "endDate": str(DAYS[-1]), "limit": 2}
        original = _PostgresPriceLocator._describe_recent_daily
        selections = []

        def cancel_after_price_selection(locator, connection):
            page = original(locator, connection)
            selections.append(page)
            locator._control.request_stop("cancel")
            return page

        with TestClient(app, raise_server_exceptions=False) as client:
            started = monotonic()
            with monkeypatch.context() as patch:
                patch.setattr(_PostgresPriceLocator, "_describe_recent_daily", cancel_after_price_selection)
                cancelled = client.get(PATH, params=params)
            record_property("cancel_ms", round((monotonic() - started) * 1000, 3))
            assert len(selections) == 1
            assert cancelled.status_code == 500 and "bars" not in cancelled.json()
            assert engine.pool.checkedout() == 0 and not app.state.technical_indicator_runtime.admission.active_leases
            started = monotonic()
            retry = client.get(PATH, params=params)
            record_property("retry_ms", round((monotonic() - started) * 1000, 3))
            assert retry.status_code == 200, retry.text
            assert retry.json()["quote"]["tradeDate"] == str(DAYS[3])
            assert retry.json()["quote"]["price"] == 20
            assert retry.json()["dataStatus"]["status"] == "DELAYED"
            assert engine.pool.checkedout() == 0 and not app.state.technical_indicator_runtime.admission.active_leases
