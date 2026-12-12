"""Physical values, publication and restart boundaries."""

from datetime import datetime
from decimal import Decimal

import pytest

from orchestrator.defs.io import limit_list_ths as io
from orchestrator.defs.io import ths_index
from orchestrator.defs.paths import raw_limit_list_ths_path
from orchestrator.defs.resources import DuckDBResource
from orchestrator.tushare_download.download_models import SourcePage, SourceRecord
from tests.limit_list_ths_support import (
    DATE,
    DAY,
    FIELDS,
    SAMPLES,
    client,
    make_lake,
    publish,
)

lake = pytest.fixture(make_lake)


def test_history_floor_and_closed_day(lake, monkeypatch):
    calls = client(monkeypatch)
    for day in ("2023-10-31", "2026-12-12"):
        with pytest.raises(ValueError, match="非开市日"):
            publish(lake, day)
    assert not calls


def test_physical_values(lake, monkeypatch):
    client(monkeypatch)
    raw, info = publish(lake)
    silver, receipt = publish(lake, raw=info)
    assert receipt["categories"] == info["categories"]
    with DuckDBResource().connect() as db:
        for path in (raw, silver):
            rel = db.read_parquet(str(path), hive_partitioning=False)
            assert tuple(rel.columns) == FIELDS
            rows = rel.order("limit_type,ts_code").fetchall()
            expected = list(SAMPLES)
            if path == silver:
                expected = [
                    (
                        DATE,
                        *r[1:10],
                        *(datetime.fromisoformat(v) if v else None for v in r[10:14]),
                        *r[14:],
                    )
                    for r in SAMPLES
                ]
            assert rows == sorted(expected, key=lambda r: (r[7], r[1]))
        assert {r[7]: r[6] for r in rows if r[1] == "000721.SZ"} == {
            "涨停池": "餐饮+资产出售+中华老字号+国企改革",
            "连扳池": None,
        }
        st = next(r for r in rows if r[2] == "*ST开元")
        assert st[5] == 2 and st[18] is None and st[20] == 0
        damaged = silver.with_name("changed.parquet")
        rel.project("* replace ((price+1)::decimal(18,4) as price)").write_parquet(
            str(damaged)
        )
        with pytest.raises(ValueError, match="price"):
            io.validate_file(db, damaged, DAY, info, raw=raw)
        info["categories"]["涨停池"]["rows"] -= 1
        info["categories"]["炸板池"]["rows"] += 1
        with pytest.raises(ValueError, match="涨停池 实际"):
            io.validate_file(db, raw, DAY, info)


A = SAMPLES[0]


@pytest.mark.parametrize(
    "bad,reason",
    [
        ([], "整日为空"),
        ([A, A], "股票重复"),
        ([("20261210", *A[1:])], "日期"),
        ([(A[0], "", *A[2:])], "业务键"),
        ([(*A[:7], "连板池", *A[8:])], "类别"),
        ([(*A[:3], Decimal("1.00001"), *A[4:])], "price"),
        ([(*A[:5], Decimal("1.2"), *A[6:])], "open_num"),
        ([(*A[:10], "09:25:00", *A[11:])], "first_lu_time"),
        (SourcePage(FIELDS[:-1], (SourceRecord(FIELDS[:-1], A[:-1], 0),)), "字段不符"),
    ],
)
def test_no_publish_on_invalid_response(lake, monkeypatch, bad, reason):
    client(
        monkeypatch,
        lambda req, _: bad if dict(req.params)["limit_type"] == "涨停池" else [],
    )
    with pytest.raises(ValueError, match=reason):
        publish(lake)
    assert not raw_limit_list_ths_path(lake, DAY).exists()


@pytest.mark.parametrize("after", [True, False])
def test_resume_rename_and_silver_only(lake, monkeypatch, after):
    calls = client(monkeypatch)
    original = ths_index.replace_file

    def interrupted(candidate, target):
        if after:
            original(candidate, target)
        raise InterruptedError

    with monkeypatch.context() as m:
        m.setattr(ths_index, "replace_file", interrupted)
        with pytest.raises(InterruptedError):
            publish(lake)
    raw = raw_limit_list_ths_path(lake, DAY)
    stamp = raw.stat().st_ino if after else None
    _, info = publish(lake)
    assert info["published"] and (not after or raw.stat().st_ino == stamp)
    with pytest.raises(ValueError, match="原运行"):
        publish(lake, run="other")
    with monkeypatch.context() as m:
        m.setattr(ths_index, "replace_file", interrupted)
        with pytest.raises(InterruptedError):
            publish(lake, raw=info)
    with pytest.raises(ValueError, match="版本变化"):
        publish(lake, raw={**info, "file_sha256": "wrong"})
    path, receipt = publish(lake, raw=info)
    assert receipt["raw_sha256"] == info["file_sha256"] and path.exists()
    assert len(calls) == 5
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="冲突"):
        publish(lake, raw=info)
