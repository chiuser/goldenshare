"""Local App wiring, real DuckDB and temporary Parquet for the sector margin contract."""

import csv
from datetime import date, datetime
import importlib
from pathlib import Path
import re

import duckdb
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
import pytest

from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.web.middleware import RequestIdMiddleware
from src.biz.api.wealth.market.sector_margin import router
from src.biz.queries.wealth.market.sector_margin import sector_margin_query
from src.foundation.clients.local_lake.sector_margin_reader import SectorMarginLakeReader
from src.foundation.config.settings import Settings, get_settings

_API = "/api/v1/wealth/market/sector-margin"
_OLD_API = "/api/v1/wealth/market/market-margin"
_PREVIOUS = date(2026, 12, 8)
_TARGET = date(2026, 12, 9)
_TODAY = date(2026, 12, 10)
_DATASETS = ("raw/tushare/margin_detail", "silver/board/dc_index", "silver/board/dc_member")

# Field projections of the formal 12-09 Raw and Silver Parquet schemas.
_SCHEMAS = (
    "trade_date VARCHAR, ts_code VARCHAR, name VARCHAR, rzmre DOUBLE, rqmcl DOUBLE",
    "trade_date DATE, ts_code VARCHAR, name VARCHAR, idx_type VARCHAR, level VARCHAR",
    "trade_date DATE, ts_code VARCHAR, con_code VARCHAR, name VARCHAR",
)
_DETAIL = [
    ("600000.SH", "  沪市明细简称  ", 20.125, 1.25),
    ("000001.SZ", "　\t ", 10, 0.75),
    ("000002.SZ", None, 20.125, 2),
    ("510300.SH", "ETF", 999, 999),
    ("900901.SH", "B 股", 999, 999),
    ("920001.BJ", "北交所", 999, 999),
    ("600019.SH", "已退市", 999, 999),
]
_BOARDS = [
    ("BK1001.DC", "二级行业甲", "行业板块", "东财二级行业"),
    ("BK1002.DC", "二级行业乙", "行业板块", "东财二级行业"),
    ("BK1003.DC", "空成分行业", "行业板块", "东财二级行业"),
    ("BK1004.DC", "一级行业", "行业板块", "东财一级行业"),
    ("BK1005.DC", "三级行业", "行业板块", "东财三级行业"),
    ("BK0891.DC", "芯片当日名称", "概念板块", None),
    ("BK0854.DC", "华为概念", "概念板块", None),
    ("BK1107.DC", "科创板做市商", "概念板块", None),
    ("BK0683.DC", "央国企改革", "概念板块", None),
    ("BK9999.DC", "新建未批准", "概念板块", None),
    ("BK0890.DC", "风格", "风格板块", None),
    ("BK0892.DC", "特殊", "特殊板块", None),
]
_MEMBERS = [
    ("BK1001.DC", "600000.SH", "沪市成分简称"),
    ("BK1001.DC", "000001.SZ", "深圳简称"),
    ("BK1002.DC", "000002.SZ", None),
    ("BK0891.DC", "600000.SH", "沪市成分简称"),
    ("BK0891.DC", "000001.SZ", "深市直码"),
    ("BK0891.DC", "000009.SZ", "历史名称"),
    ("BK0854.DC", "600000.SH", None),
    ("BK0854.DC", "000002.SZ", None),
    ("BK1107.DC", "000001.SZ", " 深市直码 "),
    ("BK1107.DC", "000009.SZ", "历史名称"),
    ("BK1107.DC", "000008.SZ", "有效期外"),
    ("BK1107.DC", "600013.SH", "有成分无明细"),
    *[("BK0891.DC", code, None) for code in ("510300.SH", "900901.SH", "920001.BJ", "600019.SH")],
    *[(board, "600000.SH", None) for board in (
        "BK1004.DC", "BK1005.DC", "BK0683.DC", "BK9999.DC", "BK0890.DC", "BK0892.DC",
    )],
]
_START = date(2020, 1, 1)
_IDENTITIES = [
    ("000009.SZ", "000001.SZ", _START, None, "namechange", "inferred"),
    ("000008.SZ", "000002.SZ", _START, _TARGET, "stock_lifecycle", "confirmed"),
    ("000001.SZ", "000002.SZ", _START, None, "stock_lifecycle", "confirmed"),
]


