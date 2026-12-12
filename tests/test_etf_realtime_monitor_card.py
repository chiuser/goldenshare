from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
import json

import pytest

from src.foundation.realtime.etf_rt_min import EtfMinuteBar
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.services.etf_realtime_monitor.baseline import MonitorSpec
from src.ops.services.etf_realtime_monitor.card import render_card
from src.ops.services.etf_realtime_monitor.decisions import (
    INDEX_UPGRADE,
    ORDINARY,
    SINGLE_FIRST,
    TOTAL_FIRST,
    TOTAL_REPEAT,
    TOTAL_UPGRADE,
    Candidate,
    Message,
    Signal,
)
from src.ops.services.etf_realtime_monitor.feishu import build_webhook_body, classify_webhook_receipt
from src.ops.services.etf_realtime_monitor.rules import Metric, MinuteEvaluation, MinuteInput, Sync
from tests.test_realtime_etf_rt_min import configure_realtime_watchlist

DAY = date(2026, 11, 27)
MINUTE = 13 * 60 + 7
CSI_300 = "沪深300"
CSI_500 = "中证500"
CSI_1000 = "中证1000"
A, B, C, D = "510300.SH", "510310.SH", "510500.SH", "512500.SH"


def _metric(amount: int, baseline: int) -> Metric:
    return Metric("hit", "thresholds_met", Fraction(amount), Fraction(baseline), Fraction(0))


def _evaluation() -> MinuteEvaluation:
    return MinuteEvaluation(
        MinuteInput(DAY, MINUTE, {}, {}),
        (A, B, C, D),
        {},
        {"512100.SH": {1: _metric(50_000_000, 20_000_000)}},
        {
            CSI_300: _metric(100_000_000, 25_000_000),
            CSI_500: _metric(150_000_000, 30_000_000),
            CSI_1000: _metric(75_000_000, 30_000_000),
        },
        {CSI_300: Sync("hit", ((A, B),)), CSI_500: Sync("hit", ((C, D),)),
         CSI_1000: Sync("miss", ())},
        _metric(360_000_000, 60_000_000),
    )


def _candidate(kind, groups, *signals):
    return Candidate(kind, "2026-11-27/PM/13:07", groups,
                     tuple(dict.fromkeys(signal.code for signal in signals)), signals)


def _minute_bars(closes):
    end = datetime(2026, 11, 27, 13, 7, tzinfo=CN_TIMEZONE)
    return {
        code: EtfMinuteBar(
            DAY, code, "1min", end, Decimal("4"), Decimal(close) if close is not None else None,
            None, None, None, Decimal("60000000"), end, end,
        )
        for code, close in closes.items()
    }


COLOR_CASES = (
    ("单只上涨", "单只异动", ((CSI_300, (A,), False),), {A: "4.01", B: "3.99"}, "red"),
    ("指数内两只 ETF 全跌", "指数异动", ((CSI_300, (A, B), True),), {A: "3.98", B: "3.99"}, "green"),
    ("合卡涨跌混合", "单只异动", ((CSI_300, (A,), False), (CSI_500, (C,), False)),
     {A: "4.01", C: "3.99"}, "grey"),
    ("单只平盘", "单只异动", ((CSI_300, (A,), False),), {A: "4"}, "grey"),
    ("单只缺收盘价", "单只异动", ((CSI_300, (A,), False),), {A: None}, "grey"),
    ("总量异动｜入选 ETF 全涨", "总量异动",
     ((CSI_300, (A, B), True), (CSI_500, (C,), False), (CSI_1000, (), False)),
     {A: "4.01", B: "4.02", C: "4.03"}, "blue"),
)


def _render_color_case(level, groups, closes):
    kind = {"单只异动": SINGLE_FIRST, "指数异动": INDEX_UPGRADE, "总量异动": TOTAL_FIRST}[level]
    signals = tuple(Signal(code, 1, _metric(60_000_000, 10_000_000))
                    for _, codes, _ in groups for code in codes)
    candidate = _candidate(kind, tuple(group for group, _, _ in groups), *signals)
    contributors = {CSI_1000: "512100.SH"} if level == "总量异动" else {}
    message = Message(MINUTE, (level, groups), (candidate,), contributors)
    return render_card(message, _evaluation(), watchlist_count=14, minute_bars=_minute_bars(closes))


@pytest.mark.parametrize(("label", "level", "groups", "closes", "color"), COLOR_CASES,
                         ids=[case[0] for case in COLOR_CASES])
