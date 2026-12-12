"""Use the public downloader with a scripted transport and an isolated lake."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io import limit_list_ths as io
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.resources import DuckDBResource
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.tushare_download import TushareDownloader
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import BINDINGS
from tests.tushare_download.fixtures import build

DAY = "2026-12-11"
DATE = date(2026, 12, 11)
AT = datetime(2026, 12, 11, 19, 30, tzinfo=contract.SHANGHAI)
KEYS = {"raw_tushare_limit_list_ths", "silver_limit_list_ths"}

# Literal 24-column HTTP rows from the approved 2026-12-11 sample (doc 355).
FIELDS = (
    "trade_date",
    "ts_code",
    "name",
    "price",
    "pct_chg",
    "open_num",
    "lu_desc",
    "limit_type",
    "tag",
    "status",
    "first_lu_time",
    "last_lu_time",
    "first_ld_time",
    "last_ld_time",
    "limit_order",
    "limit_amount",
    "turnover_rate",
    "free_float",
    "lu_limit_order",
    "limit_up_suc_rate",
    "turnover",
    "rise_rate",
    "sum_float",
    "market_type",
)
KINDS = ("涨停池", "连扳池", "冲刺涨停", "炸板池", "跌停池")
SAMPLES = (
    (
        "20261211",
        "300338.SZ",
        "*ST开元",
        Decimal("1.44"),
        Decimal("20.0"),
        2,
        "教育板块+职业教育+退市风险",
        "涨停池",
        "首板",
        "换手板",
        "2026-12-11 13:37:33",
        "2026-12-11 13:44:03",
        None,
        None,
        Decimal("4205100.0"),
        Decimal("6055344.0"),
        Decimal("15.95"),
        Decimal("503912510.0"),
        None,
        Decimal("0.5"),
        Decimal("0.0"),
        Decimal("0.0"),
        None,
        "GEM",
    ),
    (
        "20261211",
        "000721.SZ",
        "西安饮食",
        Decimal("9.14"),
        Decimal("9.99"),
        None,
        "餐饮+资产出售+中华老字号+国企改革",
        "涨停池",
        "8天6板",
        "一字板",
        "2026-12-11 09:25:00",
        "2026-12-11 09:25:00",
        None,
        None,
        Decimal("40677000.0"),
        Decimal("371787780.0"),
        Decimal("2.93"),
        Decimal("4682973200.0"),
        None,
        Decimal("0.6"),
        Decimal("0.0"),
        Decimal("0.0"),
        None,
        "HS",
    ),
    (
        "20261211",
        "000721.SZ",
        "西安饮食",
        Decimal("9.14"),
        Decimal("9.99"),
        None,
        None,
        "连扳池",
        "8天6板",
        "一字板",
        None,
        None,
        None,
        None,
        Decimal("40677000.0"),
        Decimal("371787780.0"),
        Decimal("2.93"),
        Decimal("4682973200.0"),
        None,
        Decimal("0.0"),
        None,
        Decimal("0.0"),
        Decimal("5245576800.0"),
        "HS",
    ),
    (
        "20261211",
        "002086.SZ",
        "东方海洋",
        Decimal("5.98"),
        Decimal("-9.94"),
        None,
        None,
        "跌停池",
        None,
        None,
        None,
        None,
        "2026-12-11 14:51:54",
        "2026-12-11 14:55:00",
        None,
        None,
        Decimal("44.43"),
        Decimal("9454208200.0"),
        None,
        Decimal("0.0"),
        None,
        None,
        None,
        "HS",
    ),
)


def sample(req, _):
    return [r for r in SAMPLES if r[7] == dict(req.params)["limit_type"]]


def client(monkeypatch, reply=sample, *, size=4000):
    definition = next(c for c in CONTRACTS if c.contract_name == "limit_list_ths")
    (binding,) = [b for b in BINDINGS if b.dataset_id == "limit_list_ths"]
    assert (
        binding.source_api_name == "limit_list_ths"
        and binding.adapter_key == "http_pro"
    )
    if size != 4000:
        definition = replace(
            definition,
            pagination=replace(
                definition.pagination, effective_limit=size, offset_step=size
            ),
        )
        monkeypatch.setattr(io, "PAGE_SIZE", size)
    monkeypatch.setattr(io, "INTERVAL", 0)
    downloader, calls, _, _ = build(reply, definition=definition)
    monkeypatch.setattr(TushareDownloader, "load", classmethod(lambda cls: downloader))
    return calls


def make_lake(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    settings = DuckDBConnectionSettings(temp_directory=tmp_path / "duckdb")
    monkeypatch.setattr(
        DuckDBResource, "connect", lambda self: connect_configured_duckdb(settings)
    )
    cal = silver_trade_calendar_path(root)
    cal.parent.mkdir(parents=True)
    # SSE calendar projection, bounded around the approved start and handover tests.
    with DuckDBResource().connect() as db:
        db.sql("""select * from (values ('SSE',date '2023-10-31',true),
        ('SSE',date '2023-11-01',true),('SSE',date '2024-02-20',true),
        ('SSE',date '2026-12-11',true),('SSE',date '2026-12-12',false),
        ('SSE',date '2026-12-13',false),('SSE',date '2026-12-14',true),
        ('SSE',date '2026-12-15',true)) t(exchange,trade_date,is_open)""").write_parquet(
            str(cal)
        )
    return root


def publish(lake, day=DAY, *, raw=None, run="first"):
    with DuckDBResource().connect() as db:
        return io.publish(
            db, lake, run, day, raw_info=raw, cancelled=lambda: False, progress=None
        )
