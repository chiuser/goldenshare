"""Real local Web assembly, isolated auth, and DG-shaped physical files."""

from datetime import date, datetime
import importlib
from pathlib import Path

import duckdb
from fastapi import APIRouter, FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient
import pytest

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware import RequestIdMiddleware
from src.biz.api.wealth.market import market_margin
from src.biz.queries.wealth.market.market_margin import market_margin_query
from src.foundation.clients.local_lake.market_margin_reader import MarketMarginLakeReader
from src.foundation.config.settings import Settings, get_settings

_API = "/api/v1/wealth/market/market-margin"
_PREVIOUS = date(2026, 11, 27)
_TARGET = date(2026, 11, 30)
_TODAY = date(2026, 12, 1)
_HISTORY = date(2024, 1, 2)
_CODE = "WEALTH_MARKET_MARGIN_SOURCE_UNAVAILABLE"
_FIELDS = (
    "financeBalanceYuan", "securitiesLendingBalanceYuan", "financeBalanceToFloatMarketCapPct",
    "marginBalanceToFloatMarketCapPct", "financeBuyToStockTurnoverPct",
)

# Required reader projections of DG margin/daily_info contracts preserve YYYYMMDD VARCHAR dates and DOUBLE values.
_SCHEMAS = {
    "margin": "trade_date VARCHAR, exchange_id VARCHAR, rzye DOUBLE, rqye DOUBLE, rzrqye DOUBLE",
    "margin_detail": "trade_date VARCHAR, ts_code VARCHAR, rzmre DOUBLE",
    "daily_info": "trade_date VARCHAR, exchange VARCHAR, ts_code VARCHAR, float_mv DOUBLE, amount DOUBLE",
    "sz_daily_info": "trade_date VARCHAR, ts_code VARCHAR, float_mv DOUBLE, amount DOUBLE",
}
_SUMMARY = [
    ("SSE", 60_000_000, 10_000_000, 72_000_000),
    ("SZSE", 40_000_000, 5_000_000, 48_000_000),
    ("BSE", 999_000_000, 999_000_000, 999_000_000),
]
_DETAILS = [
    ("600000.SH", 30_000_000), ("000001.SZ", 5_000_000), ("300001.SZ", 15_000_000),
    ("600019.SH", 10_000_000), ("600810.SH", 700_000_000), ("900901.SH", 700_000_000),
    ("510300.SH", 700_000_000), ("159919.SZ", 700_000_000), ("920001.BJ", 700_000_000),
]
_SH = [("SH", "SH_A", 40, 4), ("SH", "SH_STAR", 10, 1), ("SH", "SH_MARKET", 400, 40),
       ("SZ", "SZ_MAIN", 400, 40)]
_SZ = [("主板A股", 3_000_000_000, 300_000_000), ("创业板A股", 2_000_000_000, 200_000_000),
       ("创业板", 9_000_000_000, 900_000_000), ("股票", 9_000_000_000, 900_000_000)]


def _write(path: Path, schema: str, rows: list[tuple]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(":memory:") as connection:
        connection.execute(f"CREATE TABLE fixture ({schema})")
        if rows:
            values = ",".join("?" for _ in rows[0])
            connection.executemany(f"INSERT INTO fixture VALUES ({values})", rows)
        connection.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(path)])


def _raw_path(root: Path, dataset: str, day: date) -> Path:
    return root / "raw" / "tushare" / dataset / f"trade_date={day}" / "part-000.parquet"


def _raw(root: Path, dataset: str, day: date, data: list[tuple], *, row_day: date | None = None) -> None:
    trade_date = (row_day or day).strftime("%Y%m%d")
    _write(_raw_path(root, dataset, day), _SCHEMAS[dataset], [(trade_date, *row) for row in data])


def _write_calendar(root: Path, rows: list[tuple]) -> None:
    _write(
        root / "silver/calendar/trade_calendar/full/part-000.parquet",
        "exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE", rows,
    )


def _write_identity(root: Path, rows: list[tuple]) -> None:
    _write(
        root / "silver/basic/stock_identity_map/part-000.parquet",
        "source_ts_code VARCHAR, latest_ts_code VARCHAR, valid_from DATE, valid_to DATE, "
        "identity_source VARCHAR, confidence VARCHAR", rows,
    )


