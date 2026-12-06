from dataclasses import dataclass
from datetime import date, datetime, timedelta
from importlib import import_module
from pathlib import Path

import duckdb
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware import RequestIdMiddleware
from src.foundation.config.settings import Settings, get_settings

PATH = "/api/v1/wealth/market/weekly-review/major-index-trend"
A, B = "000001.SH", "399001.SZ"
CODES = (A, B, "399006.SZ", "000688.SH", "000300.SH", "000905.SH", "000852.SH", "899050.BJ", "000510.SH", "000016.SH")
PREVIOUS = date(2026, 11, 23)
CURRENT = date(2026, 11, 30)
TUESDAY = date(2026, 12, 1)
WEDNESDAY = date(2026, 12, 2)
MONDAY_195959 = "2026-11-30T19:59:59+08:00"
MONDAY_2000 = "2026-11-30T20:00:00+08:00"
SOURCE_ERROR = "WEALTH_WEEKLY_REVIEW_SOURCE_UNAVAILABLE"


@dataclass
class Lake:
    root: Path

    @property
    def calendar_path(self):
        return self.root / "silver/calendar/trade_calendar/full/part-000.parquet"

    def daily_path(self, day):
        return self.root / f"silver/index_daily/trade_date={day}/part-000.parquet"

    # Physical column types checked against the published DG 2026-12-04 daily,
    # weekly, calendar and index-basic Parquet files in weekly review LLD §2.
    def write(self, path, columns, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect() as connection:
            connection.execute(f"CREATE TABLE fixture ({columns})")
            if rows:
                placeholders = ",".join("?" for _ in rows[0])
                connection.executemany(f"INSERT INTO fixture VALUES ({placeholders})", rows)
            connection.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(path)])

    def calendar(self, *, missing=(), closed=(), start=PREVIOUS):
        days = [start + timedelta(days=i) for i in range((date(2026, 12, 6) - start).days + 1)]
        rows = []
        previous = None
        for day in days:
            if day not in missing:
                opened = day.weekday() < 5 and day not in closed
                rows.append(("SSE", day, opened, previous))
                if opened:
                    previous = day
        self.write(self.calendar_path, "exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE", rows)

    def daily(self, day, rows, *, close_type="DOUBLE", pre_closes=None):
        pre_closes = pre_closes or {}
        self.write(
            self.daily_path(day),
            "ts_code VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE, low DOUBLE, "
            + f"close {close_type}, pre_close DOUBLE",
            [(*row, pre_closes.get(row[0], 100)) for row in rows],
        )

    def weekly(self, rows, *, pct_type="DECIMAL(12,4)"):
        self.write(
            self.root / "silver/index_weekly/full/part-000.parquet",
            "ts_code VARCHAR, period_start_date DATE, trade_date DATE, close DECIMAL(18,4), "
            "change_amount DECIMAL(18,4), " + f"pct_chg {pct_type}",
            rows,
        )


def _day(code, day):
    return code, day, 100, 115, 95, 110


@pytest.fixture
def lake(tmp_path):
    data = Lake(tmp_path / "formal")
    data.calendar()
    data.write(
        data.root / "silver/index_basic/full/part-000.parquet",
        "ts_code VARCHAR, name VARCHAR", [(A, "上证指数"), (B, "深证成指")],
    )
    for offset in range(5):
        day = PREVIOUS + timedelta(days=offset)
        data.daily(day, [_day(code, day) for code in CODES])
    data.weekly([(code, PREVIOUS, PREVIOUS + timedelta(days=4), 110, 10, 10) for code in CODES])
    return data


def _client(monkeypatch, lake, clock, *, environment="local", root=None):
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    wiring = import_module("src.app.api.v1.router")
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", lake.root)
    settings = {"goldenshare_lake_root": str(lake.root if root is None else root)}
    if environment is not None:
        settings["app_env"] = environment
    router = APIRouter(prefix="/api/v1")
    wiring._include_local_weekly_review(router, Settings.model_construct(**settings), clock=clock)
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db_session] = object
    return TestClient(app)


@pytest.fixture
def api(lake, monkeypatch):
    current = [datetime.fromisoformat(MONDAY_2000)]
    client = _client(monkeypatch, lake, lambda: current[0])

    def get(when=None):
        if when is not None:
            current[0] = datetime.fromisoformat(when)
        # These query parameters cannot affect the server-side week and universe.
        return client.get(PATH, params={"tradeDate": "2020-01-01", "tsCode": "000002.SH"})

    yield get
    get_settings.cache_clear()


def _read(response):
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def _row(payload, code=A):
    return next(row for row in payload["rows"] if row["tsCode"] == code)


