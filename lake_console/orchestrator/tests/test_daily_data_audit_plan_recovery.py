"""Feishu LLD §15.1. A missed schedule and its two actual comparisons are separate facts."""

import json
from contextlib import closing
from datetime import date, datetime, timedelta

import pytest

from tests import test_daily_data_audit_notifications as notices

case = notices.case
audit = notices.audit
automatic = notices.automatic
reports = notices.reports
ledger = notices.ledger

PLAN = "2026-12-15"
MISSED = "adj_factor_revision/plan/not_run"
TUESDAY = date.fromisoformat(PLAN)
WEDNESDAY = date(2026, 12, 16)
THURSDAY = date(2026, 12, 17)
# Same synthetic weekdays as handoff.automatic. The two dates below were also
# independently checked against the formal SSE calendar (LLD §15.1).
DAYS = [date(2026, 11, 14) + timedelta(days=i) for i in range(40)]
CALENDAR = {day: day.weekday() < 5 for day in DAYS}
TARGETS = {1: "2026-12-14", 14: "2026-11-25"}


def poll(book, *reports, calendar=CALENDAR):
    latest = date.fromisoformat(reports[0].report["business_date"])
    available = {date.fromisoformat(s.report["business_date"]): s for s in reports}

    def fetch(day, known):
        item = available.get(day)
        if not item:
            return notices.ReportRead("not_generated")
        if item.run_id == known:
            return notices.ReportRead("unchanged", known)
        return item

    return notices.notifications.prepare_round(
        book, datetime.combine(latest + timedelta(days=1), notices.NOW.time(), notices.registry.SHANGHAI),
        TUESDAY, lambda _: calendar, fetch, verify_overdue=lambda _, __, ___, keys: keys,
    )


def read(reports, day, run):
    data = reports.generate(day)
    notices.validate_report(data, day)
    return notices.ReportRead("ready", run, data)


