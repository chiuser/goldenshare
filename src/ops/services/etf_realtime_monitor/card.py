"""Render a selected ETF notification as a Feishu JSON 2.0 card."""

from fractions import Fraction
from statistics import median

from .decisions import SINGLE_FIRST, TOTAL_FIRST, TOTAL_REPEAT, TOTAL_UPGRADE, Message, Signal
from .rules import Metric, MinuteEvaluation


def _markdown(content: str, *, text_size: str = "normal") -> dict:
    return {"tag": "markdown", "content": content, "text_size": text_size}


def _money(value: Fraction) -> str:
    if abs(value) >= 100_000_000:
        return f"{value / 100_000_000:.2f} 亿元"
    return f"{value / 10_000:.2f} 万元"


def _turnover(metric: Metric) -> str:
    fields = []
    if metric.amount is not None:
        fields.append(f"成交额 {_money(metric.amount)}")
    if metric.excess is not None:
        fields.append(f"较基准多成交 {_money(metric.excess)}")
    return " · ".join(fields)


def _evidence(label: str, metric: Metric) -> str:
    fields = [f"**{label}**", _turnover(metric) if metric.amount is not None else "成交额未齐"]
    if metric.baseline is not None:
        fields.append(f"基准 {_money(metric.baseline)}")
    if metric.multiple is not None:
        fields.append(f"倍数 {metric.multiple:.2f}")
    return " · ".join(filter(None, fields))


def _headline_multiple(multiple: Fraction) -> dict:
    return {
        "tag": "column_set",
        "horizontal_spacing": "4px",
        "columns": [
            {"tag": "column", "width": "auto", "vertical_align": "bottom", "elements": [value]}
            for value in (_markdown(f"**{multiple:.2f}**", text_size="heading-2"),
                          _markdown("×", text_size="notation"))
        ],
    }


def _repeat_evidence(minute: int, previous_totals: tuple[tuple[int, Metric], ...]) -> str:
    ratios = [metric.multiple for _, metric in previous_totals]
    excesses = [metric.excess for _, metric in previous_totals]
    if (tuple(slot for slot, _ in previous_totals) != tuple(range(minute - 3, minute))
            or None in ratios or None in excesses):
        raise ValueError("总量显著再放量需要冻结的前 3 分钟总量证据")
    return (f"**前 3 分钟** · 倍数中位数 {median(ratios):.2f}"
            f" · 多成交额中位数 {_money(median(excesses))}")


def render_card(
    message: Message,
    evaluation: MinuteEvaluation,
    *,
    previous_totals: tuple[tuple[int, Metric], ...] = (),
    replay: bool = False,
) -> dict:
    kinds = {candidate.kind for candidate in message.candidates}
    signals = {(signal.code, signal.window): signal
               for candidate in message.candidates for signal in candidate.signals}
    details = []
    if message.level == "总量异动":
        tag = next(kind for kind in (TOTAL_REPEAT, TOTAL_UPGRADE, TOTAL_FIRST) if kind in kinds)
        headline, metric = "14 只 ETF 合计 · 1 分钟", evaluation.total
        details.append(_evidence(headline, metric))
    else:
        tag = SINGLE_FIRST if message.level == "单只异动" and SINGLE_FIRST in kinds else message.level
        primary: Signal = max(
            (signal for (code, window), signal in signals.items()
             if window == 1 or (code, 1) not in signals),
            key=lambda signal: signal.metric.excess,
        )
        headline = f"{primary.code} · {primary.window} 分钟"
        metric = primary.metric

    elements = [_markdown(f"**{headline}**")]
    if metric.multiple is not None:
        elements.append(_headline_multiple(metric.multiple))
    elements.append(_markdown(_turnover(metric)))

    for group, codes, synchronized in message.signature[1]:
        group_title = f"**{group}**"
        if synchronized:
            group_title += " · 同指数同步放量"
        if codes:
            elements.append(_markdown(f"{group_title}\n{'、'.join(codes)}"))
        elif group in message.contributors:
            elements.append(_markdown(f"{group_title}\n主要贡献 ETF {message.contributors[group]}"))
        else:
            elements.append(_markdown(group_title))
        details.append(_evidence(f"{group}合计 · 1 分钟", evaluation.groups[group]))
        for code in codes:
            for window in (1, 3):
                signal = signals.get((code, window))
                if signal is not None:
                    details.append(_evidence(f"{code} · {window} 分钟", signal.metric))
    if tag == TOTAL_REPEAT:
        details.append(_repeat_evidence(message.minute, previous_totals))
    elements.append({
        "tag": "collapsible_panel",
        "expanded": False,
        "header": {"title": {"tag": "plain_text", "content": "明细"}},
        "elements": [_markdown(detail) for detail in details],
    })

    hours, minutes = divmod(message.minute, 60)
    subtitle = f"{evaluation.input.day.isoformat()} {hours:02d}:{minutes:02d} 北京时间"
    if replay:
        subtitle = f"回放 · {subtitle}"
    return {
        "schema": "2.0",
        "config": {"update_multi": True},
        "header": {
            "title": {"tag": "plain_text", "content": "国家队ETF实时监控"},
            "subtitle": {"tag": "plain_text", "content": subtitle},
            "text_tag_list": [
                {"tag": "text_tag", "text": {"tag": "plain_text", "content": tag}, "color": "blue"},
            ],
        },
        "body": {"elements": elements},
    }
