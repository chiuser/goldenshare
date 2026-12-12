"""Text-only Feishu cards for the local daily audit."""

TITLES = {
    "overdue": ("超期未更新", "orange"),
    "gap": ("确认缺口", "red"),
    "manual_review": ("待人工确认", "blue"),
    "not_generated": ("日报未生成", "purple"),
    "unavailable": ("日报暂无法核实", "purple"),
    "recovered": ("已恢复", "green"),
    "combined": ("同日异常汇总", "grey"),
}
REPORT_ASSET = "daily_data_audit_summary_job"


def _text(content: str) -> dict:
    return {"tag": "plain_text", "content": content}


def asset_notice(row: dict, kind: str, *, report_time: str = "") -> str:
    name = " · ".join(filter(None, (
        row["dataset_name"], (row.get("layer") or "").title(), row["scope"].get("frequency"),
    )))
    update, quality = row["update"], row["completeness"]
    if kind == "recovered":
        return f"{name}｜已复验\n{report_time}"
    if kind == "overdue":
        return (
            f"{name}\n{update['reason']['message']}\n"
            f"应到 {update['deadline_at']}\n核查 {row['observed_at']}"
        )
    if kind == "manual_review":
        reasons = [
            part["reason"]["message"]
            for part in quality["components"]
            if part["status"] == "pending" and part["reason"]["code"] == "manual_review"
        ]
        return f"{name}\n" + "；".join(dict.fromkeys(reasons or [quality["reason"]["message"]]))
    counts = [
        f"{label} {quality[key]}"
        for key, label in (
            ("expected_count", "应有"), ("actual_count", "实有"),
            ("missing_count", "已确认缺少"), ("extra_count", "已确认多出"),
        ) if quality.get(key) is not None
    ]
    return "\n".join(filter(None, (name, quality["reason"]["message"], " · ".join(counts))))


def build_card(day: str, category: str, batch_id: str, members: list[dict], *, shown: int | None = None) -> dict:
    kind = "recovered" if category == "recovery" else "combined"
    if len(members) == 1:
        kind = members[0]["kind"]
    title, color = TITLES[kind]

    visible = members if shown is None else members[:shown]
    lines = [
        (f"{TITLES[item['kind']][0]}｜" if kind == "combined" else "") + item["text"]
        for item in visible
    ]
    if len(members) > 1 or len(visible) < len(members):
        count = f"共 {len(members)} 项"
        if len(visible) < len(members):
            count += f"，其余 {len(members) - len(visible)} 项见本机数据审计"
        lines.insert(0, count)
    lines.append(f"批次 {batch_id}")
    return {
        "schema": "2.0",
        "header": {
            "template": color,
            "title": _text(title),
            "subtitle": _text(f"业务日 {day} · 财势乾坤数据审计"),
        },
        "body": {"elements": [{"tag": "div", "text": _text(line)} for line in lines]},
    }
