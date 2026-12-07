from datetime import date
from fractions import Fraction
import json

import pytest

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
from src.ops.services.etf_realtime_monitor.rules import Metric, MinuteEvaluation, MinuteInput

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
        {},
        {
            CSI_300: _metric(100_000_000, 25_000_000),
            CSI_500: _metric(150_000_000, 30_000_000),
            CSI_1000: _metric(75_000_000, 30_000_000),
        },
        {},
        _metric(360_000_000, 60_000_000),
    )


def _candidate(kind, groups, *signals):
    return Candidate(kind, "2026-11-27/PM/13:07", groups,
                     tuple(dict.fromkeys(signal.code for signal in signals)), signals)


def _label(card):
    return card["header"]["text_tag_list"][0]["text"]["content"]


@pytest.mark.parametrize(("kind", "expected_label"), [
    (SINGLE_FIRST, "单只首报"), (ORDINARY, "单只异动"),
])
def test_single_card_uses_trigger_window_and_smaller_multiple_suffix(kind, expected_label):
    first = Signal(A, 1, _metric(60_000_000, 10_000_000))
    rolling = Signal(A, 3, _metric(100_000_000, 30_000_000))
    message = Message(MINUTE, ("单只异动", ((CSI_300, (A,), False),)),
                      (_candidate(kind, (CSI_300,), first, rolling),), {})
    card = render_card(message, _evaluation(), replay=True)

    assert card["header"]["title"]["content"] == "国家队ETF实时监控"
    assert card["header"]["subtitle"]["content"] == "回放 · 2026-11-27 13:07 北京时间"
    assert _label(card) == expected_label
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**510300.SH · 1 分钟**"
    assert [(item["elements"][0]["content"], item["elements"][0]["text_size"])
            for item in elements[1]["columns"]] == [("**6.00**", "heading-2"), ("×", "notation")]
    assert "成交额 6000.00 万元" in elements[2]["content"]
    detail = elements[-1]
    assert detail["tag"] == "collapsible_panel" and detail["expanded"] is False
    assert detail["header"]["title"]["content"] == "明细"
    evidence = [item["content"] for item in detail["elements"]]
    assert any("510300.SH · 1 分钟" in line and "基准 1000.00 万元" in line for line in evidence)
    assert any("510300.SH · 3 分钟" in line and "1.00 亿元" in line for line in evidence)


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
    card = render_card(message, _evaluation())

    assert _label(card) == "指数异动"
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**512500.SH · 1 分钟**"
    assert [element["content"] for element in elements[3:-1]] == [
        "**沪深300** · 同指数同步放量\n510300.SH、510310.SH",
        "**中证500** · 同指数同步放量\n510500.SH、512500.SH",
    ]
    assert sum("510310.SH · 1 分钟" in element["content"] for element in elements[-1]["elements"]) == 1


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
            render_card(message, _evaluation(), previous_totals=previous[1:])

    card = render_card(message, _evaluation(), previous_totals=previous)
    assert _label(card) == expected_label
    elements = card["body"]["elements"]
    assert elements[0]["content"] == "**14 只 ETF 合计 · 1 分钟**"
    assert "成交额 3.60 亿元" in elements[2]["content"]
    assert "主要贡献 ETF 512100.SH" in elements[4]["content"]
    history = [item["content"] for item in elements[-1]["elements"] if "前 3 分钟" in item["content"]]
    assert history == (["**前 3 分钟** · 倍数中位数 3.00 · 多成交额中位数 1.20 亿元"]
                       if kind == TOTAL_REPEAT else [])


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
