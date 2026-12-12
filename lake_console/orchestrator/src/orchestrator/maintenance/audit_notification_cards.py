"""Feishu card layout and display data for the local daily audit."""

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from orchestrator.defs.daily_data_audit.registry import SHANGHAI

TITLES = {
    "overdue": ("超期未更新", "orange"),
    "gap": ("确认缺口", "red"),
    "manual_review": ("待人工确认", "blue"),
    "not_generated": ("日报未生成", "purple"),
    "unavailable": ("日报暂无法核实", "purple"),
    "recovered": ("已恢复", "green"),
    "combined": ("同日异常汇总", "grey"),
}
FOLLOW_UP = {
    "overdue": "在本机核对原作业和数据源。",
    "gap": "在本机数据审计核对缺口明细和检查依据。",
    "manual_review": "在本机数据审计核对待确认事项。",
    "not_generated": "先核对日报调度和本机 DG 服务状态。",
    "unavailable": "先核对本机 DG 服务，再查看当日日报。",
    "recovered": "在本机数据审计查看当日复验结果。",
    "combined": "在本机数据审计按业务日和数据集核对。",
}
REPORT_ASSET = "daily_data_audit_summary_job"


@dataclass(frozen=True)
class CardNotice:
    subject: str
    detail: str = ""
    fields: dict[str, str] = field(default_factory=dict)

    def encode(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def decode(cls, text: str) -> "CardNotice":
        if text.startswith("{"):
            return cls(**json.loads(text))
        # Recovery batches saved before the layout change already contain their final text.
        subject, _, detail = text.partition("\n")
        return cls(subject, detail)


def card_time(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(SHANGHAI).strftime("%m-%d %H:%M")


def asset_notice(row: dict, kind: str, *, report_time: str = "") -> CardNotice:
    name = " · ".join(filter(None, (
        row["dataset_name"], (row.get("layer") or "").title(), row["scope"].get("frequency"),
    )))
    update, quality = row["update"], row["completeness"]
    if kind == "recovered":
        status = []
        if update["status"] == "updated":
            status.append("已更新")
        if quality["status"] == "complete":
            status.append("齐备")
        return CardNotice(name, "同一业务日的原提醒已解除。", {
            "复验时间": card_time(report_time), "当前状态": " · ".join(status),
        })
    if kind == "overdue":
        return CardNotice(name, update["reason"]["message"], {
            "交付截止": card_time(update["deadline_at"]), "核查时间": card_time(row["observed_at"]),
        })
    if kind == "manual_review":
        reasons = [
            part["reason"]["message"]
            for part in quality["components"]
            if part["status"] == "pending" and part["reason"]["code"] == "manual_review"
        ]
        review = row.get("board_review")
        fields = (
            {"新增板块": f"+{len(review['added']):,}", "移除板块": f"−{len(review['removed']):,}"}
            if review and review.get("state") == "pending" and review.get("reference") is not None else {}
        )
        return CardNotice(name, "；".join(dict.fromkeys(reasons or [quality["reason"]["message"]])), fields)
    fields = {
        label: f"{quality[key]:,}"
        for key, label in (
            ("expected_count", "应有"), ("actual_count", "实有"),
            ("missing_count", "已确认缺少"), ("extra_count", "已确认多出"),
        ) if quality.get(key) is not None
    }
    return CardNotice(name, quality["reason"]["message"], fields)


def _text(content: str) -> dict:
    return {"tag": "plain_text", "content": content}


def _line(content: str, *, size: str = "normal", color: str | None = None) -> dict:
    text = {**_text(content), "text_size": size}
    if color:
        text["text_color"] = color
    return {"tag": "div", "text": text}


def _heading(content: str) -> dict:
    # Only the emphasis is authored as markup. Dataset names stay literal.
    escaped = re.sub(r"([\\`*_{}\[\]()<>#!|~])", r"\\\1", content)
    return {"tag": "markdown", "content": f"**{escaped}**", "text_size": "heading"}


def _information(fields: dict[str, str], *, numbers_first: bool) -> dict:
    columns = []
    for label, value in fields.items():
        caption = _line(label, size="notation")
        metric = _line(value, size="heading", color="red" if label == "已确认缺少" else None)
        columns.append({
            "tag": "column", "width": "weighted", "weight": 1,
            "padding": "8px 9px 8px 9px", "vertical_spacing": "2px",
            "elements": [metric, caption] if numbers_first else [caption, metric],
        })
    return {
        "tag": "column_set", "background_style": "grey",
        "flex_mode": "trisect" if len(columns) == 3 else "bisect", "columns": columns,
    }


def _summary_row(kind: str, subject: str) -> dict:
    title, color = TITLES[kind]
    return {
        "tag": "column_set", "flex_mode": "none", "background_style": "grey",
        "columns": [
            {"tag": "column", "width": "auto", "elements": [{
                "tag": "markdown", "text_size": "notation",
                "content": f'<text_tag color="{color}">{title}</text_tag>',
            }]},
            {"tag": "column", "width": "weighted", "weight": 1, "elements": [_line(subject)]},
        ],
    }


def build_card(day: str, category: str, batch_id: str, members: list[dict], *, shown: int | None = None) -> dict:
    kind = "recovered" if category == "recovery" else "combined"
    if len(members) == 1:
        kind = members[0]["kind"]
    title, color = TITLES[kind]

    visible = members if shown is None else members[:shown]
    elements = []
    if len(members) > 1:
        total = f"{len(members)} 项已恢复" if kind == "recovered" else f"{len(members)} 项需要处理"
        elements.append(_heading(total))
        elements.extend(_summary_row(item["kind"], CardNotice.decode(item["text"]).subject) for item in visible)
    elif visible:
        notice = CardNotice.decode(visible[0]["text"])
        elements.append(_heading(notice.subject))
        if notice.detail:
            elements.append(_line(notice.detail))
        if notice.fields:
            elements.append(_information(notice.fields, numbers_first=kind in {"gap", "manual_review"}))

    if omitted := len(members) - len(visible):
        elements.append(_line(f"其余 {omitted} 项见本机数据审计", size="notation"))
    elements.extend([
        {"tag": "hr"},
        _line(FOLLOW_UP[kind], size="notation"),
        _line(f"批次 {batch_id}", size="notation"),
    ])
    return {
        "schema": "2.0",
        "header": {
            "template": color,
            "title": _text(title),
            "subtitle": _text(f"业务日 {day} · 财势乾坤数据审计"),
        },
        "body": {"direction": "vertical", "vertical_spacing": "8px", "elements": elements},
    }
