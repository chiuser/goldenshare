from __future__ import annotations

import importlib
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import src.biz.queries.wealth.market.context.market_page_context_query as market_context
from src.app.dependencies.db import get_db_session
from src.app.exceptions import install_exception_handlers
from src.biz.api.wealth.market import context, major_indices_intraday
from src.biz.services.wealth.config import strategy_config_service
from src.foundation.config.local_minute_capability import LocalMinuteCapability
from src.foundation.config.settings import Settings, get_settings
from src.foundation.models.core.trade_calendar import TradeCalendar


PATH = "/api/v1/wealth/market/major-indices/intraday"
PREVIOUS = date(2026, 12, 4)
TODAY = date(2026, 12, 7)
# The current homepage order, with North Exchange 50 outside the Gold contract.
CODES = (
    "000001.SH", "399001.SZ", "399006.SZ", "000688.SH", "000300.SH",
    "000905.SH", "000852.SH", "000510.SH", "000016.SH",
)
OTHER_GOLD_CODE = "000680.SH"


def write_gold(root: Path, day: date, base: int, *, fault: str = "") -> Path:
    # Physical columns and types come from the DG canonical Gold minute bars producer.
    # Fixture timestamps are generated independently of the application reader.
    target = root / f"gold/quote/major_index_mins/freq=5/trade_date={day}/part-000.parquet"
    target.parent.mkdir(parents=True)
    codes = [*CODES, OTHER_GOLD_CODE]
    if fault == "missing_code":
        codes.remove("000016.SH")
    price_type = "FLOAT" if fault == "wrong_type" else "DOUBLE"
    with duckdb.connect(":memory:") as conn:
        conn.execute(f"""
            COPY (
                WITH fixture AS (
                    SELECT code, slot, $base + ordinal * 100 + slot AS price,
                        ($day::DATE + CASE WHEN slot <= 24 THEN INTERVAL '09:30:00' ELSE INTERVAL '11:00:00' END
                         + slot * INTERVAL '5 minutes')::TIMESTAMP AS stamp
                    FROM unnest($codes::VARCHAR[]) WITH ORDINALITY AS codes(code, ordinal)
                    CROSS JOIN range(1, 49) AS slots(slot)
                    WHERE $fault <> 'missing_slot' OR code <> '000001.SH' OR slot <> 1
                ), input_rows AS (
                    SELECT * FROM fixture
                    UNION ALL SELECT * FROM fixture WHERE $fault = 'duplicate' AND code = '000001.SH' AND slot = 1
                )
                SELECT code AS ts_code,
                    CASE WHEN $fault = 'wrong_freq' AND slot = 1 THEN 1 ELSE 5 END::INTEGER AS freq,
                    CASE WHEN $fault = 'wrong_date' AND slot = 1 THEN $day::DATE - 1 ELSE $day::DATE END AS trade_date,
                    CASE WHEN $fault = 'wrong_time' AND slot = 1 THEN $day::DATE + INTERVAL '12 hours'
                         ELSE stamp END AS trade_time,
                    price::DOUBLE AS open, (price + 1)::DOUBLE AS high, (price - 1)::DOUBLE AS low,
                    CASE WHEN $fault = 'zero_close' AND slot = 1 THEN 0 ELSE price END::{price_type} AS close,
                    100::DOUBLE AS vol, (price * 100)::DOUBLE AS amount,
                    CASE WHEN code LIKE '%.SH' THEN 'SSE' ELSE 'SZSE' END AS exchange,
                    price::DOUBLE AS vwap
                FROM input_rows ORDER BY ts_code DESC, trade_time DESC
            ) TO $target (FORMAT PARQUET)
        """, {"day": day, "base": base, "codes": codes, "fault": fault, "target": str(target)})
    return target


def write_reference_calendar(root: Path) -> None:
    # DG Silver trade_calendar uses VARCHAR exchange, DATE keys, and BOOLEAN is_open.
    target = root / "silver/calendar/trade_calendar/full/part-000.parquet"
    target.parent.mkdir(parents=True)
    with duckdb.connect(":memory:") as conn:
        conn.execute("""
            COPY (
                SELECT * FROM (VALUES
                    ('SSE', DATE '2026-12-04', true, DATE '2026-12-03'),
                    ('SSE', DATE '2026-12-06', false, DATE '2026-12-04'),
                    ('SSE', DATE '2026-12-07', true, DATE '2026-12-04')
                ) t(exchange, trade_date, is_open, pretrade_date)
            ) TO ? (FORMAT PARQUET)
        """, [str(target)])


