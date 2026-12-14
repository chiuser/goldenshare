"""Feishu §15.3. Only the normal poll may consume a report and send cards."""

import fcntl
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta

import pytest

from tests import test_daily_data_audit_notifications as n
from tests import test_daily_data_audit_plan_recovery as p

case = p.case
audit = p.audit
automatic = p.automatic
reports = p.reports
ledger = n.ledger
FRIDAY = date(2026, 12, 18)


def _run(book, latest, specified, *, calendar=p.CALENDAR, calls=None):
    current_day, day = (date.fromisoformat(s.report["business_date"]) for s in (latest, specified))
    now = datetime.combine(current_day + timedelta(days=1), n.NOW.time(), n.registry.SHANGHAI)

    def fetch(requested, known):
        assert known is None
        if calls is not None:
            calls.append(requested)
        return {current_day: latest, day: specified}[requested]

    return n.notifications.reconcile_revision(book, now, n.MONDAY, day, lambda _: calendar, fetch)


def _review(book):
    return [tuple(r) for r in book.conn.execute("SELECT * FROM review ORDER BY day")]


def _open_plan(book, *, calendar=p.CALENDAR):
    missing = p.snapshot(p.TUESDAY, 1, missed=True)
    n._deliver(book, p.poll(book, missing, calendar=calendar))
    return book.current_issue(p.PLAN, p.MISSED)["id"]


def test_real_reports_replay_only_known_plan_then_regular_poll_sends_both(tmp_path, reports, automatic):
    # Real report and comparison producers with handoff.automatic's private DG, calendar and provider.
    assert reports.revise(n.MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    missed = p.read(reports, p.TUESDAY, "missed")
    assert reports.revise(p.WEDNESDAY, p.PLAN, hour=1).success
    assert reports.revise(p.WEDNESDAY, "2026-12-16").success
    processed = p.read(reports, p.WEDNESDAY, "processed")
    current = p.read(reports, p.THURSDAY, "current")
    assert current.report[n.REVISION]["status"] == "not_run"
    path = tmp_path / "replay.sqlite3"
    with closing(n.open_ledger(path)) as db:
        book = n.DeliveryLedger(db)
        n._deliver(book, p.poll(book, missed))
        original = book.current_issue(p.PLAN, p.MISSED)["id"]
        before = _review(book)
        calls, trace = [], []
        db.set_trace_callback(trace.append)
        result = _run(book, current, processed, calls=calls)
        assert calls == [p.THURSDAY, p.WEDNESDAY]  # Wednesday is also the ETF window.
        assert trace.count("COMMIT") == 1
        assert result["status"] == "reconciled"
        item, = result["issues"]
        assert item["issue_id"] == original and item["completed"] == ["2026-12-14", "2026-11-25"]
        assert not item["remaining"] and not book.open_revisions()
        queued, = book.batches("2026-12-17")
        assert (queued["category"], queued["attempts"], queued["id"]) == ("recovery", 0, item["recovery_batch_id"])
        assert book.members(queued["id"])[0]["summary_run_id"] == "processed"
        assert _review(book) == before and not book.batches("2026-12-16")
        assert _run(book, current, processed, calls=calls)["status"] == "skipped"
        assert calls == [p.THURSDAY, p.WEDNESDAY]
    with closing(n.open_ledger(path)) as db:
        book = n.DeliveryLedger(db)
        selected = p.poll(book, current, processed)
        assert {b["category"] for b, _ in selected} == {"alerts", "recovery"}
        assert book.current_issue("2026-12-17", p.MISSED)
        cards = n._deliver(book, selected)
        assert sum("原计划应查范围已补齐" in str(card) for card in cards) == 1
        assert book.status(queued["id"])["status"] == "accepted"
        assert not p.poll(book, current, processed)


def test_plan_can_use_two_processing_days_in_reverse_order_and_roll_back(ledger, monkeypatch):
    issue_id = _open_plan(ledger)
    recent = p.snapshot(FRIDAY, 4)
    early = p.snapshot(p.WEDNESDAY, 1, [1])
    later = p.snapshot(p.THURSDAY, 2, [14])
    before = _review(ledger)
    partial = _run(ledger, recent, later)
    assert partial["status"] == "partial"
    assert partial["issues"][0]["remaining"] == ["2026-12-14"]
    assert _run(ledger, recent, later) == partial
    assert not ledger.batches(str(FRIDAY))

    def interrupt(*args):
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "queue", interrupt)
        with pytest.raises(InterruptedError):
            _run(ledger, recent, early)
    assert ledger.current_issue(p.PLAN, p.MISSED)["id"] == issue_id
    assert [r["summary_run_id"] for r in ledger.plan_progress(issue_id)] == [None, later.run_id]
    result = _run(ledger, recent, early)
    assert result["status"] == "reconciled" and _review(ledger) == before
    assert [r["summary_run_id"] for r in ledger.plan_progress(issue_id)] == [early.run_id, later.run_id]
    assert ledger.members(result["issues"][0]["recovery_batch_id"])[0]["summary_run_id"] == early.run_id


