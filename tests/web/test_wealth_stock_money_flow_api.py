"""Stock detail money flow through the real routes, using isolated DB and Silver inputs."""

import importlib
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import duckdb
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.biz.api.wealth.market.stock_money_flow.router import build_router
from src.foundation.clients.local_lake.stock_money_flow_reader import StockMoneyFlowLakeReader
from src.foundation.config.settings import Settings
from src.foundation.models.core.equity_moneyflow import EquityMoneyflow

URL = "/api/v1/wealth/market/stock-detail/money-flow"
DAY = date(2026, 12, 17)
PARAMS = {"tsCode": " 000001.sz ", "tradeDate": DAY.isoformat()}
# 2026-12-17 DG Silver and core_serving.equity_moneyflow, in 万元.
SAMPLE = {
    "buy_elg_amount": Decimal("38230.41"), "sell_elg_amount": Decimal("30649.07"),
    "buy_lg_amount": Decimal("45348.28"), "sell_lg_amount": Decimal("50357.18"),
    "buy_md_amount": Decimal("46353.75"), "sell_md_amount": Decimal("46870.11"),
    "buy_sm_amount": Decimal("33056.65"), "sell_sm_amount": Decimal("35112.72"),
    "net_mf_amount": Decimal("3587.98"),
}


def _app(reader, session=None):
    app = FastAPI()
    app.include_router(build_router(reader=reader), prefix="/api/v1")
    install_exception_handlers(app)
    app.dependency_overrides[require_quote_access] = lambda: None
    if session is not None:
        app.dependency_overrides[get_db_session] = lambda: session
    return app


def _file(root):
    path = root / "silver/moneyflow/moneyflow/trade_date=2026-12-17/part-000.parquet"
    path.parent.mkdir(parents=True)
    return path


def _silver(root):
    # Relevant columns of SILVER_MONEYFLOW_SCHEMA. Wrong day is deliberately
    # placed in the same file to detect accidental Hive date substitution.
    path = _file(root)
    with duckdb.connect(":memory:") as conn:
        fields = ", ".join(f"{key} DECIMAL(20,4)" for key in SAMPLE)
        conn.execute(f"CREATE TABLE flows (ts_code VARCHAR, trade_date DATE, {fields})")
        conn.executemany("INSERT INTO flows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            ("000001.SZ", date(2026, 12, 16), *([0] * 9)),
            ("600519.SH", DAY, *([0] * 9)),
            ("000001.SZ", DAY, *SAMPLE.values()),
        ])
        conn.execute("COPY flows TO ? (FORMAT PARQUET)", [str(path)])


@pytest.fixture()
def database(db_session):
    EquityMoneyflow.__table__.create(db_session.get_bind(), checkfirst=True)
    return db_session


@pytest.mark.parametrize("local", [True, False])
def test_real_routes_single_day_and_independent_net(database, tmp_path, local):
    if local:
        _silver(tmp_path)
        app = _app(StockMoneyFlowLakeReader(tmp_path))
    else:
        database.add_all([
            EquityMoneyflow(ts_code="000001.SZ", trade_date=date(2026, 12, 16)),
            EquityMoneyflow(ts_code="600519.SH", trade_date=DAY),
            EquityMoneyflow(ts_code="000001.SZ", trade_date=DAY, **SAMPLE),
        ])
        database.commit()
        app = _app(None, database)
    with TestClient(app) as client:
        result = client.get(URL, params=PARAMS).json()
        rows = result.pop("rows")
        assert result == dict(tsCode="000001.SZ", tradeDate="2026-12-17", status="READY",
                              netAmount=3587.98, direction="UP")
        assert [(r["size"], r["buyAmount"], r["sellAmount"], r["netAmount"], r["direction"]) for r in rows] == [
            ("elg", 38230.41, 30649.07, 7581.34, "UP"),
            ("lg", 45348.28, 50357.18, -5008.90, "DOWN"),
            ("md", 46353.75, 46870.11, -516.36, "DOWN"),
            ("sm", 33056.65, 35112.72, -2056.07, "DOWN"),
        ]
        assert [round(r["barPercent"], 2) for r in rows] == [100, 66.07, 6.81, 27.12]
        assert [round(r["sharePercent"], 2) for r in rows] == [21.13, 29.36, 28.60, 20.91]
        empty = client.get(URL, params={**PARAMS, "tsCode": "300750.SZ"}).json()
        assert empty == dict(tsCode="300750.SZ", tradeDate="2026-12-17", status="EMPTY",
                             netAmount=None, direction="UNKNOWN", rows=[])


