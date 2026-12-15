"""Public fields of the daily DC membership review. No run or input identities."""

from datetime import date

SUMMARY_FIELDS = (
    "business_date", "previous_trade_date", "observed_at", "checked_at",
    "status", "reason", "counts",
)
_COUNT_FIELDS = (
    "suspected", "planned", "compared", "failed", "unstarted", "changed", "unresolved",
    "excess", "requests", "retries",
)
_BOARD_FIELDS = (
    "code", "name", "category", "reasons", "local_count", "reported", "status",
    "source_count", "added", "removed", "renamed", "reason",
)


def public_member_review(section: dict, day: date) -> dict:
    if section["business_date"] != day.isoformat() or section["status"] not in (
        "waiting", "incomplete", "review", "checked",
    ):
        raise ValueError("东方财富板块成分复查日期或状态不符")
    result = {key: section.get(key) for key in SUMMARY_FIELDS}
    if "counts" not in section:
        return result

    result["counts"] = {key: section["counts"][key] for key in _COUNT_FIELDS}
    control = section["control"]
    result["control"] = {
        "available": control["available"],
        **{
            key: {field: control[key][field] for field in ("not_confirmed", "absent")}
            for key in ("local", "source") if key in control
        },
    }
    boards = [{key: board.get(key) for key in _BOARD_FIELDS} for board in section["boards"]]
    result["boards"] = boards
    result["difference_count"] = sum(
        (board[key] or 0) for board in boards for key in ("added", "removed", "renamed")
    )
    samples = section["samples"]
    result["samples"] = {
        "excess": samples["excess"],
        "unstarted": samples["unstarted"],
        "differences": [
            {key: row[key] for key in ("code", "stock", "change", "local_name", "source_name")}
            for row in samples["differences"]
        ],
    }
    return result