def write_daily_closes(root: Path, day: date, closes: dict[str, float | None]) -> Path:
    # DG Silver index_daily uses physical DATE trade_date and DOUBLE close.
    target = root / f"silver/index_daily/trade_date={day}/part-000.parquet"
    target.parent.mkdir(parents=True)
    with duckdb.connect(":memory:") as conn:
        conn.execute("""
            COPY (
                SELECT unnest($codes::VARCHAR[]) AS ts_code, $day::DATE AS trade_date,
                    unnest($closes::DOUBLE[]) AS close
            ) TO $target (FORMAT PARQUET)
        """, {"codes": list(closes), "day": day, "closes": list(closes.values()), "target": str(target)})
    return target


@pytest.fixture
def intraday_client(tmp_path, db_session, monkeypatch):
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    app = FastAPI()
    install_exception_handlers(app)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.include_router(major_indices_intraday.build_router(lake_root=tmp_path), prefix="/api/v1")
    app.include_router(context.router, prefix="/api/v1")
    with TestClient(app) as client:
        yield client


def test_cutoff_and_weekend_use_effective_homepage_date(intraday_client, tmp_path, db_session, monkeypatch):
    write_gold(tmp_path, PREVIOUS, 2000)
    write_gold(tmp_path, TODAY, 3000)
    write_reference_calendar(tmp_path)
    write_daily_closes(tmp_path, date(2026, 12, 3), {code: 700 + i for i, code in enumerate(CODES, 1)})
    write_daily_closes(tmp_path, PREVIOUS, {code: 800 + i for i, code in enumerate(CODES, 1)})
    # The Monday chart already has its reference even before Monday's daily file exists.
    write_daily_closes(tmp_path, date(2026, 12, 6), {code: 900 for code in CODES})
    TradeCalendar.__table__.create(db_session.get_bind(), checkfirst=True)
    db_session.add_all([
        TradeCalendar(exchange="SSE", trade_date=PREVIOUS, is_open=True, pretrade_date=date(2026, 12, 3)),
        TradeCalendar(exchange="SSE", trade_date=date(2026, 12, 6), is_open=False, pretrade_date=PREVIOUS),
        TradeCalendar(exchange="SSE", trade_date=TODAY, is_open=True, pretrade_date=PREVIOUS),
    ])
    db_session.commit()

    shanghai = ZoneInfo("Asia/Shanghai")
    for now, expected_day, base, reference_base in (
        (datetime(2026, 12, 7, 19, 59, tzinfo=shanghai), PREVIOUS, 2000, 700),
        (datetime(2026, 12, 7, 20, 0, tzinfo=shanghai), TODAY, 3000, 800),
        (datetime(2026, 12, 6, 20, 0, tzinfo=shanghai), PREVIOUS, 2000, 700),
    ):
        monkeypatch.setattr(market_context, "_now_cn", lambda: now)
        day_response = intraday_client.get("/api/v1/wealth/market/context")
        assert day_response.status_code == 200, day_response.text
        day = day_response.json()["pageContext"]["tradeDate"]
        assert day == expected_day.isoformat()
        response = intraday_client.get(PATH, params={"tradeDate": day})
        assert response.status_code == 200, response.text
        assert response.json() == {
            "tradeDate": day,
            "rows": [
                {
                    "tsCode": code,
                    "closes": list(range(base + index * 100 + 1, base + index * 100 + 49)),
                    "preClose": reference_base + index,
                }
                for index, code in enumerate(CODES, start=1)
            ],
        }


@pytest.mark.parametrize("unavailable", ["calendar", "daily", "corrupt_daily", "single_code"])
def test_reference_unavailability_does_not_block_complete_minutes(intraday_client, tmp_path, unavailable):
    write_gold(tmp_path, TODAY, 3000)
    if unavailable != "calendar":
        write_reference_calendar(tmp_path)
    if unavailable in {"calendar", "corrupt_daily", "single_code"}:
        target = write_daily_closes(tmp_path, PREVIOUS, {
            "000001.SH": 3618.689,
            "399001.SZ": None,
            "399006.SZ": float("inf"),
            "000688.SH": 0,
            OTHER_GOLD_CODE: 5100,
        })
        if unavailable == "corrupt_daily":
            target.write_bytes(b"invalid Parquet")

    response = intraday_client.get(PATH, params={"tradeDate": TODAY.isoformat()})
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert [row["tsCode"] for row in rows] == list(CODES)
    assert all(len(row["closes"]) == 48 for row in rows)
    assert [row["preClose"] for row in rows] == [
        3618.689 if code == "000001.SH" and unavailable == "single_code" else None for code in CODES
    ]


@pytest.mark.parametrize("fault", ["missing_partition", "missing_code", "missing_slot"])
def test_unready_partition_does_not_fall_back_or_render_partial(intraday_client, tmp_path, fault):
    write_gold(tmp_path, PREVIOUS, 2000)
    if fault != "missing_partition":
        write_gold(tmp_path, TODAY, 3000, fault=fault)
    response = intraday_client.get(PATH, params={"tradeDate": TODAY.isoformat()})
    assert response.status_code == 200
    assert response.json() == {"tradeDate": TODAY.isoformat(), "rows": []}


