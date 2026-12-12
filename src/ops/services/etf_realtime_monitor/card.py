"""Render a selected ETF notification as a Feishu JSON 2.0 card."""

from collections.abc import Mapping
from fractions import Fraction
from statistics import median

from src.foundation.realtime.etf_rt_min import EtfMinuteBar

from .decisions import SINGLE_FIRST, TOTAL_FIRST, TOTAL_REPEAT, TOTAL_UPGRADE, Message
from .rules import Metric, MinuteEvaluation


def _markdown(content: str, *, text_size: str = "normal") -> dict:
    return {"tag": "markdown", "content": content, "text_size": text_size}


def _money(value: Fraction | None, *, signed: bool = False) -> str:
    if value is None:
        return "—"
    divisor, unit = (100_000_000, "亿元") if abs(value) >= 100_000_000 else (10_000, "万元")
    number = format(value / divisor, "+.2f" if signed else ".2f")
    return f"{number} {unit}"


def _multiple(value: Fraction | None) -> str:
    return f"{value:.2f}×" if value is not None else "—"


def _column(*elements: dict, weight: int = 1) -> dict:
    return {"tag": "column", "width": "weighted", "weight": weight, "elements": list(elements)}


def _headline_value(value: str, color: str) -> dict:
    if not value.endswith("×"):
        return _markdown(f"**<font color='{color}'>{value}</font>**", text_size="heading-1")
    return {
        "tag": "column_set",
        "horizontal_spacing": "2px",
        "columns": [
            {"tag": "column", "width": "auto", "vertical_align": "bottom", "elements": [value]}
            for value in (_markdown(f"**<font color='{color}'>{value[:-1]}</font>**", text_size="heading-1"),
                          _markdown(f"<font color='{color}'>×</font>", text_size="notation"))
        ],
    }


def _headlines(items: tuple[tuple[str, str], tuple[str, str]], color: str) -> dict:
    return {
        "tag": "column_set",
        "flex_mode": "bisect",
        "background_style": "grey",
        "horizontal_spacing": "8px",
        "columns": [
            _column(_headline_value(value, color), _markdown(label, text_size="notation"))
            | {"padding": "8px 8px 8px 8px"}
            for label, value in items
        ],
    }


def _detail_row(label: str, value: str) -> dict:
    return {
        "tag": "column_set",
        "horizontal_spacing": "8px",
        "columns": [
            _column(_markdown(label, text_size="notation"), weight=3),
            _column(_markdown(f"**{value}**", text_size="notation") | {"text_align": "right"}, weight=2),
        ],
    }


def _group_panel(group: str, color: str, synchronized: bool, rows: list[tuple[str, str]]) -> dict:
    title = f"<text_tag color='{color}'>{group}</text_tag>"
    if synchronized:
        title += " **同步放量**"
    elements = [_markdown(title)]
    if rows:
        labels, multiples = zip(*rows)
        elements.append({
            "tag": "column_set",
            "horizontal_spacing": "8px",
            "columns": [
                _column(_markdown("<br>".join(labels)), weight=3),
                _column(_markdown("<br>".join(multiples)) | {"text_align": "right"}, weight=2),
            ],
        })
    return {
        "tag": "column_set",
        "background_style": "grey",
        "columns": [_column(*elements) | {"padding": "8px 12px 8px 12px"}],
    }


def _direction_color(codes: tuple[str, ...], minute_bars: Mapping[str, EtfMinuteBar]) -> str:
    colors = set()
    for code in codes:
        bar = minute_bars.get(code)
        if bar is None or bar.open is None or bar.close is None or bar.close == bar.open:
            return "grey"
        colors.add("red" if bar.close > bar.open else "green")
    return colors.pop() if len(colors) == 1 else "grey"


def _repeat_details(
    minute: int, current: Metric, previous_totals: tuple[tuple[int, Metric], ...],
) -> list[tuple[str, str]]:
    ratios = [metric.multiple for _, metric in previous_totals]
    excesses = [metric.excess for _, metric in previous_totals]
    if (tuple(slot for slot, _ in previous_totals) != tuple(range(minute - 3, minute))
            or None in ratios or None in excesses):
        raise ValueError("总量显著再放量需要冻结的前 3 分钟总量证据")
    ratio, excess = median(ratios), median(excesses)
    details = [("前 3 分钟倍数中位数", _multiple(ratio)), ("前 3 分钟多成交额中位数", _money(excess))]
    changes = [f"{label} {value / reference - 1:+.0%}"
               for label, value, reference in (("倍数", current.multiple, ratio), ("多成交额", current.excess, excess))
               if reference > 0]
    if changes:
        details.append(("较前 3 分钟", " / ".join(changes)))
    return details


def _selected_pairs(message: Message, evaluation: MinuteEvaluation) -> dict[str, tuple[str, str]]:
    pairs = {}
    for group, codes, synchronized in message.signature[1]:
        if synchronized:
            for pair in evaluation.synchronization[group].pairs:
                if all(code in codes for code in pair):
                    pairs[group] = pair
                    break
    return pairs


def _detail_panel(rows: list[tuple[str, str]]) -> dict:
    return {
        "tag": "collapsible_panel",
        "expanded": False,
        "padding": "4px 8px 8px 8px",
        "border": {"color": "grey-300", "corner_radius": "8px"},
        "header": {
            "title": _markdown("**<font color='blue'>数据明细</font>**"),
            "padding": "8px 12px 8px 12px",
            "icon": {"tag": "standard_icon", "token": "down-small-ccm_outlined", "size": "16px 16px"},
            "icon_position": "right",
        },
        "elements": [{
            "tag": "column_set",
            "background_style": "grey",
            "columns": [_column(*(_detail_row(label, value) for label, value in rows))
                        | {"padding": "4px 8px 4px 8px"}],
        }],
    }