def _week(payload, start, end):
    assert (payload["weekStartDate"], payload["weekEndDate"]) == (start, end)
    assert [row["tsCode"] for row in payload["rows"]] == list(CODES)
    assert all(start <= bar["tradeDate"] <= end for row in payload["rows"] for bar in row["dailyBars"])


def _error(response):
    assert response.status_code == 503, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["code"] == SOURCE_ERROR
    assert response.json()["request_id"]


def test_d1_weekend_displays_complete_five_bar_week(lake, api):
    for offset in range(5):
        day = CURRENT + timedelta(days=offset)
        lake.daily(day, [_day(code, day) for code in CODES])
    lake.weekly([(code, CURRENT, date(2026, 12, 4), 110, 10, 10) for code in CODES])
    for instant in ("2026-12-05T10:00:00+08:00", "2026-12-06T20:00:00+08:00"):
        payload = _read(api(instant))
        _week(payload, "2026-11-30", "2026-12-06")
        assert payload["tradingDates"] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
        assert all(len(row["dailyBars"]) == 5 and row["weekQuoteStatus"] == "READY" for row in payload["rows"])


def test_d2_cutover_inclusive_at_2000_only_requires_one_index(lake, api):
    lake.daily(CURRENT, [_day(A, CURRENT)])
    lake.daily(TUESDAY, [_day(B, TUESDAY)])  # A future file is not a visible bar.
    before = _read(api(MONDAY_195959))
    _week(before, "2026-11-23", "2026-11-29")
    assert len(_row(before)["dailyBars"]) == 5
    after = _read(api(MONDAY_2000))
    _week(after, "2026-11-30", "2026-12-06")
    assert _read(api("2026-11-30T12:00:00+00:00")) == after
    assert _row(after)["weekQuoteStatus"] == "PENDING"
    assert [bar["tradeDate"] for bar in _row(after)["dailyBars"]] == ["2026-11-30"]
    assert all(row["weekQuoteStatus"] == "NO_DAILY" for row in after["rows"][1:])


def test_d3_late_or_invalid_first_day_preserves_prior_week(lake, api):
    before = _read(api(MONDAY_195959))
    assert _read(api(MONDAY_2000)) == before
    lake.daily(CURRENT, [_day("000002.SH", CURRENT), (B, CURRENT, 100, 115, None, 110)])
    lake.daily(TUESDAY, [_day(B, TUESDAY)], pre_closes={B: 80})
    lake.weekly([(A, CURRENT, CURRENT, 110, 10, 10)] + [
        (code, PREVIOUS, PREVIOUS + timedelta(days=4), 110, 10, 10) for code in CODES
    ])
    assert _read(api("2026-12-01T21:00:00+08:00")) == before
    lake.daily(CURRENT, [_day(A, CURRENT)])
    result = _read(api())
    _week(result, "2026-11-30", "2026-12-06")
    assert _row(result, A)["tradeDate"] == "2026-11-30"
    assert _row(result, B)["tradeDate"] == "2026-12-01"
    assert _row(result, B)["weekAmplitudePct"] is None


def test_d4_holiday_moves_first_cutover_to_tuesday(lake, api):
    lake.calendar(closed={CURRENT})
    lake.daily(CURRENT, [_day(A, CURRENT)])  # A closed day must not affect selection or positions.
    lake.daily(TUESDAY, [_day(B, TUESDAY)], pre_closes={B: 80})
    lake.weekly([(B, TUESDAY, TUESDAY, 111, 10, 10)])
    for instant in (MONDAY_2000, "2026-12-01T19:59:59+08:00"):
        _week(_read(api(instant)), "2026-11-23", "2026-11-29")
    result = _read(api("2026-12-01T20:00:00+08:00"))
    _week(result, "2026-11-30", "2026-12-06")
    assert result["tradingDates"] == ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert _row(result, B)["point"] == 111
    assert _row(result, B)["weekQuoteStatus"] == "READY"
    assert _row(result, B)["weekAmplitudePct"] == 25
    assert not _row(result)["dailyBars"]


def test_d5_closed_weeks_and_subsequent_open_days(lake, api):
    lake.calendar(start=date(2026, 11, 16), closed={CURRENT + timedelta(days=i) for i in range(-7, 7)})
    lake.daily(date(2026, 11, 20), [_day(A, date(2026, 11, 20))])
    _week(_read(api("2026-12-06T20:00:00+08:00")), "2026-11-16", "2026-11-22")
    lake.calendar()
    lake.daily(CURRENT, [_day(A, CURRENT)])
    lake.daily(TUESDAY, [(A, TUESDAY, 110, 120, 90, 100)])
    result = _read(api("2026-12-01T19:30:00+08:00"))
    _week(result, "2026-11-30", "2026-12-06")
    assert [bar["tradeDate"] for bar in _row(result)["dailyBars"]] == ["2026-11-30", "2026-12-01"]


