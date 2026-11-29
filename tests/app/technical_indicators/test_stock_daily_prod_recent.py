"""Stock detail through the real kernel and a disposable PostgreSQL database."""

from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import stock_daily_technical_indicators as wiring
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware.access_log import AccessLogMiddleware
from src.biz.api.wealth.market.stock_detail import build_router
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


def test_prod_stock_reads_one_snapshot_and_preserves_delay_empty_and_missing_day(tmp_path):
    with isolated_postgres(tmp_path) as engine:
        seed_stock(engine)
        sessions = sessionmaker(engine)
        settings = Settings(_env_file=None, APP_ENV="prod", TECHNICAL_INDICATOR_BATCH_ROWS=2)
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

        @asynccontextmanager
        async def lifespan(app):
            async with wiring.stock_daily_technical_indicators_lifespan(
                app, settings_provider=lambda: settings, session_factory_provider=lambda: sessions,
            ):
                yield

        app = FastAPI(lifespan=lifespan)
        app.add_middleware(AccessLogMiddleware)
        app.include_router(build_router(local=False), prefix="/api/v1")
        app.dependency_overrides[require_quote_access] = lambda: None
        install_exception_handlers(app)
        wiring.install_stock_daily_technical_indicators(app)
        with TestClient(app, raise_server_exceptions=False) as client:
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
