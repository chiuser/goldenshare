"""Feishu §15.2. Exercise the planner, SQLite and signed bodies with an isolated sender."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace

import pytest

from orchestrator.defs.daily_data_audit.evidence import DeliveryEvidence
from tests import test_daily_data_audit_notifications as n

DAY = n.MONDAY
LABEL = DAY.isoformat()
LIMIT = n.CardReceipt("retryable", 11232)
ledger = n.ledger


def _mixed(version, *, waiting=False, closed=False):
    # The producer's unavailable section cannot verify an earlier revision notice.
    snapshot = n._snapshot(DAY, version, n._event(DAY, closed=closed, hour=10 + version),
                           rows=[n._row(DAY, n.ETF, "gap")])
    if waiting:
        snapshot.report[n.REVISION]["status"] = "unavailable"
    return snapshot


def test_revision_waiting_in_same_batch_does_not_block_etf_gap(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    with closing(n.open_ledger(path)) as conn:
        ledger = n.DeliveryLedger(conn)
        (original, members), = n._poll(ledger, _mixed(1))
        assert [m["asset"] for m in members] == [n.ETF, n.AUDIT]
        (ready, sending), = n._poll(ledger, _mixed(2, waiting=True))
        assert ready["id"] == original["id"]
        assert [m["asset"] for m in sending] == [n.ETF]
        card, = n._deliver(ledger, [(ready, sending)])
        assert n._card_text(card, DAY)[0] == n.ETF
        assert "股票复权因子" not in str(card)
        assert ledger.last_accepted_kind(members[1]["issue_id"]) is None
        child, = ledger.batches(LABEL)
        assert ledger.members(child["id"]) == [members[1]]
        old = conn.execute("SELECT * FROM member WHERE delivery_id=? AND active=0", (original["id"],)).fetchone()
        assert old["issue_id"] == members[1]["issue_id"]

    with closing(n.open_ledger(path)) as conn:
        ledger = n.DeliveryLedger(conn)
        assert not n._poll(ledger, _mixed(3, waiting=True))
        current = _mixed(4)
        (batch, restored), = n._poll(ledger, current)
        assert batch["id"] == child["id"]
        assert [(m["issue_id"], m["summary_run_id"]) for m in restored] == [(old["issue_id"], current.run_id)]
        issue = ledger.revision_issue(n.TARGET, n.AUDIT)
        assert issue["delivery_id"] == child["id"] and issue["text"] != old["text"]
        assert tuple(conn.execute("SELECT * FROM member WHERE delivery_id=? AND active=0",
                                  (original["id"],)).fetchone()) == tuple(old)
        card, = n._deliver(ledger, [(batch, restored)], LIMIT)
        assert "股票复权因子" in str(card) and n.ETF not in str(card)
        assert ledger.status(child["id"])["status"] == "retryable"
        n._deliver(ledger, n._poll(ledger, current))
        assert ledger.last_accepted_kind(old["issue_id"]) == "revision_audit_failed"
        assert not n._poll(ledger, current)
    with closing(n.open_ledger(path, read_only=True)) as conn:
        status = n.DeliveryLedger(conn).status(child["id"])
        assert (status["parent_id"], status["prior_attempts"], status["attempts"]) == (original["id"], 0, 2)


def test_unsent_resolution_cancels_child_without_borrowing_parent_receipt(ledger):
    n._poll(ledger, _mixed(1))
    n._deliver(ledger, n._poll(ledger, _mixed(2, waiting=True)))
    child, = ledger.batches(LABEL)
    assert not n._poll(ledger, _mixed(3, closed=True))
    issue = ledger.revision_issue(n.TARGET, n.AUDIT)
    assert issue["status"] == "recovered" and issue["delivery_id"] == child["id"]
    assert ledger.last_accepted_kind(issue["id"]) is None
    assert ledger.status(child["id"])["status"] == "canceled"
    assert not n._poll(ledger, _mixed(1))


def test_retryable_members_split_twice_and_keep_only_one_retry(tmp_path):
    dates = ["2026-12-09", "2026-12-10", n.TARGET]

    def report(version, known):
        events = [n._event(DAY, target=d, hour=10 + version) for d in dates]
        for event in events[known:]:
            event["state"] = "unverified"
        return n._snapshot(DAY, version, *events)

    path = tmp_path / "retry.sqlite3"
    with closing(n.open_ledger(path)) as conn:
        book = n.DeliveryLedger(conn)
        (first, members), = n._poll(book, report(1, 3))
        assert [m["day"] for m in members] == dates
        n._deliver(book, [(first, members)], LIMIT)
        parent = first["id"]
    for i, day in enumerate(dates):
        with closing(n.open_ledger(path)) as conn:
            book = n.DeliveryLedger(conn)
            (batch, ready), = n._poll(book, report(i + 2, i + 1))
            assert batch["id"] == parent and batch["status"] == "retryable"
            assert [m["day"] for m in ready] == [day]
            card, = n._deliver(book, [(batch, ready)], LIMIT)
            assert [d for d in dates if d in str(card)] == [day]
            status = book.status(parent)
            assert status["status"] == "rejected"
            assert (status["prior_attempts"], status["attempts"]) == ((0, 2) if i == 0 else (1, 1))
            if i < 2:
                child, = book.batches(LABEL)
                assert book.status(child["id"])["parent_id"] == parent
                assert (child["prior_attempts"], child["attempts"]) == (1, 0)
                assert [m["day"] for m in book.members(child["id"])] == dates[i + 1:]
                parent = child["id"]
            else:
                assert not n._poll(book, report(6, 3))
                assert not any(book.last_accepted_kind(m["issue_id"]) for m in members)


@pytest.mark.parametrize("recurs", [False, True])
def test_mixed_recovery_keeps_its_proof_unless_a_new_failure_supersedes_it(ledger, recurs):
    n._deliver(ledger, n._poll(ledger, _mixed(1)))
    closed = n._snapshot(DAY, 2, n._event(DAY, hour=12, closed=True))
    (recovery, original), = n._poll(ledger, closed)
    assert recovery["category"] == "recovery" and len(original) == 2
    missing = n._snapshot(DAY, 3)
    missing.report.pop(n.REVISION)
    (batch, ready), = n._poll(ledger, missing)
    assert batch["id"] == recovery["id"] and ready == original[:1]
    card, = n._deliver(ledger, [(batch, ready)])
    assert n._title(card) == "已恢复" and n._card_text(card, DAY)[0] == n.ETF
    held, = ledger.batches(LABEL)
    assert held["category"] == "recovery" and ledger.members(held["id"]) == original[1:]
    current = n._snapshot(DAY, 4, n._event(DAY, hour=14, closed=not recurs))
    (next_batch, members), = n._poll(ledger, current)
    if recurs:
        assert ledger.status(held["id"])["status"] == "canceled"
        assert next_batch["category"] == "alerts" and members[0]["issue_id"] != original[1]["issue_id"]
    else:
        assert next_batch["id"] == held["id"] and members == original[1:]
        assert members[0]["summary_run_id"] == closed.run_id
    card, = n._deliver(ledger, [(next_batch, members)])
    assert (n._title(card) == "已恢复") is not recurs
    assert not n._poll(ledger, current)


def test_split_is_atomic_and_restart_can_only_send_the_active_members(tmp_path, monkeypatch):
    path = tmp_path / "interrupted.sqlite3"
    waiting = _mixed(2, waiting=True)
    with closing(n.open_ledger(path)) as conn:
        book = n.DeliveryLedger(conn)
        (first, original), = n._poll(book, _mixed(1))
        split = book.split_pending

        def stop_after_move(*args):
            split(*args)
            raise InterruptedError

        monkeypatch.setattr(book, "split_pending", stop_after_move)
        with pytest.raises(InterruptedError):
            n._poll(book, waiting)
        assert book.members(first["id"]) == original
        assert conn.execute("SELECT COUNT(*) FROM delivery_split").fetchone()[0] == 0
        assert book.review(LABEL)["run_id"] == original[0]["summary_run_id"]

    with closing(n.open_ledger(path)) as conn:
        book = n.DeliveryLedger(conn)
        planned, = n._poll(book, waiting)
        assert planned[0]["id"] == first["id"]
        parent, child = book.batches(LABEL)
        assert book.members(child["id"]) == original[1:]

    def stop_after_send(_url, body):
        request = json.loads(body)
        assert request["sign"] and len(body) <= 20_000
        assert n._card_text(request["card"], DAY)[0] == n.ETF
        assert "股票复权因子" not in body.decode()
        raise InterruptedError

    with closing(n.open_ledger(path)) as conn:
        book = n.DeliveryLedger(conn)
        resumed, = n._poll(book, waiting)
        assert resumed[0]["id"] == parent["id"] and resumed[1] == planned[1]
        with pytest.raises(InterruptedError):
            n.notifications.deliver_round(book, [resumed], "fixture", "fixture", send=stop_after_send)
    with closing(n.open_ledger(path)) as conn:
        book = n.DeliveryLedger(conn)
        (retry, members), = n._poll(book, _mixed(3))
        assert book.status(parent["id"])["status"] == "indeterminate"
        assert retry["id"] == child["id"] and retry["prior_attempts"] == retry["attempts"] == 0
        assert [m["asset"] for m in members] == [n.AUDIT]
        n._deliver(book, [(retry, members)])
        resolved = n._snapshot(DAY, 4, n._event(DAY, hour=14, closed=True))
        (recovery, restored), = n._poll(book, resolved)
        assert recovery["category"] == "recovery" and [m["asset"] for m in restored] == [n.AUDIT]


DAILY = "silver_dc_daily"
MEMBER = "silver_dc_member"


def _overdue(key):
    return n._row(n.DAY, key, "pending", update="overdue")


def test_single_query_includes_later_batches_and_only_selected_mixed_batch_splits(ledger):
    day = str(n.DAY)
    calls = []
    first = {n.DAY: n._ready(n.DAY, 1, _overdue(DAILY))}
    (initial, members), = n._round(ledger, first)
    n._deliver(ledger, [(initial, members)], LIMIT)
    all_rows = {n.DAY: n._ready(n.DAY, 2, _overdue(DAILY), _overdue(MEMBER), n._row(n.DAY, n.ETF, "gap"))}

    def lookup(_day, _calendar, _now, keys):
        calls.append(keys)
        return {DAILY: "unpublished" if len(calls) == 1 else "unverified", MEMBER: "unverified"}

    # Retryable goes first. The second, mixed batch must remain intact.
    (old, ready), = n._round(ledger, all_rows, verify_overdue=lookup)
    assert old["id"] == initial["id"] and [m["asset"] for m in ready] == [DAILY]
    _, later = ledger.batches(day)
    assert [m["asset"] for m in ledger.members(later["id"])] == [MEMBER, n.ETF]
    assert ledger.conn.execute("SELECT COUNT(*) FROM delivery_split").fetchone()[0] == 0
    # The first batch is now all unverified. Release only the gap from the second.
    (batch, ready), = n._round(ledger, all_rows, verify_overdue=lookup)
    assert batch["id"] == later["id"] and [m["asset"] for m in ready] == [n.ETF]
    n._deliver(ledger, [(batch, ready)])
    assert not n._round(ledger, all_rows, verify_overdue=lookup)
    assert calls == [{DAILY, MEMBER}] * 3
    assert ledger.conn.execute("SELECT COUNT(*) FROM delivery_split").fetchone()[0] == 1
    retry, pending = ledger.batches(day)
    assert retry["id"] == old["id"] and retry["attempts"] == 1
    assert ledger.status(pending["id"])["parent_id"] == later["id"]
    assert not n._round(ledger, all_rows, verify_overdue=n._all_published)
    for item in (retry, pending):
        assert ledger.status(item["id"])["status"] == "canceled"
    assert ledger.current_issue(day, DAILY) and ledger.current_issue(day, MEMBER)


def test_query_failure_holds_only_overdue_and_no_ordinary_evidence_holds_business_cards(ledger, monkeypatch):
    rows = [_overdue(MEMBER), n._row(n.DAY, n.ETF, "gap"),
            n._row(n.DAY, "raw_tushare_dc_index", "pending", reason="manual_review")]
    snapshot = {n.DAY: n._ready(n.DAY, 1, *rows)}

    def failed(*_args):
        raise OSError

    monkeypatch.setattr(n.source, "local_dagster_postgres_config", failed)
    batch, = n._round(ledger, snapshot, verify_overdue=n.source.read_overdue_publications)
    assert [m["kind"] for m in batch[1]] == ["gap", "manual_review"]
    unavailable = {n.DAY: n.ReportRead("unavailable")}
    assert not n._round(ledger, unavailable, verify_overdue=lambda *_: pytest.fail("No current overdue evidence"))
    assert len(ledger.batches(str(n.DAY))) == 2
    card, = n._deliver(ledger, n._round(ledger, snapshot, verify_overdue=n.source.read_overdue_publications))
    assert n._card_text(card)[0] == "2 项需要处理" and MEMBER not in str(card)


def test_publication_results_isolate_invalid_bindings_missing_keys_and_exact_dates(monkeypatch):
    # Real registry targets. The incomplete return and wrong as-of below are deliberate defects.
    targets = {t.asset_key: t for t in n.registry.targets_for_day(n.DAY, n.SSE)}
    weekly = "silver_index_weekly"
    monthly = "silver_index_monthly"
    snapshot = "silver_stock_basic"
    targets[snapshot] = replace(targets[snapshot], expected_date=None)
    monkeypatch.setattr(n.source, "targets_for_day", lambda *_: targets.values())
    monkeypatch.setattr(n.source, "local_dagster_postgres_config", lambda *_: (None, "fixture"))
    monkeypatch.setattr(n.source, "create_engine", lambda *_args, **_kw: SimpleNamespace(
        connect=lambda: closing(SimpleNamespace(close=lambda: None)), dispose=lambda: None,
    ))
    calls = []

    def evidence(_conn, requested, day, now):
        assert day == n.DAY and now == n.NOW
        calls.append({t.asset_key for t in requested})
        # DeliveryEvidence(None) is a row from the outer join without a matching event.
        return {
            (DAILY, str(n.DAY)): DeliveryEvidence(),
            (MEMBER, str(n.DAY)): DeliveryEvidence(SimpleNamespace()),
            (weekly, None): DeliveryEvidence(SimpleNamespace(
                asset_materialization=n.dg.AssetMaterialization(weekly, metadata={"trade_date": "2026-12-10"}))),
            (monthly, "2026-12"): DeliveryEvidence(SimpleNamespace(
                asset_materialization=n.dg.AssetMaterialization(monthly, metadata={"trade_date": "2026-12-11"}))),
        }

    monkeypatch.setattr(n.source, "load_publication_evidence", evidence)
    keys = {DAILY, MEMBER, n.ETF, weekly, monthly, snapshot, "unknown"}
    assert n.source.read_overdue_publications(n.DAY, n.SSE, n.NOW, keys) == {
        DAILY: "unpublished", MEMBER: "published", n.ETF: "unverified", weekly: "unverified",
        monthly: "published", snapshot: "unverified", "unknown": "unverified",
    }
    assert n.source.read_overdue_publications(n.DAY, n.SSE, n.NOW, {"unknown"}) == {"unknown": "unverified"}
    assert calls == [{DAILY, MEMBER, n.ETF, weekly, monthly}]


def test_status_reads_existing_ledger_before_and_after_first_write(tmp_path, monkeypatch, capsys):
    path = tmp_path / "delivery.sqlite3"
    # The delivery table as of 7e9b25dd2, prior to any split records.
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""CREATE TABLE delivery (
            id TEXT PRIMARY KEY, day TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            receipt_code INTEGER)""")
        conn.execute("INSERT INTO delivery VALUES ('old',?,'alerts','accepted','t','t',1,0)", (LABEL,))
    original = path.read_bytes()
    monkeypatch.setattr(n.notifications, "STATE_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--status", "old"])
    for _ in range(2):
        assert n.notifications.main() == 0
        assert json.loads(capsys.readouterr().out) == {
            "id": "old", "day": LABEL, "category": "alerts", "status": "accepted", "created_at": "t",
            "updated_at": "t", "attempts": 1, "receipt_code": 0, "parent_id": None, "prior_attempts": 0,
        }
        assert path.read_bytes() == original
        with closing(n.open_ledger(path)) as conn:
            assert n.DeliveryLedger(conn).status("unknown") is None
        original = path.read_bytes()


@pytest.mark.parametrize("receipt", [n.CardReceipt("indeterminate", None), n.CardReceipt("rejected", 19021)])
def test_failed_parent_never_retries_or_claims_an_accepted_child(ledger, receipt):
    n._poll(ledger, _mixed(1))
    first, = n._poll(ledger, _mixed(2, waiting=True))
    n._deliver(ledger, [first], receipt)
    fresh = _mixed(3)
    child, = n._poll(ledger, fresh)
    assert [m["asset"] for m in child[1]] == [n.AUDIT]
    n._deliver(ledger, [child])
    assert not n._poll(ledger, fresh)
    status = ledger.status(first[0]["id"])
    assert (status["status"], status["attempts"]) == (receipt.status, 1)
    assert ledger.last_accepted_kind(first[1][0]["issue_id"]) is None
    assert ledger.last_accepted_kind(child[1][0]["issue_id"]) == "revision_audit_failed"