def test_color_follows_triggered_etfs_for_the_whole_card(label, level, groups, closes, color):
    card = _render_color_case(level, groups, closes)
    tag_color = "neutral" if color == "grey" else color
    assert card["header"]["template"] == color, label
    assert card["header"]["text_tag_list"][0]["color"] == tag_color
    assert _label(card) == {"单只异动": "单只首报", "指数异动": "指数异动", "总量异动": "总量首报"}[level]
    for panel in card["body"]["elements"][3:-1]:
        title, _, values = _group_text(panel)
        assert f"color='{tag_color}'" in title
        assert f"color='{color}'" in values or "主要贡献" in values


def _label(card):
    return card["header"]["text_tag_list"][0]["text"]["content"]


def _details(card):
    panel = card["body"]["elements"][-1]
    return [tuple(column["elements"][0]["content"] for column in row["columns"])
            for row in panel["elements"][0]["columns"][0]["elements"]]


def _group_text(panel):
    assert panel["tag"] == "column_set" and panel["background_style"] == "grey"
    assert "padding" not in panel
    title, rows = panel["columns"][0]["elements"]
    left, right = (column["elements"][0] for column in rows["columns"])
    assert right["text_align"] == "right"
    return title["content"], left["content"], right["content"]


@pytest.mark.parametrize(("kind", "expected_label"), [
    (SINGLE_FIRST, "单只首报"), (ORDINARY, "单只异动"),
])
def test_single_card_uses_trigger_window_and_smaller_multiple_suffix(kind, expected_label):
    first = Signal(A, 1, _metric(60_000_000, 10_000_000))
    rolling = Signal(A, 3, _metric(100_000_000, 30_000_000))
    message = Message(MINUTE, ("单只异动", ((CSI_300, (A,), False),)),
                      (_candidate(kind, (CSI_300,), first, rolling),), {})
    card = render_card(message, _evaluation(), watchlist_count=14, minute_bars=_minute_bars({A: "4.01"}), replay=True)

    assert card["header"]["title"]["content"] == "【回放】国家队ETF实时监控"
    assert card["header"]["subtitle"]["content"] == "2026-11-27 13:07 · 北京时间"
    assert card["header"]["template"] == card["header"]["text_tag_list"][0]["color"] == "red"
    assert _label(card) == expected_label
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**510300.SH · 沪深300**"
    assert elements[1]["content"] == "单只 1 分钟成交额异常放大"
    metrics = elements[2]
    assert metrics["flex_mode"] == "bisect" and metrics["background_style"] == "grey"
    assert "padding" not in metrics
    assert [column["padding"] for column in metrics["columns"]] == ["8px 8px 8px 8px"] * 2
    multiple, amount = (column["elements"] for column in metrics["columns"])
    assert multiple[1]["content"] == "放量倍数"
    assert [(column["elements"][0]["content"], column["elements"][0]["text_size"])
            for column in multiple[0]["columns"]] == [
        ("**<font color='red'>6.00</font>**", "heading-1"), ("<font color='red'>×</font>", "notation"),
    ]
    assert amount[0]["content"] == "**<font color='red'>6000.00 万</font>**"
    assert amount[0]["text_size"] == "heading-1"
    assert amount[1]["content"] == "1 分钟成交额"
    assert _group_text(elements[3]) == (
        "<text_tag color='red'>沪深300</text_tag>", A, "**<font color='red'>6.00</font>**×",
    )
    detail = elements[-1]
    assert detail["tag"] == "collapsible_panel" and detail["expanded"] is False
    assert "数据明细" in detail["header"]["title"]["content"]
    assert detail["header"]["icon"]["token"] == "down-small-ccm_outlined"
    assert detail["header"]["padding"] == "8px 12px 8px 12px"
    assert "padding" not in detail["elements"][0]
    assert _details(card) == [
        ("同窗口历史基准", "**1000.00 万元**"), ("多成交额", "**5000.00 万元**"),
        ("14 只合计倍数", "**6.00×**"), ("510300.SH · 1 分钟成交额", "**6000.00 万元**"),
        ("510300.SH · 3 分钟成交额", "**1.00 亿元**"),
    ]


