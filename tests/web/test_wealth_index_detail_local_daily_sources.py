from datetime import date
from decimal import Decimal

import duckdb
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
from src.biz.queries.wealth.market.index_detail.index_detail_dg_constituents import IndexDetailDgConstituents
from src.foundation.clients.local_lake.index_constituent_lake_reader import IndexConstituentLakeReader
from src.foundation.clients.local_lake.index_daily_basic_reader import IndexDailyBasicLakeReader
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader
from src.foundation.clients.local_lake.index_weight_reader import IndexWeightLakeReader
from src.foundation.clients.local_lake.reference_data_reader import LakeSecurityReferenceReader
from src.foundation.models.core.index_daily_basic import IndexDailyBasic
from src.foundation.models.core.index_weight import IndexWeight


BASE = "/api/v1/wealth/market/index-detail"
CODE = "399001.SZ"
STAR = "000688.SH"
WED, THU, FRI, SAT, SUN, MON = (date(2026, 11, day) for day in range(18, 24))
HISTORY_DAY = date(2019, 12, 30)
OCTOBER_BATCH = date(2026, 10, 30)
UP, SUSPENDED, DOWN, MISSING, NON_CNY = "000001.SZ", "000002.SZ", "600003.SH", "600004.SH", "900901.SH"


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


def write_weights(root, month, rows, *, ts_code=CODE):
    # DG Raw stores YYYYMMDD, and weight is the original percentage in DECIMAL(20,8).
    path = root / f"raw/tushare/index_weight/month={month}/index_code={ts_code}/part-000.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "index_code": pa.array([ts_code] * len(rows), type=pa.string()),
        "trade_date": pa.array([day.strftime("%Y%m%d") for day, _, _ in rows], type=pa.string()),
        "con_code": pa.array([code for _, code, _ in rows], type=pa.string()),
        "weight": pa.array([Decimal(weight) if weight is not None else None for _, _, weight in rows],
                           type=pa.decimal128(20, 8)),
    }), path)
    return path


def write_security(root):
    path = root / "raw/tushare/stock_basic/full/part-000.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "ts_code": [UP, SUSPENDED, DOWN, MISSING, NON_CNY],
        "name": ["上涨成分", "停牌成分", "历史成分", None, "B 股"],
        "exchange": ["SZSE", "SZSE", "SSE", "SSE", "SSE"],
        "curr_type": ["CNY", "CNY", "CNY", "CNY", "USD"],
        "list_status": ["L", "L", "D", "L", "L"],
    }), path)