def _write(path: Path, schema: str, rows: list[tuple]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(":memory:") as con:
        con.execute(f"CREATE TABLE fixture ({schema})")
        if rows:
            values = ", ".join("?" for _ in rows[0])
            con.executemany(f"INSERT INTO fixture VALUES ({values})", rows)
        con.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(path)])


def _path(root, dataset, day):
    return root / _DATASETS[dataset] / f"trade_date={day}" / "part-000.parquet"


def _day_file(root, dataset, day, rows, *, row_day=None):
    row_day = row_day or day
    key = row_day.strftime("%Y%m%d") if dataset == 0 else row_day
    _write(_path(root, dataset, day), _SCHEMAS[dataset], [(key, *row) for row in rows])


def _identity(root, rows):
    _write(
        root / "silver/basic/stock_identity_map/part-000.parquet",
        "source_ts_code VARCHAR, latest_ts_code VARCHAR, valid_from DATE, valid_to DATE, "
        "identity_source VARCHAR, confidence VARCHAR", rows,
    )


@pytest.fixture
def lake(tmp_path):
    root = tmp_path / "dg"
    _write(
        root / "silver/calendar/trade_calendar/full/part-000.parquet",
        "exchange VARCHAR, trade_date DATE, is_open BOOLEAN, pretrade_date DATE",
        [("SSE", _PREVIOUS, True, None), ("SSE", _TARGET, True, _PREVIOUS),
         ("SSE", _TODAY, False, _TARGET), ("SSE", date(2026, 12, 11), True, _TARGET)],
    )
    _write(
        root / "silver/basic/stock_lifecycle/full/part-000.parquet",
        "ts_code VARCHAR, exchange VARCHAR, is_cny_stock BOOLEAN, list_date DATE, delist_date DATE",
        [("600000.SH", "SSE", True, _START, None), ("000001.SZ", "SZSE", True, _START, None),
         ("000002.SZ", "SZSE", True, _START, None), ("600013.SH", "SSE", True, _START, None),
         ("600019.SH", "SSE", True, _START, _PREVIOUS), ("510300.SH", "SSE", False, _START, None),
         ("900901.SH", "SSE", False, _START, None), ("920001.BJ", "BSE", True, _START, None)],
    )
    _identity(root, _IDENTITIES)
    for day in (_PREVIOUS, _TARGET):
        rows = _DETAIL if day == _TARGET else [
            ("600000.SH", "昨日沪市", 1, 1),
            ("000009.SZ", "昨日深市", 100, 5),
            ("000002.SZ", "深市乙", 20, 2),
        ]
        for dataset, data in enumerate((rows, _BOARDS, _MEMBERS)):
            _day_file(root, dataset, day, data)
    return root


@pytest.fixture
def client_factory(lake, monkeypatch, tmp_path):
    monkeypatch.setenv("GOLDENSHARE_ENV_FILE", str(tmp_path / "absent.env"))
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
    get_settings.cache_clear()
    wiring = importlib.import_module("src.app.api.v1.router")
    monkeypatch.setattr(wiring, "FORMAL_LAKE_ROOT", lake)

    def create(*, today=_TODAY, env="local", root=lake):
        class Clock:
            @staticmethod
            def now(tz):
                assert tz.key == "Asia/Shanghai"
                return datetime.combine(today, datetime.min.time(), tzinfo=tz)

        monkeypatch.setattr(router, "datetime", Clock)
        routes = APIRouter(prefix="/api/v1")
        options = {} if env is None else {"APP_ENV": env}
        wiring._include_local_market_margin(routes, Settings(
            _env_file=None, GOLDENSHARE_LAKE_ROOT=str(root), **options,
        ))
        app = FastAPI()
        install_exception_handlers(app)
        app.add_middleware(RequestIdMiddleware)
        app.include_router(routes)
        app.dependency_overrides[get_db_session] = object
        return TestClient(app)

    yield create
    get_settings.cache_clear()


def _success(client):
    response = client.get(_API)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["requestId"] == response.headers["x-request-id"]
    assert set(body) == {"status", "targetTradeDate", "dataTradeDate", "industry", "concept", "requestId"}
    return body


def _assert_503(client):
    response = client.get(_API)
    assert response.status_code == 503, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "code": "WEALTH_SECTOR_MARGIN_SOURCE_UNAVAILABLE",
        "message": "板块两融榜加载失败",
        "request_id": response.headers["x-request-id"],
    }