def test_two_index_groups_share_one_card_and_evidence_is_not_duplicated():
    first, second, third, fourth = (
        Signal(code, 1, _metric(amount, 10_000_000))
        for code, amount in zip((A, B, C, D), (40_000_000, 60_000_000, 70_000_000, 80_000_000), strict=True)
    )
    candidates = (_candidate(INDEX_UPGRADE, (CSI_300,), first, second),
                  _candidate(INDEX_UPGRADE, (CSI_500,), third, fourth),
                  _candidate(ORDINARY, (CSI_300,), second))
    message = Message(MINUTE, ("指数异动", ((CSI_300, (A, B), True), (CSI_500, (C, D), True))),
                      candidates, {})
    card = render_card(message, _evaluation(), watchlist_count=14,
                       minute_bars=_minute_bars({A: "3.99", B: "3.98", C: "3.97", D: "3.96"}))

    assert _label(card) == "指数异动"
    assert card["header"]["template"] == card["header"]["text_tag_list"][0]["color"] == "green"
    assert card["header"]["title"]["content"] == "国家队ETF实时监控"
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**沪深300两只 ETF 同步放量**"
    assert [column["elements"][1]["content"] for column in elements[2]["columns"]] == [A, B]
    assert [_group_text(element) for element in elements[3:-1]] == [
        ("<text_tag color='green'>沪深300</text_tag> **同步放量**", "510300.SH<br>510310.SH",
         "**<font color='green'>4.00</font>**×<br>**<font color='green'>6.00</font>**×"),
        ("<text_tag color='green'>中证500</text_tag> **同步放量**", "510500.SH<br>512500.SH",
         "**<font color='green'>7.00</font>**×<br>**<font color='green'>8.00</font>**×"),
    ]
    rows = dict(_details(card))
    assert rows["沪深300同步 ETF 倍数之比"] == "**1.50×**"
    assert len(rows) == len(_details(card)) == 5
    assert rows["510310.SH · 1 分钟成交额"] == "**6000.00 万元**"


def test_index_without_sync_marks_rolling_signal_and_does_not_claim_synchronization():
    first = Signal(A, 1, _metric(60_000_000, 10_000_000))
    second = Signal(B, 3, _metric(120_000_000, 50_000_000))
    message = Message(MINUTE, ("指数异动", ((CSI_300, (A, B), False),)),
                      (_candidate(ORDINARY, (CSI_300,), first, second),), {})
    card = render_card(message, _evaluation(), watchlist_count=14, minute_bars=_minute_bars({A: "4.01", B: "4.01"}))
    assert card["header"]["template"] == "red"
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**沪深300两只 ETF 放量**"
    assert elements[2]["columns"][1]["elements"][1]["content"] == "510310.SH · 3 分钟"
    assert _group_text(elements[3]) == (
        "<text_tag color='red'>沪深300</text_tag>", "510300.SH<br>510310.SH · 3 分钟",
        "**<font color='red'>6.00</font>**×<br>**<font color='red'>2.40</font>**×",
    )
    assert dict(_details(card))["510310.SH · 3 分钟成交额"] == "**1.20 亿元**"


@pytest.mark.parametrize(("kind", "expected_label"), [
    (TOTAL_FIRST, "总量首报"), (TOTAL_UPGRADE, "首次总量升级"), (TOTAL_REPEAT, "总量显著再放量"),
])
def test_total_card_keeps_index_and_contributor_details(kind, expected_label):
    signals = (Signal(A, 1, _metric(40_000_000, 10_000_000)), Signal(B, 1, _metric(60_000_000, 10_000_000)))
    message = Message(
        MINUTE,
        ("总量异动", ((CSI_300, (A, B), True), (CSI_1000, (), False))),
        (_candidate(kind, (CSI_300, CSI_1000), *signals),),
        {CSI_1000: "512100.SH"},
    )
    previous = (
        (MINUTE - 3, _metric(160_000_000, 40_000_000)),
        (MINUTE - 2, _metric(100_000_000, 50_000_000)),
        (MINUTE - 1, _metric(180_000_000, 60_000_000)),
    )
    if kind == TOTAL_REPEAT:
        with pytest.raises(ValueError, match="前 3 分钟"):
            render_card(message, _evaluation(), watchlist_count=14, previous_totals=previous[1:])

    card = render_card(message, _evaluation(), watchlist_count=14, previous_totals=previous)
    assert _label(card) == expected_label
    assert card["header"]["template"] == card["header"]["text_tag_list"][0]["color"] == "blue"
    elements = card["body"]["elements"]
    expected_headline = "沪深300两只 ETF 同步放量" if kind == TOTAL_REPEAT else "3 个指数成交额过线"
    assert elements[0]["content"] == f"**{expected_headline}**"
    assert elements[1]["content"] == "14 只 ETF 合计成交 3.60 亿元"
    multiple, excess = (item["elements"] for item in elements[2]["columns"])
    assert multiple[1]["content"] == "总量倍数"
    assert "6.00" in multiple[0]["columns"][0]["elements"][0]["content"]
    assert "+3.00 亿" in excess[0]["content"]
    assert excess[1]["content"] == "多成交额"
    assert _group_text(elements[4]) == (
        "<text_tag color='blue'>中证1000</text_tag>", "512100.SH", "<font color='grey'>主要贡献</font>",
    )
    detail = dict(_details(card))
    assert detail["14 只 ETF 成交额"] == "**3.60 亿元**"
    assert detail["14 只同分钟历史基准"] == "**6000.00 万元**"
    assert detail["512100.SH · 1 分钟成交额"] == "**5000.00 万元**"
    history = [(label, value) for label, value in detail.items() if "前 3 分钟" in label]
    assert history == ([
        ("前 3 分钟倍数中位数", "**3.00×**"),
        ("前 3 分钟多成交额中位数", "**1.20 亿元**"),
        ("较前 3 分钟", "**倍数 +100% / 多成交额 +150%**"),
    ] if kind == TOTAL_REPEAT else [])


