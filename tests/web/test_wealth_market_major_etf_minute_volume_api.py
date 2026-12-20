"""Use the registered route, real DuckDB, and Parquet matching the DG Silver fields."""

import asyncio
from datetime import date, datetime, timedelta
from importlib import import_module
from time import monotonic
from zoneinfo import ZoneInfo

import duckdb
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware import RequestIdMiddleware
from src.biz.api.wealth.market import major_etf_minute_volume
from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader
from src.foundation.config.settings import Settings, get_settings

_PATH = "/api/v1/wealth/market/major-etf-monitor/minute-volume"
_TODAY = date(2026, 12, 4)
_OPEN_DAYS = [day for i in range(45) if (day := _TODAY - timedelta(days=i)).weekday() < 5][:26][::-1]
_CODES = (
    "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
    "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH", "588080.SH",
)
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_SNAPSHOT = "a" * 64


def _minute_path(root, day):
    return root / "silver" / "quote" / "etf_mins" / "freq=1min" / f"trade_date={day}" / "part-000.parquet"


def _copy(db, sql, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET)", [str(path)])


def _write_lake(root):
    with duckdb.connect(":memory:") as db:
        # TRADE_CALENDAR and ETF_MINUTES_SILVER in the DG asset column schemas.
        db.execute("CREATE TABLE calendar (exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE)")
        db.executemany("INSERT INTO calendar VALUES ('SSE', ?, true, ?)", [
            (day, _OPEN_DAYS[i-1] if i else None) for i, day in enumerate(_OPEN_DAYS)
        ])
        db.execute("INSERT INTO calendar VALUES ('SSE', '2026-12-05', false, '2026-12-04')")
        _copy(db, "SELECT * FROM calendar", root / "silver/calendar/trade_calendar/full/part-000.parquet")
        db.execute("CREATE TABLE codes (code VARCHAR, ordinal INTEGER)")
        db.executemany("INSERT INTO codes VALUES (?, ?)", [(code, i) for i, code in enumerate(_CODES)])
        db.execute("INSERT INTO codes VALUES ('511360.SH', 16)")
        for i, day in enumerate(_OPEN_DAYS):
            db.execute("""
                CREATE OR REPLACE TEMP TABLE minute_bars AS
                SELECT code AS ts_code, '1min'::VARCHAR AS freq,
                       ?::TIMESTAMP + (CASE WHEN s <= 120 THEN 570 + s ELSE 660 + s END)
                           * INTERVAL '1 minute' AS trade_time,
                       CASE
                           WHEN ordinal = 16 THEN 1000000
                           WHEN s = 98 AND ? THEN CASE WHEN ordinal < 2 THEN 75 ELSE 1 END
                           WHEN s = 98 AND ordinal >= 2 THEN 1
                           WHEN s = 98 AND ? BETWEEN 5 AND 13 THEN CASE ordinal WHEN 0 THEN 0 ELSE 90 END
                           WHEN s = 98 AND ? BETWEEN 14 AND 22 THEN CASE ordinal WHEN 0 THEN 90 ELSE 0 END
                           WHEN s = 98 THEN 10
                           WHEN s = 55 AND ordinal = 0 THEN CASE WHEN ? THEN 39000 ELSE 10000 END
                           WHEN s = 239 THEN 0
                           WHEN NOT ? THEN 100
                           WHEN s IN (0, 238, 240) THEN 500
                           WHEN s = 220 THEN 0
                           WHEN ordinal = 0 AND s = 1 THEN 350
                           WHEN s = 45 THEN 350
                           WHEN ordinal = 0 AND s IN (119, 120) THEN 600
                           WHEN ordinal = 0 AND s IN (229, 230) THEN 450
                           WHEN ordinal = 1 AND s = 231 THEN 550
                           ELSE 100
                       END::DOUBLE AS amount
                FROM codes CROSS JOIN range(241) AS minutes(s)
            """, [day, day == _TODAY, i, i, day == _TODAY, day == _TODAY])
            _copy(db, "SELECT * FROM minute_bars", _minute_path(root, day))

        db.execute("CREATE TABLE basic (ts_code VARCHAR, csname VARCHAR, extname VARCHAR, cname VARCHAR)")
        db.executemany("INSERT INTO basic VALUES (?, ?, ?, ?)", [
            (_CODES[0], " 短名称 ", "备用", "全称"),
            (_CODES[1], "", " 扩位简称 ", "全称"),
            (_CODES[2], "", "", " 基金全称 "),
            (_CODES[3], "重名记录甲", None, None), (_CODES[3], "重名记录乙", None, None),
        ])
        _copy(db, "SELECT * FROM basic", root / "silver/basic/etf_basic" / f"snapshot_id={_SNAPSHOT}" / "part-000.parquet")


