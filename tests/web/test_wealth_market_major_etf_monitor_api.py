"""Exercise the registered monitor route with DG-shaped Parquet and isolated auth/metadata."""

from datetime import date, datetime, timedelta
import importlib
import json
from types import SimpleNamespace

import duckdb
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware import RequestIdMiddleware
from src.biz.queries.wealth.market.major_etf_monitor import share_unit_events
from src.biz.queries.wealth.market.major_etf_monitor.window_starts import major_etf_window_starts
from src.foundation.clients.local_lake import etf_daily_reader
from src.foundation.clients.local_lake.reference_data_reader import LakeTradeCalendarReader
from src.foundation.config.settings import Settings, get_settings

_PATH = "/api/v1/wealth/market/major-etf-monitor"
_TODAY = date(2026, 3, 31)
_START = date(2025, 12, 31)
_YEAR_START = date(2025, 3, 31)
_YEAR_SEED = date(2025, 3, 28)
_CODES = (
    "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
    "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH", "588080.SH",
)
_OUTSIDER = "511360.SH"
_SNAPSHOT = "a" * 64
_WINDOWS = {
    "oneMonthStartDate": "2026-02-28", "threeMonthStartDate": "2025-12-31",
    "sixMonthStartDate": "2025-09-30", "oneYearStartDate": "2025-03-31",
}
_EMPTY_WINDOWS = dict.fromkeys(_WINDOWS)
_CUMULATIVE_KEYS = (
    "oneMonthCumulativeNetSubscriptionAmountYuan", "threeMonthCumulativeNetSubscriptionAmountYuan",
    "sixMonthCumulativeNetSubscriptionAmountYuan", "oneYearCumulativeNetSubscriptionAmountYuan",
)
_EMPTY_NET = {"indexGroups": [], "concentration": {}, "status": "empty", "shareTradeDate": None, **_EMPTY_WINDOWS, "trend": [], "latest": None}
_NO_SHARE = {"shareDetail": None, "netSubscriptionAmountYuan": None, "netSubscriptionMissingReason": None}
_EMPTY = {
    "status": "empty", "tradeDate": None, **_EMPTY_WINDOWS, "watchlistCount": 16, "trend": [], "quotes": [],
    "netSubscription": _EMPTY_NET,
}
_UNAVAILABLE = "MAJOR_ETF_MONITOR_SOURCE_UNAVAILABLE"


def _daily_path(root, day):
    return root / "silver" / "quote" / "etf_daily" / f"trade_date={day}" / "part-000.parquet"


def _share_path(root, day):
    return root / "raw" / "tushare" / "etf_share_size" / f"trade_date={day}" / "part-000.parquet"


def _write_parquet(db, path, table):
    path.parent.mkdir(parents=True, exist_ok=True)
    db.execute(f"COPY {table} TO ? (FORMAT PARQUET)", [str(path)])


def _write_daily(path, day, rows, *, amount_type="DOUBLE"):
    # FUND_DAILY_SILVER_COLUMN_TYPES defines trade_date: DATE, ts_code: VARCHAR and the three DOUBLEs.
    with duckdb.connect(":memory:") as db:
        db.execute(f"""CREATE TABLE daily (
            ts_code VARCHAR, trade_date DATE, close DOUBLE, pct_chg DOUBLE, amount {amount_type}
        )""")
        if rows:
            db.executemany("INSERT INTO daily VALUES (?, ?, ?, ?, ?)", [
                (code, day, close, pct, amount) for code, close, pct, amount in rows
            ])
        _write_parquet(db, path, "daily")


def _write_names(path, rows):
    # DG silver_etf_basic projects all three ETF name fields as VARCHAR.
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TABLE basic (ts_code VARCHAR, csname VARCHAR, extname VARCHAR, cname VARCHAR)")
        db.executemany("INSERT INTO basic VALUES (?, ?, ?, ?)", rows)
        _write_parquet(db, path, "basic")


def _write_shares(path, rows, *, nav_type="DECIMAL(18,8)", size=300):
    # Physical DG RAW_ETF_SHARE_SIZE_SCHEMA preserves source dates and DECIMAL precisions.
    with duckdb.connect(":memory:") as db:
        db.execute(f"""CREATE TABLE shares (
            trade_date VARCHAR, ts_code VARCHAR, total_share DECIMAL(24,6), nav {nav_type}, total_size DECIMAL(24,6)
        )""")
        if rows:
            db.executemany("INSERT INTO shares VALUES (?, ?, ?, ?, ?)", [(*row, size) for row in rows])
        _write_parquet(db, path, "shares")


def _write_calendar(root, rows):
    # DG Silver calendar carries natural days, including closed days and the SSE prior-session link.
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TABLE calendar (exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE)")
        db.executemany("INSERT INTO calendar VALUES (?, ?, ?, ?)", rows)
        path = root / "silver" / "calendar" / "trade_calendar" / "full" / "part-000.parquet"
        _write_parquet(db, path, "calendar")


def _rows(codes, *, amount=100):
    return [(code, 4.0, 0.0, amount) for code in codes]


def _latest_rows():
    return [(_CODES[0], 4.125, -0.28, 234.5), (_CODES[1], 4.0, 0.0, 0), *_rows(_CODES[2:])]


@pytest.fixture
def lake(tmp_path):
    root = tmp_path / "formal"
    current = _daily_path(root, _TODAY)
    basic = root / "silver" / "basic" / "etf_basic" / f"snapshot_id={_SNAPSHOT}" / "part-000.parquet"
    _write_names(basic, [
        (_CODES[0], " 沪深300ETF ", "后备名", "另一个名称"),
        (_CODES[1], "  ", " 扩位简称 ", "后备名"),
        (_CODES[2], None, " ", " 基金全称 "),
        (_CODES[3], " ", None, ""),
        (_OUTSIDER, "名单外", None, None),
    ])
    _write_daily(_daily_path(root, _YEAR_START), _YEAR_START, _rows(_CODES, amount=150))
    _write_daily(_daily_path(root, _START), _START, [*_rows(reversed(_CODES)), *_rows([_OUTSIDER], amount=10**9)])
    partial_day = date(2026, 1, 5)
    _write_daily(_daily_path(root, partial_day), partial_day, _rows(_CODES[:-1]))
    outside_only_day = date(2026, 2, 27)
    _write_daily(_daily_path(root, outside_only_day), outside_only_day, _rows([_OUTSIDER]))
    zero_day = date(2026, 3, 2)
    _write_daily(_daily_path(root, zero_day), zero_day, _rows(_CODES, amount=0))
    _write_daily(current, _TODAY, [*_rows([_OUTSIDER], amount=10**9), *reversed(_latest_rows())])
    for day in [_YEAR_SEED, date(2026, 4, 1)]:
        # These files would fail even schema inspection if they entered the query.
        path = _daily_path(root, day)
        path.parent.mkdir(parents=True)
        path.write_text("out of range")
    (current.parent.parent / "trade_date=20260330").mkdir()
    _share_path(root, _TODAY).parent.parent.mkdir(parents=True)
    return SimpleNamespace(root=root, current=current, basic=basic, daily_dir=current.parent.parent)


