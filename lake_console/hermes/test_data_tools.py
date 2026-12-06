import re
from datetime import date
from pathlib import Path

import duckdb
import pytest
import catalog
from catalog import load_datasets
from data_tools import json_value, query_dataset, search_datasets, select_partition
from render_dataset_docs import render_documents

DATASETS = load_datasets()


@pytest.mark.parametrize(("term", "expected"), [
    ("今天开市吗", {"trade_cal"}),
    ("红盘率、上涨家数", {"market_breadth"}),
    ("市场赚钱效应怎么样", {"market_breadth", "stock_return_distribution"}),
    ("某概念板块有哪些股票", {"dc_member"}),
    ("行业上涨家数", {"dc_index", "dc_daily"}),
    ("同花顺概念板块净流入", {"moneyflow_cnt_ths"}),
    ("北向资金净流入", set()),
    ("深圳市场每日交易概况", {"sz_daily_info"}),
    ("前复权分钟线 MACD", set()),
    ("stock_daily_qfq", set()),
])
def test_search(term, expected):
    result = search_datasets(DATASETS, term)
    assert {match["dataset_id"] for match in result["datasets"]} == expected
    assert all(match["match_reason"] for match in result["datasets"])
    if "MACD" in term:
        assert result["next_tool"] == "list_indicators"


def test_generated_documents():
    for path, expected in render_documents().items():
        actual = path.read_text(encoding="utf-8")
        assert actual == expected
        for link in re.findall(r"\]\(([^)]+)\)", actual):
            assert (path.parent / link).is_file()


def test_sz_daily_info_reads_trade_date_from_parquet_not_from_directory(tmp_path):
    entry = DATASETS["sz_daily_info"]
    scope = {"partition_key": "2026-12-03"}
    path, _, _ = select_partition(entry, entry.assets[0], tmp_path, scope)
    path.parent.mkdir(parents=True)
    # The source contract uses YYYYMMDD VARCHAR dates inside a YYYY-MM-DD directory.
    with duckdb.connect() as con:
        con.sql("SELECT '20261203'::VARCHAR AS trade_date, 'TEST'::VARCHAR AS ts_code").write_parquet(str(path))
    args = {"scope": scope, "fields": ["trade_date"], "limit": 1}
    result = query_dataset(entry, root=tmp_path, **args)
    assert result["rows"] == [{"trade_date": "20261203"}]
    assert result["data_date_range"] == ["20261203", "20261203"]
    aggregate = query_dataset(entry, root=tmp_path, scope=scope, fields=[], limit=1, aggregations=[{"op": "count"}])
    assert aggregate["rows"] == [{"count": 1}]
    assert aggregate["data_date_range"] == ["20261203", "20261203"]
    wrong_format = query_dataset(
        entry, root=tmp_path, **args,
        filters=[{"field": "trade_date", "op": "eq", "value": "2026-12-03"}],
    )
    assert wrong_format["status"] == "no_match"


def test_one_partition_grouped_query_and_rejections(tmp_path):
    entry = DATASETS["dc_daily"]
    scope = {"partition_key": "2026-12-01"}
    path, _, _ = select_partition(entry, entry.assets[0], tmp_path, scope)
    path.parent.mkdir(parents=True)
    # Columns and date/category types follow SILVER_DC_DAILY_SCHEMA; independent hand-counted example.
    with duckdb.connect() as con:
        relation = con.sql("""
            SELECT '2026-12-01'::DATE AS trade_date, * FROM (VALUES
                ('BK0001.DC', '行业板块', 1.5::DOUBLE),
                ('BK0002.DC', '行业板块', 2.5::DOUBLE),
                ('BK0003.DC', '概念板块', 4.0::DOUBLE)
            ) t(ts_code, category, pct_change)
        """)
        relation.write_parquet(str(path))
    args = {"scope": scope, "fields": ["category"], "limit": 1}
    result = query_dataset(
        entry, root=tmp_path, **args, aggregations=[{"op": "count"}],
        order_by=[{"field": "count", "descending": True}],
    )
    assert result["status"] == "ok"
    assert result["rows"] == [{"category": "行业板块", "count": 2}]
    assert result["truncated"] is True
    empty = query_dataset(
        entry, root=tmp_path, **args,
        filters=[{"field": "category", "op": "eq", "value": "x' OR true --"}],
    )
    assert empty["status"] == "no_match"
    batch_args = {"scope": scope, "fields": ["ts_code"], "limit": 5}
    codes = {"field": "ts_code", "op": "in", "value": ["BK0001.DC", "BK0002.DC", "x' OR true --"]}
    batch = query_dataset(
        entry, root=tmp_path, **batch_args, filters=[codes, {"field": "category", "op": "eq", "value": "行业板块"}],
        order_by=[{"field": "ts_code"}],
    )
    assert batch["rows"] == [{"ts_code": "BK0001.DC"}, {"ts_code": "BK0002.DC"}]
    assert not batch["truncated"]
    equivalent = query_dataset(
        entry, root=tmp_path, **batch_args, filters=[
            {"field": "trade_date", "op": "eq", "value": "2026-12-01"},
            {"field": "trade_date", "op": "eq", "value": "2026-12-1"},
            {"field": "pct_change", "op": "eq", "value": 1.5},
            {"field": "pct_change", "op": "eq", "value": "1.50"},
        ],
    )
    assert equivalent["rows"] == [{"ts_code": "BK0001.DC"}]
    with pytest.raises(ValueError, match="非空列表"):
        query_dataset(entry, root=tmp_path, **batch_args, filters=[codes | {"value": []}])
    assert query_dataset(
        entry, root=tmp_path, **(args | {"scope": {"partition_key": "2026-12-02"}}),
    )["status"] == "missing_partition"
    with pytest.raises(ValueError, match="字段不存在"):
        query_dataset(entry, root=tmp_path, **(args | {"fields": ["arbitrary SQL"]}))
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        query_dataset(entry, root=tmp_path, **(args | {"scope": {"partition_key": "../next"}}))