@pytest.fixture
def lake(tmp_path):
    root = tmp_path / "dg"
    _write_calendar(root, [
        ("SSE", _HISTORY, True, None), ("SSE", _PREVIOUS, True, _HISTORY),
        ("SSE", date(2026, 11, 28), False, _PREVIOUS), ("SSE", _TARGET, True, _PREVIOUS),
        ("SSE", _TODAY, True, _TARGET),
    ])
    start = date(2020, 1, 1)
    _write(
        root / "silver/basic/stock_lifecycle/full/part-000.parquet",
        "ts_code VARCHAR, exchange VARCHAR, is_cny_stock BOOLEAN, list_date DATE, delist_date DATE",
        [("600000.SH", "SSE", True, start, None), ("000001.SZ", "SZSE", True, start, None),
         ("300002.SZ", "SZSE", True, start, None), ("600019.SH", "SSE", True, start, _TARGET),
         ("600810.SH", "SSE", True, _TODAY, None), ("900901.SH", "SSE", False, start, None),
         ("920001.BJ", "BSE", True, start, None)],
    )
    _write_identity(root, [("300001.SZ", "300002.SZ", start, None, "namechange", "inferred")])
    for day in (_PREVIOUS, _TARGET):
        for ds, rows in zip(_SCHEMAS, (_SUMMARY, _DETAILS, _SH, _SZ), strict=True):
            _raw(root, ds, day, rows)
    return root


@pytest.fixture
def client_factory(lake, monkeypatch, tmp_path):
    monkeypatch.setenv("GOLDENSHARE_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    wiring = importlib.import_module("src.app.api.v1.router")
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", lake)

    def create(*, today=_TODAY, env="local", root=lake):
        class FixtureClock:
            @staticmethod
            def now(tz):
                assert tz.key == "Asia/Shanghai"
                return datetime.combine(today, datetime.min.time(), tzinfo=tz)

        monkeypatch.setattr(market_margin, "datetime", FixtureClock)
        options = {} if env is None else {"APP_ENV": env}
        api = APIRouter(prefix="/api/v1")
        wiring._include_local_market_margin(api, Settings(
            _env_file=None, GOLDENSHARE_LAKE_ROOT=str(root), **options,
        ))
        app = FastAPI()
        install_exception_handlers(app)
        app.add_middleware(RequestIdMiddleware)
        app.include_router(api)
        app.dependency_overrides[get_db_session] = object
        return TestClient(app)

    yield create
    get_settings.cache_clear()


def _get(client, suffix=""):
    response = client.get(_API + suffix)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["requestId"] == response.headers["x-request-id"]
    return data


def _assert_unavailable(response):
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "code": _CODE, "message": "两融数据暂不可读取，请重试",
        "request_id": response.headers["x-request-id"],
    }


def test_registered_route_calculates_five_metrics_and_same_day_snapshot(client_factory):
    client = client_factory()
    data = _get(client)
    assert data["window"] == "overview" and data["status"] == "ready"
    assert data["rangeStarts"] == {"1m": "2026-10-30", "3m": "2026-08-30"}
    assert data["targetTradeDate"] == "2026-11-30"
    assert data["snapshot"] == data["points"][-1] == {
        "tradeDate": "2026-11-30", "financeBalanceYuan": 100_000_000,
        "securitiesLendingBalanceYuan": 15_000_000, "financeBalanceToFloatMarketCapPct": 1.0,
        "marginBalanceToFloatMarketCapPct": 1.2, "financeBuyToStockTurnoverPct": 5.0,
    }
    assert [point["tradeDate"] for point in data["points"]] == ["2026-11-27", "2026-11-30"]
    assert data["points"][0]["financeBuyToStockTurnoverPct"] == 6.0  # Before the delisting date.
    history = _get(client, "?window=history")
    assert history["window"] == "history" and history["status"] == "partial"
    assert history["rangeStarts"] == {"3m": "2026-08-30", "1y": "2025-11-30", "3y": "2023-11-30"}
    assert history["snapshot"] == data["snapshot"]
    assert history["points"][0] == {"tradeDate": "2024-01-02", **dict.fromkeys(_FIELDS)}


def test_missing_shenzhen_preserves_daily_balances_and_refreshes_snapshot(lake, client_factory):
    _raw_path(lake, "sz_daily_info", _TARGET).unlink()
    client = client_factory()
    data = _get(client)
    assert data["status"] == "delayed" and data["targetTradeDate"] == str(_TARGET)
    assert data["snapshot"]["tradeDate"] == str(_PREVIOUS)
    assert data["points"][-1] == {
        "tradeDate": str(_TARGET), "financeBalanceYuan": 100_000_000,
        "securitiesLendingBalanceYuan": 15_000_000, **dict.fromkeys(_FIELDS[2:]),
    }
    _raw(lake, "sz_daily_info", _TARGET, _SZ)
    assert _get(client)["snapshot"]["tradeDate"] == str(_TARGET)


