from dataclasses import replace
from decimal import Decimal

import pytest

from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListPending,
    download_day,
    validated_rows,
)
from orchestrator.tushare_download import DownloadError, DownloadMode, DownloadTask
from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_CONTRACT
from orchestrator.tushare_download.download_models import SourcePage
from tests.tushare_download.fixtures import build

DAY = "2026-12-02"
# The 19 source columns were independently verified in the LLD, including swing.
FIELDS = (
    "trade_date",
    "ts_code",
    "industry",
    "name",
    "close",
    "pct_chg",
    "amount",
    "limit_amount",
    "float_mv",
    "total_mv",
    "turnover_ratio",
    "fd_amount",
    "first_time",
    "last_time",
    "open_times",
    "up_stat",
    "limit_times",
    "limit",
    "swing",
)


def event(code, category="Z", **changes):
    row = dict.fromkeys(FIELDS)
    row.update(trade_date="20261202", ts_code=code, limit=category, **changes)
    return tuple(row.values())


@pytest.mark.parametrize("extra", [0, 336])
def test_full_page_followed_by_short_or_empty_page(extra):
    first = [event(f"{n:06}.SZ", "D") for n in range(2500)]
    second = [event(f"{n:06}.SZ", "D") for n in range(2500, 2500 + extra)]
    downloader, calls, _, _ = build(
        lambda request, _: first if request.position.offset == 0 else second,
        definition=LIMIT_LIST_D_CONTRACT,
    )
    rows, _ = download_day(DAY, downloader_factory=lambda: downloader)
    assert len(rows) == 2500 + extra
    assert [dict(request.params) for request in calls] == [
        {"trade_date": "20261202", "limit": 2500, "offset": offset}
        for offset in (0, 2500)
    ]
    assert all(request.fields == FIELDS for request in calls)


def test_valid_events_cannot_prove_an_incomplete_download():
    downloader, _, _, _ = build(
        lambda *_: [event("920092.BJ")], definition=LIMIT_LIST_D_CONTRACT
    )
    task = DownloadTask("limit_list_d", DownloadMode.BY_POINT, points=(DAY,))
    with downloader.download(task) as session:
        complete = next(iter(session))
    assert len(validated_rows(DAY, complete)) == 1
    partial = replace(complete.termination, all_scopes_complete=False)
    with pytest.raises(LimitListError, match="分页未完整结束"):
        validated_rows(DAY, replace(complete, termination=partial))


@pytest.mark.parametrize("name", ["exchange", "limit_type", "ts_code", "start_date"])
def test_source_filters_are_not_available(name):
    downloader, calls, _, _ = build(definition=LIMIT_LIST_D_CONTRACT)
    task = DownloadTask(
        "limit_list_d", DownloadMode.BY_POINT, points=(DAY,), filters={name: "SZ"}
    )
    with pytest.raises(DownloadError), downloader.download(task) as session:
        next(session)
    assert calls == []


def test_source_preserves_beijing_codes_distinct_events_and_nulls():
    # Beijing codes confirmed by upstream. Same-code distinct categories are a synthetic boundary.
    values = (
        event("920092.BJ", "Z", swing=Decimal("7.20")),
        event("920092.BJ", "U"),
        event("920564.BJ", "Z"),
    )
    downloader, _, _, _ = build(lambda *_: values, definition=LIMIT_LIST_D_CONTRACT)
    rows, _ = download_day(DAY, downloader_factory=lambda: downloader)
    assert [
        (row["ts_code"], row["limit"], row["swing"], row["limit_amount"])
        for row in rows
    ] == [
        ("920092.BJ", "Z", Decimal("7.20"), None),
        ("920092.BJ", "U", None, None),
        ("920564.BJ", "Z", None, None),
    ]


def test_structural_empty_is_pending_but_missing_fields_are_errors():
    downloader, _, _, _ = build(definition=LIMIT_LIST_D_CONTRACT)
    with pytest.raises(LimitListPending, match="待发布"):
        download_day(DAY, downloader_factory=lambda: downloader)
    downloader, _, _, _ = build(
        lambda *_: SourcePage(FIELDS[:-1], ()),
        definition=LIMIT_LIST_D_CONTRACT,
    )
    with pytest.raises(LimitListError, match="缺少合同字段"):
        download_day(DAY, downloader_factory=lambda: downloader)


@pytest.mark.parametrize(
    "bad",
    [
        [event("920092.BJ")] * 2,
        [event("920092.BJ", swing=Decimal("7.20001"))],
        [("20261201", *event("920092.BJ")[1:])],
    ],
)
def test_invalid_events_are_rejected(bad):
    downloader, _, _, _ = build(lambda *_: bad, definition=LIMIT_LIST_D_CONTRACT)
    with pytest.raises(LimitListError):
        download_day(DAY, downloader_factory=lambda: downloader)


def test_cancelled_before_request_does_not_acquire_source():
    with pytest.raises(InterruptedError):
        download_day(
            DAY,
            cancelled=lambda: True,
            downloader_factory=lambda: pytest.fail("已取消不得初始化下载器"),
        )