def test_w1_late_weekly_updates_summary_then_preserves_daily_ohlc_and_extrema(lake, api):
    lake.daily(CURRENT, [_day(A, CURRENT)])
    pending = _row(_read(api()))
    assert pending == {
        "tsCode": A, "name": "上证指数", "tradeDate": "2026-11-30", "point": 110,
        "weekChange": None, "weekChangePct": None, "weekQuoteStatus": "PENDING", "weekDirection": "UNKNOWN",
        "weekHigh": 115, "weekLow": 95, "weekAmplitudePct": 20,
        "dailyBars": [{"tradeDate": "2026-11-30", "open": 100, "high": 115, "low": 95, "close": 110, "direction": "UP"}],
    }
    lake.weekly([(A, CURRENT, CURRENT, "110.25", "12.2022", "0.3400")])
    ready = _row(_read(api()))
    assert ready == {**pending, "point": 110.25, "weekChange": 12.2022, "weekChangePct": 0.34,
                     "weekQuoteStatus": "READY", "weekDirection": "UP"}


@pytest.mark.parametrize("start,cutoff,pct", [
    (PREVIOUS, date(2026, 11, 27), 1), (CURRENT, CURRENT, 1),
    (CURRENT, WEDNESDAY, 1), (CURRENT, TUESDAY, None),
])
def test_w2_mismatched_weekly_stays_pending_for_only_that_index(lake, api, start, cutoff, pct):
    lake.daily(CURRENT, [_day(A, CURRENT), _day(B, CURRENT)])
    lake.daily(TUESDAY, [(A, TUESDAY, 110, 120, 90, 100)])
    lake.weekly([(A, start, cutoff, 121, 21, pct), (B, CURRENT, CURRENT, 111, 11, 11)])
    payload = _read(api("2026-12-01T21:00:00+08:00"))
    assert _row(payload)["point"] == 100
    assert _row(payload)["weekChange"] is _row(payload)["weekChangePct"] is None
    assert _row(payload)["weekQuoteStatus"] == "PENDING"
    assert _row(payload, B)["weekQuoteStatus"] == "READY"
    lake.weekly([(A, CURRENT, TUESDAY, 101, 1, 1), (B, CURRENT, CURRENT, 111, 11, 11)])
    updated = _read(api())
    assert _row(updated)["point"] == 101
    assert _row(updated)["weekQuoteStatus"] == "READY"
    assert _row(updated, B) == _row(payload, B)


@pytest.mark.parametrize("change,direction", [(0, "FLAT"), (2, "UP")])
def test_w3_zero_and_independent_directions_and_w4_no_daily(lake, api, change, direction):
    lake.daily(CURRENT, [(A, CURRENT, 111, 120, 90, 100)])
    lake.weekly([(A, CURRENT, CURRENT, 100, change, change), (B, CURRENT, CURRENT, 110, 10, 10)])
    payload = _read(api())
    assert _row(payload)["weekChange"] == _row(payload)["weekChangePct"] == change
    assert _row(payload)["weekDirection"] == direction
    assert _row(payload)["dailyBars"][0]["direction"] == "DOWN"
    assert _row(payload, B) == {
        "tsCode": B, "name": "深证成指", "tradeDate": None, "point": None, "weekChange": None,
        "weekChangePct": None, "weekQuoteStatus": "NO_DAILY", "weekDirection": "UNKNOWN",
        "weekHigh": None, "weekLow": None, "weekAmplitudePct": None, "dailyBars": [],
    }
    assert payload["rows"][2]["name"] == CODES[2]


def test_w5_amplitude_uses_only_the_opening_day_reference_and_actual_daily_range(lake, api):
    lake.daily(CURRENT, [_day(A, CURRENT)], pre_closes={A: 80})
    lake.daily(TUESDAY, [(A, TUESDAY, 112, 120, 90, 100), _day(B, TUESDAY)], pre_closes={A: 110, B: 160})

    pending = _read(api("2026-12-01T20:00:00+08:00"))
    assert _row(pending)["weekAmplitudePct"] == 37.5
    assert _row(pending)["weekQuoteStatus"] == "PENDING"
    assert _row(pending, B)["weekAmplitudePct"] is None
    assert _row(pending, B)["weekHigh"] == 115
    lake.weekly([(A, CURRENT, TUESDAY, 101, 1, 1), (B, CURRENT, TUESDAY, 111, 11, 11)])
    ready = _read(api())
    assert _row(ready)["weekAmplitudePct"] == 37.5
    assert _row(ready)["weekQuoteStatus"] == "READY"
    assert _row(ready, B)["weekAmplitudePct"] is None
    assert _row(ready, B)["weekQuoteStatus"] == "READY"