def test_partial_without_snapshot_and_empty_window(lake, client_factory):
    for day in (_PREVIOUS, _TARGET):
        for ds in ("daily_info", "sz_daily_info"):
            _raw_path(lake, ds, day).unlink()
    client = client_factory()
    data = _get(client)
    assert data["status"] == "partial" and data["snapshot"] is None
    assert [p["financeBalanceYuan"] for p in data["points"]] == [100_000_000, 100_000_000]
    for day in (_PREVIOUS, _TARGET):
        for ds in ("margin", "margin_detail"):
            _raw_path(lake, ds, day).unlink()
    data = _get(client)
    assert data["status"] == "empty" and data["snapshot"] is None
    assert data["points"] == [{"tradeDate": str(d), **dict.fromkeys(_FIELDS)} for d in (_PREVIOUS, _TARGET)]


def test_partial_field_validation_and_valid_zero(lake, client_factory):
    _raw(lake, "margin", _TARGET, [("SSE", 0, 0, 0), ("SZSE", 0, None, 0)])
    _raw(lake, "margin_detail", _TARGET, [("600000.SH", 0), ("000001.SZ", 0), ("510300.SH", None)])
    _raw(lake, "sz_daily_info", _TARGET, [("主板A股", 3_000_000_000, 300_000_000),
                                          ("创业板", 2_000_000_000, 200_000_000)])
    target = _get(client_factory())["points"][-1]
    assert tuple(target[field] for field in _FIELDS) == (0, None, 0, 0, 0)


def test_zero_denominator_is_a_gap(lake, client_factory):
    _raw(lake, "daily_info", _TARGET, [("SH", "SH_A", 0, 0), ("SH", "SH_STAR", 0, 0)])
    _raw(lake, "sz_daily_info", _TARGET, [("主板A股", 0, 0), ("创业板A股", 0, 0)])
    result = _get(client_factory())["points"][-1]
    assert [result[f] for f in _FIELDS] == [100_000_000, 15_000_000, None, None, None]


def test_same_day_exchange_report_repairs_only_invalid_shenzhen_fields(lake, client_factory):
    _raw(lake, "sz_daily_info", _TARGET, [("主板A股", 0, 300_000_000),
                                          ("创业板A股", 2_000_000_000, 200_000_000)])
    client = client_factory()
    prior = _get(client)
    assert prior["points"][-1]["financeBalanceToFloatMarketCapPct"] is None
    assert prior["points"][-1]["financeBuyToStockTurnoverPct"] == 5.0
    # Projection of the independently registered, ISO-dated SZSE Raw report schema.
    _write(
        lake / "raw/szse/security_category_statistics" / f"trade_date={_TARGET}" / "part-000.parquet",
        "trade_date VARCHAR, security_category VARCHAR, security_count BIGINT, amount_yuan DECIMAL(24,2), "
        "total_market_cap_yuan DECIMAL(24,2), float_market_cap_yuan DECIMAL(24,2)",
        [(str(_TARGET), "主板A股", 1492, 500_000_000, 6_000_000_000, 5_000_000_000),
         (str(_TARGET), "创业板A股", 1398, 300_000_000, 4_000_000_000, 3_000_000_000),
         (str(_TARGET), "主板B股", 38, 90_000_000, 3_000_000_000, 2_000_000_000)],
    )
    result = _get(client)
    assert result["status"] == "ready"
    assert result["points"][0] == prior["points"][0]
    point = result["snapshot"]
    assert point["tradeDate"] == str(_TARGET)
    # Shanghai 5bn + SZSE A shares 8bn. Turnover still uses 500m from valid Tushare.
    assert [point[field] for field in _FIELDS] == pytest.approx([100_000_000, 15_000_000, 10 / 13, 12 / 13, 5.0])
    _raw_path(lake, "sz_daily_info", _TARGET).unlink()
    assert _get(client)["snapshot"]["financeBuyToStockTurnoverPct"] == pytest.approx(50 / 13)
    _raw(lake, "sz_daily_info", _TARGET, _SZ)
    snapshot = _get(client)["snapshot"]
    assert [snapshot[field] for field in _FIELDS[2:]] == [1.0, 1.2, 5.0]


def test_historical_code_validity_excludes_the_end_date(lake, client_factory):
    _write_identity(lake, [("300001.SZ", "300002.SZ", _PREVIOUS, _TARGET, "namechange", "inferred")])
    data = _get(client_factory())
    assert [point["financeBuyToStockTurnoverPct"] for point in data["points"]] == [6.0, 3.5]


@pytest.mark.parametrize("fault", ["duplicate", "duplicate_resolved", "conflicting_mapping", "null", "no_stock"])
def test_invalid_financing_detail_only_masks_its_indicator(lake, client_factory, fault):
    if fault == "conflicting_mapping":
        _write_identity(lake, [("300001.SZ", "300002.SZ", date(2020, 1, 1), None, "namechange", "inferred"),
                               ("300001.SZ", "000001.SZ", date(2020, 1, 1), None, "namechange", "inferred")])
    else:
        rows = {
            "duplicate": [*_DETAILS, ("600000.SH", 1)],
            "duplicate_resolved": [*_DETAILS, ("300002.SZ", 1)],
            "null": [("600000.SH", None), ("000001.SZ", 1)],
            "no_stock": [("510300.SH", 1), ("159919.SZ", 1)],
        }[fault]
        _raw(lake, "margin_detail", _TARGET, rows)
    result = _get(client_factory())["points"][-1]
    assert [result[f] for f in _FIELDS] == [100_000_000, 15_000_000, 1.0, 1.2, None]