def test_allowlist_matches_versioned_seed_and_approved_exclusions():
    root = Path(__file__).resolve().parents[2]
    seed = root / "lake_console/orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.cn_a.v1.csv"
    plan = (root / "wealth/docs/pages/market-overview/sector-margin-product-plan-v1.md").read_text()
    excluded_section = plan.split("### 排除的 56 个 BK 代码", 1)[1].split("**名单对账。**", 1)[0]
    excluded = set(re.findall(r"^\| `(BK[0-9]{4}\.DC)` \|", excluded_section, re.MULTILINE))
    with seed.open() as source:
        concepts = {row["ts_code"] for row in csv.DictReader(source) if row["board_type"] == "概念板块"}
    assert len(concepts) == 433 and len(excluded) == 56 and excluded <= concepts
    assert sector_margin_query.CONCEPT_CODES == tuple(sorted(concepts - excluded))
    assert sector_margin_query.CONCEPT_CODE_SHA256 == "1634b39741ef736796b66bbc5e2dd7794cf4d40462bf88fd7ebb6dbbf29c20ad"


def test_four_rankings_same_day_with_ties_and_missing_names(client_factory, lake, monkeypatch):
    def forbid_discovery(*args, **kwargs):
        pytest.fail("Ready target must not enumerate or open earlier partitions")

    query = SectorMarginLakeReader.query
    read_paths = []

    def record(sql, params, *, deadline):
        read_paths.append(tuple(params[2:5]))
        return query(sql, params, deadline=deadline)

    monkeypatch.setattr(SectorMarginLakeReader, "earlier_partition_days", forbid_discovery)
    monkeypatch.setattr(SectorMarginLakeReader, "query", staticmethod(record))
    body = _success(client_factory(env="dev"))
    assert (body["status"], body["targetTradeDate"], body["dataTradeDate"]) == ("ready", "2026-12-09", "2026-12-09")
    assert read_paths == [tuple(str(_path(lake, number, _TARGET)) for number in range(3))]
    assert body["industry"] == {
        "financingBuy": [
            {"rank": 1, "boardCode": "BK1001.DC", "boardName": "二级行业甲", "amountYuan": 30.13,
             "leadingStockCode": "600000.SH", "leadingStockName": "沪市明细简称"},
            {"rank": 2, "boardCode": "BK1002.DC", "boardName": "二级行业乙", "amountYuan": 20.13,
             "leadingStockCode": "000002.SZ", "leadingStockName": None},
        ],
        "securitiesLendingSell": [
            {"rank": 1, "boardCode": "BK1001.DC", "boardName": "二级行业甲", "shares": 2,
             "leadingStockCode": "600000.SH", "leadingStockName": "沪市明细简称"},
            {"rank": 2, "boardCode": "BK1002.DC", "boardName": "二级行业乙", "shares": 2,
             "leadingStockCode": "000002.SZ", "leadingStockName": None},
        ],
    }
    assert body["concept"] == {
        "financingBuy": [
            {"rank": 1, "boardCode": "BK0854.DC", "boardName": "华为概念", "amountYuan": 40.26,
             "leadingStockCode": "000002.SZ", "leadingStockName": None},
            {"rank": 2, "boardCode": "BK0891.DC", "boardName": "芯片当日名称", "amountYuan": 30.13,
             "leadingStockCode": "600000.SH", "leadingStockName": "沪市明细简称"},
            {"rank": 3, "boardCode": "BK1107.DC", "boardName": "科创板做市商", "amountYuan": 10,
             "leadingStockCode": "000001.SZ", "leadingStockName": "深市直码"},
        ],
        "securitiesLendingSell": [
            {"rank": 1, "boardCode": "BK0854.DC", "boardName": "华为概念", "shares": 3.25,
             "leadingStockCode": "000002.SZ", "leadingStockName": None},
            {"rank": 2, "boardCode": "BK0891.DC", "boardName": "芯片当日名称", "shares": 2,
             "leadingStockCode": "600000.SH", "leadingStockName": "沪市明细简称"},
            {"rank": 3, "boardCode": "BK1107.DC", "boardName": "科创板做市商", "shares": 0.75,
             "leadingStockCode": "000001.SZ", "leadingStockName": "深市直码"},
        ],
    }