def test_w5_invalid_reference_only_blanks_amplitude_and_flat_stays_zero(lake, api):
    missing, zero, negative, nonfinite, flat = CODES[:5]
    lake.daily(
        CURRENT, [_day(code, CURRENT) for code in (missing, zero, negative, nonfinite)]
        + [(flat, CURRENT, 100, 100, 100, 100)],
        pre_closes={missing: None, zero: 0, negative: -10, nonfinite: float("nan"), flat: 80},
    )
    payload = _read(api())
    for code in (missing, zero, negative, nonfinite):
        row = _row(payload, code)
        assert row["weekAmplitudePct"] is None
        assert row["weekQuoteStatus"] == "PENDING"
        assert len(row["dailyBars"]) == 1
    assert _row(payload, flat)["weekAmplitudePct"] == 0


def test_k1_and_k4_api_preserves_raw_prices_and_open_day_slots(lake, api):
    lake.daily(CURRENT, [(A, CURRENT, 100.002, 100.004, 100.001, 100.003)])
    lake.daily(WEDNESDAY, [(B, WEDNESDAY, 110.20, 120, 90, 110)])
    payload = _read(api("2026-12-02T13:00:00+08:00"))
    assert payload["tradingDates"] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert (_row(payload)["weekHigh"], _row(payload)["weekLow"]) == (100.004, 100.001)
    assert _row(payload)["dailyBars"] == [{
        "tradeDate": "2026-11-30", "open": 100.002, "high": 100.004, "low": 100.001,
        "close": 100.003, "direction": "UP",
    }]
    assert _row(payload, B)["dailyBars"] == [{
        "tradeDate": "2026-12-02", "open": 110.20, "high": 120, "low": 90,
        "close": 110, "direction": "DOWN",
    }]


def test_e1_readable_empty_source_is_distinct_from_calendar_gap(lake, api):
    lake.calendar(start=CURRENT)
    payload = _read(api())
    assert payload["weekStartDate"] is payload["weekEndDate"] is None
    assert payload["tradingDates"] == []
    assert len(payload["rows"]) == 10
    assert all(row["weekQuoteStatus"] == "NO_DAILY" for row in payload["rows"])
    lake.calendar(missing={TUESDAY})
    _error(api())


@pytest.mark.parametrize("invalid", ["corrupt", "wrong_date", "duplicate", "mixed_type", "weekly_type", "config"])
def test_e1_source_contract_errors(lake, api, monkeypatch, invalid, tmp_path):
    lake.daily(CURRENT, [_day(A, CURRENT)])
    if invalid == "corrupt":
        lake.daily_path(TUESDAY).parent.mkdir(parents=True)
        lake.daily_path(TUESDAY).write_text("not a parquet file")
    elif invalid == "wrong_date":
        lake.daily(TUESDAY, [_day(A, CURRENT)])
    elif invalid == "duplicate":
        lake.daily(TUESDAY, [_day(A, TUESDAY), _day(A, TUESDAY)])
    elif invalid == "mixed_type":
        lake.daily(TUESDAY, [_day(A, TUESDAY)])
        lake.daily(WEDNESDAY, [_day(A, WEDNESDAY)], close_type="VARCHAR")
    elif invalid == "weekly_type":
        lake.weekly([(A, CURRENT, CURRENT, 110, 10, 10)], pct_type="DOUBLE")
    else:
        module = import_module("src.biz.services.wealth.config.strategy_config_service")
        (tmp_path / "major_indices.cn_a.v1.json").write_text("{}")
        monkeypatch.setattr(module, "get_default_definitions_dir", lambda: tmp_path)
    _error(api("2026-12-02T21:00:00+08:00"))


@pytest.mark.parametrize("environment", [None, "prod", "production", "test"])
def test_e4_nonlocal_route_and_page_return_404(lake, monkeypatch, environment):
    client = _client(monkeypatch, lake, lambda: datetime.fromisoformat(MONDAY_2000), environment=environment)
    assert client.get(PATH).status_code == 404
    web = import_module("src.app.web.app")
    settings = {} if environment is None else {"app_env": environment}
    monkeypatch.setattr(web, "settings", Settings.model_construct(**settings))
    assert TestClient(web.app).get("/wealth/exploration/weekly-review").status_code == 404
    get_settings.cache_clear()


def test_e4_local_missing_root_and_missing_credentials(lake, monkeypatch, tmp_path):
    client = _client(monkeypatch, lake, lambda: datetime.fromisoformat(MONDAY_2000), root=tmp_path, environment="dev")
    _error(client.get(PATH))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    response = client.get(PATH)
    assert response.status_code == 401
    assert response.json()["code"] == "auth_required"
    get_settings.cache_clear()
