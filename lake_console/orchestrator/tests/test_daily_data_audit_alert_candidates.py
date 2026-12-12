from datetime import date

import pytest

from orchestrator.defs.daily_data_audit import registry
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)

DAY = date(2026, 12, 11)
DEADLINE = "2026-12-12T00:00:00+08:00"
BEFORE_DEADLINE = "2026-12-11T23:59:59+08:00"
SHENZHEN_DAILY = "raw_tushare_sz_daily_info"
SHENZHEN_MANUAL = "raw_szse_security_category_statistics"
ETF_DAILY = "silver_etf_daily"
BOARD_RAW = "raw_tushare_dc_index"


def _row(
    key,
    *,
    update="updated",
    completeness="pending",
    reason="not_verified",
    components=(),
    deadline=DEADLINE,
    observed_at=DEADLINE,
):
    # This projects fields from the existing v1 audit output. Counts and Check evidence
    # stay with the published audit conclusion. See test_daily_data_audit_evidence.py.
    return {
        "scope": {"asset_key": key, "business_date": DAY.isoformat()},
        "update": {"status": update, "deadline_at": deadline},
        "observed_at": observed_at,
        "completeness": {
            "status": completeness,
            "reason": {"code": reason},
            "components": list(components),
        },
    }


def _report(*rows):
    return {"business_date": DAY.isoformat(), "rows": list(rows)}


def test_old_report_cannot_alert_manual_statistics_or_paused_assets():
    report = _report(
        _row(SHENZHEN_MANUAL, update="overdue", completeness="gap"),
        _row("raw_tushare_stk_nineturn", update="overdue"),
        _row("silver_stock_nineturn_daily", completeness="gap"),
        _row(SHENZHEN_DAILY, update="overdue"),
    )
    assert select_daily_audit_alerts(report, {DAY: True}) == {SHENZHEN_DAILY: "overdue"}


def test_resumed_asset_can_alert_on_the_first_approved_business_day(monkeypatch):
    paused_key = "raw_tushare_stk_nineturn"
    monkeypatch.setitem(registry.AUDIT_PAUSE_PERIODS, paused_key, (date(2026, 12, 5), DAY))
    report = _report(_row(paused_key, update="overdue"))
    assert select_daily_audit_alerts(report, {DAY: True}) == {paused_key: "overdue"}


@pytest.mark.parametrize("calendar", [{}, {DAY: False}])
def test_unknown_or_closed_trade_day_produces_no_alert(calendar):
    report = _report(_row(SHENZHEN_DAILY, update="overdue"), _row(ETF_DAILY, completeness="gap"))
    assert select_daily_audit_alerts(report, calendar) == {}


def test_overdue_uses_row_observation_and_requires_a_known_deadline():
    for row in (
        _row(SHENZHEN_DAILY, update="not_due"),
        _row(SHENZHEN_DAILY, update="unknown"),
        _row(SHENZHEN_DAILY, update="overdue", deadline=None),
        _row(SHENZHEN_DAILY, update="overdue", observed_at=BEFORE_DEADLINE),
    ):
        assert select_daily_audit_alerts(_report(row), {DAY: True}) == {}
    row = _row("raw_tushare_suspend_d", update="overdue", completeness="not_applicable")
    assert select_daily_audit_alerts(_report(row), {DAY: True}) == {
        "raw_tushare_suspend_d": "overdue"
    }


def test_uses_confirmed_gap_and_explicit_manual_review_from_the_report():
    manual = {"status": "pending", "reason": {"code": "manual_review"}}
    report = _report(
        _row(SHENZHEN_DAILY, update="overdue", completeness="gap"),
        _row(ETF_DAILY, update="unknown", completeness="gap"),
        _row(BOARD_RAW, reason="reference_missing", components=[manual]),
        _row("silver_dc_index", reason="upstream_parity_only"),
        _row("raw_tushare_fund_daily", reason="not_verified"),
    )
    assert select_daily_audit_alerts(report, {DAY: True}) == {
        SHENZHEN_DAILY: "overdue",
        ETF_DAILY: "gap",
        BOARD_RAW: "manual_review",
    }

    gap = _row(BOARD_RAW, completeness="gap", components=[manual])
    assert select_daily_audit_alerts(_report(gap), {DAY: True}) == {BOARD_RAW: "gap"}