def render_card(
    message: Message,
    evaluation: MinuteEvaluation,
    *,
    watchlist_count: int,
    previous_totals: tuple[tuple[int, Metric], ...] = (),
    minute_bars: Mapping[str, EtfMinuteBar] | None = None,
    replay: bool = False,
) -> dict:
    kinds = {candidate.kind for candidate in message.candidates}
    signals = {(signal.code, signal.window): signal
               for candidate in message.candidates for signal in candidate.signals}
    preferred = {code: signal for (code, _), signal in signals.items()}
    preferred.update({code: signal for (code, window), signal in signals.items() if window == 1})
    groups = message.signature[1]
    pairs = _selected_pairs(message, evaluation)
    pair = next(iter(pairs.items()), None)
    color = "blue" if message.level == "总量异动" else _direction_color(tuple(preferred), minute_bars or {})
    tag_color = "neutral" if color == "grey" else color
    details: list[tuple[str, str]] = []
    if message.level == "总量异动":
        tag = next(kind for kind in (TOTAL_REPEAT, TOTAL_UPGRADE, TOTAL_FIRST) if kind in kinds)
        metric = evaluation.total
        count = sum(metric.status == "hit" for metric in evaluation.groups.values())
        headline = f"{pair[0]}两只 ETF 同步放量" if tag == TOTAL_REPEAT and pair else f"{count} 个指数成交额过线"
        intro = f"{watchlist_count} 只 ETF 合计成交 {_money(metric.amount)}"
        item_a = ("总量倍数", _multiple(metric.multiple))
        item_b = ("多成交额", _money(metric.excess, signed=True).removesuffix("元"))
        details.extend([
            (f"{watchlist_count} 只 ETF 成交额", _money(metric.amount)),
            (f"{watchlist_count} 只同分钟历史基准", _money(metric.baseline)),
        ])
        if tag == TOTAL_REPEAT:
            details.extend(_repeat_details(message.minute, metric, previous_totals))
    elif message.level == "指数异动":
        tag = message.level
        if pair:
            group, codes = pair
            first, second = (signals[code, 1] for code in codes)
            headline = f"{group}两只 ETF 同步放量"
            lower, upper = sorted((first.metric.multiple, second.metric.multiple))
            details.append((f"{group}同步 ETF 倍数之比", _multiple(upper / lower)))
        else:
            group, codes, _ = next(item for item in groups if len(item[1]) >= 2)
            first, second = (preferred[code] for code in codes[:2])
            headline = f"{group}两只 ETF 放量"
        intro = "同指数 ETF 成交额异动"
        if sum(len(codes) for _, codes, _ in groups) > 2:
            intro = "同分钟的其他异动一并列出"
        item_a, item_b = tuple(
            (signal.code + (" · 3 分钟" if signal.window == 3 else ""), _multiple(signal.metric.multiple))
            for signal in (first, second)
        )
    else:
        tag = SINGLE_FIRST if SINGLE_FIRST in kinds else message.level
        primary = max(preferred.values(), key=lambda signal: signal.metric.excess)
        group = next(name for name, codes, _ in groups if primary.code in codes)
        headline = f"{primary.code} · {group}"
        intro = f"单只 {primary.window} 分钟成交额异常放大"
        item_a = ("放量倍数", _multiple(primary.metric.multiple))
        item_b = (f"{primary.window} 分钟成交额", _money(primary.metric.amount).removesuffix("元"))
        details.extend(
            [("同窗口历史基准", _money(primary.metric.baseline)),
             ("多成交额", _money(primary.metric.excess)),
             (f"{watchlist_count} 只合计倍数", _multiple(evaluation.total.multiple))]
        )

    elements = [_markdown(f"**{headline}**", text_size="heading"),
                _markdown(intro, text_size="notation"), _headlines((item_a, item_b), color)]
    for group, codes, _ in groups:
        rows = []
        for code in codes:
            signal = preferred[code]
            label = f"{code} · 3 分钟" if signal.window == 3 else code
            multiple = f"**<font color='{color}'>{signal.metric.multiple:.2f}</font>**×"
            rows.append((label, multiple))
            for window in (1, 3):
                if (code, window) in signals:
                    metric = signals[code, window].metric
                    details.append((f"{code} · {window} 分钟成交额", _money(metric.amount)))
        if group in message.contributors:
            code = message.contributors[group]
            rows.append((code, "<font color='grey'>主要贡献</font>"))
            details.append((f"{code} · 1 分钟成交额", _money(evaluation.single[code][1].amount)))
        elements.append(_group_panel(group, tag_color, group in pairs, rows))
    elements.append(_detail_panel(details))

    hours, minutes = divmod(message.minute, 60)
    return {
        "schema": "2.0",
        "config": {"update_multi": True},
        "header": {
            "template": color,
            "title": {"tag": "plain_text", "content": ("【回放】" if replay else "") + "国家队ETF实时监控"},
            "subtitle": {"tag": "plain_text",
                         "content": f"{evaluation.input.day.isoformat()} {hours:02d}:{minutes:02d} · 北京时间"},
            "text_tag_list": [
                {"tag": "text_tag", "text": {"tag": "plain_text", "content": tag}, "color": tag_color},
            ],
        },
        "body": {"padding": "12px", "vertical_spacing": "8px", "elements": elements},
    }
