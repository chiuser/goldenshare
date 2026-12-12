"""Request, response and pagination boundaries for THS stock limit lists."""

from dataclasses import replace

import pytest

from orchestrator.defs.io import limit_list_ths as io
from orchestrator.defs.paths import raw_limit_list_ths_path
from orchestrator.tushare_download import (
    DownloadCancelled,
    DownloadError,
    DownloadErrorCode,
    DownloadMode,
    DownloadTask,
    TushareDownloader,
)
from orchestrator.tushare_download.download_models import AttemptFailure
from orchestrator.tushare_download.source_response import parse_http
from orchestrator.tushare_download.unit_memory import UnitMemory
from tests.limit_list_ths_support import (
    DAY,
    FIELDS,
    KINDS,
    SAMPLES,
    client,
    make_lake,
    publish,
)
from tests.tushare_download.fixtures import small_config

lake = pytest.fixture(make_lake)


def test_five_distinct_units_with_empty_pools(monkeypatch):
    calls = client(monkeypatch)
    rows, info = io.download_day(DAY, lambda: False, None)
    assert rows == list(SAMPLES)
    assert [dict(c.params) for c in calls] == [
        {"trade_date": "20261211", "limit_type": k, "limit": 4000, "offset": 0}
        for k in KINDS
    ]
    assert all(c.fields == FIELDS and c.api_name == "limit_list_ths" for c in calls)
    assert [p["rows"] for p in info["categories"].values()] == [2, 1, 0, 0, 1]
    assert info["request_count"] == 5
    for body in (b"", b'{"code":0,"data":{"fields":[],"items":[]}}'):
        failure = parse_http(
            body,
            calls[-1],
            io.contract.LIMIT_LIST_THS_CONTRACT,
            UnitMemory(small_config()),
        )
        assert failure.code == DownloadErrorCode.NO_VALID_RESPONSE
    del info["categories"]["炸板池"]
    with pytest.raises(ValueError, match="未齐备"):
        io.validate_pages(info)


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"enum_values": {"limit_type": ("连板池",)}},
        {"enum_values": {"limit_type": KINDS}, "filters": {"market": "HS"}},
    ],
)
def test_cannot_default_misspell_or_filter_pool(monkeypatch, args):
    calls = client(monkeypatch)
    task = DownloadTask("limit_list_ths", DownloadMode.BY_POINT, points=(DAY,), **args)
    with (
        pytest.raises(DownloadError),
        TushareDownloader.load().download(task) as stream,
    ):
        next(iter(stream))
    assert not calls


def test_wrong_request_is_not_an_empty_pool(monkeypatch):
    client(monkeypatch, lambda *_: [])
    task = DownloadTask(
        "limit_list_ths",
        DownloadMode.BY_POINT,
        points=(DAY,),
        enum_values={"limit_type": KINDS},
    )
    with TushareDownloader.load().download(task) as stream:
        first = next(iter(stream))
        wrong = replace(
            first,
            request_inputs=((("trade_date", "20261211"), ("limit_type", "炸板池")),),
        )
        with pytest.raises(ValueError, match="请求类别"):
            list(io._unit_rows(wrong, DAY, "涨停池"))


def test_full_page_retry_empty_tail_and_cancel(monkeypatch):
    # One exact full pool and four legitimate empty pools.
    page = [(DAY.replace("-", ""), f"{i:06d}.SZ", *SAMPLES[0][2:]) for i in range(4000)]

    def reply(req, attempt):
        params = dict(req.params)
        if params["limit_type"] != "涨停池":
            return []
        if not params["offset"]:
            return page
        if attempt == 1:
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        return []

    calls = client(monkeypatch, reply)
    rows, info = io.download_day(DAY, lambda: False, None)
    assert len(rows) == 4000
    assert [dict(c.params)["offset"] for c in calls] == [0, 4000, 4000, 0, 0, 0, 0]
    unit = info["categories"]["涨停池"]
    assert unit == {
        "rows": 4000,
        "request_count": 3,
        "retry_count": 1,
        "pages_complete": True,
        "page_count": 2,
        "last_offset": 4000,
    }
    unit["last_offset"] = 0
    with pytest.raises(ValueError, match="涨停池 分页"):
        io.validate_pages(info)
    with pytest.raises(DownloadCancelled):
        io.download_day(DAY, lambda: len(calls) > 7, None)
    assert len(calls) == 8


@pytest.mark.parametrize("repeat", [True, False])
def test_sixth_page(lake, monkeypatch, repeat):
    # Synthetic 2-row pages expose duplicates only on page six.
    def reply(req, _):
        params = dict(req.params)
        if params["limit_type"] != "涨停池":
            return []
        start = params["offset"]
        return [
            (SAMPLES[0][0], f"{0 if repeat and i == 10 else i:06d}.SZ", *SAMPLES[0][2:])
            for i in range(start, min(start + 2, 11))
        ]

    calls = client(monkeypatch, reply, size=2)
    if repeat:
        with pytest.raises(ValueError, match="涨停池 股票重复"):
            publish(lake)
        assert not raw_limit_list_ths_path(lake, DAY).exists()
    else:
        _, info = publish(lake)
        assert info["source_rows"] == 11
    assert [dict(c.params)["offset"] for c in calls[:6]] == [0, 2, 4, 6, 8, 10]