def test_cross_day_full_plan_recovers_once(ledger, reports, automatic):
    assert reports.revise(notices.MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    missing = read(reports, TUESDAY, "missing")
    alarm, = poll(ledger, missing)
    notices._deliver(ledger, [alarm])
    assert reports.revise(WEDNESDAY, PLAN, hour=1).success
    assert reports.revise(WEDNESDAY, "2026-12-16").success
    caught = read(reports, WEDNESDAY, "caught")
    selection = poll(ledger, caught, missing)
    assert not ledger.current_issue(PLAN, MISSED)
    card, = notices._deliver(ledger, selection)
    text = " ".join(notices._card_text(card, WEDNESDAY))
    assert all(value in text for value in ("原计划应查范围已补齐", PLAN, *TARGETS.values()))
    assert not poll(ledger, caught, missing)
    assert missing.report[notices.REVISION]["status"] == "not_run"
    assert reports.generate(TUESDAY)[notices.REVISION]["status"] == "not_run"
    assert {k["interval"]: k["trade_date"] for k in caught.report[notices.REVISION]["evidence"]["plan_checks"]
            if k["planned_date"] == PLAN} == TARGETS


def test_separate_comparisons_survive_restart_and_other_plan_missing(tmp_path, reports, automatic):
    # Both checks are submitted after the regular Dec 16 run registered the missed plan.
    assert reports.revise(notices.MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    path = tmp_path / "progress.sqlite3"
    missing = read(reports, TUESDAY, "missed")
    with closing(notices.open_ledger(path)) as db:
        book = notices.DeliveryLedger(db)
        notices._deliver(book, poll(book, missing))
        issue_id = book.current_issue(PLAN, MISSED)["id"]
        assert [(r["interval"], r["trade_date"]) for r in book.plan_progress(issue_id)] == list(TARGETS.items())
        assert reports.revise(WEDNESDAY, "2026-12-16", hour=1).success
        first = reports.revise(WEDNESDAY, PLAN, target_date="2026-11-25")
        assert first.success
        partial = read(reports, WEDNESDAY, "one")
        assert not poll(book, partial, missing)
        one, fourteen = book.plan_progress(issue_id)
        assert one["receipt"] is None and json.loads(fourteen["receipt"])["run_id"] == first.run_id
        assert fourteen["report_day"] == "2026-12-16" and fourteen["summary_run_id"] == "one"
    with closing(notices.open_ledger(path)) as db:
        book = notices.DeliveryLedger(db)
        assert reports.revise(THURSDAY, PLAN, target_date="2026-12-14").success
        complete = read(reports, THURSDAY, "two")
        assert complete.report[notices.REVISION]["status"] == "not_run"
        batches = poll(book, complete, partial)
        assert {m["kind"] for _, members in batches for m in members} == {"revision_audit_failed", "recovered"}
        assert book.current_issue("2026-12-17", MISSED)
        assert not book.current_issue(PLAN, MISSED)
        assert [r["summary_run_id"] for r in book.plan_progress(issue_id)] == ["two", "one"]
    with closing(notices.open_ledger(path)) as db:
        book = notices.DeliveryLedger(db)
        resumed = poll(book, complete, partial)
        assert [b["id"] for b, _ in resumed] == [b["id"] for b, _ in batches]
        cards = notices._deliver(book, resumed)
        assert len(cards) == 2
        assert not poll(book, complete, partial)
        assert not poll(book, read(reports, TUESDAY, "old"))
        assert not book.current_issue(PLAN, MISSED)


def test_first_read_already_covered_does_not_create_delivery(ledger, reports, automatic):
    for hour, target in enumerate(TARGETS.values(), 1):
        assert reports.revise(TUESDAY, PLAN, target_date=target, hour=hour).success
    latest = read(reports, TUESDAY, "single-checks")
    assert latest.report[notices.REVISION]["status"] == "not_run"
    assert not notices.notifications.preview_revisions(latest.report, CALENDAR)
    assert not poll(ledger, latest)
    issue = ledger.last_plan(PLAN, MISSED)
    assert issue["status"] == "recovered"
    assert len(ledger.plan_progress(issue["id"])) == 2
    assert not ledger.conn.execute("SELECT 1 FROM member WHERE issue_id=?", (issue["id"],)).fetchone()
    assert not poll(ledger, read(reports, TUESDAY, "replay"))
    assert ledger.last_plan(PLAN, MISSED)["id"] == issue["id"]


def test_source_failure_not_coverage_and_recheck_failure_separate(ledger, reports, automatic, case):
    # No response for the first attempt. The later correction has a full comparison
    # and a failed recheck, which needs its own alert even after the missed plan closes.
    _, _, _, responses, _ = automatic
    missing = read(reports, TUESDAY, "missing")
    notices._deliver(ledger, poll(ledger, missing))
    responses["2026-12-14"] = [RuntimeError("no source")]
    assert not reports.revise(WEDNESDAY, PLAN, hour=1).success
    failed = read(reports, WEDNESDAY, "failed")
    assert [c["trade_date"] for c in failed.report[notices.REVISION]["evidence"]["plan_checks"]] == ["2026-11-25"]
    assert all(m["kind"] != "recovered" for _, members in poll(ledger, failed, missing) for m in members)
    assert ledger.current_issue(PLAN, MISSED)
    samples = notices.producer.samples
    samples.files(case["lake"], "2026-12-14", samples.OLD, samples.OLD)
    responses["2026-12-14"] = [samples.NEW, RuntimeError("recheck failed")]
    assert not reports.revise(WEDNESDAY, PLAN, target_date="2026-12-14").success
    corrected = read(reports, WEDNESDAY, "compared")
    selections = poll(ledger, corrected, missing)
    assert any(m["kind"] == "recovered" and m["asset"] == MISSED for _, ms in selections for m in ms)
    assert not ledger.current_issue(PLAN, MISSED)
    assert ledger.current_issue("2026-12-14", notices.AUDIT)


def snapshot(day, version, intervals=(), *, missed=False):
    # Literal projection of the producer and receipt binding checked by the integration cases above.
    events = []
    if missed:
        stamp = "2026-12-16T00:00:00+08:00"
        events.append({
            "scope": "plan", "date": PLAN, "kind": "audit_failed", "step": "not_run", "count": None,
            "state": "open", "first_seen": stamp, "last_processed_at": stamp, "evidence": {"run_id": None},
            "next_steps": ["verify_progress"], "reasons": ["not_run"],
        })
    result = notices._snapshot(day, version, *events)
    section = result.report[notices.REVISION]
    section["status"] = "not_run" if missed else "complete"
    evidence = section["evidence"]
    evidence["plan_checks"] = []
    for interval in intervals:
        target = TARGETS[interval]
        ref = {"run_id": f"00000000-0000-0000-0000-{interval:012}", "sha256": "c" * 64}
        evidence["receipts"][target] = [ref]
        evidence["plan_checks"].append({
            "planned_date": PLAN, "trade_date": target, "interval": interval,
            "observed_at": f"{day}T10:00:00+08:00", "receipt": ref.copy(),
        })
    return result


@pytest.mark.parametrize("problem", [
    "unrelated", "interval", "other_day", "wrong_receipt", "wrong_time", "no_confirmation",
    "old_schema", "empty", "repeated", "bad_type", "calendar_changed",
])
def test_incomplete_or_invalid_evidence_cannot_resolve(ledger, problem):
    missing = snapshot(TUESDAY, 1, missed=True)
    notices._deliver(ledger, poll(ledger, missing))
    new = snapshot(WEDNESDAY, 2, [1, 14])
    evidence = new.report[notices.REVISION]["evidence"]
    check = evidence["plan_checks"][1]
    calendar = CALENDAR
    if problem == "unrelated":
        check["planned_date"] = "2026-12-16"
    elif problem == "interval":
        check["interval"] = 1
    elif problem == "other_day":
        check["trade_date"] = TARGETS[1]
    elif problem == "wrong_receipt":
        check["receipt"]["sha256"] = "d" * 64
    elif problem == "wrong_time":
        check["observed_at"] = "2026-12-16T10:00:00"
    elif problem == "no_confirmation":
        evidence["confirmed"] = None
    elif problem == "old_schema":
        del evidence["plan_checks"]
    elif problem == "empty":
        evidence["plan_checks"] = []
    elif problem == "repeated":
        evidence["plan_checks"][1] = evidence["plan_checks"][0]
    elif problem == "bad_type":
        evidence["plan_checks"][0]["interval"] = True
    elif problem == "calendar_changed":
        calendar = dict(CALENDAR)
        calendar[date(2026, 12, 14)] = False
    # This valid ETF gap must continue to show up even if the new list is broken.
    new.report["rows"] = [notices._row(WEDNESDAY, notices.ETF, "gap")]
    alarm, = poll(ledger, new, missing, calendar=calendar)
    assert [m["kind"] for m in alarm[1]] == ["gap"]
    assert ledger.current_issue(PLAN, MISSED)
    notices._deliver(ledger, [alarm])
    assert not poll(ledger, snapshot(THURSDAY, 3, [1]), new)
    assert ledger.current_issue(PLAN, MISSED)


def test_incomplete_calendar_rechecks_same_report_without_a_second_alert(ledger):
    incomplete = dict(CALENDAR)
    del incomplete[date(2026, 12, 13)]  # Even the intervening closed days must be known.
    missing = snapshot(TUESDAY, 1, [14], missed=True)
    alarm, = poll(ledger, missing, calendar=incomplete)
    card, = notices._deliver(ledger, [alarm])
    assert "范围待核实" in " ".join(notices._card_text(card, TUESDAY))
    original = ledger.current_issue(PLAN, MISSED)["id"]
    assert not ledger.plan_progress(original)
    assert not poll(ledger, missing)
    one, fourteen = ledger.plan_progress(original)
    assert not one["receipt"] and fourteen["receipt"]
    assert ledger.current_issue(PLAN, MISSED)["id"] == original
    recovered, = poll(ledger, snapshot(WEDNESDAY, 2, [1]), missing)
    assert recovered[1][0]["issue_id"] == original and recovered[1][0]["kind"] == "recovered"


@pytest.mark.parametrize("delivery", ["pending", "indeterminate", "rejected"])
def test_only_accepted_missed_plan_can_send_recovery(ledger, delivery):
    missing = snapshot(TUESDAY, 1, [14], missed=True)
    first, = poll(ledger, missing)
    raw = json.loads(first[1][0]["text"])
    assert raw["fields"]["待复查交易日"] == "2026-12-14"
    if delivery != "pending":
        notices._deliver(ledger, [first], notices.CardReceipt(delivery))
    latest = snapshot(WEDNESDAY, 2, [1])
    assert not poll(ledger, latest, missing)
    assert ledger.status(first[0]["id"])["status"] == ("canceled" if delivery == "pending" else delivery)
    assert not ledger.current_issue(PLAN, MISSED)
    assert not poll(ledger, latest, missing)


def test_rollback_preserves_partial_coverage_then_replays_once(ledger, monkeypatch):
    first = snapshot(TUESDAY, 1, [1], missed=True)
    notices._deliver(ledger, poll(ledger, first))
    issue = ledger.current_issue(PLAN, MISSED)["id"]
    complete = snapshot(WEDNESDAY, 2, [14])

    def stop(*args):
        raise RuntimeError("before commit")

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "queue", stop)
        with pytest.raises(RuntimeError, match="before commit"):
            poll(ledger, complete, first)
    assert ledger.current_issue(PLAN, MISSED)["id"] == issue
    assert not ledger.review(WEDNESDAY.isoformat())
    assert [r["interval"] for r in ledger.plan_progress(issue) if r["receipt"]] == [1]
    recovery, = poll(ledger, complete, first)
    assert recovery[1][0]["issue_id"] == issue
    notices._deliver(ledger, [recovery])
    assert not poll(ledger, complete, first)


def test_queued_recovery_holds_calendar_conflict_and_reuses_proof(ledger):
    missing = snapshot(TUESDAY, 1, missed=True)
    notices._deliver(ledger, poll(ledger, missing))
    completed = snapshot(WEDNESDAY, 2, [1, 14])
    original, = poll(ledger, completed, missing)
    changed = dict(CALENDAR)
    changed[date(2026, 12, 14)] = False
    assert not poll(ledger, completed, missing, calendar=changed)
    assert ledger.status(original[0]["id"])["status"] == "pending"
    retry, = poll(ledger, completed, missing)
    assert retry[0]["id"] == original[0]["id"]
    notices._deliver(ledger, [retry])
    assert not poll(ledger, completed, missing)


def test_newer_edition_retains_historical_miss_without_reopening(ledger):
    first = snapshot(TUESDAY, 1, missed=True)
    notices._deliver(ledger, poll(ledger, first))
    complete = snapshot(TUESDAY, 2, [1, 14], missed=True)
    recovery, = poll(ledger, complete)
    assert recovery[1][0]["kind"] == "recovered"
    notices._deliver(ledger, [recovery])
    historical = snapshot(TUESDAY, 3, missed=True)
    assert not poll(ledger, historical)
    assert ledger.review(PLAN)["run_id"] == historical.run_id
    assert not ledger.current_issue(PLAN, MISSED)
