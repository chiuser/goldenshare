from datetime import date
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy import event

from src.app.auth.dependencies import require_quote_access
from src.app.dependencies.db import get_db_session
from src.app.exceptions.web import install_exception_handlers
from src.biz.api.wealth.market import index_detail, index_detail_debug
from src.foundation.clients.local_lake.index_daily_basic_reader import IndexDailyBasicLakeReader
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader
from src.foundation.models.core.index_daily_basic import IndexDailyBasic
from src.foundation.models.core.index_weight import IndexWeight


BASE = "/api/v1/wealth/market/index-detail"
CODE = "399001.SZ"
STAR = "000688.SH"
WED, THU, FRI, SAT, SUN, MON = (date(2026, 11, day) for day in range(18, 24))
HISTORY_DAY = date(2019, 12, 30)


def write_daily(root, day, *, ts_code=CODE, **overrides):
    # Match the DG Silver DATE/VARCHAR/DOUBLE contract verified on 2026-11-20.
    path = root / f"silver/index_daily/trade_date={day}/part-000.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = dict(open=101.0, high=103.0, low=99.0, close=102.0, pre_close=100.0,
                  change_amount=2.0, pct_chg=2.0, vol=123456.0, amount=654321.0)
    fields.update(overrides)
    pq.write_table(pa.table({
        "ts_code": [ts_code], "trade_date": [day],
        **{name: pa.array([value], type=pa.float64()) for name, value in fields.items()},
    }), path)


def write_daily_basic(root, day, *, ts_code=CODE, pb=Decimal("1.2500")):
    # Source types and column order match the 2026-12-01 DG Raw file in LLD §31.1.
    path = root / f"raw/tushare/index_daily_basic/trade_date={day}/part-000.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "ts_code": [ts_code], "trade_date": [day.strftime("%Y%m%d")],
        "total_mv": pa.array([Decimal("20000.0000")], type=pa.decimal128(20, 4)),
        "float_mv": pa.array([Decimal("12500.0000")], type=pa.decimal128(20, 4)),
        "total_share": pa.array([None], type=pa.decimal128(20, 4)),
        "float_share": pa.array([None], type=pa.decimal128(20, 4)),
        "free_share": pa.array([None], type=pa.decimal128(20, 4)),
        "turnover_rate": pa.array([Decimal("0.4321")], type=pa.decimal128(12, 4)),
        "turnover_rate_f": pa.array([None], type=pa.decimal128(12, 4)),
        "pe": pa.array([Decimal("12.3400")], type=pa.decimal128(18, 4)),
        "pe_ttm": pa.array([Decimal("11.2300")], type=pa.decimal128(18, 4)),
        "pb": pa.array([pb], type=pa.decimal128(18, 4)),
    }), path)
    return path


@pytest.fixture
def local_index_client(tmp_path, db_session, monkeypatch):
    basic = tmp_path / "silver/index_basic/full/part-000.parquet"
    basic.parent.mkdir(parents=True)
    pq.write_table(pa.table({
        "ts_code": [CODE, STAR], "name": ["DG 深证成指", "DG 科创50"], "market": ["SZSE", "SSE"],
        "publisher": ["SZSE", "SSE"], "category": ["综合", "成份"],
    }), basic)
    calendar = tmp_path / "silver/calendar/trade_calendar/full/part-000.parquet"
    calendar.parent.mkdir(parents=True)
    pq.write_table(pa.table({
        "exchange": ["SSE"] * 7, "trade_date": [HISTORY_DAY, WED, THU, FRI, SAT, SUN, MON],
        "is_open": [True, True, True, True, False, False, True],
        "pretrade_date": [date(2019, 12, 27), date(2026, 11, 17), WED, THU, FRI, FRI, FRI],
    }), calendar)
    for day in (WED, THU, FRI):
        write_daily(tmp_path, day)
    write_daily(tmp_path, HISTORY_DAY)
    write_daily(tmp_path, date(2019, 12, 31), ts_code=STAR, open=None, high=None, low=None, close=1000.0)
    engine = db_session.get_bind()
    for table in (IndexDailyBasic.__table__, IndexWeight.__table__):
        table.create(engine, checkfirst=True)
    db_session.add(IndexDailyBasic(ts_code=CODE, trade_date=FRI, pe=Decimal("98.0000")))
    db_session.commit()
    statements = []
    reads = []

    def reject_factor_files(*args, **kwargs):
        pytest.fail("local requests must not read DG index daily technical factors")

    def reject_legacy_sql(conn, cursor, statement, parameters, context, executemany):
        sql = statement.lower()
        assert not any(name in sql for name in (
            "index_factor_pro", "index_daily_serving", "index_basic", "trade_calendar", "index_daily_basic",
        )), statement
        statements.append(sql)

    read_daily_basic = IndexDailyBasicLakeReader.read_daily_basic

    def observe_daily_basic(self, ts_code, *, trade_date):
        reads.append((ts_code, trade_date))
        return read_daily_basic(self, ts_code, trade_date=trade_date)

    monkeypatch.setattr(IndexDailyLakeReader, "factor_dates", reject_factor_files)
    monkeypatch.setattr(IndexDailyLakeReader, "factor_rows", reject_factor_files)
    monkeypatch.setattr(IndexDailyBasicLakeReader, "read_daily_basic", observe_daily_basic)
    reader = IndexDailyLakeReader(tmp_path)
    daily_basic_reader = IndexDailyBasicLakeReader(tmp_path)
    app = FastAPI()
    app.state.index_daily_basic_reads = reads
    app.state.index_sql = statements
    install_exception_handlers(app)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[require_quote_access] = lambda: None
    for module in (index_detail, index_detail_debug):
        app.include_router(module.build_router(
            daily_lake=reader, daily_basic_lake=daily_basic_reader,
        ), prefix="/api/v1")
    event.listen(engine, "before_cursor_execute", reject_legacy_sql)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        event.remove(engine, "before_cursor_execute", reject_legacy_sql)


