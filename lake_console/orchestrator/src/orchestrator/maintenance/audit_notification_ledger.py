"""Local delivery state. Callers hold the poll lock for the lifetime of a write session."""

import json
import sqlite3
from datetime import date
from pathlib import Path
from uuid import uuid4

from orchestrator.defs.notifications.feishu import CardReceipt
from orchestrator.maintenance.audit_notification_cards import REPORT_ASSET

PENDING = ("pending", "retryable")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS issue (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, asset TEXT NOT NULL, kind TEXT NOT NULL,
    status TEXT NOT NULL, summary_run_id TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS open_issue ON issue(day, asset) WHERE status='open';
CREATE INDEX IF NOT EXISTS open_issue_day ON issue(day) WHERE status='open';
CREATE INDEX IF NOT EXISTS revision_group ON issue(day, asset, id) WHERE asset GLOB 'adj_factor_revision/*';
CREATE TABLE IF NOT EXISTS plan_progress (
    issue_id INTEGER NOT NULL REFERENCES issue(id), interval INTEGER NOT NULL, trade_date TEXT NOT NULL,
    report_day TEXT, summary_run_id TEXT, receipt TEXT, observed_at TEXT,
    PRIMARY KEY(issue_id, interval)
);
CREATE TABLE IF NOT EXISTS delivery (
    id TEXT PRIMARY KEY, day TEXT NOT NULL, category TEXT NOT NULL, status TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, receipt_code INTEGER
);
CREATE INDEX IF NOT EXISTS sendable_delivery ON delivery(status, day);
CREATE TABLE IF NOT EXISTS delivery_split (
    delivery_id TEXT PRIMARY KEY REFERENCES delivery(id),
    parent_id TEXT NOT NULL REFERENCES delivery(id), prior_attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS member (
    delivery_id TEXT NOT NULL REFERENCES delivery(id),
    issue_id INTEGER NOT NULL REFERENCES issue(id), kind TEXT NOT NULL, text TEXT NOT NULL, summary_run_id TEXT,
    active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(delivery_id, issue_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS reserved_notice ON member(issue_id, kind) WHERE active=1;
CREATE INDEX IF NOT EXISTS revision_member ON member(issue_id) WHERE kind GLOB 'revision_*';
CREATE TABLE IF NOT EXISTS review (
    day TEXT PRIMARY KEY, checked_at TEXT NOT NULL, run_id TEXT, generated_at TEXT,
    month_complete INTEGER NOT NULL DEFAULT 0
);
"""


def open_ledger(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    conn = sqlite3.connect(path.as_uri() + ("?mode=ro" if read_only else ""), uri=True)
    conn.row_factory = sqlite3.Row
    if not read_only:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_SCHEMA)
    return conn


class DeliveryLedger:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def recover_interrupted(self, now: str) -> None:
        self.conn.execute(
            "UPDATE delivery SET status='indeterminate', updated_at=? WHERE status='sending'", (now,)
        )

    def review(self, day: str):
        return self.conn.execute("SELECT * FROM review WHERE day=?", (day,)).fetchone()

    def checked(self, day: str, now: str) -> None:
        self.conn.execute(
            """INSERT INTO review(day, checked_at) VALUES (?, ?)
               ON CONFLICT(day) DO UPDATE SET checked_at=excluded.checked_at""", (day, now)
        )

    def save_report(self, day: str, run_id: str, generated: str) -> None:
        self.conn.execute("UPDATE review SET run_id=?, generated_at=? WHERE day=?", (run_id, generated, day))

    def last_generated(self):
        return self.conn.execute("SELECT MAX(generated_at) FROM review").fetchone()[0]

    def finish_month(self, day: str) -> None:
        self.conn.execute("UPDATE review SET month_complete=1 WHERE day=?", (day,))

    def next_old_day(self, start: date, today: date, current: set[date]) -> date | None:
        placeholders = ",".join("?" for _ in current) or "NULL"
        exclusion = f"AND work.day NOT IN ({placeholders})" if current else ""
        row = self.conn.execute(
            """SELECT work.day FROM (
                 SELECT day FROM issue WHERE status='open' AND asset NOT GLOB 'adj_factor_revision/*'
                 UNION SELECT day FROM delivery WHERE status IN ('pending','retryable')
               ) AS work LEFT JOIN review ON review.day=work.day
               WHERE work.day>=? AND work.day<? """ + exclusion +
            " ORDER BY review.checked_at, work.day LIMIT 1",
            (start.isoformat(), today.isoformat(), *(day.isoformat() for day in sorted(current))),
        ).fetchone()
        return date.fromisoformat(row["day"]) if row else None

    def tracked_assets(self, day: str) -> set[str]:
        return {row["asset"] for row in self.conn.execute(
            """SELECT asset FROM issue WHERE day=? AND status='open' AND asset NOT GLOB 'adj_factor_revision/*'
               UNION SELECT issue.asset FROM delivery
               JOIN member ON member.delivery_id=delivery.id JOIN issue ON issue.id=member.issue_id
               WHERE delivery.day=? AND delivery.status IN ('pending','retryable') AND member.active=1
               AND issue.asset NOT GLOB 'adj_factor_revision/*'""",
            (day, day),
        )}

    def open_issue(self, day: str, asset: str, kind: str, run_id: str | None) -> int:
        current = self.current_issue(day, asset)
        if current:
            self.conn.execute("UPDATE issue SET kind=?, summary_run_id=? WHERE id=?", (kind, run_id, current["id"]))
            return current["id"]
        cursor = self.conn.execute(
            "INSERT INTO issue(day,asset,kind,status,summary_run_id) VALUES (?,?,?,'open',?)",
            (day, asset, kind, run_id),
        )
        return cursor.lastrowid

    def current_issue(self, day: str, asset: str):
        return self.conn.execute(
            "SELECT * FROM issue WHERE day=? AND asset=? AND status='open'", (day, asset)
        ).fetchone()

    def pending_revisions(self) -> bool:
        return self.conn.execute(
            """SELECT 1 FROM delivery JOIN member ON member.delivery_id=delivery.id
               JOIN issue ON issue.id=member.issue_id
               WHERE delivery.status IN ('pending','retryable') AND member.active=1
               AND issue.asset GLOB 'adj_factor_revision/*' LIMIT 1"""
        ).fetchone() is not None

    def open_revisions(self):
        return self.conn.execute(
            "SELECT * FROM issue WHERE status='open' AND asset GLOB 'adj_factor_revision/*'"
        ).fetchall()

    def last_plan(self, day, asset):
        # A plan already covered on first read has no delivery member.
        return self.conn.execute(
            """SELECT id, status FROM issue WHERE day=? AND asset=? AND asset GLOB 'adj_factor_revision/*'
               ORDER BY id DESC LIMIT 1""", (day, asset)
        ).fetchone()

    def needs_plan_scope(self, day, asset):
        return self.conn.execute(
            """SELECT 1 FROM issue WHERE day=? AND asset=? AND status='open'
               AND NOT EXISTS (SELECT 1 FROM plan_progress WHERE issue_id=issue.id)""", (day, asset)
        ).fetchone() is not None

    def plan_progress(self, issue_id):
        return self.conn.execute(
            "SELECT * FROM plan_progress WHERE issue_id=? ORDER BY interval", (issue_id,)
        ).fetchall()

    def start_plan(self, issue_id, targets):
        self.conn.executemany(
            "INSERT INTO plan_progress(issue_id,interval,trade_date) VALUES (?,?,?)",
            ((issue_id, interval, day) for day, interval in targets.items()),
        )

    def record_checks(self, issue_id, snapshot, checks, *, directed):
        # Directed reconciliation never advances the regular review row.
        version = {"report_generated_at": snapshot.report["generated_at"]} if directed else {}
        self.conn.executemany(
            """UPDATE plan_progress SET report_day=?, summary_run_id=?, receipt=?, observed_at=?
               WHERE issue_id=? AND interval=? AND trade_date=? AND receipt IS NULL""",
            ((snapshot.report["business_date"], snapshot.run_id, json.dumps({**check["receipt"], **version}),
              check["observed_at"],
              issue_id, check["interval"], check["trade_date"]) for check in checks),
        )

    def revision_issue(self, day, asset):
        # Include withdrawn alerts. A stale report must not reopen a closed occurrence.
        return self.conn.execute(
            """SELECT i.*, m.delivery_id, m.text FROM issue i JOIN member m ON m.issue_id=i.id
               WHERE i.id=coalesce((SELECT id FROM issue WHERE day=?1 AND asset=?2 AND status='open'),
                                   (SELECT id FROM issue WHERE day=?1 AND asset=?2 AND asset GLOB 'adj_factor_revision/*'
                                    ORDER BY id DESC LIMIT 1))
               AND m.kind GLOB 'revision_*'
               ORDER BY m.active DESC, m.rowid DESC LIMIT 1""", (day, asset),
        ).fetchone()

    def move_revision(self, issue_id, day, asset):
        self.conn.execute("UPDATE issue SET day=?, asset=? WHERE id=?", (day, asset, issue_id))

    def save_revision(self, issue, text, run_id):
        # The original delivery's run ID and rendered content remain the receipt for that send.
        self.conn.execute("UPDATE issue SET summary_run_id=? WHERE id=?", (run_id, issue["id"]))
        self.conn.execute(
            "UPDATE member SET text=? WHERE delivery_id=? AND issue_id=?",
            (text, issue["delivery_id"], issue["id"]),
        )

    def cancel_pending(self, issue_id, timestamp):
        rows = self.conn.execute(
            """SELECT delivery.id FROM member JOIN delivery ON delivery.id=member.delivery_id
               WHERE issue_id=? AND active=1 AND delivery.status IN ('pending','retryable')""", (issue_id,)
        ).fetchall()
        for row in rows:
            self.withdraw_member(row["id"], issue_id)
            self.cancel_empty(row["id"], timestamp)

    def end_issue(self, issue_id: int, state: str, run_id: str | None) -> None:
        self.conn.execute("UPDATE issue SET status=?, summary_run_id=? WHERE id=?", (state, run_id, issue_id))

    def last_accepted_kind(self, issue_id: int) -> str | None:
        row = self.conn.execute(
            """SELECT member.kind FROM member JOIN delivery ON delivery.id=member.delivery_id
               WHERE issue_id=? AND active=1 AND delivery.status='accepted'
               AND member.kind!='recovered' ORDER BY updated_at DESC, delivery.rowid DESC LIMIT 1""",
            (issue_id,),
        ).fetchone()
        return row["kind"] if row else None

    def has_notice(self, issue_id: int, kind: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM member WHERE issue_id=? AND kind=? AND active=1", (issue_id, kind)
        ).fetchone() is not None

    def _new_delivery(self, day: str, category: str, now: str, status: str) -> str:
        batch_id = uuid4().hex[:16]
        self.conn.execute(
            "INSERT INTO delivery(id,day,category,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (batch_id, day, category, status, now, now),
        )
        return batch_id

    def queue(
        self, day: str, members: list[tuple[int, str, str]], category: str, now: str, run_id: str | None,
    ) -> str | None:
        if not members:
            return
        batch_id = self._new_delivery(day, category, now, "pending")
        self.conn.executemany(
            "INSERT INTO member(delivery_id,issue_id,kind,text,summary_run_id) VALUES (?,?,?,?,?)",
            ((batch_id, issue, kind, message, run_id) for issue, kind, message in members),
        )
        return batch_id

    def split_pending(self, parent, held: list[dict], now: str) -> str:
        # Snapshot attempts before the parent sends. Later requests exclude these members.
        child = self._new_delivery(parent["day"], parent["category"], now, parent["status"])
        self.conn.execute(
            "INSERT INTO delivery_split(delivery_id,parent_id,prior_attempts) VALUES (?,?,?)",
            (child, parent["id"], parent["prior_attempts"] + parent["attempts"]),
        )
        for member in held:
            self.withdraw_member(parent["id"], member["issue_id"])
        self.conn.executemany(
            "INSERT INTO member(delivery_id,issue_id,kind,text,summary_run_id) VALUES (?,?,?,?,?)",
            ((child, m["issue_id"], m["kind"], m["text"], m["summary_run_id"]) for m in held),
        )
        return child

    def batches(self, day: str):
        return self.conn.execute(
            """SELECT d.*, coalesce(s.prior_attempts,0) AS prior_attempts FROM delivery d
               LEFT JOIN delivery_split s ON s.delivery_id=d.id
               WHERE d.day=? AND d.status IN ('pending','retryable')
               ORDER BY d.status='retryable' DESC, d.rowid""", (day,)
        ).fetchall()

    def members(self, batch_id: str) -> list[dict]:
        return [dict(row) for row in self.conn.execute(
            """SELECT member.issue_id, issue.day, issue.asset, member.kind, member.text, member.summary_run_id
               FROM member JOIN issue ON issue.id=member.issue_id
               WHERE delivery_id=? AND active=1 ORDER BY member.rowid""", (batch_id,)
        )]

    def update_member(self, batch_id: str, issue_id: int, message: str, run_id: str | None) -> None:
        self.conn.execute(
            "UPDATE member SET text=?, summary_run_id=? WHERE delivery_id=? AND issue_id=?",
            (message, run_id, batch_id, issue_id),
        )

    def withdraw_member(self, batch_id: str, issue_id: int) -> None:
        self.conn.execute("UPDATE member SET active=0 WHERE delivery_id=? AND issue_id=?", (batch_id, issue_id))

    def cancel_empty(self, batch_id: str, now: str) -> None:
        self.conn.execute(
            """UPDATE delivery SET status='canceled', updated_at=? WHERE id=?
               AND NOT EXISTS (SELECT 1 FROM member WHERE delivery_id=? AND active=1)""",
            (now, batch_id, batch_id),
        )

    def sending(self, batch_id: str, now: str) -> None:
        self.conn.execute(
            "UPDATE delivery SET status='sending', attempts=attempts+1, updated_at=? WHERE id=?",
            (now, batch_id),
        )

    def finish(self, batch_id: str, receipt: CardReceipt, now: str) -> str:
        status = receipt.status
        if status == "retryable":
            batch = self.status(batch_id)
            if batch["prior_attempts"] + batch["attempts"] >= 2:
                status = "rejected"
        self.conn.execute(
            "UPDATE delivery SET status=?, receipt_code=?, updated_at=? WHERE id=?",
            (status, receipt.code, now, batch_id),
        )
        return status

    def status(self, batch_id: str) -> dict | None:
        # --status also works before the first writable open of an existing ledger.
        if self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_split'").fetchone():
            query = """SELECT d.*, s.parent_id, coalesce(s.prior_attempts,0) AS prior_attempts
                       FROM delivery d LEFT JOIN delivery_split s ON s.delivery_id=d.id WHERE d.id=?"""
        else:
            query = "SELECT *, NULL AS parent_id, 0 AS prior_attempts FROM delivery WHERE id=?"
        row = self.conn.execute(query, (batch_id,)).fetchone()
        return dict(row) if row else None


def delivery_category(asset: str, kind: str) -> str:
    if asset == REPORT_ASSET:
        return "report"
    return "recovery" if kind == "recovered" else "alerts"