def test_actual_calendar_failure_and_later_confirmed_plan(ledger, reports, automatic, case):
    samples = n.producer.samples
    samples.calendar(case["lake"], date(2026, 12, 23), exclude=[date(2026, 11, 26)])
    assert not reports.revise(n.MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    initial = p.read(reports, n.MONDAY, "failure")
    n._deliver(ledger, n._poll(ledger, initial, verify=n._all_published))
    original = ledger.current_issue(str(n.MONDAY), "adj_factor_revision/plan/calendar")
    samples.calendar(case["lake"], date(2026, 12, 23))
    assert reports.revise(n.TUESDAY, "2026-12-14", first_planned_date="2026-12-14").success
    processed = p.read(reports, n.TUESDAY, "fixed")
    recent = p.read(reports, n.WEDNESDAY, "current")
    result = _run(ledger, recent, processed)
    assert result["status"] == "reconciled"
    assert result["issues"][0]["issue_id"] == original["id"]
    assert not ledger.open_revisions() and ledger.review(str(n.WEDNESDAY)) is None


def test_partial_from_designated_day_combines_with_unconsumed_latest(ledger):
    issue_id = _open_plan(ledger)
    specified = p.snapshot(p.WEDNESDAY, 2, [14])
    recent = p.snapshot(p.THURSDAY, 3, [1])
    result = _run(ledger, recent, specified)
    assert result["status"] == "reconciled"
    assert [r["report_day"] for r in ledger.plan_progress(issue_id)] == ["2026-12-17", "2026-12-16"]
    assert ledger.review("2026-12-17") is None and ledger.review("2026-12-16") is None
    batch, = p.poll(ledger, recent, specified)
    assert batch[0]["id"] == result["issues"][0]["recovery_batch_id"]


@pytest.mark.parametrize("version", [1, 2])
def test_older_or_conflicting_partial_cannot_complete_same_report_day(ledger, version):
    issue_id = _open_plan(ledger)
    latest = p.snapshot(FRIDAY, 3)
    good = p.snapshot(p.WEDNESDAY, 2, [14])
    assert _run(ledger, latest, good)["status"] == "partial"
    bad = p.snapshot(p.WEDNESDAY, version, [1])
    bad = n.ReportRead("ready", "different-run", bad.report)
    assert "冲突" in _run(ledger, latest, bad)["issues"][0]["reason"]
    assert [r["summary_run_id"] for r in ledger.plan_progress(issue_id)] == [None, good.run_id]
    assert _run(ledger, latest, p.snapshot(p.WEDNESDAY, 3, [1]))["status"] == "reconciled"


def test_original_day_can_supply_unknown_calendar_scope_without_creating_an_alert(ledger):
    broken = {k: v for k, v in p.CALENDAR.items() if k != date(2026, 11, 26)}
    issue_id = _open_plan(ledger, calendar=broken)
    assert not ledger.plan_progress(issue_id)
    original = p.snapshot(p.TUESDAY, 1, missed=True)
    latest = p.snapshot(p.THURSDAY, 2, [14])
    calls = []

    def calendar(day):
        calls.append(day)
        return p.CALENDAR if day == p.TUESDAY else broken

    result = n.notifications.reconcile_revision(
        ledger, datetime(2026, 12, 18, 0, 10, tzinfo=n.registry.SHANGHAI), n.MONDAY, p.TUESDAY, calendar,
        lambda d, _: {p.THURSDAY: latest, p.TUESDAY: original}[d],
    )
    assert calls == [FRIDAY, p.TUESDAY]
    assert result["status"] == "partial" and result["issues"][0]["completed"] == ["2026-11-25"]
    assert not ledger.batches(str(p.THURSDAY)) and not ledger.batches(p.PLAN)
    assert [r["trade_date"] for r in ledger.plan_progress(issue_id)] == ["2026-12-14", "2026-11-25"]


def test_old_resolution_does_not_consume_ordinary_findings_or_survive_recurrence(ledger):
    initial = n._snapshot(n.MONDAY, 1, n._event(n.MONDAY))
    n._deliver(ledger, n._poll(ledger, initial))
    with ledger.conn:
        ordinary = ledger.open_issue(str(n.MONDAY), n.ETF, "gap", "old")
    before = _review(ledger)
    old = n._snapshot(n.TUESDAY, 2, n._event(n.TUESDAY, closed=True), n._event(n.TUESDAY, target="2026-11-24"),
                      rows=[n._row(n.TUESDAY, n.SZ, "gap")])
    current = n._snapshot(n.WEDNESDAY, 3, rows=[n._row(n.WEDNESDAY, n.ETF, "gap")])
    result = _run(ledger, current, old)
    queued = result["issues"][0]["recovery_batch_id"]
    assert _review(ledger) == before
    assert ledger.current_issue(str(n.MONDAY), n.ETF)["id"] == ordinary
    assert not ledger.open_revisions() and not ledger.current_issue(str(n.TUESDAY), n.SZ)
    assert not ledger.current_issue(str(n.WEDNESDAY), n.ETF)
    # A new edition has a later failure. Retire the queued recovery before sending.
    renewed = n._snapshot(n.WEDNESDAY, 4, n._event(n.WEDNESDAY), rows=[n._row(n.WEDNESDAY, n.ETF, "gap")])
    batches = n._poll(ledger, renewed, old, initial)
    assert ledger.status(queued)["status"] == "canceled"
    assert [m["asset"] for b, ms in batches if b["day"] == str(n.WEDNESDAY) for m in ms] == [n.ETF, n.AUDIT]
    assert not any(b["category"] == "recovery" for b, _ in batches)


@pytest.mark.parametrize("state", ["pending", "indeterminate", "rejected"])
def test_original_without_receipt_never_gets_recovery(ledger, state):
    alarm, = n._poll(ledger, n._snapshot(n.MONDAY, 1, n._event(n.MONDAY)))
    if state != "pending":
        n._deliver(ledger, [alarm], n.CardReceipt(state, None))
    result = _run(ledger, n._snapshot(n.WEDNESDAY, 3),
                  n._snapshot(n.TUESDAY, 2, n._event(n.TUESDAY, closed=True)))
    assert result["status"] == "reconciled" and "recovery_batch_id" not in result["issues"][0]
    assert ledger.status(alarm[0]["id"])["status"] == ("canceled" if state == "pending" else state)
    assert not ledger.batches(str(n.WEDNESDAY))


@pytest.mark.parametrize("bad", ["early", "other", "missing", "invalid", "unverified", "same_day", "older"])
def test_no_resolution_without_matching_current_proof(ledger, bad):
    first = n._snapshot(n.MONDAY, 1, n._event(n.MONDAY, hour=13))
    n._deliver(ledger, n._poll(ledger, first))
    current = n._snapshot(n.WEDNESDAY, 4)
    resolution = n._event(n.TUESDAY, closed=True)
    if bad == "early":
        resolution["last_processed_at"] = "2026-12-14T11:00:00+08:00"
    elif bad == "other":
        resolution["kind"] = "manual_review"
    elif bad == "unverified":
        current = n._snapshot(n.WEDNESDAY, 4, dict(n._event(n.WEDNESDAY), state="unverified"))
    old = n._snapshot(n.TUESDAY, 2, resolution)
    if bad == "missing":
        old.report.pop(n.REVISION)
    elif bad == "invalid":
        old.report[n.REVISION]["evidence"]["receipts"] = {}
    elif bad in {"same_day", "older"}:
        with ledger.conn:
            ledger.checked(str(n.TUESDAY), "checked")
            generated = old.report["generated_at"] if bad == "same_day" else "2026-12-16T00:03:00+08:00"
            ledger.save_report(str(n.TUESDAY), "prior", generated)
    before = _review(ledger)
    result = _run(ledger, current, old)
    assert result["status"] in {"skipped", "pending"}
    assert result.get("reason") or result["issues"][0]["reason"]
    assert _review(ledger) == before and ledger.current_issue(n.TARGET, n.AUDIT)
    assert not ledger.batches(str(n.WEDNESDAY))


@pytest.mark.parametrize("step", ["calendar", "interrupted"])
def test_plan_failure_must_have_its_own_confirmed_attempt(ledger, step):
    # Plan identity and receipt shape follow _collect_rows, _read_window and _validate_groups.
    event = dict(n._event(n.MONDAY, target=str(n.MONDAY), step=step, count=None), scope="plan")
    first = n._snapshot(n.MONDAY, 1, event)
    first.report[n.REVISION]["evidence"].update(confirmed=event["evidence"], attempts=[{
        "run_id": event["evidence"]["run_id"], "at": event["last_processed_at"], "status": "FAILURE",
        "planned_date": str(n.MONDAY), "failed_step": step,
    }])
    n._deliver(ledger, n._poll(ledger, first))
    original = ledger.current_issue(str(n.MONDAY), "adj_factor_revision/plan/" + step)
    current = n._snapshot(n.WEDNESDAY, 3)
    good = n._snapshot(n.MONDAY if step == "interrupted" else n.TUESDAY, 2)
    section = good.report[n.REVISION]
    evidence = section["evidence"]
    ref = evidence["confirmed"]
    if step == "calendar":
        section["notifications"] = [dict(event, state="resolved", count=0, evidence=ref)]
    else:
        # A full retry after interruption has a confirmed target history, not a calendar resolution.
        section["status"] = "complete"
        section["current"] = [{
            **section["totals"], "trade_date": n.TARGET, "planned_dates": [str(n.MONDAY)],
            "history": [{"confirmed": True, "manual": False, "planned_dates": [str(n.MONDAY)]}],
        }]
        evidence["receipts"][n.TARGET] = [dict(ref, sha256="d" * 64)]
    assert _run(ledger, current, good)["status"] == "pending"
    evidence.update(runs=[ref["run_id"]], attempts=[{
        "run_id": ref["run_id"], "at": f"{section['business_date']}T14:00:00+08:00", "status": "SUCCESS",
        "planned_date": str(n.MONDAY), "failed_step": None,
    }])
    result = _run(ledger, current, good)
    assert result["status"] == "reconciled" and result["issues"][0]["issue_id"] == original["id"]


@pytest.mark.parametrize("which", ["latest", "specified"])
def test_read_failure_changes_no_issue_or_review(ledger, which):
    issue_id = _open_plan(ledger)
    before = _review(ledger)
    calls = []

    def fetch(day, known):
        calls.append(day)
        if day == (p.THURSDAY if which == "latest" else p.WEDNESDAY):
            return n.ReportRead("unavailable")
        return p.snapshot(day, 3)

    result = n.notifications.reconcile_revision(
        ledger, datetime(2026, 12, 18, tzinfo=n.registry.SHANGHAI), n.MONDAY, p.WEDNESDAY, lambda _: p.CALENDAR, fetch,
    )
    assert calls == ([p.THURSDAY] if which == "latest" else [p.THURSDAY, p.WEDNESDAY])
    assert result["status"] == "skipped" and _review(ledger) == before
    assert not any(row["receipt"] for row in ledger.plan_progress(issue_id))


def _cli(monkeypatch, tmp_path, day="2026-12-15"):
    monkeypatch.setattr(n.notifications, "STATE_DIR", tmp_path)
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_NOTIFY_START_DATE", str(n.MONDAY))
    for key in ("WEBHOOK_URL", "WEBHOOK_SECRET"):
        monkeypatch.delenv("GOLDENSHARE_DATA_AUDIT_FEISHU_" + key, raising=False)
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--reconcile-revision", day])
    monkeypatch.setattr(n.notifications, "deliver_round", lambda *_: pytest.fail("Directed review cannot send"))
    monkeypatch.setattr(n.source, "_query", lambda *_: pytest.fail("Unexpected DG query"))
    monkeypatch.setattr(n.notifications, "read_calendar", lambda *_args, **_kw: p.CALENDAR)


def test_cli_no_bot_four_requests_same_lock_and_read_only_status(tmp_path, monkeypatch, capsys):
    _cli(monkeypatch, tmp_path)
    path = tmp_path / "delivery.sqlite3"
    assert n.notifications.main() == 1 and not path.exists()
    assert "不存在" in json.loads(capsys.readouterr().out)["reason"]
    with closing(n.open_ledger(path)) as db:
        book = n.DeliveryLedger(db)
        first, = n._poll(book, n._snapshot(n.MONDAY, 1, n._event(n.MONDAY)))
        with db:
            book.sending(first[0]["id"], "sent")
            book.finish(first[0]["id"], n.ACCEPTED, "received")
        before = _review(book)
    with (tmp_path / "poll.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert n.notifications.main() == 1
        assert "正在使用" in json.loads(capsys.readouterr().out)["reason"]
    processed = n._snapshot(n.TUESDAY, 2, n._event(n.TUESDAY, closed=True))
    latest = n._snapshot(n.WEDNESDAY, 3)
    requests = []

    def query(document, variables, deadline):
        requests.append(document)
        if document == n.source._RUNS:
            day = variables["filter"]["tags"][0]["value"]
            run = {str(n.TUESDAY): processed, str(n.WEDNESDAY): latest}[day]
            return {"runsOrError": {"__typename": "Runs", "results": [{"runId": run.run_id}]}}
        snap = {processed.run_id: processed, latest.run_id: latest}[variables["id"]]
        return {"logsForRun": {"events": [{
            "stepKey": "generate_data_audit_summary",
            "metadataEntries": [{"label": "data_audit_summary", "jsonString": json.dumps(snap.report)}],
        }]}}

    class AuditClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 17, 0, 10, tzinfo=n.registry.SHANGHAI).astimezone(tz)

    monkeypatch.setattr(n.source, "_query", query)
    monkeypatch.setattr(n.notifications, "datetime", AuditClock)
    assert n.notifications.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["requested_day"] == "2026-12-15" and result["latest_day"] == "2026-12-16"
    assert n.notifications.main() == 1
    assert json.loads(capsys.readouterr().out)["status"] == "skipped"
    assert requests == [n.source._RUNS, n.source._OUTPUT] * 2
    batch = result["issues"][0]["recovery_batch_id"]
    original = path.read_bytes()
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--status", batch])
    assert n.notifications.main() == 0
    status = json.loads(capsys.readouterr().out)
    assert status["day"] == "2026-12-16" and status["attempts"] == 0 and status["status"] == "pending"
    assert path.read_bytes() == original
    with closing(n.open_ledger(path, read_only=True)) as db:
        assert _review(n.DeliveryLedger(db)) == before


def test_pre_revision_ledger_gains_empty_tables_without_touching_review(tmp_path, monkeypatch, capsys):
    # §13 successful date and no issue or delivery. Original schema from 37f058418.
    _cli(monkeypatch, tmp_path)
    path = tmp_path / "delivery.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE issue (
                id INTEGER PRIMARY KEY, day TEXT NOT NULL, asset TEXT NOT NULL, kind TEXT NOT NULL,
                status TEXT NOT NULL, summary_run_id TEXT);
            CREATE UNIQUE INDEX open_issue ON issue(day, asset) WHERE status='open';
            CREATE INDEX open_issue_day ON issue(day) WHERE status='open';
            CREATE TABLE delivery (
                id TEXT PRIMARY KEY, day TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                receipt_code INTEGER);
            CREATE INDEX sendable_delivery ON delivery(status, day);
            CREATE TABLE member (
                delivery_id TEXT NOT NULL REFERENCES delivery(id), issue_id INTEGER NOT NULL REFERENCES issue(id),
                kind TEXT NOT NULL, text TEXT NOT NULL, summary_run_id TEXT, active INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(delivery_id, issue_id));
            CREATE UNIQUE INDEX reserved_notice ON member(issue_id, kind) WHERE active=1;
            CREATE TABLE review (
            day TEXT PRIMARY KEY, checked_at TEXT NOT NULL, run_id TEXT, generated_at TEXT,
            month_complete INTEGER NOT NULL DEFAULT 0)""")
        db.execute("INSERT INTO review VALUES ('2026-12-11','checked','old','generated',1)")
    for _ in range(2):
        assert n.notifications.main() == 1
        assert "没有已跟踪" in json.loads(capsys.readouterr().out)["reason"]
        with closing(n.open_ledger(path, read_only=True)) as db:
            assert _review(n.DeliveryLedger(db)) == [("2026-12-11", "checked", "old", "generated", 1)]
            for table in ["issue", "delivery", "member", "plan_progress", "delivery_split"]:
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize("args", [
    ["20261215"], ["2026-13-15"], [], ["2026-12-15", "--once"],
    ["2026-12-15", "--preview", "x"], ["2026-12-15", "--status", "x"],
])
def test_strict_cli_date_and_exclusive_mode(tmp_path, monkeypatch, args):
    _cli(monkeypatch, tmp_path)
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--reconcile-revision", *args])
    with pytest.raises(SystemExit) as error:
        n.notifications.main()
    assert error.value.code == 2 and not list(tmp_path.iterdir())


@pytest.mark.parametrize(("requested", "reason"), [
    ("2026-12-11", "起始日"), ("2026-12-16", "最近日报日"),
    ("2026-12-17", "最近日报日"), ("2026-12-13", "休市"),
])
def test_day_outside_directed_scope_never_reads_dg(ledger, requested, reason):
    _open_plan(ledger)
    start = date(2026, 12, 12)
    result = n.notifications.reconcile_revision(
        ledger, datetime(2026, 12, 17, tzinfo=n.registry.SHANGHAI), start, date.fromisoformat(requested),
        lambda _: p.CALENDAR, lambda *_: pytest.fail("Out of scope"),
    )
    assert result["status"] == "skipped" and reason in result["reason"]


def test_missing_calendar_leaves_tracked_plan_unchanged(ledger):
    issue_id = _open_plan(ledger)

    def unavailable(_day):
        raise OSError

    for calendar in [unavailable, lambda _: {}, lambda _: {p.THURSDAY: True}]:
        result = n.notifications.reconcile_revision(
            ledger, datetime(2026, 12, 18, tzinfo=n.registry.SHANGHAI), n.MONDAY, p.WEDNESDAY,
            calendar, lambda *_: pytest.fail("Calendar unavailable"),
        )
        assert result["status"] == "skipped" and result["reason"]
    assert ledger.current_issue(p.PLAN, p.MISSED)["id"] == issue_id
