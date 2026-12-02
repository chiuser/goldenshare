import re

import duckdb
import pytest
from catalog import load_datasets
from data_tools import query_dataset, search_datasets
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


def test_one_partition_grouped_query_and_rejections(tmp_path):
    from data_tools import select_partition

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
    assert query_dataset(
        entry, root=tmp_path, **(args | {"scope": {"partition_key": "2026-12-02"}}),
    )["status"] == "missing_partition"
    with pytest.raises(ValueError, match="字段不存在"):
        query_dataset(entry, root=tmp_path, **(args | {"fields": ["arbitrary SQL"]}))
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        query_dataset(entry, root=tmp_path, **(args | {"scope": {"partition_key": "../next"}}))