def write_stock_facts(root, day, *, daily=(), suspended=(), row_day=None):
    for dataset, column, arrow_type, rows in (
        ("stock_daily", "pct_chg", pa.float64(), daily),
        ("stock_suspend_daily", "suspend_type", pa.string(), suspended),
    ):
        path = root / f"silver/quote/{dataset}/trade_date={day}/part-000.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table({
            "ts_code": pa.array([code for code, _ in rows], type=pa.string()),
            "trade_date": pa.array([row_day or day] * len(rows), type=pa.date32()),
            column: pa.array([value for _, value in rows], type=arrow_type),
        }), path)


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
    db_session.add_all([
        IndexDailyBasic(ts_code=CODE, trade_date=FRI, pe=Decimal("98.0000")),
        IndexWeight(index_code=CODE, trade_date=FRI, con_code=NON_CNY, weight=Decimal("100")),
    ])
    db_session.commit()
    statements = []
    reads = []
    file_reads = []

    def reject_factor_files(*args, **kwargs):
        pytest.fail("local requests must not read DG index daily technical factors")

    def reject_legacy_sql(conn, cursor, statement, parameters, context, executemany):
        sql = statement.lower()
        assert not any(name in sql for name in (
            "index_factor_pro", "index_daily_serving", "index_basic", "trade_calendar", "index_daily_basic",
            "index_weight", "equity_daily_bar", "equity_suspend_d", "security_serving",
        )), statement
        statements.append(sql)

    read_daily_basic = IndexDailyBasicLakeReader.read_daily_basic

    def observe_daily_basic(self, ts_code, *, trade_date):
        reads.append((ts_code, trade_date))
        return read_daily_basic(self, ts_code, trade_date=trade_date)

    monkeypatch.setattr(IndexDailyLakeReader, "factor_dates", reject_factor_files)
    monkeypatch.setattr(IndexDailyLakeReader, "factor_rows", reject_factor_files)
    monkeypatch.setattr(IndexDailyBasicLakeReader, "read_daily_basic", observe_daily_basic)

    connect = duckdb.connect

    class ObservedConnection:
        def __init__(self, *args, **kwargs):
            self.connection = connect(*args, **kwargs)

        def __enter__(self):
            self.connection.__enter__()
            return self

        def __exit__(self, *args):
            return self.connection.__exit__(*args)

        def execute(self, statement, params=None):
            file = params[0] if params else None
            if isinstance(file, str) and any(f"/{folder}/" in file for folder in (
                "index_weight", "stock_basic", "stock_daily", "stock_suspend_daily",
            )):
                file_reads.append((file.removeprefix(str(tmp_path) + "/"), params[1:] if params else []))
            return self.connection.execute(statement, params)

        def __getattr__(self, attribute):
            return getattr(self.connection, attribute)

    monkeypatch.setattr(duckdb, "connect", ObservedConnection)
    reader = IndexDailyLakeReader(tmp_path)
    daily_basic_reader = IndexDailyBasicLakeReader(tmp_path)
    app = FastAPI()
    app.state.index_daily_basic_reads = reads
    app.state.index_sql = statements
    app.state.constituent_file_reads = file_reads
    install_exception_handlers(app)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[require_quote_access] = lambda: None
    dg_constituents = IndexDetailDgConstituents(
        IndexWeightLakeReader(tmp_path), IndexConstituentLakeReader(tmp_path), LakeSecurityReferenceReader(tmp_path),
    )
    for module in (index_detail, index_detail_debug):
        app.include_router(module.build_router(
            daily_lake=reader, daily_basic_lake=daily_basic_reader,
            dg_constituents=dg_constituents,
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
    assert local_index_client.app.state.index_sql == []
    assert body["constituentBreadth"] is None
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


@pytest.mark.parametrize("prefix", ["", "/debug"])
def test_local_constituents_share_actual_quote_date_and_fallback_batch(local_index_client, tmp_path, prefix):
    write_daily_basic(tmp_path, FRI)
    write_security(tmp_path)
    write_weights(tmp_path, "2026-11", [(MON, NON_CNY, "99")])
    write_weights(tmp_path, "2026-10", [(OCTOBER_BATCH, code, weight) for code, weight in (
        (UP, "20"), (SUSPENDED, "10"), (DOWN, "10"), (MISSING, "5"), (NON_CNY, "55"),
    )])
    older = write_weights(tmp_path, "2026-09", [(date(2026, 9, 30), UP, "100")])
    older.write_bytes(b"wrong month must not be read")
    write_stock_facts(tmp_path, FRI, daily=[(UP, 2.0), (DOWN, -1.0), (SUSPENDED, None), (NON_CNY, 4.0)],
                      suspended=[(UP, "S"), (SUSPENDED, "S"), (DOWN, "S"), (MISSING, "R")])
    write_stock_facts(tmp_path, THU, daily=[(MISSING, 9.0)])
    observations = local_index_client.app.state.constituent_file_reads
    params = {"tsCode": CODE, "tradeDate": str(MON)}

    first = local_index_client.get(f"{BASE}{prefix}/page-init", params=params)
    assert first.status_code == 200, first.text
    page = first.json()
    assert page["asOfTradeDate"] == str(FRI)
    assert page["dataStatus"]["status"] == "DELAYED"
    assert page["constituentBreadth"] == {
        "tradeDate": str(FRI), "weightTradeDate": str(OCTOBER_BATCH), "upCount": 1, "flatCount": 1,
        "downCount": 1, "totalConstituentCount": 4, "matchedCount": 3, "missingCount": 1,
        "dataStatus": {"status": "READY", "expectedTradeDate": str(FRI), "observedTradeDate": str(FRI)},
    }
    first_reads = observations.copy()

    # The page sends the actual quote date to the lazy-loaded tab.
    observations.clear()
    second = local_index_client.get(f"{BASE}{prefix}/weights", params={**params, "tradeDate": page["asOfTradeDate"]})
    assert second.status_code == 200, second.text
    weights = second.json()
    assert weights["indexRef"]["name"] == "DG 深证成指"
    assert weights["contributionTradeDate"] == str(FRI)
    assert weights["weightTradeDate"] == str(OCTOBER_BATCH)
    assert weights["dataStatus"]["status"] == "READY"
    assert weights["coverage"] == {
        "totalCount": 4, "returnedCount": 4, "contributionAvailableCount": 3,
        "contributionMissingCount": 1, "isTruncated": False,
    }
    assert [(row["conCode"], row["name"], row["weight"], row["changePct"], row["contributionPoint"], row["direction"])
            for row in weights["rows"]] == [
        (UP, "上涨成分", 20.0, 2.0, 0.4, "UP"), (SUSPENDED, "停牌成分", 10.0, 0.0, 0.0, "FLAT"),
        (DOWN, "历史成分", 10.0, -1.0, -0.1, "DOWN"), (MISSING, None, 5.0, None, None, "UNKNOWN"),
    ]
    assert observations == first_reads
    assert [file for file, _ in observations] == [
        f"raw/tushare/index_weight/month=2026-11/index_code={CODE}/part-000.parquet",
        f"raw/tushare/index_weight/month=2026-10/index_code={CODE}/part-000.parquet",
        "raw/tushare/stock_basic/full/part-000.parquet",
        f"silver/quote/stock_daily/trade_date={FRI}/part-000.parquet",
        f"silver/quote/stock_suspend_daily/trade_date={FRI}/part-000.parquet",
    ]
    assert set(observations[3][1][0]) == {UP, SUSPENDED, DOWN, MISSING}
    assert set(observations[4][1][0]) == {SUSPENDED, MISSING}
    assert local_index_client.app.state.index_sql == []
    if prefix:
        assert "ID_SOURCE_DELAYED" in {item["code"] for item in page["debugInfo"]["exceptions"]}
        assert not weights["debugInfo"]["exceptions"]
        assert weights["debugInfo"]["modules"][0]["missingCount"] == 1


@pytest.mark.parametrize("prefix", ["", "/debug"])
@pytest.mark.parametrize("only_non_cny", [False, True])
def test_local_no_weight_batch_and_batch_without_a_shares_differ(local_index_client, tmp_path, prefix, only_non_cny):
    write_daily_basic(tmp_path, FRI)
    if only_non_cny:
        write_security(tmp_path)
        write_weights(tmp_path, "2026-11", [(FRI, NON_CNY, "100")])
    params = {"tsCode": CODE, "tradeDate": str(FRI)}
    first = local_index_client.get(f"{BASE}{prefix}/page-init", params=params)
    assert first.status_code == 200, first.text
    page = first.json()
    second = local_index_client.get(f"{BASE}{prefix}/weights", params=params)
    weights = second.json()

    if only_non_cny:
        breadth = page["constituentBreadth"]
        assert breadth["weightTradeDate"] == str(FRI) and breadth["dataStatus"]["status"] == "READY"
        assert all(breadth[field] == 0 for field in (
            "upCount", "flatCount", "downCount", "totalConstituentCount", "matchedCount", "missingCount",
        ))
        assert second.status_code == 500 and weights["code"] == "ID_QUERY_FAILED"
        assert weights["message"] == "指数权重批次不完整"
    else:
        assert page["constituentBreadth"] is None and page["dataStatus"]["status"] == "PARTIAL"
        assert second.status_code == 200 and weights["dataStatus"]["status"] == "EMPTY"
        assert weights["weightTradeDate"] is None and weights["rows"] == []
        if prefix:
            for body in (page, weights):
                assert "ID_WEIGHT_EMPTY" in {item["code"] for item in body["debugInfo"]["exceptions"]}
    assert not any("silver/quote/" in file for file, _ in local_index_client.app.state.constituent_file_reads)
    assert local_index_client.app.state.index_sql == []


def test_local_weights_uses_most_recent_same_month_batch_and_missing_index_pre_close(local_index_client, tmp_path):
    write_daily(tmp_path, FRI, pre_close=None)
    write_security(tmp_path)
    write_weights(tmp_path, "2026-11", [(THU, NON_CNY, "100"), (FRI, UP, "30"), (MON, NON_CNY, "100")])
    write_stock_facts(tmp_path, FRI, daily=[(UP, 1.0)])

    reply = local_index_client.get(f"{BASE}/debug/weights", params={"tsCode": CODE, "tradeDate": str(MON)})
    assert reply.status_code == 200, reply.text
    payload = reply.json()
    assert payload["contributionTradeDate"] == payload["weightTradeDate"] == str(FRI)
    assert payload["rows"][0]["changePct"] == 1.0 and payload["rows"][0]["contributionPoint"] is None
    assert payload["dataStatus"]["status"] == "PARTIAL"
    assert "ID_WEIGHT_CONTRIBUTION_PARTIAL" in {item["code"] for item in payload["debugInfo"]["exceptions"]}
    assert len(local_index_client.app.state.constituent_file_reads) == 3


def test_local_weights_skips_month_without_requested_index(local_index_client, tmp_path):
    write_security(tmp_path)
    unrelated = write_weights(tmp_path, "2026-10", [(OCTOBER_BATCH, UP, "100")], ts_code=STAR)
    unrelated.write_bytes(b"unrelated index: do not open")
    earlier = date(2026, 9, 30)
    write_weights(tmp_path, "2026-09", [(earlier, UP, "100")])
    write_stock_facts(tmp_path, FRI, daily=[(UP, 1.0)])

    reply = local_index_client.get(BASE + "/weights", params={"tsCode": CODE, "tradeDate": str(FRI)})
    assert reply.status_code == 200, reply.text
    assert reply.json()["weightTradeDate"] == str(earlier)
    weight_reads = [file for file, _ in local_index_client.app.state.constituent_file_reads if "index_weight/" in file]
    assert weight_reads == [f"raw/tushare/index_weight/month=2026-09/index_code={CODE}/part-000.parquet"]


def test_local_weights_without_index_quote_do_not_read_constituents(local_index_client, tmp_path):
    weights = write_weights(tmp_path, "2019-12", [(date(2019, 12, 30), UP, "100")], ts_code=STAR)
    weights.write_bytes(b"no quote: do not open")
    reply = local_index_client.get(f"{BASE}/debug/weights", params={"tsCode": STAR, "tradeDate": "2019-12-31"})
    assert reply.status_code == 200, reply.text
    payload = reply.json()
    assert payload["contributionTradeDate"] == "2019-12-31" and payload["dataStatus"]["status"] == "EMPTY"
    assert payload["weightTradeDate"] is None and payload["rows"] == []
    assert local_index_client.app.state.constituent_file_reads == []


@pytest.mark.parametrize("defect", ["empty", "wrong_month", "duplicate", "unreadable"])
@pytest.mark.parametrize("endpoint", ["/page-init", "/debug/weights"])
def test_local_invalid_published_weights_fail_and_recover_with_same_params(local_index_client, tmp_path, defect, endpoint):
    write_daily_basic(tmp_path, FRI)
    write_security(tmp_path)
    write_weights(tmp_path, "2026-10", [(OCTOBER_BATCH, UP, "100")])
    valid = [(FRI, UP, "100")]
    rows = {"empty": [], "wrong_month": [(OCTOBER_BATCH, UP, "100")], "duplicate": valid * 2, "unreadable": valid}
    file = write_weights(tmp_path, "2026-11", rows[defect])
    if defect == "unreadable":
        file.write_bytes(b"broken")
    params = {"tsCode": CODE, "tradeDate": str(FRI)}
    reply = local_index_client.get(BASE + endpoint, params=params)
    assert reply.status_code == 500 and reply.json()["code"] == "ID_QUERY_FAILED"
    assert len(local_index_client.app.state.constituent_file_reads) == 1

    write_weights(tmp_path, "2026-11", valid)
    reply = local_index_client.get(BASE + endpoint, params=params)
    assert reply.status_code == 200, reply.text
    payload = reply.json()
    batch = payload["constituentBreadth"] if endpoint.endswith("page-init") else payload
    assert batch["weightTradeDate"] == str(FRI)


def test_local_weights_rejects_missing_weight_and_cross_date_stock_fact(local_index_client, tmp_path):
    write_security(tmp_path)
    params = {"tsCode": CODE, "tradeDate": str(FRI)}
    write_weights(tmp_path, "2026-11", [(FRI, UP, None)])
    response = local_index_client.get(BASE + "/weights", params=params)
    assert response.status_code == 500 and response.json()["code"] == "ID_QUERY_FAILED"
    assert response.json()["message"] == "指数权重批次不完整"

    write_weights(tmp_path, "2026-11", [(FRI, UP, "100")])
    write_stock_facts(tmp_path, FRI, daily=[(UP, 1.0)], row_day=THU)
    response = local_index_client.get(BASE + "/weights", params=params)
    assert response.status_code == 500 and response.json()["code"] == "ID_QUERY_FAILED"