@pytest.mark.parametrize("count", [14, 16])
def test_total_card_with_all_codes_and_both_trigger_windows_fits_webhook(count, tmp_path, monkeypatch):
    if count == 16:
        configure_realtime_watchlist(monkeypatch, tmp_path, start=DAY)
    spec = MonitorSpec.load(DAY)
    assert len(spec.codes) == count
    groups = tuple((group, members, False) for group, members in spec.groups)
    signals = tuple(Signal(code, window, _metric(123_400_000, 10_000_000))
                    for code in spec.codes for window in (1, 3))
    message = Message(MINUTE, ("总量异动", groups),
                      (_candidate(TOTAL_REPEAT, tuple(group for group, _ in spec.groups), *signals),), {})
    previous = tuple((slot, _metric(120_000_000, 60_000_000)) for slot in range(MINUTE - 3, MINUTE))
    card = render_card(message, _evaluation(), watchlist_count=count, previous_totals=previous)
    assert len(_details(card)) == 2 * count + 5
    assert dict(_details(card))[f"{count} 只同分钟历史基准"] == "**6000.00 万元**"
    assert card["body"]["elements"][1]["content"] == f"{count} 只 ETF 合计成交 3.60 亿元"
    assert len(build_webhook_body(card, timestamp=1717040000, secret="secret")) <= 20_000


def test_webhook_signs_and_checks_the_entire_utf8_body():
    body = build_webhook_body({"标题": "国家队ETF实时监控"}, timestamp=1717040000, secret="secret")
    assert json.loads(body) == {
        "timestamp": "1717040000",
        "sign": "Z3crSkklA8UfQNgJeDck5szvUcIqfhb9lzQdsmWatkU=",
        "msg_type": "interactive",
        "card": {"标题": "国家队ETF实时监控"},
    }
    assert "国家队".encode() in body
    overhead = len(build_webhook_body({"text": ""}, timestamp=1717040000, secret="secret"))
    chars, remainder = divmod(20_000 - overhead, len("字".encode()))
    boundary = "字" * chars + "a" * remainder
    assert len(build_webhook_body({"text": boundary}, timestamp=1717040000, secret="secret")) == 20_000
    with pytest.raises(ValueError, match="20001 字节"):
        build_webhook_body({"text": boundary + "a"}, timestamp=1717040000, secret="secret")


@pytest.mark.parametrize(("http_status", "body", "status", "code", "retryable"), [
    (200, b'{"code":0}', "accepted", 0, False),
    (200, b'{"code":9499}', "known_failure", 9499, False),
    (200, b'{"code":19021}', "known_failure", 19021, False),
    (200, b'{"code":11232}', "known_failure", 11232, True),
    (200, b'{"code":99000}', "unknown", 99000, False),
    (None, b'', "unknown", None, False),
    (200, b'{', "unknown", None, False),
    (200, b'{"StatusCode":0}', "unknown", None, False),
    (200, b'{"code":false}', "unknown", None, False),
    (500, b'{"code":0}', "unknown", None, False),
])
def test_webhook_receipt_classification(http_status, body, status, code, retryable):
    receipt = classify_webhook_receipt(http_status, body)
    assert (receipt.status, receipt.code, receipt.retryable) == (status, code, retryable)