def _replace(path, select):
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TEMP TABLE original AS SELECT * FROM read_parquet(?, hive_partitioning=false)", [str(path)])
        replacement = path.with_suffix(".replacement")
        _copy(db, select, replacement)
        replacement.replace(path)


@pytest.fixture
def lake(tmp_path):
    lake = tmp_path / "formal"
    _write_lake(lake)
    return lake


@pytest.fixture
def api(lake, monkeypatch, tmp_path):
    monkeypatch.setenv("GOLDENSHARE_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    wiring = import_module("src.app.api.v1.router")
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", lake)
    moment = [_TODAY, 20, 0]

    class FixtureClock:
        @staticmethod
        def now(tz):
            assert tz == _SHANGHAI
            return datetime.combine(moment[0], datetime.min.time(), tz).replace(hour=moment[1], minute=moment[2])

    monkeypatch.setattr(major_etf_minute_volume, "datetime", FixtureClock)
    name_requests = []

    async def post(_self, url, *, json, timeout):
        assert url == "http://127.0.0.1:3000/graphql" and "silver_etf_mins_1m" in json["query"]
        assert 0 < timeout <= 5 and "limit: 1" in json["query"]
        day = date.fromisoformat(json["variables"]["day"])
        name_requests.append(day)
        asset = {"__typename": "AssetNode", "assetMaterializations": [{
            "partition": day.isoformat(),
            "metadataEntries": [
                {"label": "dagster/uri", "path": str(_minute_path(lake, day))},
                {"label": "goldenshare/basic_raw_snapshot_hash", "text": _SNAPSHOT},
            ],
        }]}
        return httpx.Response(200, json={"data": {"assetNodeOrError": asset}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)

    def client(*, env="local", root=lake):
        target = APIRouter(prefix="/api/v1")
        wiring._include_local_etf_activity(target, Settings(
            _env_file=None, APP_ENV=env, GOLDENSHARE_LAKE_ROOT=str(root),
        ))
        app = FastAPI()
        app.add_middleware(RequestIdMiddleware)
        install_exception_handlers(app)
        app.include_router(target)
        app.dependency_overrides[get_db_session] = object
        return TestClient(app)

    yield client, moment, name_requests
    get_settings.cache_clear()


def _body(response):
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    return response.json()


def test_minute_details_and_amounts(api):
    client, _, names = api
    result = _body(client().get(_PATH))
    assert result["status"] == "ready" and result["targetTradeDate"] == "2026-12-04"
    assert [(d["tradeDate"], d["status"], d["readySlots"]) for d in result["days"]] == [
        (d.isoformat(), "ready", 241) for d in _OPEN_DAYS[-5:]
    ]
    assert [item["tsCode"] for item in result["instruments"]] == list(_CODES)
    assert [item["name"] for item in result["instruments"][:4]] == ["短名称", "扩位简称", "基金全称", None]
    assert names == [_TODAY]
    points = result["days"][-1]["points"]
    assert [(points[i]["time"], points[i]["slotIndex"]) for i in (0, 120, 121, 240)] == [
        ("09:30", 0), ("11:30", 120), ("13:01", 121), ("15:00", 240),
    ]
    assert points[98]["amountYuan"] == 164 and points[98]["multiple"] == pytest.approx(164 / 104)
    for i in (0, 238, 239, 240):
        assert points[i]["detailKind"] == "notEvaluated" and points[i]["details"] == []
    assert points[0]["amountYuan"] == 8000 and points[0]["multiple"] == 5
    assert points[239]["amountYuan"] == 0 and points[239]["multiple"] is None
    assert points[220]["amountYuan"] == 0 and points[220]["multiple"] == 0
    assert points[2]["detailKind"] == "none" and points[2]["details"] == []
    assert points[121]["detailKind"] == "none" and points[121]["details"] == []
    assert points[45]["detailKind"] == "contribution"
    assert points[45]["details"] == [
        {"tsCode": code, "amountYuan": 350, "rollingOnly": False} for code in _CODES
    ]
    # 3.9 times one ETF alone pushes the basket over 3, but only one index group qualifies.
    assert points[55]["multiple"] > 3 and points[55]["detailKind"] == "none"
    assert points[230]["details"] == [{"tsCode": _CODES[0], "amountYuan": 450, "rollingOnly": False}]
    assert points[231]["detailKind"] == "single"
    assert points[231]["details"] == [
        {"tsCode": _CODES[1], "amountYuan": 550, "rollingOnly": False},
        {"tsCode": _CODES[0], "amountYuan": 100, "rollingOnly": True},
    ]


def test_explicit_day_is_not_shifted_by_cutoff_and_uses_its_own_baselines(api, lake, monkeypatch):
    client, moment, names = api
    moment[1:] = [19, 59]
    view = client()
    assert _body(view.get(_PATH + "?tradeDate=2026-12-04"))["targetTradeDate"] == "2026-12-04"
    _minute_path(lake, _TODAY).write_text("must not read tomorrow")
    calls = []
    minute_files = EtfMinuteVolumeLakeReader.minute_files

    def observe(self, dates, **kwargs):
        calls.append(dates)
        return minute_files(self, dates, **kwargs)

    monkeypatch.setattr(EtfMinuteVolumeLakeReader, "minute_files", observe)
    # At 09:40 all sixteen trade 100 per fund. One fund rises 100 per day.
    # Its trailing 20-day median advances by 100 for each of the five windows.
    for i, day in enumerate(_OPEN_DAYS[:-1]):
        _replace(_minute_path(lake, day), f"""
            SELECT * REPLACE (CASE WHEN ts_code = '588080.SH' AND trade_time::TIME = '09:40'
                                 THEN {100 * (i + 1)} ELSE amount END AS amount) FROM original
        """)
    data = _body(view.get(_PATH + "?tradeDate=2026-12-03"))
    assert calls == [_OPEN_DAYS[:-1]] and names == [_TODAY, _OPEN_DAYS[-2]]
    assert data["targetTradeDate"] == "2026-12-03"
    assert [row["tsCode"] for row in data["instruments"]] == list(_CODES)
    assert [row["tradeDate"] for row in data["days"]] == [d.isoformat() for d in _OPEN_DAYS[-6:-1]]
    for j, row in enumerate(data["days"]):
        point = row["points"][10]
        assert point["amountYuan"] == 3600 + j * 100
        assert point["multiple"] == pytest.approx((3600 + j * 100) / (2550 + j * 100))


def test_both_added_etfs_can_trigger_independently_before_realtime_activation(api, lake):
    client, _, _ = api
    _replace(_minute_path(lake, _OPEN_DAYS[-2]), """
        SELECT * REPLACE (CASE WHEN ts_code = '510180.SH' AND trade_time::TIME = '10:00' THEN 500
                               WHEN ts_code = '588080.SH' AND trade_time::TIME = '10:10' THEN 700
                               WHEN ts_code = '588080.SH' AND trade_time::TIME = '10:20' THEN NULL
                               ELSE amount END AS amount) FROM original
    """)
    last = _body(client().get(_PATH + "?tradeDate=2026-12-03"))["days"][-1]
    assert last["status"] == "partial" and last["readySlots"] == 240
    for slot, code, amount in [(30, "510180.SH", 500), (40, "588080.SH", 700)]:
        point = last["points"][slot]
        assert point["detailKind"] == "single" and point["amountYuan"] == 1500 + amount
        assert point["details"] == [{"tsCode": code, "amountYuan": amount, "rollingOnly": False}]
    assert last["points"][50]["amountYuan"] is last["points"][50]["multiple"] is None


def test_new_groups_can_supply_both_basket_hits_without_single_hits(api, lake):
    # Two large constituents in 上证180 and 科创50, at 3.5x. All others stay flat.
    for day in _OPEN_DAYS[-21:]:
        _replace(_minute_path(lake, day), f"""
            SELECT * REPLACE (CASE WHEN trade_time::TIME = '10:00' THEN
                CASE WHEN ts_code IN ('510180.SH', '588080.SH') THEN {3500 if day == _TODAY else 1000}
                ELSE 10 END ELSE amount END AS amount) FROM original
        """)
    client, _, _ = api
    point = _body(client().get(_PATH))["days"][-1]["points"][30]
    assert point["amountYuan"] == 7140 and point["multiple"] == pytest.approx(7140 / 2140)
    assert point["detailKind"] == "contribution"
    assert point["details"] == [
        {"tsCode": code, "amountYuan": 3500, "rollingOnly": False} for code in ("510180.SH", "588080.SH")
    ]


def test_explicit_window_crosses_year_end_without_filling_a_calendar_gap(api, lake):
    client, _, names = api
    calendar = lake / "silver/calendar/trade_calendar/full/part-000.parquet"
    # Synthetic closure spans 1–4 January. Only the last five open dates should be displayed.
    _replace(calendar, """
        SELECT 'SSE' AS exchange, d::DATE AS trade_date, opened AS is_open, prior::DATE AS pretrade_date
        FROM (VALUES
            ('2025-12-26', true, '2025-12-25'), ('2025-12-29', true, '2025-12-26'),
            ('2025-12-30', true, '2025-12-29'), ('2025-12-31', true, '2025-12-30'),
            ('2026-01-01', false, '2025-12-31'), ('2026-01-02', false, '2025-12-31'),
            ('2026-01-03', false, '2025-12-31'), ('2026-01-04', false, '2025-12-31'),
            ('2026-01-05', true, '2025-12-31'), ('2026-01-06', true, '2026-01-05')
        ) t(d, opened, prior)
    """)
    view = client()
    path = _PATH + "?tradeDate=2026-01-06"
    data = _body(view.get(path))
    assert [d["tradeDate"] for d in data["days"]] == [
        "2025-12-29", "2025-12-30", "2025-12-31", "2026-01-05", "2026-01-06",
    ]
    assert view.get(_PATH + "?tradeDate=2026-01-01").status_code == 422
    _replace(calendar, "SELECT * FROM original WHERE trade_date <> DATE '2025-12-31'")
    assert view.get(path).status_code == 503 and not names


def test_explicit_invalid_closed_future_and_missing_dates(api, lake):
    client, moment, names = api
    moment[0] = date(2026, 12, 5)
    view = client()
    for value in ("", "20261204", "2026-12-04T00:00", "2026-02-30", "2026-12-05", "2026-12-07"):
        error = view.get(_PATH, params={"tradeDate": value})
        assert error.status_code == 422 and error.headers["Cache-Control"] == "no-store"
        assert error.json()["code"] == "validation_error"
    assert view.get(_PATH + "?tradeDate=2025-01-01").status_code == 503  # Calendar is absent, not closed.
    for day in _OPEN_DAYS[-6:-1]:
        _minute_path(lake, day).unlink()
    data = _body(view.get(_PATH + "?tradeDate=2026-12-03"))
    assert data["status"] == "empty" and data["targetTradeDate"] == "2026-12-03"
    assert [day["status"] for day in data["days"]] == ["missing"] * 5
    assert names == []


def test_cutoff_calendar_and_waiting_for_latest_partition(api, lake):
    client, moment, names = api
    view = client()
    moment[1:] = [19, 59]
    before = _body(view.get(_PATH))
    assert before["targetTradeDate"] == "2026-12-03"
    # The just-closed date must not be read before 20:00, even if a file is present.
    _minute_path(lake, _TODAY).write_text("unreadable future partition")
    assert _body(view.get(_PATH))["targetTradeDate"] == "2026-12-03"
    moment[1:] = [20, 0]
    assert view.get(_PATH).status_code == 503
    _minute_path(lake, _TODAY).unlink()
    today = _body(view.get(_PATH))
    assert today["targetTradeDate"] == "2026-12-04"
    assert today["days"][-1] == {"tradeDate": "2026-12-04", "status": "missing", "readySlots": 0, "points": []}
    assert [day["status"] for day in today["days"][:-1]] == ["ready"] * 4
    moment[:] = [date(2026, 12, 5), 10, 0]
    assert _body(view.get(_PATH)) == today
    assert names == [date(2026, 12, 3)] * 4


def test_duplicate_and_nonfinite_amount_leave_gaps_and_keep_single(api, lake):
    client, _, names = api
    _replace(_minute_path(lake, _TODAY), """
        SELECT * REPLACE (CASE WHEN ts_code = '588000.SH' AND trade_time::TIME = '14:52'
                               THEN 'NaN'::DOUBLE ELSE amount END AS amount) FROM original
        UNION ALL SELECT * FROM original WHERE ts_code = '588000.SH' AND trade_time::TIME = '14:51'
    """)
    last = _body(client().get(_PATH))["days"][-1]
    assert last["status"] == "partial" and last["readySlots"] == 239
    assert last["points"][231]["amountYuan"] is None
    assert last["points"][231]["details"] == [
        {"tsCode": _CODES[1], "amountYuan": 550, "rollingOnly": False},
        {"tsCode": _CODES[0], "amountYuan": 100, "rollingOnly": True},
    ]
    assert last["points"][232]["amountYuan"] is None
    assert last["points"][233]["amountYuan"] == 1600
    assert names[-1] == _TODAY


def test_single_details_remain_even_if_basket_missing_all_day(api, lake):
    client, _, names = api
    _replace(_minute_path(lake, _TODAY), "SELECT * FROM original WHERE ts_code != '588000.SH'")
    response = _body(client().get(_PATH))
    last = response["days"][-1]
    assert (last["status"], last["readySlots"], len(last["points"])) == ("missing", 0, 241)
    assert last["points"][230]["details"] == [{"tsCode": _CODES[0], "amountYuan": 450, "rollingOnly": False}]
    assert last["points"][5]["detailKind"] == "notEvaluated"
    assert all(point["amountYuan"] is None for point in last["points"])
    assert names == [_TODAY]


def test_missing_history_is_not_replaced_by_an_earlier_partition(api, lake):
    client, _, _ = api
    _minute_path(lake, _OPEN_DAYS[5]).unlink()
    last = _body(client().get(_PATH))["days"][-1]
    assert last["readySlots"] == 241
    assert last["points"][45]["amountYuan"] == 5600
    assert last["points"][45]["multiple"] is None
    assert last["points"][45]["detailKind"] == "notEvaluated"


@pytest.mark.parametrize("projection", [
    "SELECT * REPLACE (amount::VARCHAR AS amount) FROM original",
    "SELECT * REPLACE ('5min' AS freq) FROM original",
    "SELECT * REPLACE (trade_time + INTERVAL '1 day' AS trade_time) FROM original",
    "SELECT * REPLACE (trade_time + INTERVAL '1 second' AS trade_time) FROM original",
    """SELECT * REPLACE (date_trunc('day', trade_time) + INTERVAL '13 hours' AS trade_time)
       FROM original WHERE ts_code = '510300.SH' LIMIT 1""",
])
def test_corrupt_partition_is_a_generic_uncached_503(api, lake, projection):
    client, _, names = api
    # Use a history file so schema checking must also examine files after the first.
    _replace(_minute_path(lake, _OPEN_DAYS[10]), projection)
    failure = client().get(_PATH)
    assert failure.status_code == 503 and failure.headers["Cache-Control"] == "no-store"
    assert failure.json()["code"] == "MAJOR_ETF_MINUTE_VOLUME_SOURCE_UNAVAILABLE"
    assert failure.json()["request_id"] and str(lake) not in failure.text
    assert names == []


def test_names_can_degrade_and_recover_on_next_request(api, lake):
    client, _, _ = api
    basic = lake / "silver/basic/etf_basic" / f"snapshot_id={_SNAPSHOT}" / "part-000.parquet"
    content = basic.read_bytes()
    basic.unlink()
    view = client()
    degraded = _body(view.get(_PATH))
    assert degraded["days"][-1]["points"][231]["details"][1]["rollingOnly"]
    assert all(item["name"] is None for item in degraded["instruments"])
    basic.write_bytes(content)
    assert _body(view.get(_PATH))["instruments"][0]["name"] == "短名称"


def test_empty_and_short_calendar(api, lake):
    client, _, names = api
    path = lake / "silver/calendar/trade_calendar/full/part-000.parquet"
    _replace(path, "SELECT * FROM original ORDER BY trade_date DESC LIMIT 2")
    view = client()
    short = _body(view.get(_PATH))
    assert short["targetTradeDate"] == "2026-12-04" and len(short["days"]) == 1
    assert short["days"][0]["points"][0]["multiple"] is None
    _minute_path(lake, _TODAY).unlink()
    pending = _body(view.get(_PATH))
    assert pending["status"] == "empty" and pending["days"][0]["points"] == []
    _replace(path, "SELECT * FROM original WHERE NOT is_open")
    empty = _body(view.get(_PATH))
    assert empty["status"] == "empty" and empty["targetTradeDate"] is None and empty["days"] == []
    assert names == [_TODAY]


def test_scope_auth_and_timeout(api, lake, monkeypatch):
    client, _, _ = api
    assert client(env="prod").get(_PATH).status_code == 404
    assert client(root=lake.parent).get(_PATH).status_code == 503

    def must_not_query(*_args, **_kwargs):
        pytest.fail("Authentication must run before DG access")

    monkeypatch.setattr(EtfMinuteVolumeLakeReader, "minute_files", must_not_query)
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    failure = client().get(_PATH)
    assert failure.status_code == 401 and failure.json()["code"] == "auth_required"
    assert failure.headers["Cache-Control"] == "no-store"

    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    query = import_module("src.biz.queries.wealth.market.major_etf_monitor.major_etf_minute_volume_query")
    monkeypatch.setattr(query, "_TIMEOUT_SECONDS", 0)
    failure = client().get(_PATH)
    assert failure.status_code == 503
    assert failure.json()["code"] == "MAJOR_ETF_MINUTE_VOLUME_SOURCE_UNAVAILABLE"


def test_name_metadata_shares_the_overall_deadline(lake, monkeypatch):
    async def slow_post(*_args, **_kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(httpx.AsyncClient, "post", slow_post)
    with pytest.raises(TimeoutError):
        EtfMinuteVolumeLakeReader(lake).names(
            day=_TODAY, minute_file=_minute_path(lake, _TODAY),
            codes=_CODES, deadline=monotonic() + 0.1,
        )