@pytest.mark.parametrize("path", ["/page-init", "/debug/page-init"])
def test_local_page_init_uses_one_dg_bar_and_preserves_latest_published_anchor(local_index_client, tmp_path, path):
    write_daily_basic(tmp_path, FRI)
    response = local_index_client.get(BASE + path, params={"tsCode": CODE, "tradeDate": str(MON)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pageContext"]["tradeDate"] == str(MON)
    assert body["pageContext"]["isTradingDay"]
    assert body["asOfTradeDate"] == body["quote"]["tradeDate"] == str(FRI)
    assert body["index"]["name"] == "DG 深证成指"
    assert body["quote"]["point"] == 102.0
    assert (body["quote"]["vol"], body["quote"]["amount"]) == (123456.0, 654321.0)
    assert body["quote"]["volDisplay"] == "12.35万"
    assert body["dailyBasic"] == {
        "tradeDate": str(FRI), "pe": 12.34, "peTtm": 11.23, "pb": 1.25,
        "turnoverRate": 0.4321, "floatMv": 12500.0, "totalMv": 20000.0,
    }
    assert local_index_client.app.state.index_daily_basic_reads == [(CODE, FRI)]
    assert sum("index_weight" in statement for statement in local_index_client.app.state.index_sql) == 1
    assert body["capabilities"]["supportsTrendChannel"] is True
    assert body["chartDefaults"]["availableMainOverlays"] == ["MA", "BOLL", "TREND_CHANNEL"]
    if path.startswith("/debug"):
        quote = next(row for row in body["debugInfo"]["modules"] if row["module"] == "quote")
        assert quote["status"] == "DELAYED"


def test_local_page_init_null_quantity_and_pre_origin_are_distinct(local_index_client, tmp_path):
    write_daily(tmp_path, FRI, amount=None)
    reply = local_index_client.get(BASE + "/debug/page-init", params={"tsCode": CODE, "tradeDate": str(SUN)})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["quote"]["amount"] is None and body["quote"]["vol"] == 123456.0
    assert body["asOfTradeDate"] == str(FRI)
    assert body["dataStatus"]["status"] == "PARTIAL"
    missing = next(row for row in body["debugInfo"]["exceptions"] if row["code"] == "ID_FACTOR_PARTIAL")
    assert missing["message"] == "DG 普通指数日线缺失成交额"

    reply = local_index_client.get(BASE + "/page-init", params={"tsCode": STAR, "tradeDate": "2019-12-31"})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["quote"] is body["asOfTradeDate"] is None
    assert body["dataStatus"]["status"] == "EMPTY"
    assert local_index_client.app.state.index_daily_basic_reads == [(CODE, FRI)]


@pytest.mark.parametrize("path", ["/page-init", "/debug/page-init"])
@pytest.mark.parametrize("data", ["partial", "other_index", "pre_2020"])
def test_local_daily_basic_preserves_missing_values(local_index_client, tmp_path, path, data):
    requested = SUN
    actual = FRI
    if data == "partial":
        write_daily_basic(tmp_path, FRI, pb=None)
    elif data == "other_index":
        write_daily_basic(tmp_path, FRI, ts_code=STAR)
    else:
        requested = actual = HISTORY_DAY

    reply = local_index_client.get(BASE + path, params={"tsCode": CODE, "tradeDate": str(requested)})
    assert reply.status_code == 200, reply.text
    payload = reply.json()
    assert payload["asOfTradeDate"] == str(actual)
    assert payload["dataStatus"]["status"] == "PARTIAL"
    assert local_index_client.app.state.index_daily_basic_reads == [(CODE, actual)]
    if data == "partial":
        assert payload["dailyBasic"]["pb"] is None and payload["dailyBasic"]["pe"] == 12.34
    else:
        assert payload["dailyBasic"] is None
    if path.startswith("/debug"):
        assert "ID_BASIC_DAILY_PARTIAL" in {item["code"] for item in payload["debugInfo"]["exceptions"]}


@pytest.mark.parametrize("path", ["/page-init", "/debug/page-init"])
def test_local_daily_basic_bad_file_fails_and_can_retry_same_request(local_index_client, tmp_path, path):
    file = write_daily_basic(tmp_path, FRI)
    file.write_bytes(b"bad parquet")
    params = {"tsCode": CODE, "tradeDate": str(FRI)}
    reply = local_index_client.get(BASE + path, params=params)
    assert reply.status_code == 500 and reply.json()["code"] == "ID_QUERY_FAILED"

    write_daily_basic(tmp_path, FRI)
    reply = local_index_client.get(BASE + path, params=params)
    assert reply.status_code == 200 and reply.json()["dailyBasic"]["pe"] == 12.34
    assert local_index_client.app.state.index_daily_basic_reads == [(CODE, FRI), (CODE, FRI)]