@pytest.mark.parametrize("case", ["zero", "side", "total", "equal"])
def test_null_is_not_zero(database, case):
    amounts = dict(SAMPLE)
    if case == "zero":
        amounts = dict.fromkeys(SAMPLE, 0)
    if case == "equal":
        amounts = dict.fromkeys(SAMPLE, 3)
    if case == "side":
        amounts.update(buy_elg_amount=None, net_mf_amount=-1)
    if case == "total":
        amounts["net_mf_amount"] = None
    database.add(EquityMoneyflow(ts_code="000001.SZ", trade_date=DAY, **amounts))
    database.commit()
    with TestClient(_app(None, database)) as client:
        data = client.get(URL, params=PARAMS).json()
    rows = data["rows"]
    if case in ("zero", "equal"):
        assert data["status"] == "READY"
        assert data["direction"] == ("FLAT" if case == "zero" else "UP")
        assert all(r["direction"] == "FLAT" and r["barPercent"] == r["netAmount"] == 0 for r in rows)
        assert [r["sharePercent"] for r in rows] == [None if case == "zero" else 25] * 4
    elif case == "side":
        assert data["status"] == "PARTIAL" and data["direction"] == "DOWN"
        assert rows[0]["sellAmount"] == 30649.07 and rows[0]["direction"] == "UNKNOWN"
        assert rows[0]["netAmount"] is rows[0]["barPercent"] is None
        assert rows[1]["barPercent"] == 100 and all(r["sharePercent"] is None for r in rows)
    else:
        assert data["status"] == "PARTIAL" and data["netAmount"] is None and data["direction"] == "UNKNOWN"
        assert round(rows[0]["sharePercent"], 2) == 21.13


@pytest.mark.parametrize("case", ["root", "missing", "broken", "schema"])
def test_lake_errors_never_switch_to_database(tmp_path, case):
    if case == "broken":
        _file(tmp_path).write_bytes(b"corrupt parquet")
    if case == "schema":
        with duckdb.connect(":memory:") as conn:
            conn.execute("COPY (SELECT 1 AS unrelated) TO ? (FORMAT PARQUET)", [str(_file(tmp_path))])
    app = _app(StockMoneyFlowLakeReader(None if case == "root" else tmp_path))
    calls = []
    app.dependency_overrides[get_db_session] = lambda: calls.append("unexpected DB")
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(URL, params=PARAMS)
        if case == "missing":
            assert response.status_code == 200 and response.json()["status"] == "EMPTY"
        else:
            assert response.status_code == 500
    assert not calls


def test_quote_access_and_parameters(monkeypatch, tmp_path):
    monkeypatch.setattr("src.app.auth.dependencies.get_web_settings", lambda: SimpleNamespace(quote_api_auth_required=True))
    app = _app(StockMoneyFlowLakeReader(tmp_path))
    app.dependency_overrides[get_db_session] = lambda: None
    app.dependency_overrides.pop(require_quote_access)
    with TestClient(app) as client:
        assert client.get(URL, params=PARAMS).status_code == 401
        app.dependency_overrides[require_quote_access] = lambda: None
        for params in [{"tsCode": "000001.SZ"}, {"tradeDate": "2026-12-17"}, {**PARAMS, "tradeDate": "invalid"}]:
            assert client.get(URL, params=params).status_code == 422


def test_environment_selects_lake_only_when_explicit(monkeypatch, tmp_path):
    assembly = importlib.import_module("src.app.api.v1.router")
    assert [r.path for r in assembly.router.routes].count(URL.removeprefix("/api")) == 1
    monkeypatch.delenv("APP_ENV", raising=False)
    for env in [None, "test", "prod", "dev", "local"]:
        settings = Settings(_env_file=None, GOLDENSHARE_LAKE_ROOT=str(assembly.FORMAL_LAKE_ROOT),
                            **({"APP_ENV": env} if env else {}))
        reader = assembly._resolve_stock_money_flow_lake(settings)
        if env in ("dev", "local"):
            assert reader.root == assembly.FORMAL_LAKE_ROOT.resolve()
        else:
            assert reader is None
    invalid = Settings(_env_file=None, APP_ENV="dev", GOLDENSHARE_LAKE_ROOT=str(tmp_path))
    assert assembly._resolve_stock_money_flow_lake(invalid).root is None
