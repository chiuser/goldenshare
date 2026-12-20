"""Use bound daily limit-list and price checks without reopening lake files."""

import re

from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.run_contracts import limit_list_d, stk_limit

EVENTS = (limit_list_d.RAW_ASSET, limit_list_d.SILVER_ASSET)
PRICES = (stk_limit.RAW_ASSET, stk_limit.SILVER_ASSET)
LIMIT_PAIRS = (EVENTS, PRICES)
LIMIT_CHECKS = {
    limit_list_d.RAW_ASSET: limit_list_d.RAW_CHECK,
    limit_list_d.SILVER_ASSET: limit_list_d.SILVER_CHECK,
    stk_limit.RAW_ASSET: stk_limit.RAW_CHECK,
    stk_limit.SILVER_ASSET: stk_limit.SILVER_CHECK,
}
_EVENT_COUNTS = ("limit_up_rows", "limit_down_rows", "failed_limit_up_rows")


def verified_fields(key, bundle):
    """The reader has already bound the check to the current partition and publication."""
    check = bundle.checks.get(LIMIT_CHECKS[key])
    if not check or not check.evaluation.passed:
        return None
    fields = metadata(bundle.materialization.asset_materialization)
    checked = metadata(check.evaluation)
    rows = fields.get("dagster/row_count")
    if type(rows) is not int or rows <= 0:
        return None
    if key in EVENTS:
        counts = tuple(fields.get(name) for name in _EVENT_COUNTS)
        observed = tuple(checked.get(name) for name in ("up", "down", "broken"))
        total = checked.get("rows")
        if (
            not all(type(n) is int and n >= 0 for n in (*counts, *observed))
            or sum(counts) != rows
            or counts != observed
        ):
            return None
    else:
        total = checked.get("row_count")
    return fields if type(total) is int and total == rows else None


def raw_coverage(key, fields):
    if not fields or fields.get("source") != "tushare":
        return None
    if key == limit_list_d.RAW_ASSET:
        up, down, broken = (fields[name] for name in _EVENT_COUNTS)
        return (
            f"涨停 {up} 条、跌停 {down} 条、炸板 {broken} 条，事件键及分类检查通过",
            {},
        )

    # StkLimitStore.build rejects missing codes before publishing these counts.
    digest = fields.get("lifecycle_sha256")
    expected = fields.get("expected_codes")
    outside = fields.get("outside_lifecycle")
    rows = fields["dagster/row_count"]
    if (
        not isinstance(digest, str)
        or not re.fullmatch("[0-9a-f]{64}", digest)
        or type(expected) is not int
        or expected <= 0
        or type(outside) is not int
        or outside < 0
        or rows - outside != expected
    ):
        return None
    message = f"发布时 A 股名单共 {expected} 只，全部覆盖。"
    return message, {
        "expected_count": expected,
        "actual_count": rows - outside,
        "missing_count": 0,
        "extra_count": 0,
    }


def silver_matches(key, fields, raw, evidence):
    if not fields or fields["dagster/row_count"] != raw["dagster/row_count"]:
        return False
    if key == stk_limit.SILVER_ASSET:
        return (
            fields.get("source") == "raw"
            and fields.get("raw_sha256") == raw["file_sha256"]
        )

    source = limit_list_d.RAW_ASSET
    if fields.get("source") != source or any(
        fields[k] != raw[k] for k in _EVENT_COUNTS
    ):
        return False
    if "raw_sha256" in fields:
        return fields["raw_sha256"] == raw["file_sha256"]

    # The daily Silver check compares every field against the preceding Raw.
    # Without an explicit digest that comparison only proves the same run's pair.
    first, second = evidence[source], evidence[key]
    run = first.materialization.run_id
    return (
        bool(run)
        and first.materialization.storage_id < second.materialization.storage_id
        and run == second.materialization.run_id
        and run == first.checks[limit_list_d.RAW_CHECK].run_id
        and run == second.checks[limit_list_d.SILVER_CHECK].run_id
    )