def test_conflicting_board_codes_are_rejected_before_reading_partition(tmp_path, monkeypatch):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("互斥板块代码不应打开日行情分区")

    monkeypatch.setattr(duckdb, "connect", unexpected_connection)
    # The conflicting codes from the 2026-12-04 review had all been sent as eq conditions.
    codes = ["BK0949.DC", "BK0981.DC", "BK1012.DC", "BK0690.DC", "BK1082.DC", "BK1754.DC"]
    with pytest.raises(ValueError, match="ts_code.*互斥.*op=in"):
        query_dataset(
            DATASETS["dc_index"], root=tmp_path, scope={"partition_key": "2026-12-04"},
            fields=["ts_code"], limit=20,
            filters=[{"field": "ts_code", "op": "eq", "value": code} for code in codes],
        )


def test_silver_limit_datasets_keep_price_precision_and_event_filter(tmp_path, monkeypatch):
    config = (Path(__file__).parent / "datasets.toml").read_text(encoding="utf-8")
    published = re.sub(r"^(stk_limit|limit_list_d) = \{ published = false, ", r"\1 = { ", config, flags=re.MULTILINE)
    (tmp_path / "datasets.toml").write_text(published, encoding="utf-8")
    monkeypatch.setattr(catalog, "DIRECTORY", tmp_path)
    datasets = load_datasets()
    scope = {"partition_key": "2026-12-02"}
    # Silver contracts define DATE partitions, decimal prices and a separate event code.
    # The limit of 39.9400 and U event for 920092.BJ come from the audited 2026-12-02 partitions.
    fixtures = {
        "stk_limit": "SELECT DATE '2026-12-02' trade_date, '920092.BJ' ts_code, 39.9400::DECIMAL(18,4) up_limit",
        "limit_list_d": """SELECT DATE '2026-12-02' trade_date, * FROM
            (VALUES ('920092.BJ', 'U'), ('OTHER.SZ', 'Z')) AS events(ts_code, "limit")""",
    }
    with duckdb.connect() as connection:
        for dataset_id, sql in fixtures.items():
            entry = datasets[dataset_id]
            path, _, _ = select_partition(entry, entry.assets[0], tmp_path, scope)
            path.parent.mkdir(parents=True)
            connection.sql(sql).write_parquet(str(path))

    prices = query_dataset(datasets["stk_limit"], root=tmp_path, scope=scope, fields=["up_limit"], limit=1)
    assert prices["status"] == "ok"
    assert prices["data_date_range"] == [date(2026, 12, 2)] * 2
    assert json_value(prices["rows"][0]["up_limit"]) == "39.9400"

    events = query_dataset(
        datasets["limit_list_d"], root=tmp_path, scope=scope, fields=["ts_code", "limit"], limit=1,
        filters=[{"field": "limit", "op": "eq", "value": "U"}],
    )
    assert events["status"] == "ok"
    assert events["rows"] == [{"ts_code": "920092.BJ", "limit": "U"}]
    assert not events["truncated"]