def test_partition_dates_and_missing_exchange_cannot_produce_totals(lake, client_factory):
    _raw(lake, "margin", _TARGET, [_SUMMARY[0], _SUMMARY[-1]])
    _raw(lake, "daily_info", _TARGET, _SH, row_day=_PREVIOUS)
    data = _get(client_factory())
    assert data["status"] == "delayed"
    assert data["points"][-1] == {"tradeDate": str(_TARGET), **dict.fromkeys(_FIELDS)}


@pytest.mark.parametrize("environment", [None, "prod", "test"])
def test_local_route_not_mounted_in_other_environments(client_factory, monkeypatch, environment):
    monkeypatch.delenv("APP_ENV", raising=False)
    assert client_factory(env=environment).get(_API).status_code == 404


@pytest.mark.parametrize(("environment", "status"), [("prod", 404), ("local", 200), ("dev", 200)])
def test_wealth_market_margin_page_deep_link(environment, status, monkeypatch):
    web = importlib.import_module("src.app.web.app")
    monkeypatch.setattr(web, "settings", Settings(_env_file=None, APP_ENV=environment))
    monkeypatch.setattr(web, "_wealth_app_response", lambda: PlainTextResponse("Wealth app"))
    client = TestClient(web.app)

    for suffix in ("", "/"):
        response = client.get(f"/wealth/exploration/market-margin{suffix}?metric=lending")
        assert response.status_code == status
        assert response.text == ("Wealth app" if status == 200 else "当前部署不提供沪深两融走势")


def test_auth_validation_and_read_deadline(client_factory, monkeypatch):
    client = client_factory(env="dev")
    invalid = client.get(_API + "?window=three-years")
    assert invalid.status_code == 422 and invalid.json()["code"] == "validation_error"
    assert invalid.headers["cache-control"] == "no-store"
    monkeypatch.setattr(market_margin_query, "_REQUEST_SECONDS", 0)
    _assert_unavailable(client.get(_API))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()

    def forbidden(*_args, **_kwargs):
        pytest.fail("Unauthorized requests must not read DG data")

    monkeypatch.setattr(MarketMarginLakeReader, "calendar", forbidden)
    unauth = client.get(_API)
    assert unauth.status_code == 401 and unauth.json()["code"] == "auth_required"


@pytest.mark.parametrize("fault", ["root", "corrupt", "missing_column", "escape"])
def test_unreadable_source_is_503(lake, client_factory, tmp_path, fault):
    if fault == "root":
        _assert_unavailable(client_factory(root=tmp_path).get(_API))
        return
    path = _raw_path(lake, "margin", _TARGET)
    path.unlink()
    if fault == "corrupt":
        path.write_bytes(b"invalid parquet")
    elif fault == "missing_column":
        _write(path, "trade_date VARCHAR, exchange_id VARCHAR, rzye DOUBLE", [("20261130", "SSE", 0)])
    else:
        outside = tmp_path / "outside.parquet"
        _write(outside, _SCHEMAS["margin"], [("20261130", *row) for row in _SUMMARY])
        path.symlink_to(outside)
    _assert_unavailable(client_factory().get(_API))


def test_holiday_prior_session_and_month_end_clamping(lake, client_factory):
    outside = date(2026, 4, 30)
    inside = date(2026, 5, 6)
    previous_friday = date(2026, 7, 31)
    saturday = date(2026, 8, 1)
    monday = date(2026, 8, 3)
    _write_calendar(lake, [("SSE", outside, True, None), ("SSE", inside, True, outside),
                           ("SSE", previous_friday, True, inside), ("SSE", saturday, False, previous_friday),
                           ("SSE", monday, False, previous_friday)])
    data = _get(client_factory(today=monday))
    assert data["targetTradeDate"] == "2026-07-31"
    assert data["rangeStarts"] == {"1m": "2026-06-30", "3m": "2026-04-30"}
    assert [p["tradeDate"] for p in data["points"]] == ["2026-05-06", "2026-07-31"]


def test_calendar_with_no_prior_open_day(lake, client_factory):
    _write_calendar(lake, [("SSE", _TODAY, True, None)])
    data = _get(client_factory())
    assert data["status"] == "empty" and data["targetTradeDate"] is None
    assert data["rangeStarts"] == {} and data["points"] == [] and data["snapshot"] is None