def test_top_ten_and_each_metric_uses_its_own_leader(client_factory, lake):
    boards = [(f"BK{2000 + number}.DC", f"行业{number}", "行业板块", "东财二级行业") for number in range(12)]
    _day_file(lake, 1, _TARGET, [*_BOARDS, *boards])
    _day_file(lake, 2, _TARGET, [*_MEMBERS, *[(board, "600000.SH", None) for board, *_ in boards]])
    source = [("600000.SH", None, 20, 0), ("000001.SZ", None, 5, 12), *_DETAIL[2:]]
    _day_file(lake, 0, _TARGET, source)
    data = _success(client_factory())
    assert [row["boardCode"] for row in data["industry"]["financingBuy"]] == [
        "BK1001.DC", "BK1002.DC", *[f"BK{2000 + number}.DC" for number in range(8)],
    ]
    assert [row["rank"] for row in data["industry"]["financingBuy"]] == list(range(1, 11))
    assert len(data["industry"]["securitiesLendingSell"]) == 2
    assert data["industry"]["financingBuy"][0]["leadingStockCode"] == "600000.SH"
    assert data["industry"]["securitiesLendingSell"][0]["leadingStockCode"] == "000001.SZ"
    chip_buy, chip_sell = (
        next(row for row in data["concept"][metric] if row["boardCode"] == "BK0891.DC")
        for metric in ("financingBuy", "securitiesLendingSell")
    )
    assert (chip_buy["leadingStockCode"], chip_buy["leadingStockName"], chip_buy["amountYuan"]) == (
        "600000.SH", "沪市成分简称", 25,
    )
    assert (chip_sell["leadingStockCode"], chip_sell["leadingStockName"], chip_sell["shares"]) == (
        "000001.SZ", "深市直码", 12,
    )


@pytest.mark.parametrize("dataset", range(3))
def test_late_file_and_recovery_keep_both_leaders_on_display_date(client_factory, lake, dataset):
    path = _path(lake, dataset, _TARGET)
    contents = path.read_bytes()
    path.unlink()
    client = client_factory()
    delayed = _success(client)
    assert (delayed["status"], delayed["targetTradeDate"], delayed["dataTradeDate"]) == (
        "delayed", "2026-12-09", "2026-12-08",
    )
    # The 8th still includes the alias that expires on the 9th.
    assert delayed["concept"]["financingBuy"][0] == {
        "rank": 1, "boardCode": "BK1107.DC", "boardName": "科创板做市商", "amountYuan": 120,
        "leadingStockCode": "000001.SZ", "leadingStockName": "昨日深市",
    }
    assert delayed["concept"]["financingBuy"][1]["amountYuan"] == 101
    assert delayed["concept"]["securitiesLendingSell"][0]["leadingStockName"] == "昨日深市"
    assert delayed["industry"]["financingBuy"][0] == {
        "rank": 1, "boardCode": "BK1001.DC", "boardName": "二级行业甲", "amountYuan": 101,
        "leadingStockCode": "000001.SZ", "leadingStockName": "昨日深市",
    }
    assert delayed["industry"]["securitiesLendingSell"][0]["leadingStockName"] == "昨日深市"
    path.write_bytes(contents)
    ready = _success(client)
    assert ready["status"] == "ready" and ready["dataTradeDate"] == "2026-12-09"
    assert ready["concept"]["financingBuy"][0]["leadingStockCode"] == "000002.SZ"
    assert ready["industry"]["financingBuy"][0]["leadingStockCode"] == "600000.SH"