@pytest.mark.parametrize("fault", ["duplicate", "wrong_type", "wrong_date", "wrong_time", "wrong_freq", "zero_close", "corrupt"])
def test_contract_errors_are_logged_without_exposing_path(intraday_client, tmp_path, caplog, fault):
    target = write_gold(tmp_path, TODAY, 3000, fault=fault)
    if fault == "corrupt":
        target.write_bytes(b"invalid Parquet")
    response = intraday_client.get(PATH, params={"tradeDate": TODAY.isoformat()})
    assert response.status_code == 500
    assert response.json()["code"] == "MI_QUERY_FAILED"
    assert str(tmp_path) not in response.text
    assert TODAY.isoformat() in caplog.text


def test_single_partition_rejects_symbolic_link(intraday_client, tmp_path):
    previous = write_gold(tmp_path, PREVIOUS, 2000)
    target = previous.parent.with_name(f"trade_date={TODAY}") / previous.name
    target.parent.mkdir()
    target.symlink_to(previous)
    response = intraday_client.get(PATH, params={"tradeDate": TODAY.isoformat()})
    assert response.status_code == 500 and response.json()["code"] == "MI_QUERY_FAILED"


def test_reuses_major_index_config_validation_and_order(intraday_client, tmp_path, monkeypatch):
    write_gold(tmp_path, TODAY, 3000)
    definitions = tmp_path / "config"
    definitions.mkdir()
    name = "major_indices.cn_a.v1.json"
    original = strategy_config_service.get_default_definitions_dir() / name
    definition = json.loads(original.read_text(encoding="utf-8"))
    monkeypatch.setattr(strategy_config_service, "get_default_definitions_dir", lambda: definitions)
    params = {"tradeDate": TODAY.isoformat()}

    missing = intraday_client.get(PATH, params=params)
    assert missing.status_code == 500 and missing.json()["code"] == "MI_CONFIG_MISSING"

    (definitions / name).write_text("{}", encoding="utf-8")
    invalid = intraday_client.get(PATH, params=params)
    assert invalid.status_code == 500 and invalid.json()["code"] == "MI_CONFIG_INVALID"

    definition["payload"]["indexCodes"] = [OTHER_GOLD_CODE, *reversed(CODES)]
    (definitions / name).write_text(json.dumps(definition), encoding="utf-8")
    response = intraday_client.get(PATH, params=params)
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert [row["tsCode"] for row in rows] == [OTHER_GOLD_CODE, *reversed(CODES)]
    assert sum(len(row["closes"]) for row in rows) == 480


@pytest.mark.parametrize("value", [None, "20261207", "2026-02-30", "1796601600"])
def test_date_query_is_required_and_iso(intraday_client, value):
    response = intraday_client.get(PATH, params={} if value is None else {"tradeDate": value})
    assert response.status_code == 422 and response.json()["code"] == "validation_error"


def test_requires_existing_quote_auth_policy(intraday_client, monkeypatch):
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    response = intraday_client.get(PATH, params={"tradeDate": TODAY.isoformat()})
    assert response.status_code == 401 and response.json()["code"] == "auth_required"


def test_router_mounts_only_with_local_index_minute_capability(tmp_path, monkeypatch):
    app_router = importlib.import_module("src.app.api.v1.router")
    disabled = LocalMinuteCapability(enabled=False, lake_root=None, reason_code=None)
    monkeypatch.setattr(app_router, "resolve_local_minute_capability", lambda _settings: disabled)
    for capability in (disabled, LocalMinuteCapability(enabled=True, lake_root=tmp_path, reason_code=None)):
        monkeypatch.setattr(app_router, "resolve_index_minute_capability", lambda _settings: capability)
        target = APIRouter(prefix="/api/v1")
        app_router._include_local_minute_router(target)
        assert (PATH in {route.path for route in target.routes}) == capability.enabled


@pytest.mark.parametrize(("environment", "flag"), [("prod", True), ("local", False)])
def test_production_or_disabled_settings_do_not_mount_intraday(tmp_path, monkeypatch, environment, flag):
    app_router = importlib.import_module("src.app.api.v1.router")
    settings = Settings(
        _env_file=None,
        APP_ENV=environment,
        WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED=flag,
        GOLDENSHARE_LAKE_ROOT=str(tmp_path),
    )
    monkeypatch.setattr(app_router, "get_settings", lambda: settings)
    target = APIRouter(prefix="/api/v1")
    app_router._include_local_minute_router(target)
    assert PATH not in {route.path for route in target.routes}
