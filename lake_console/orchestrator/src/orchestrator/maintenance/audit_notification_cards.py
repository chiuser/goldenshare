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
    "revision_manual_review": ("股票复权因子待人工核实", "blue"),
    "revision_repair_failed": ("股票复权因子修正失败", "red"),
    "revision_audit_failed": ("股票复权因子复查失败", "orange"),
}
FOLLOW_UP = {
    "overdue": "在本机核对原作业和数据源。",
    "gap": "在本机数据审计核对缺口明细和检查依据。",
    "manual_review": "在本机数据审计核对待确认事项。",
    "not_generated": "先核对日报调度和本机 DG 服务状态。",
    "unavailable": "先核对本机 DG 服务，再查看当日日报。",
    "recovered": "在本机数据审计查看当日复验结果。",
    "combined": "在本机数据审计按业务日和数据集核对。",
    "revision_manual_review": "在本机数据审计查看股票复权因子历史复查。",
    "revision_repair_failed": "在本机数据审计核对 Raw、Silver 处理进度。",
    "revision_audit_failed": "在本机数据审计核对股票复权因子复查进度。",
}
REPORT_ASSET = "daily_data_audit_summary_job"
CARD_ELEMENT_LIMIT = 200  # Feishu card JSON 2.0, including nested text elements.


def card_element_count(value) -> int:
    if isinstance(value, dict):
        return int("tag" in value) + sum(card_element_count(v) for v in value.values())
    if isinstance(value, list):
        return sum(card_element_count(v) for v in value)
    return 0


@dataclass(frozen=True)
class CardNotice:
    subject: str
    detail: str = ""
    fields: dict[str, str] = field(default_factory=dict)

    def encode(self, *, revision=None) -> str:
        content = asdict(self)
        if revision is not None:
            content["revision"] = revision
        return json.dumps(content, ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def decode(cls, text: str) -> "CardNotice":
        if text.startswith("{"):
            content = json.loads(text)
            content.pop("revision", None)
            return cls(**content)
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
        if progress := row.get("mapping_follow_up"):
            return CardNotice(name, progress["message"])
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


_REVISION_STEPS = {
    "calendar": ("交易日历不完整", "核实交易日历"),
    "not_run": ("应查未运行", "核实计划执行情况"),
    "prepare": ("取源或准备失败", "重新取源核对"),
    "recheck": ("复验请求失败", "补复验"),
    "interrupted": ("复查中断", "核实中断进度"),
    "verify_progress": ("提交进度待核实", "核实发布进度"),
    "checks": ("候选文件检查失败", "核实检查结果"),
    "publish": ("文件发布失败", "接续文件发布"),
}
_REVISION_REASONS = {
    "source_missing": "源端少返回", "unknown_identity": "股票身份待核实",
    "lifecycle_conflict": "上市或退市日期冲突", "missing_raw": "Raw 缺少记录",
    "missing_silver": "Silver 缺少记录", "missing_both": "两层均缺少记录", "value": "复权因子值有差异",
}
_LAYERS = {
    "not_started": "未开始", "prepared": "已准备", "replaced": "已替换待核实",
    "verified": "已核实", "changed": "已修正", "unchanged": "未改动",
}


def revision_notice(event, row=None):
    target = "原交易日" if event["scope"] == "target" else "计划复查日"
    title = f"股票复权因子 · {target} {event['date']}"
    kind, step = event["kind"], event["step"]
    count = event["count"]
    fields = {"最近处理": card_time(event["last_processed_at"]),
              "涉及股票": "未知" if count is None else f"{count:,} 只"}
    if step == "not_run":
        if event["state"] == "resolved":
            dates = "、".join(event["targets"])
            return CardNotice(f"{title} · 原计划应查范围已补齐（{dates}）",
                              "仅确认这次计划的复查范围，其他异常单独跟踪。", {"最近处理": fields["最近处理"]})
        remaining = event.get("remaining")
        fields["待复查交易日"] = "、".join(remaining) if remaining else "范围待核实"
    if event["state"] == "resolved":
        fields["仍待处理"] = fields.pop("涉及股票")
        outcome = {
            "manual_review": "人工核实已完成", "repair_failed": "文件修正已核实", "audit_failed": "复查失败已解除",
        }[kind]
        if kind == "manual_review" and "source_missing" in event["reasons"]:
            if event.get("retained"):
                outcome = "源端少返回，已按人工决定保留原值"
            elif row and row.get("retained") and row["last_processed_at"] == event["last_processed_at"]:
                outcome = f"源端少返回已核实，该日已核定保留 {row['retained']:,} 只"
        if event["scope"] == "plan":
            outcome = "计划复查日已核实"
        return CardNotice(f"{title} · {outcome}", "该类待办已清零。", fields)
    if kind == "manual_review":
        reason, action = "需要人工决定", "人工核实"
    elif kind == "repair_failed":
        reason, action = _REVISION_STEPS[step if step in {"publish", "checks", "verify_progress"} else "publish"]
    else:
        reason, action = _REVISION_STEPS.get(step, ("复查未完成", "核实执行进度"))
    if step == "recheck" and kind == "audit_failed" and event.get("file_status") == "verified":
        action = "文件已修正，只需补复验"
    details = [reason, *(_REVISION_REASONS[r] for r in event["reasons"] if r in _REVISION_REASONS)]
    if row and row.get("raw") in _LAYERS and row.get("silver") in _LAYERS:
        details.append(f"Raw {_LAYERS[row['raw']]}，Silver {_LAYERS[row['silver']]}")
    if event.get("latest_status") == "unverified":
        details.append("最新源值未核实")
    return CardNotice(f"{title} · {action}", "。".join(details), fields)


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
