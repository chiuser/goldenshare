"""Exercise the registered local route against small, independently priced DG-shaped files."""

from datetime import date, timedelta
from importlib import import_module

import duckdb
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
import pytest

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.biz.queries.wealth.market.major_etf_monitor import major_etf_cost_query
from src.foundation.config.settings import Settings, get_settings

_PATH = "/api/v1/wealth/market/major-etf-monitor/cost"
_LAST = date(2026, 12, 1)
_DAYS = [day for i in range(30) if (day := _LAST - timedelta(days=i)).weekday() < 5][::-1]
_CODES = [
    "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
    "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH", "588080.SH",
]


@pytest.fixture
def local(tmp_path, monkeypatch):
    root = tmp_path / "formal"
    monkeypatch.setenv("GOLDENSHARE_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    wiring = import_module("src.app.api.v1.router")
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", root)

    def client(env="local", lake=root):
        router = APIRouter(prefix="/api/v1")
        wiring._include_local_etf_activity(router, Settings(
            _env_file=None, APP_ENV=env, GOLDENSHARE_LAKE_ROOT=str(lake),
        ))
        app = FastAPI()
        install_exception_handlers(app)
        app.include_router(router)
        app.dependency_overrides[get_db_session] = object
        return TestClient(app)

    yield client, root
    get_settings.cache_clear()


def _write_files(root):
    # Same projected types as DG silver/calendar/trade_calendar, quote/etf_daily and
    # quote/etf_mins/freq=1min. Values below are artificial amounts in yuan and volumes in shares.
    with duckdb.connect(":memory:") as db:
        def copy(sql, path):
            dest = root / "silver" / path / "part-000.parquet"
            dest.parent.mkdir(parents=True, exist_ok=True)
            db.execute(f"COPY ({sql}) TO '{dest}' (FORMAT PARQUET)")

        db.execute("CREATE TABLE cal(exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE)")
        db.executemany("INSERT INTO cal VALUES ('SSE', ?, true, ?)", [
            (day, _DAYS[i - 1] if i else None) for i, day in enumerate(_DAYS)
        ])
        copy("SELECT * FROM cal", "calendar/trade_calendar/full")
        copy(f"SELECT '510180.SH' ts_code, DATE '{_LAST}' trade_date, 4.1::DOUBLE AS close",
             f"quote/etf_daily/trade_date={_LAST}")
        db.execute("CREATE TABLE funds AS SELECT unnest(?::VARCHAR[]) ts_code", [_CODES])
        for i, day in enumerate(_DAYS):
            copy(f"""
                SELECT ts_code, '1min' AS freq, TIMESTAMP '{day}' +
                       (CASE WHEN s <= 120 THEN 570 ELSE 660 END + s) * INTERVAL '1 minute' AS trade_time,
                       CASE WHEN {i}=20 AND s IN (0,238,239,240) THEN 1000
                            WHEN ts_code='588080.SH' AND {i}=19 AND s BETWEEN 1 AND 100 THEN 50
                            WHEN ts_code='588080.SH' AND {i}=20 AND s=237 THEN 50
                            WHEN ts_code='510330.SH' AND s=1 AND {i}<20 THEN 0
                            WHEN ts_code='510300.SH' AND {i}=20 AND s=1 THEN 39.99
                            WHEN {i}=20 AND s=1 THEN 40 ELSE 10 END::DOUBLE AS amount,
                       CASE WHEN ts_code='159919.SZ' AND {i}=20 AND s=1 THEN 0 ELSE 10 END::BIGINT AS vol
                FROM funds CROSS JOIN range(241) AS t(s)
                CROSS JOIN LATERAL range(CASE WHEN ts_code='510500.SH' AND {i}=20 AND s=237 THEN 2 ELSE 1 END)
                WHERE NOT (ts_code='512500.SH' AND {i}=1 AND s=120)
            """, f"quote/etf_mins/freq=1min/trade_date={day}")


def test_single_minute_thresholds_dates_and_units(local):
    client, root = local
    _write_files(root)
    api = client()
    response = api.get(_PATH, params={"tradeDate": _LAST})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assert result["dates"] == [str(d) for d in _DAYS]
    assert result["tradeDate"] == str(_LAST)
    funds = {fund["tsCode"]: fund["days"] for fund in result["funds"]}
    assert list(funds) == _CODES
    assert funds["510180.SH"][-2:] == [
        {"closePrice": None, "bursts": [{"amountYuan": 40.0, "volume": 10}]},
        {"closePrice": 4.1, "bursts": []},
    ]
    # 100 of 4740 historical residuals equal 40, the rest 0. P98 is 40.
    # 40 / 10 meets the multiple but misses that threshold. 50 - 10 exactly meets it.
    assert funds["588080.SH"][-2]["bursts"] == [{"amountYuan": 50.0, "volume": 10}]
    assert funds["510300.SH"][-2]["bursts"] == []  # under four times
    assert funds["510330.SH"][-2]["bursts"] == []  # zero median
    assert funds["159919.SZ"][-2]["bursts"] is None  # no volume for the trade
    assert all(day["bursts"] is None for day in funds["510180.SH"][:20])
    assert funds["510500.SH"][-2]["bursts"] is None  # two rows at 14:57
    assert funds["512500.SH"][-2]["bursts"] is None
    assert funds["512500.SH"][-1]["bursts"] is None
    # Remove a partition in the last 20 sessions. Day 0 must not replace the gap.
    (root / f"silver/quote/etf_mins/freq=1min/trade_date={_DAYS[5]}/part-000.parquet").unlink()
    missing = api.get(_PATH, params={"tradeDate": _LAST}).json()
    assert missing["funds"][5]["days"][-1] == {"closePrice": 4.1, "bursts": None}


def test_cost_scope_and_errors(local, monkeypatch):
    client, root = local
    url = f"{_PATH}?tradeDate={_LAST}"
    assert client("prod").get(url).status_code == 404  # local app with route disabled
    assert client(lake=root.parent).get(url).status_code == 503
    assert client().get(_PATH).status_code == 422
    monkeypatch.setattr(major_etf_cost_query, "_TIMEOUT_SECONDS", 0)
    failure = client().get(url)
    assert failure.status_code == 503 and failure.headers["Cache-Control"] == "no-store"
    assert failure.json()["code"] == "MAJOR_ETF_COST_SOURCE_UNAVAILABLE"
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    assert client().get(url).status_code == 401