@pytest.mark.parametrize("fault", [
    "date", "outside_index", "one_market", "duplicate_raw", "duplicate_member", "missing_metric",
    "negative_metric", "non_finite", "no_industry", "ambiguous_member", "duplicate_stock",
])
def test_incomplete_business_date_falls_back(client_factory, lake, fault):
    if fault == "date":
        _day_file(lake, 1, _TARGET, _BOARDS, row_day=_PREVIOUS)
    elif fault == "outside_index":
        _day_file(lake, 2, _TARGET, [*_MEMBERS, ("BK7777.DC", "600000.SH", None)])
    elif fault == "one_market":
        _day_file(lake, 0, _TARGET, [row for row in _DETAIL if not row[0].endswith(".SH")])
    elif fault == "duplicate_raw":
        _day_file(lake, 0, _TARGET, [*_DETAIL, _DETAIL[0]])
    elif fault == "duplicate_member":
        _day_file(lake, 2, _TARGET, [*_MEMBERS, _MEMBERS[0]])
    elif fault == "no_industry":
        _day_file(lake, 1, _TARGET, [
            (code, name, kind, "东财三级行业" if kind == "行业板块" else level)
            for code, name, kind, level in _BOARDS
        ])
    elif fault == "ambiguous_member":
        _identity(lake, [*_IDENTITIES, ("000009.SZ", "000002.SZ", _TARGET, None, "namechange", "inferred")])
    elif fault == "duplicate_stock":
        _day_file(lake, 0, _TARGET, [*_DETAIL, ("000009.SZ", None, 0, 0)])
    else:
        value = {"missing_metric": None, "negative_metric": -1, "non_finite": float("inf")}[fault]
        _day_file(lake, 0, _TARGET, [("600000.SH", None, 20, value), *_DETAIL[1:]])
    assert _success(client_factory())["dataTradeDate"] == "2026-12-08"


def test_valid_zero_lists_and_empty_day_are_distinct(client_factory, lake):
    client = client_factory()
    _day_file(lake, 0, _TARGET, [(code, name, 0, 0) for code, name, _, _ in _DETAIL])
    zero = _success(client)
    assert zero["status"] == "ready" and zero["dataTradeDate"] == "2026-12-09"
    assert zero["industry"] == zero["concept"] == {"financingBuy": [], "securitiesLendingSell": []}
    for day in (_PREVIOUS, _TARGET):
        _path(lake, 0, day).unlink()
    empty = _success(client)
    assert empty["status"] == "empty" and empty["dataTradeDate"] is None
    assert empty["targetTradeDate"] == "2026-12-09" and empty["industry"] == empty["concept"] == zero["industry"]
    assert _success(client_factory(today=_PREVIOUS))["targetTradeDate"] is None


def test_later_partitions_and_closed_days_are_never_used(client_factory, lake):
    for number, rows in enumerate((_DETAIL, _BOARDS, _MEMBERS)):
        _day_file(lake, number, _TODAY, rows)
        _day_file(lake, number, date(2026, 12, 11), rows)
    assert _success(client_factory())["dataTradeDate"] == "2026-12-09"
    _path(lake, 0, date(2026, 12, 11)).unlink()
    weekend = _success(client_factory(today=date(2026, 12, 12)))
    assert weekend["targetTradeDate"] == "2026-12-11"
    assert weekend["dataTradeDate"] == "2026-12-09"


@pytest.mark.parametrize("fault", ["corrupt", "missing_column", "wrong_type", "bad_root", "bad_allowlist", "timeout"])
def test_read_failures_are_503_without_changing_legacy_route(client_factory, lake, tmp_path, monkeypatch, fault):
    client = client_factory(root=tmp_path if fault == "bad_root" else lake)
    if fault == "corrupt":
        _path(lake, 0, _TARGET).write_bytes(b"not parquet")
    elif fault == "missing_column":
        _write(_path(lake, 2, _TARGET), "trade_date DATE, ts_code VARCHAR, con_code VARCHAR", [])
    elif fault == "wrong_type":
        _write(_path(lake, 0, _TARGET), _SCHEMAS[0].replace("rqmcl DOUBLE", "rqmcl BIGINT"), [])
    elif fault == "bad_allowlist":
        # Preserve the number of codes and exercise checksum failure.
        monkeypatch.setattr(sector_margin_query, "CONCEPT_CODES", (*sector_margin_query.CONCEPT_CODES[:-1], "BK9999.DC"))
        assert client.get(_OLD_API + "?window=invalid").status_code == 422
    elif fault == "timeout":
        monkeypatch.setattr(sector_margin_query, "_REQUEST_SECONDS", 0)
    _assert_503(client)


def test_requires_local_app_and_auth_before_any_read(client_factory, monkeypatch):
    assert client_factory(env="prod").get(_API).status_code == 404
    client = client_factory()
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()

    def forbidden(*args, **kwargs):
        pytest.fail("Unauthenticated requests must not read the Lake")

    monkeypatch.setattr(SectorMarginLakeReader, "calendar", forbidden)
    response = client.get(_API)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["code"] == "auth_required"