@pytest.fixture
def wiring(monkeypatch, tmp_path):
    monkeypatch.setenv("GOLDENSHARE_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    yield importlib.import_module("src.app.api.v1.router")
    get_settings.cache_clear()


def _client(wiring, **settings):
    target = APIRouter(prefix="/api/v1")
    wiring._include_local_etf_activity(
        target, Settings(_env_file=None, WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED=False, **settings),
    )
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_exception_handlers(app)
    app.include_router(target)
    # Run actual quote auth. The stand-in session has no DB methods.
    app.dependency_overrides[get_db_session] = object
    return TestClient(app)


@pytest.fixture
def request_api(wiring, lake, monkeypatch):
    api = importlib.import_module("src.biz.api.wealth.market.major_etf_monitor")

    class FixtureClock:
        @staticmethod
        def now(tz):
            assert tz.key == "Asia/Shanghai"
            return datetime.combine(_TODAY, datetime.min.time(), tzinfo=tz)

    monkeypatch.setattr(api, "datetime", FixtureClock)
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", lake.root)

    def forbidden(*_args, **_kwargs):
        pytest.fail("The monitor route must not choose a different market date via the calendar")

    monkeypatch.setattr(LakeTradeCalendarReader, "latest_open_among", forbidden)
    prefix_reads = []
    recent = LakeTradeCalendarReader.recent_open_rows

    def read_prefix(self, **kwargs):
        prefix_reads.append(kwargs)
        return recent(self, **kwargs)

    monkeypatch.setattr(LakeTradeCalendarReader, "recent_open_rows", read_prefix)
    calendar_reads = []
    range_rows = LakeTradeCalendarReader.range_rows

    def read_calendar(self, **kwargs):
        calendar_reads.append(kwargs)
        return range_rows(self, **kwargs)

    monkeypatch.setattr(LakeTradeCalendarReader, "range_rows", read_calendar)

    requests = []
    reference = {"day": _TODAY.isoformat(), "daily": str(lake.current), "basic": str(lake.basic), "available": True}

    def respond(request):
        assert request.method == "POST" and str(request.url) == "http://127.0.0.1:3000/graphql"
        body = json.loads(request.content)
        assert 'assetKey: {path: ["silver_etf_daily"]}' in body["query"]
        assert "partitions: [$day], limit: 1" in body["query"]
        requests.append(body["variables"])
        if not reference["available"]:
            return httpx.Response(503)
        return httpx.Response(200, json={"data": {"assetNodeOrError": {
            "__typename": "AssetNode",
            "assetMaterializations": [{
                "partition": reference["day"],
                "metadataEntries": [
                    {"label": "dagster/uri", "path": reference["daily"]},
                    {"label": "goldenshare/basic_raw_snapshot_hash", "text": _SNAPSHOT},
                    {"label": "goldenshare/basic_silver_uri", "text": reference["basic"]},
                ],
            }],
        }}})

    client_type = httpx.Client

    def dg_client(*, trust_env):
        assert trust_env is False
        return client_type(transport=httpx.MockTransport(respond), trust_env=False)

    monkeypatch.setattr(etf_daily_reader.httpx, "Client", dg_client)
    reads = []
    query_parquet = etf_daily_reader.EtfDailyLakeReader.query_parquet

    def read(self, sql, parameters, *, columns_by_file, deadline):
        reads.append(tuple(columns_by_file))
        return query_parquet(self, sql, parameters, columns_by_file=columns_by_file, deadline=deadline)

    monkeypatch.setattr(etf_daily_reader.EtfDailyLakeReader, "query_parquet", read)
    return SimpleNamespace(
        client=_client(wiring, APP_ENV="local", GOLDENSHARE_LAKE_ROOT=str(lake.root)),
        requests=requests, reference=reference, reads=reads, calendar_reads=calendar_reads, prefix_reads=prefix_reads,
    )


def _assert_unavailable(response):
    assert response.status_code == 503 and response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body == {
        "code": _UNAVAILABLE,
        "message": "主要ETF（国家队）监测暂不可读取，请重试",
        "request_id": response.headers["x-request-id"],
    }


def test_route_aggregates_only_monitored_codes_and_returns_quotes_in_fixed_order(request_api, lake):
    response = request_api.client.get(_PATH, params={"tsCode": _OUTSIDER, "tradeDate": "2025-12-30", "range": "1m"})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data == {
        "status": "ready", "tradeDate": "2026-03-31", **_WINDOWS, "watchlistCount": 16,
        "netSubscription": _EMPTY_NET,
        "trend": [
            {"tradeDate": "2025-03-31", "amountYuan": 2_400_000.0},
            {"tradeDate": "2025-12-31", "amountYuan": 1_600_000.0},
            {"tradeDate": "2026-01-05", "amountYuan": None},
            {"tradeDate": "2026-02-27", "amountYuan": None},
            {"tradeDate": "2026-03-02", "amountYuan": 0.0},
            {"tradeDate": "2026-03-31", "amountYuan": 1_634_500.0},
        ],
        "quotes": [
            {"tsCode": _CODES[0], "name": "沪深300ETF", "closePrice": 4.125, "priceChangePct": -0.28,
             "amountYuan": 234_500.0, **_NO_SHARE},
            {"tsCode": _CODES[1], "name": "扩位简称", "closePrice": 4.0, "priceChangePct": 0.0,
             "amountYuan": 0.0, **_NO_SHARE},
            *[
                {"tsCode": code, "name": "基金全称" if code == _CODES[2] else None,
                 "closePrice": 4.0, "priceChangePct": 0.0, "amountYuan": 100_000.0, **_NO_SHARE}
                for code in _CODES[2:]
            ],
        ],
    }
    assert request_api.requests == [{"day": "2026-03-31"}]
    days = [_YEAR_START, _START, date(2026, 1, 5), date(2026, 2, 27), date(2026, 3, 2), _TODAY]
    assert request_api.reads == [(*(_daily_path(lake.root, day) for day in days), lake.basic)]
    [fallback] = request_api.calendar_reads
    assert (fallback["start"], fallback["end"]) == (_YEAR_START, _TODAY)
    assert not request_api.prefix_reads


def test_partial_latest_keeps_all_16_rows_and_does_not_report_a_partial_sum(request_api, lake):
    _write_daily(lake.current, _TODAY, _latest_rows()[1:])
    data = request_api.client.get(_PATH).json()
    assert data["status"] == "ready" and data["tradeDate"] == "2026-03-31"
    assert data["trend"][-1] == {"tradeDate": "2026-03-31", "amountYuan": None}
    assert [quote["tsCode"] for quote in data["quotes"]] == list(_CODES)
    assert data["quotes"][0] == {
        "tsCode": _CODES[0], "name": "沪深300ETF", "closePrice": None, "priceChangePct": None, "amountYuan": None,
        **_NO_SHARE,
    }
    assert data["quotes"][1]["amountYuan"] == 0.0


def test_latest_with_no_matches_preserves_history_without_backdating_quotes(request_api, lake):
    _write_daily(lake.current, _TODAY, _rows([_OUTSIDER]))
    data = request_api.client.get(_PATH).json()
    assert data["status"] == "ready" and data["tradeDate"] == "2026-03-31" and data["quotes"] == []
    assert data["trend"][0] == {"tradeDate": "2025-03-31", "amountYuan": 2_400_000.0}
    assert data["trend"][-1] == {"tradeDate": "2026-03-31", "amountYuan": None}
    for day in (_YEAR_START, _START, date(2026, 3, 2)):
        _daily_path(lake.root, day).unlink()
    assert request_api.client.get(_PATH).json() == _EMPTY


def test_empty_directory_and_absent_directory_have_distinct_responses(request_api, lake):
    lake.daily_dir.rename(lake.daily_dir.with_name("isolated"))
    _assert_unavailable(request_api.client.get(_PATH))
    lake.daily_dir.mkdir()
    response = request_api.client.get(_PATH)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == _EMPTY and request_api.requests == [] and request_api.reads == []


def test_index_history_remains_visible_with_no_complete_portfolio_day(request_api, lake, share_history):
    _write_daily(lake.current, _TODAY, _rows([_OUTSIDER]))
    for day in (_YEAR_START, _START, date(2026, 3, 2)):
        _daily_path(lake.root, day).unlink()
    data = request_api.client.get(_PATH).json()
    assert data["tradeDate"] == "2026-03-31"
    assert all(day["amountYuan"] is None for day in data["trend"])
    groups = {g["indexName"]: g for g in data["netSubscription"]["indexGroups"]}
    assert groups["沪深300"]["turnoverTrend"][0] == {"tradeDate": "2026-01-05", "amountYuan": 400_000}
    assert groups["科创50"]["turnoverTrend"][0]["amountYuan"] is None


@pytest.mark.parametrize("fault", ["duplicate", "date", "schema", "null_amount", "negative_amount", "inf_amount"])
def test_malformed_history_is_a_source_error(request_api, lake, fault):
    path = _daily_path(lake.root, _START)
    day = date(2025, 12, 30) if fault == "date" else _START
    amount = {"null_amount": None, "negative_amount": -1, "inf_amount": float("inf")}.get(fault, 100)
    codes = [_CODES[0]] * 2 if fault == "duplicate" else _CODES
    _write_daily(path, day, _rows(codes, amount=amount), amount_type="BIGINT" if fault == "schema" else "DOUBLE")
    _assert_unavailable(request_api.client.get(_PATH))


@pytest.mark.parametrize(("close", "pct"), [(None, 0), (-1, 0), (float("inf"), 0), (4, None), (4, float("nan"))])
def test_bad_latest_quote_is_a_source_error(request_api, lake, close, pct):
    _write_daily(lake.current, _TODAY, [(_CODES[0], close, pct, 1)])
    _assert_unavailable(request_api.client.get(_PATH))


def test_bad_quote_columns_of_other_etfs_and_historical_prices_do_not_block(request_api, lake):
    _write_daily(_daily_path(lake.root, _START), _START, [(code, None, None, 100) for code in _CODES])
    _write_daily(lake.current, _TODAY, [*_latest_rows(), (_OUTSIDER, None, None, -1)])
    result = request_api.client.get(_PATH)
    assert result.status_code == 200 and result.json()["trend"][1]["amountYuan"] == 1_600_000.0


def test_duplicate_target_name_and_dg_reference_errors_are_reported_and_retry_recovers(request_api, lake, caplog):
    for key, bad in [("day", "2026-03-30"), ("daily", "/not-the-daily-file"), ("basic", "/not-a-dg-snapshot"),
                     ("available", False)]:
        good = request_api.reference[key]
        request_api.reference[key] = bad
        _assert_unavailable(request_api.client.get(_PATH))
        request_api.reference[key] = good
    assert request_api.reads == []
    basic_bytes = lake.basic.read_bytes()
    lake.basic.unlink()
    _assert_unavailable(request_api.client.get(_PATH))
    _write_names(lake.basic, [(_CODES[0], "先", None, None), (_CODES[0], "后", None, None)])
    _assert_unavailable(request_api.client.get(_PATH))
    lake.basic.write_bytes(basic_bytes)
    assert request_api.client.get(_PATH).status_code == 200
    assert request_api.requests == [{"day": _TODAY.isoformat()}] * 7
    assert "阶段=同日 ETF 基础信息引用" in caplog.text
    assert "阶段=DG Parquet 核对与计算" in caplog.text


def test_read_deadline_and_auth_stop_before_query(request_api, lake, monkeypatch):
    query = importlib.import_module("src.biz.queries.wealth.market.major_etf_monitor.major_etf_monitor_query")
    monkeypatch.setattr(query, "_REQUEST_SECONDS", 0)
    _assert_unavailable(request_api.client.get(_PATH))
    lake.daily_dir.rename(lake.daily_dir.with_name("isolated"))
    lake.daily_dir.mkdir()
    _assert_unavailable(request_api.client.get(_PATH))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    failure = request_api.client.get(_PATH)
    assert failure.status_code == 401 and failure.json()["code"] == "auth_required"
    assert failure.headers["cache-control"] == "no-store"
    assert request_api.requests == [] and request_api.reads == []


@pytest.mark.parametrize("environment", [None, "prod", "test"])
def test_nonlocal_modes_never_initialize_the_reader(wiring, tmp_path, monkeypatch, environment):
    monkeypatch.delenv("APP_ENV", raising=False)

    def forbidden(*_args, **_kwargs):
        pytest.fail("The nonlocal API must not instantiate the DG reader")

    monkeypatch.setattr(etf_daily_reader, "EtfDailyLakeReader", forbidden)
    values = {} if environment is None else {"APP_ENV": environment}
    client = _client(wiring, GOLDENSHARE_LAKE_ROOT=str(tmp_path / "formal"), **values)
    assert client.get(_PATH).status_code == 404


def test_local_mode_rejects_nonformal_root_before_any_metadata_read(wiring, tmp_path, monkeypatch):
    wiring_root = tmp_path / "formal"
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", wiring_root)

    def forbidden(*_args, **_kwargs):
        pytest.fail("An incorrect DG root must stop before the metadata request")

    monkeypatch.setattr(etf_daily_reader.EtfDailyLakeReader, "basic_file", forbidden)
    client = _client(wiring, APP_ENV="dev", GOLDENSHARE_LAKE_ROOT=str(tmp_path / "other"))
    _assert_unavailable(client.get(_PATH))


_TEST_SHARE_DAYS = tuple(date(2026, 3, day) for day in (24, 25, 26, 27, 30, 31))


@pytest.fixture
def share_history(lake):
    days = []
    start = _YEAR_SEED
    previous = date(2025, 3, 27)
    for offset in range((_TODAY - start).days + 1):
        day = start + timedelta(days=offset)
        # Weekday fixture with an explicit New Year's closure.
        opened = day.weekday() < 5 and day != date(2026, 1, 1)
        days.append(("SSE", day, opened, previous))
        if opened:
            previous = day
    _write_calendar(lake.root, days)
    inputs = {}
    for i, day in enumerate(_TEST_SHARE_DAYS):
        raw_date = day.strftime("%Y%m%d")
        rows = [
            (raw_date, code, 100 + 2 * i if n == 0 else 100 - i if n == 1 else 100, 4 if n == 0 else 2)
            for n, code in enumerate(_CODES)
        ]
        inputs[day] = rows
        _write_shares(_share_path(lake.root, day), [*reversed(rows), (raw_date, _OUTSIDER, 10_000 * (i + 1), 1000)])
    for excluded in (date(2025, 2, 28), date(2026, 3, 29), date(2026, 4, 1)):
        path = _share_path(lake.root, excluded)
        path.parent.mkdir(parents=True)
        path.write_text("out of range or closed day")
    return SimpleNamespace(inputs=inputs, calendar=days)


def test_share_contract_and_inputs_use_only_bounded_files(request_api, lake, share_history):
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    assert data["tradeDate"] == net["shareTradeDate"] == "2026-03-31"
    assert net["status"] == "ready"
    assert {key: net[key] for key in _WINDOWS} == {key: data[key] for key in _WINDOWS} == _WINDOWS
    assert [point["tradeDate"] for point in net["trend"]] == [
        row[1].isoformat() for row in share_history.calendar if row[2]
    ]
    assert len(net["trend"]) < len(share_history.calendar)
    assert net["trend"][-6]["netSubscriptionAmountYuan"] is None
    assert net["latest"] == {
        "totalShares": 16_050_000.0, "fundSizeYuan": 48_000_000.0,
        "tradeDate": "2026-03-31", "netSubscriptionAmountYuan": 60_000.0,
        "amountCoverageCount": 16, "shareChangeCoverageCount": 16, "subscriptionCount": 1, "redemptionCount": 1,
        "unchangedCount": 14, "fiveTradeDayNetSubscriptionAmountYuan": 300_000.0, "fiveTradeDayCoverageCount": 5,
        "twentyTradeDayNetSubscriptionAmountYuan": None, "twentyTradeDayCoverageCount": 5,
    }
    assert net["trend"][0]["tradeDate"] == _YEAR_SEED.isoformat()
    assert net["trend"][0]["concentration"] is net["trend"][-1]["concentration"] is None
    assert net["trend"][-5] == {
        key: value for key, value in net["latest"].items()
        if not key.startswith(("fiveTradeDay", "twentyTradeDay")) and key not in {"totalShares", "fundSizeYuan"}
    } | {
        "tradeDate": "2026-03-25", "shareChange": 10_000, **dict.fromkeys(_CUMULATIVE_KEYS),
        "totalShares": 16_010_000, "fundSizeYuan": 48_000_000,
        "concentration": {
            "netSubscriptionAmountYuan": net["concentration"]["netSubscriptionAmountYuan"],
            "fiveTradeDayNetSubscriptionAmountYuan": None, "twentyTradeDayNetSubscriptionAmountYuan": None,
        },
    }
    assert [row["tsCode"] for row in data["quotes"]] == list(_CODES)
    assert [row["netSubscriptionAmountYuan"] for row in data["quotes"]] == [80_000.0, -20_000.0, *([0.0] * 14)]
    assert [row["netSubscriptionMissingReason"] for row in data["quotes"]] == [None] * 16
    assert request_api.reads[-1] == tuple(_share_path(lake.root, day) for day in _TEST_SHARE_DAYS)
    assert request_api.requests == [{"day": "2026-03-31"}]
    [prefix] = request_api.prefix_reads
    assert (prefix["exchange"], prefix["bound"], prefix["include_bound"], prefix["limit"]) == ("SSE", _YEAR_START, False, 19)
    [calendar] = request_api.calendar_reads
    assert (calendar["exchange"], calendar["start"], calendar["end"]) == ("SSE", _YEAR_START, _TODAY)
    assert calendar["timeout_seconds"] <= 5


def test_full_prefix_and_gap_only_affect_dependent_windows(request_api, lake, share_history):
    # Synthetic SSE calendar. March 3..28 has twenty weekdays before the first visible Monday.
    seed = date(2025, 3, 3)
    previous = date(2025, 2, 28)
    calendar = []
    days = []
    for i in range((_YEAR_SEED - seed).days):
        day = seed + timedelta(days=i)
        calendar.append(("SSE", day, day.weekday() < 5, previous))
        if day.weekday() < 5:
            days.append(day)
            previous = day
    _write_calendar(lake.root, calendar + share_history.calendar)
    days += [row[1] for row in share_history.calendar if row[2]][:21]
    # Only 510180.SH increases by 10,000 shares a day, at NAV 2.
    for i, day in enumerate(days):
        _write_shares(_share_path(lake.root, day), [
            (day.strftime("%Y%m%d"), code, 100 + i if code == "510180.SH" else 100, 2)
            for code in _CODES
        ])
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    assert len(request_api.reads) == 2 and request_api.reads[1][0] == _share_path(lake.root, seed)
    assert net["trend"][0]["tradeDate"] == "2025-03-04"
    assert all(row["concentration"] is None and all(row[key] is None for key in _CUMULATIVE_KEYS)
               for row in net["trend"][:19])
    first = net["trend"][19]
    assert first["tradeDate"] == "2025-03-31"
    assert first["oneYearCumulativeNetSubscriptionAmountYuan"] == 20_000
    assert first["totalShares"] == 16_200_000 and first["fundSizeYuan"] == 48_000_000
    for key, amount in [("netSubscriptionAmountYuan", 20_000), ("fiveTradeDayNetSubscriptionAmountYuan", 100_000),
                        ("twentyTradeDayNetSubscriptionAmountYuan", 400_000)]:
        period = first["concentration"][key]
        assert period["leadingIndexName"] == "上证180" and period["leadingAmountYuan"] == amount
        assert period["positiveCount"] == 1 and period["leadingSharePct"] == 100
    group = next(g for g in net["indexGroups"] if g["indexName"] == "上证180")
    fund = next(q for q in data["quotes"] if q["tsCode"] == "510180.SH")["shareDetail"]
    for series in (group["trend"], fund["trend"]):
        assert [r["tradeDate"] for r in series] == [r["tradeDate"] for r in net["trend"]]
        assert series[19]["totalShares"] == 1_200_000 and series[19]["fundSizeYuan"] == 3_000_000
    assert net["trend"][38]["oneYearCumulativeNetSubscriptionAmountYuan"] == 400_000

    _share_path(lake.root, days[10]).unlink()
    gap = request_api.client.get(_PATH).json()["netSubscription"]["trend"]
    assert gap[9]["totalShares"] is None and gap[10]["totalShares"] is not None
    assert gap[9]["netSubscriptionAmountYuan"] is gap[10]["netSubscriptionAmountYuan"] is None
    assert gap[19]["concentration"]["twentyTradeDayNetSubscriptionAmountYuan"] is None
    assert gap[19]["concentration"]["fiveTradeDayNetSubscriptionAmountYuan"]["positiveAmountYuan"] == 100_000
    assert gap[19]["oneYearCumulativeNetSubscriptionAmountYuan"] == 20_000
    assert gap[30]["concentration"]["twentyTradeDayNetSubscriptionAmountYuan"]["positiveAmountYuan"] == 400_000


def test_missing_share_source_keeps_calendar_slots_and_never_fills_weekends(request_api, lake, share_history):
    _share_path(lake.root, _TODAY).write_text("unreadable")
    data = request_api.client.get(_PATH).json()
    assert data["netSubscription"]["status"] == "unavailable"
    observed = {p["tradeDate"]: p["amountYuan"] for p in data["trend"]}
    assert observed["2026-03-30"] is None and observed["2026-03-02"] == 0
    assert "2026-03-29" not in observed and "2026-01-01" not in observed
    assert len(request_api.calendar_reads) == 1  # A bad share partition must not cause a second calendar scan.


def test_year_window_clamps_leap_day_in_previous_year():
    assert major_etf_window_starts(date(2024, 2, 29)) == {
        "oneMonthStartDate": date(2024, 1, 29),
        "threeMonthStartDate": date(2023, 11, 29),
        "sixMonthStartDate": date(2023, 8, 29),
        "oneYearStartDate": date(2023, 2, 28),
    }


def test_four_cumulative_windows_and_twenty_day_summary(request_api, lake, share_history):
    march = [day for _, day, opened, _ in share_history.calendar if opened and day.year == 2026 and day.month == 3]
    six_month_start = date(2025, 9, 30)
    open_days = [_YEAR_SEED, _YEAR_START, six_month_start, _START, date(2026, 2, 27), *march]
    previous = date(2025, 3, 27)
    calendar = []
    for _, day, _, _ in share_history.calendar:
        opened = day in open_days
        calendar.append(("SSE", day, opened, previous))
        if opened:
            previous = day
    _write_calendar(lake.root, calendar)

    # Only one ETF gains a share unit per open day at NAV 1. The last day is flat.
    inputs = {}
    for i, day in enumerate(open_days):
        share = 100 + i - (day == _TODAY)
        rows = [(day.strftime("%Y%m%d"), code, share if n == 0 else 100, 1) for n, code in enumerate(_CODES)]
        inputs[day] = rows
        _write_shares(_share_path(lake.root, day), rows)

    def read_net():
        response = request_api.client.get(_PATH)
        assert response.status_code == 200
        net = response.json()["netSubscription"]
        prefix = net["trend"].pop(0)
        assert prefix["tradeDate"] == _YEAR_SEED.isoformat() and all(prefix[key] is None for key in _CUMULATIVE_KEYS)
        return net

    def cumulative(point):
        return [point[key] for key in _CUMULATIVE_KEYS]

    net = read_net()
    assert cumulative(net["trend"][0]) == [None, None, None, 10_000]
    assert cumulative(net["trend"][1]) == [None, None, 10_000, 20_000]
    assert cumulative(net["trend"][2]) == [None, 10_000, 20_000, 30_000]
    assert cumulative(net["trend"][4]) == [10_000, 30_000, 40_000, 50_000]
    assert cumulative(net["trend"][-1]) == [210_000, 230_000, 240_000, 250_000]
    assert net["latest"]["netSubscriptionAmountYuan"] == 0
    assert net["latest"]["fiveTradeDayNetSubscriptionAmountYuan"] == 40_000
    assert net["latest"]["twentyTradeDayNetSubscriptionAmountYuan"] == 190_000
    assert net["latest"]["twentyTradeDayCoverageCount"] == 20
    group = next(item for item in net["indexGroups"] if item["indexName"] == "沪深300")
    assert group["twentyTradeDayNetSubscriptionAmountYuan"] == 190_000
    assert group["fiveTradeDayNetSubscriptionAmountYuan"] == 40_000

    def mask_nav(day):
        first, *remaining = inputs[day]
        _write_shares(_share_path(lake.root, day), [(*first[:3], None), *remaining])

    mask_nav(six_month_start)
    net = read_net()
    assert net["trend"][1]["netSubscriptionAmountYuan"] is None
    assert net["trend"][2]["netSubscriptionAmountYuan"] == 10_000
    assert cumulative(net["trend"][-1]) == [210_000, 230_000, None, None]
    assert net["latest"]["twentyTradeDayNetSubscriptionAmountYuan"] == 190_000

    mask_nav(date(2026, 3, 16))
    net = read_net()
    assert cumulative(net["trend"][-1]) == [None, None, None, None]
    assert net["latest"]["netSubscriptionAmountYuan"] == 0
    assert net["latest"]["fiveTradeDayNetSubscriptionAmountYuan"] == 40_000
    assert net["latest"]["twentyTradeDayNetSubscriptionAmountYuan"] is None
    assert net["latest"]["twentyTradeDayCoverageCount"] == 19


@pytest.mark.parametrize("later", ["quote", "share"])
def test_quote_and_share_dates_are_independent(request_api, lake, share_history, later):
    if later == "quote":
        _share_path(lake.root, _TODAY).unlink()
    else:
        latest_quote = date(2026, 3, 30)
        earlier = _daily_path(lake.root, latest_quote)
        _write_daily(earlier, latest_quote, _latest_rows())
        lake.current.unlink()
        request_api.reference.update(day=latest_quote.isoformat(), daily=str(earlier))
    result = request_api.client.get(_PATH)
    assert result.status_code == 200
    data = result.json()
    assert data["tradeDate"] == ("2026-03-31" if later == "quote" else "2026-03-30")
    assert data["netSubscription"]["shareTradeDate"] == ("2026-03-30" if later == "quote" else "2026-03-31")
    for group in data["netSubscription"]["indexGroups"]:
        assert group["turnoverTrend"][-1]["tradeDate"] == data["tradeDate"]
        assert group["trend"][-1]["tradeDate"] == data["netSubscription"]["shareTradeDate"]
    assert len(data["quotes"]) == 16
    assert data["oneYearStartDate"] == ("2025-03-31" if later == "quote" else "2025-03-30")
    assert data["netSubscription"]["oneYearStartDate"] == ("2025-03-30" if later == "quote" else "2025-03-31")


@pytest.mark.parametrize("keep_snapshot", [False, True])
def test_share_only_returns_fixed_quotes_and_existing_names_if_available(request_api, lake, share_history, keep_snapshot):
    if keep_snapshot:
        _write_daily(lake.current, _TODAY, _rows([_OUTSIDER]))
    else:
        lake.daily_dir.rename(lake.daily_dir.with_name("isolated"))
        lake.daily_dir.mkdir()
    result = request_api.client.get(_PATH)
    assert result.status_code == 200
    data = result.json()
    assert data["status"] == "ready" and data["netSubscription"]["status"] == "ready"
    assert data["tradeDate"] == (_TODAY.isoformat() if keep_snapshot else None)
    assert [row["tsCode"] for row in data["quotes"]] == list(_CODES)
    assert all(row["amountYuan"] is None and row["closePrice"] is None for row in data["quotes"])
    assert data["quotes"][0]["name"] == ("沪深300ETF" if keep_snapshot else None)
    assert data["quotes"][0]["netSubscriptionAmountYuan"] == 80_000.0


@pytest.mark.parametrize(("fault", "reason", "direction_coverage"), [
    ("missing", "shareUnavailable", 15), ("duplicate", "shareUnavailable", 15),
    ("bad_date", "shareUnavailable", 15), ("date_mismatch", "shareUnavailable", 15),
    ("zero_share", "shareUnavailable", 15), ("missing_nav", "navUnavailable", 16), ("zero_nav", "navUnavailable", 16),
])
def test_invalid_one_share_row_keeps_latest_day_and_masks_totals(
    request_api, lake, share_history, caplog, fault, reason, direction_coverage,
):
    first, *remaining = share_history.inputs[_TODAY]
    raw_day, code, share, nav = first
    replacement = {
        "missing": [], "duplicate": [first, first],
        "bad_date": [("2026-03-31", code, share, nav)],
        "date_mismatch": [("20260330", code, share, nav)],
        "zero_share": [(raw_day, code, 0, nav)],
        "missing_nav": [(raw_day, code, share, None)],
        "zero_nav": [(raw_day, code, share, 0)],
    }[fault]
    _write_shares(_share_path(lake.root, _TODAY), [*replacement, *remaining])
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    assert net["status"] == "ready" and net["shareTradeDate"] == _TODAY.isoformat()
    assert net["latest"]["amountCoverageCount"] == 15
    assert net["latest"]["shareChangeCoverageCount"] == direction_coverage
    assert net["latest"]["netSubscriptionAmountYuan"] is None
    assert net["latest"]["fiveTradeDayNetSubscriptionAmountYuan"] is None
    assert net["latest"]["fiveTradeDayCoverageCount"] == 4
    assert data["quotes"][0]["netSubscriptionAmountYuan"] is None
    assert data["quotes"][0]["netSubscriptionMissingReason"] == reason
    assert data["quotes"][1]["netSubscriptionAmountYuan"] == -20_000.0
    assert data["quotes"][0]["closePrice"] == 4.125
    if fault == "duplicate":
        assert "重复键=1" in caplog.text
    if fault in ("bad_date", "date_mismatch"):
        assert "日期无效键=1" in caplog.text


def test_missing_previous_open_partition_never_compares_to_earlier_record(request_api, lake, share_history):
    _share_path(lake.root, date(2026, 3, 30)).unlink()
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    assert net["status"] == "ready" and net["shareTradeDate"] == _TODAY.isoformat()
    missing_day, latest = net["trend"][-2:]
    assert missing_day["tradeDate"] == "2026-03-30"
    assert missing_day["netSubscriptionAmountYuan"] is latest["netSubscriptionAmountYuan"] is None
    assert missing_day["shareChangeCoverageCount"] == latest["shareChangeCoverageCount"] == 0
    assert net["latest"]["fiveTradeDayCoverageCount"] == 3
    assert all(row["netSubscriptionMissingReason"] == "shareUnavailable" for row in data["quotes"])


def test_published_share_partition_with_no_target_rows_is_ready_with_empty_amounts(
    request_api, lake, share_history,
):
    for day in _TEST_SHARE_DAYS:
        _share_path(lake.root, day).unlink()
    _write_shares(_share_path(lake.root, _TODAY), [("20260331", _OUTSIDER, 100, 1)])
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    assert net["status"] == "ready" and net["shareTradeDate"] == _TODAY.isoformat()
    assert net["trend"] and all(point["netSubscriptionAmountYuan"] is None for point in net["trend"])
    assert net["latest"]["amountCoverageCount"] == net["latest"]["shareChangeCoverageCount"] == 0
    assert net["latest"]["fiveTradeDayCoverageCount"] == 0
    assert all(row["netSubscriptionMissingReason"] == "shareUnavailable" for row in data["quotes"])


def test_prior_nav_not_required_and_true_zero_is_not_missing(request_api, lake, share_history):
    prev, latest = _TEST_SHARE_DAYS[-2:]
    pday, pcode, pshare, _ = share_history.inputs[prev][0]
    _write_shares(_share_path(lake.root, prev), [(pday, pcode, pshare, None), *share_history.inputs[prev][1:]])
    day, code, _, _ = share_history.inputs[latest][0]
    _write_shares(_share_path(lake.root, latest), [(day, code, pshare + 1, 2), *share_history.inputs[latest][1:]])
    data = request_api.client.get(_PATH).json()
    assert data["netSubscription"]["latest"]["amountCoverageCount"] == 16
    assert data["netSubscription"]["latest"]["netSubscriptionAmountYuan"] == 0
    assert data["netSubscription"]["latest"]["fiveTradeDayCoverageCount"] == 4
    assert data["quotes"][0]["netSubscriptionAmountYuan"] == 20_000.0


def test_first_open_date_reads_its_seed_and_small_nonzero_amount_keeps_direction(request_api, lake, share_history):
    seed = _YEAR_SEED
    _write_shares(_share_path(lake.root, seed), [(seed.strftime("%Y%m%d"), code, 100, 2) for code in _CODES])
    _write_shares(_share_path(lake.root, _YEAR_START), [
        (_YEAR_START.strftime("%Y%m%d"), code, "100.000001" if i == 0 else 100, 2)
        for i, code in enumerate(_CODES)
    ])
    net = request_api.client.get(_PATH).json()["netSubscription"]
    assert net["trend"][1] == {
        "totalShares": 16_000_000.01, "fundSizeYuan": 48_000_000,
        "concentration": {
            "netSubscriptionAmountYuan": {
                "positiveCount": 1, "positiveAmountYuan": 0.02, "leadingIndexName": "沪深300",
                "leadingAmountYuan": 0.02, "leadingSharePct": 100, "otherAmountYuan": 0,
            },
            "fiveTradeDayNetSubscriptionAmountYuan": None, "twentyTradeDayNetSubscriptionAmountYuan": None,
        },
        "tradeDate": _YEAR_START.isoformat(), "netSubscriptionAmountYuan": 0.02, "shareChange": 0.01,
        "amountCoverageCount": 16, "shareChangeCoverageCount": 16, "subscriptionCount": 1,
        "redemptionCount": 0, "unchangedCount": 15,
        **dict.fromkeys(_CUMULATIVE_KEYS[:-1]), "oneYearCumulativeNetSubscriptionAmountYuan": 0.02,
    }
    assert request_api.reads[-1][:2] == (_share_path(lake.root, seed), _share_path(lake.root, _YEAR_START))


def test_share_deadline_does_not_discard_successful_quote_query(request_api, monkeypatch):
    def time_out(*_args, **_kwargs):
        raise TimeoutError("test share deadline")

    monkeypatch.setattr(etf_daily_reader.EtfDailyLakeReader, "share_files", time_out)
    response = request_api.client.get(_PATH)
    assert response.status_code == 200
    data = response.json()
    assert data["netSubscription"] == {**_EMPTY_NET, "status": "unavailable"}
    assert data["quotes"][0]["closePrice"] == 4.125


def test_confirmed_event_affects_only_the_cross_unit_comparison(request_api, lake, share_history, monkeypatch):
    event = _TEST_SHARE_DAYS[-2]
    previous_rows = share_history.inputs[event]
    current_rows = share_history.inputs[_TODAY]
    _write_shares(_share_path(lake.root, event), [(previous_rows[0][0], _CODES[0], 1_000, 1), *previous_rows[1:]])
    _write_shares(_share_path(lake.root, _TODAY), [(current_rows[0][0], _CODES[0], 1_002, 1), *current_rows[1:]])
    original = request_api.client.get(_PATH).json()
    assert original["netSubscription"]["trend"][-2]["netSubscriptionAmountYuan"] == 8_920_000.0
    record = share_unit_events.ShareUnitChange(_CODES[0], event, "https://example.test/disclosure", _TODAY)
    outsider = share_unit_events.ShareUnitChange(_OUTSIDER, _TODAY, "https://example.test/outsider", _TODAY)
    monkeypatch.setattr(share_unit_events, "CONFIRMED_SHARE_UNIT_CHANGES", (record, outsider))
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    masked = net["trend"][-2]
    assert masked["netSubscriptionAmountYuan"] is None
    assert masked["amountCoverageCount"] == masked["shareChangeCoverageCount"] == 15
    assert masked["subscriptionCount"] == 0
    assert masked["shareChange"] is None
    assert data["quotes"][0]["shareDetail"]["trend"][-2]["shareChange"] is None
    assert data["quotes"][0]["shareDetail"]["trend"][-2]["netSubscriptionMissingReason"] == "shareUnitChange"
    group = next(g for g in net["indexGroups"] if g["indexName"] == "沪深300")
    assert group["trend"][-2]["shareChange"] is None and group["trend"][-1]["shareChange"] == 10_000
    assert net["latest"]["netSubscriptionAmountYuan"] == 0.0
    assert net["latest"]["fiveTradeDayCoverageCount"] == 4
    assert data["quotes"][0]["netSubscriptionAmountYuan"] == 20_000.0
    assert data["quotes"][0]["netSubscriptionMissingReason"] is None

    latest_record = share_unit_events.ShareUnitChange(_CODES[0], _TODAY, record.announcement_url, event)
    monkeypatch.setattr(share_unit_events, "CONFIRMED_SHARE_UNIT_CHANGES", (latest_record,))
    detail = request_api.client.get(_PATH).json()["quotes"][0]["shareDetail"]
    assert detail["totalShares"] == 10_020_000
    assert detail["shareChange"] is None and detail["trend"][-1]["netSubscriptionAmountYuan"] is None
    _write_shares(_share_path(lake.root, _TODAY), current_rows[1:])
    data = request_api.client.get(_PATH).json()
    assert data["quotes"][0]["netSubscriptionMissingReason"] == "shareUnitChange"
    detail = data["quotes"][0]["shareDetail"]
    assert detail["shareChange"] is None and detail["totalShares"] is None
    assert detail["trend"][-1]["netSubscriptionAmountYuan"] is None


@pytest.mark.parametrize("problem", ["dir", "schema", "calendar_gap", "closed_latest", "prior_link", "path_escape"])
def test_share_source_error_preserves_original_quotes_and_retry_recovers(request_api, lake, share_history, caplog, problem):
    raw_file = _share_path(lake.root, _TODAY)
    original_raw = raw_file.read_bytes()
    if problem == "dir":
        directory = raw_file.parent.parent
        directory.rename(directory.with_name("isolated-share"))
    elif problem == "schema":
        _write_shares(raw_file, share_history.inputs[_TODAY], nav_type="DOUBLE")
    elif problem == "path_escape":
        target = lake.root / "other-source.parquet"
        target.write_bytes(original_raw)
        raw_file.unlink()
        raw_file.symlink_to(target)
    else:
        rows = share_history.calendar
        if problem == "calendar_gap":
            rows = rows[:-2] + rows[-1:]
        elif problem == "closed_latest":
            rows = rows[:-1] + [("SSE", _TODAY, False, date(2026, 3, 30))]
        else:
            rows = rows[:-1] + [("SSE", _TODAY, True, date(2026, 3, 27))]
        _write_calendar(lake.root, rows)
    response = request_api.client.get(_PATH)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["status"] == "ready" and data["tradeDate"] == _TODAY.isoformat()
    assert data["netSubscription"] == {**_EMPTY_NET, "status": "unavailable"}
    assert data["quotes"][0]["closePrice"] == 4.125
    assert all(row["netSubscriptionMissingReason"] is None for row in data["quotes"])
    assert response.headers["x-request-id"] in caplog.text

    if problem == "dir":
        directory.with_name("isolated-share").rename(directory)
    elif problem in ("schema", "path_escape"):
        raw_file.unlink()
        raw_file.write_bytes(original_raw)
    else:
        _write_calendar(lake.root, share_history.calendar)
    assert request_api.client.get(_PATH).json()["netSubscription"]["status"] == "ready"


def test_share_details_and_seven_index_groups_follow_daily_list(request_api, lake, share_history):
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    # Six known open dates. First fund gains 2 万份 at NAV 4, second loses 1 at NAV 2.
    expected_groups = (["沪深300"] * 4 + ["上证50", "上证180"] + ["中证500"] * 2
                       + ["中证1000"] * 4 + ["创业板指"] * 2 + ["科创50"] * 2)
    assert [row["shareDetail"]["indexName"] for row in data["quotes"]] == expected_groups
    one, two = [row["shareDetail"] for row in data["quotes"][:2]]
    assert [item["tradeDate"] for item in one["trend"]] == [item["tradeDate"] for item in net["trend"]]
    assert one["trend"][-6]["totalShares"] == 1_000_000
    assert one["trend"][-6]["netSubscriptionAmountYuan"] is None
    assert one["trend"][-1] == {
        "fundSizeYuan": 3_000_000, "netSubscriptionMissingReason": None,
        "tradeDate": "2026-03-31", "totalShares": 1_100_000, "shareChange": 20_000, "netSubscriptionAmountYuan": 80_000,
    }
    assert one["shareChange"] == 20_000 and two["shareChange"] == -10_000
    assert one["fundSizeYuan"] == 3_000_000  # Published size differs from total shares times NAV.
    assert one["fiveTradeDayNetSubscriptionAmountYuan"] == 400_000
    assert two["fiveTradeDayNetSubscriptionAmountYuan"] == -100_000
    assert one["twentyTradeDayNetSubscriptionAmountYuan"] is None
    groups = {row["indexName"]: row for row in net["indexGroups"]}
    assert len(groups) == len(net["indexGroups"]) == 7
    assert {name: row["fundCount"] for name, row in groups.items()} == {
        "沪深300": 4, "上证50": 1, "上证180": 1, "中证500": 2, "中证1000": 4, "创业板指": 2, "科创50": 2,
    }
    assert groups["沪深300"]["netSubscriptionAmountYuan"] == 60_000
    assert groups["沪深300"]["fiveTradeDayNetSubscriptionAmountYuan"] == 300_000
    assert groups["科创50"]["fiveTradeDayNetSubscriptionAmountYuan"] == 0
    assert len(request_api.reads) == 2
    csi = groups["沪深300"]
    assert [point["amountYuan"] for point in csi["turnoverTrend"]] == [
        600_000, 400_000, 400_000, None, 0, 434_500,
    ]
    assert [point["amountYuan"] for point in groups["科创50"]["turnoverTrend"]] == [
        300_000, 200_000, None, None, 0, 200_000,
    ]
    assert csi["totalShares"] == 4_050_000 and csi["fundSizeYuan"] == 12_000_000
    assert csi["fiveTradeDayCoverageCount"] == csi["twentyTradeDayCoverageCount"] == 5
    assert csi["trend"][-1] == {
        "fundSizeYuan": 12_000_000, "totalShares": 4_050_000,
        "tradeDate": "2026-03-31", "shareChange": 10_000, "netSubscriptionAmountYuan": 60_000,
        "amountCoverageCount": 4, "shareChangeCoverageCount": 4, "subscriptionCount": 1,
        "redemptionCount": 1, "unchangedCount": 2,
    }
    assert net["concentration"]["fiveTradeDayNetSubscriptionAmountYuan"]["positiveAmountYuan"] == 300_000
    assert net["concentration"]["twentyTradeDayNetSubscriptionAmountYuan"] is None


@pytest.mark.parametrize("fault", ["nav", "size", "missing"])
def test_incomplete_groups_preserve_independent_metrics(request_api, lake, share_history, fault):
    first, *rows = share_history.inputs[_TODAY]
    if fault != "missing":
        rows.append((*first[:3], None) if fault == "nav" else first)
    _write_shares(_share_path(lake.root, _TODAY),
                  rows, size=None if fault == "size" else 300)
    data = request_api.client.get(_PATH).json()
    net = data["netSubscription"]
    detail = data["quotes"][0]["shareDetail"]
    groups = {row["indexName"]: row for row in net["indexGroups"]}
    assert groups["沪深300"]["fiveTradeDayNetSubscriptionAmountYuan"] == (300_000 if fault == "size" else None)
    assert groups["科创50"]["fiveTradeDayNetSubscriptionAmountYuan"] == 0
    assert net["latest"]["totalShares"] == (None if fault == "missing" else 16_050_000)
    assert net["latest"]["fundSizeYuan"] == (48_000_000 if fault == "nav" else None)
    assert detail["shareChange"] == (None if fault == "missing" else 20_000)
    assert detail["fundSizeYuan"] == (3_000_000 if fault == "nav" else None)
    csi = groups["沪深300"]
    assert csi["trend"][-1]["shareChange"] == (None if fault == "missing" else 10_000)
    assert csi["trend"][-1]["amountCoverageCount"] == (4 if fault == "size" else 3)
    assert csi["fundSizeYuan"] == (12_000_000 if fault == "nav" else None)
    assert (net["concentration"]["netSubscriptionAmountYuan"] is None) == (fault != "size")


def test_index_concentration_uses_only_positive_group_totals(request_api, lake, share_history):
    # 沪深300 +6 万元 (+8 and -2), 上证50 +2, 上证180 -5. Net +3, positive denominator +8.
    rows = list(share_history.inputs[_TODAY])
    rows[4] = (*rows[4][:2], 101, 2)
    rows[5] = (*rows[5][:2], 95, 1)
    _write_shares(_share_path(lake.root, _TODAY), rows)
    day = request_api.client.get(_PATH).json()["netSubscription"]["concentration"]["netSubscriptionAmountYuan"]
    assert day == {
        "positiveCount": 2, "positiveAmountYuan": 80_000, "leadingIndexName": "沪深300",
        "leadingAmountYuan": 60_000, "leadingSharePct": 75, "otherAmountYuan": -30_000,
    }
    rows[4] = (*rows[4][:2], 100, 2)
    rows[0] = (*rows[0][:2], 108, 4)
    _write_shares(_share_path(lake.root, _TODAY), rows)
    day = request_api.client.get(_PATH).json()["netSubscription"]["concentration"]["netSubscriptionAmountYuan"]
    assert day == {
        "positiveCount": 0, "positiveAmountYuan": 0, "leadingIndexName": None,
        "leadingAmountYuan": None, "leadingSharePct": None, "otherAmountYuan": None,
    }
