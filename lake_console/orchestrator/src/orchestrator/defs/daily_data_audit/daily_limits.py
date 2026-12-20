"""Use bound daily price checks without reopening lake files."""

import re

from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.run_contracts import stk_limit

PRICES = (stk_limit.RAW_ASSET, stk_limit.SILVER_ASSET)
LIMIT_PAIRS = (PRICES,)
LIMIT_CHECKS = {
    stk_limit.RAW_ASSET: stk_limit.RAW_CHECK,
    stk_limit.SILVER_ASSET: stk_limit.SILVER_CHECK,
}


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
    total = checked.get("row_count")
    return fields if type(total) is int and total == rows else None


def raw_coverage(key, fields):
    if not fields or fields.get("source") != "tushare":
        return None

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
    return (
        fields.get("source") == "raw"
        and fields.get("raw_sha256") == raw["file_sha256"]
    )
