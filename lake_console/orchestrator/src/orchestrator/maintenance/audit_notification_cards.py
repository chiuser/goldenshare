"""Feishu audit cards and their fixed, read-only Wealth destination."""

from urllib.parse import urlencode

TITLES = {
    "overdue": ("超期未更新", "orange", "查看超期详情"),
    "gap": ("确认缺口", "red", "查看缺口明细"),
    "manual_review": ("待人工确认", "blue", "查看待确认"),
    "not_generated": ("日报未生成", "purple", "查看审计运行"),
    "unavailable": ("日报暂无法核实", "purple", "查看审计运行"),
    "recovered": ("已恢复", "green", "查看复验结果"),
    "combined": ("同日异常汇总", "grey", "查看当日异常"),
}
REPORT_ASSET = "daily_data_audit_summary_job"


def _text(content: str) -> dict:
    return {"tag": "plain_text", "content": content}


def asset_notice(row: dict, kind: str, *, report_time: str = "") -> str:
    name = row["dataset_name"]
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


def build_card(
    origin: str, day: str, category: str, batch_id: str, members: list[dict], *, shown: int | None = None
) -> dict:
    single, = members if len(members) == 1 else [None]
    kind = single["kind"] if single else "recovered" if category == "recovery" else "combined"
    title, color, button = TITLES[kind]
    params = {"date": day, "view": "day"}
    if single and single["asset"] != REPORT_ASSET:
        params.update(view="asset", asset_key=single["asset"])
    elif single and kind in {"not_generated", "unavailable"}:
        params["view"] = "run"
    elif kind == "combined":
        params["view"] = "issues"

    visible = members if shown is None else members[:shown]
    lines = [
        (f"{TITLES[item['kind']][0]}｜" if kind == "combined" else "") + item["text"]
        for item in visible
    ]
    if len(members) > 1 or len(visible) < len(members):
        count = f"共 {len(members)} 项"
        if len(visible) < len(members):
            count += f"，其余 {len(members) - len(visible)} 项见数据中心"
        lines.insert(0, count)
    return {
        "schema": "2.0",
        "header": {
            "template": color,
            "title": _text(title),
            "subtitle": _text(f"业务日 {day} · 财势乾坤数据审计"),
        },
        "body": {
            "elements": [
                *({"tag": "div", "text": _text(line)} for line in lines),
                {
                    "tag": "button",
                    "text": _text(button),
                    "type": "primary",
                    "behaviors": [{
                        "type": "open_url",
                        "default_url": f"{origin}/wealth/data-center/data-audit?{urlencode(params)}",
                    }],
                },
                {"tag": "div", "text": _text(f"批次 {batch_id}")},
            ],
        },
    }
