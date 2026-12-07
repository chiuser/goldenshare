"""Durable shadow state, with no network transport or production database connection."""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3

from src.biz.services.wealth.news_intelligence import scheduled_screening as schedule


_DDL = """
CREATE TABLE IF NOT EXISTS batch (
    end_at TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'WAITING',
    snapshot TEXT, records TEXT, summary TEXT
);
CREATE TABLE IF NOT EXISTS digest (
    key TEXT PRIMARY KEY, due TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'WAITING',
    detail TEXT
);
CREATE TABLE IF NOT EXISTS cctv (
    day TEXT PRIMARY KEY, sections TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    key TEXT PRIMARY KEY, kind TEXT NOT NULL, group_key TEXT NOT NULL, part INTEGER NOT NULL,
    payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
    attempts INTEGER NOT NULL DEFAULT 0, next_at TEXT,
    UNIQUE (group_key, part)
);
CREATE TABLE IF NOT EXISTS attempt (
    message_key TEXT NOT NULL, number INTEGER NOT NULL, started TEXT NOT NULL, outcome TEXT,
    PRIMARY KEY (message_key, number)
);
CREATE TABLE IF NOT EXISTS feishu_card (
    message_key TEXT PRIMARY KEY, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_anchor (
    key INTEGER PRIMARY KEY CHECK (key = 1), start_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_input (
    end_at TEXT PRIMARY KEY, checksum TEXT NOT NULL, content BLOB, observed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_seen (
    source_key TEXT PRIMARY KEY, published_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_live_seen_published ON live_seen(published_at);
CREATE TABLE IF NOT EXISTS cctv_observation (
    day TEXT PRIMARY KEY, row_count INTEGER NOT NULL
);
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _when(value: datetime) -> str:
    return schedule.beijing(value).isoformat()


@dataclass(frozen=True)
class SimulatedReceipt:
    outcome: str
    retry_after: timedelta = timedelta()


class ShadowLedger:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript(_DDL)

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def tick(self, after: datetime, through: datetime):
        with self._write() as db:
            db.executemany("INSERT INTO batch(end_at) VALUES (?) ON CONFLICT DO NOTHING",
                           ((_when(end),) for end in schedule.batch_ends(after, through)))
            db.executemany("INSERT INTO digest(key, due) VALUES (?, ?) ON CONFLICT DO NOTHING",
                           ((slot.key, _when(slot.due)) for slot in schedule.digest_slots(after, through)))
            due = db.execute("SELECT * FROM digest WHERE status = 'WAITING' AND due <= ? ORDER BY due",
                             (_when(through),)).fetchall()
            for row in due:
                at = datetime.fromisoformat(row["due"])
                slot = next(slot for slot in schedule.slots_on(at.date()) if slot.key == row["key"])
                self._finalize_slot(db, slot, through)

    def begin_batch(self, end: datetime, snapshot_sha: str) -> bool:
        at = _when(end)
        with self._write() as db:
            row = db.execute("SELECT * FROM batch WHERE end_at = ?", (at,)).fetchone()
            if row is None or row["snapshot"] not in (None, snapshot_sha):
                raise ValueError("筛选批次尚未计划或快照哈希不一致")
            if row["status"] == "COMPLETE":
                return False
            db.execute("UPDATE batch SET snapshot = ?, status = 'RUNNING' WHERE end_at = ?",
                       (snapshot_sha, at))
            return True

    def finish_batch(self, end: datetime, records: list[dict], summary: dict):
        ready = (len(records) == summary["expected"] and not summary["failure"]
                 and not any(row["unresolved"] or row["decision"] == "VERIFY" for row in records))
        with self._write() as db:
            result = db.execute(
                "UPDATE batch SET records = ?, summary = ?, status = ? WHERE end_at = ? AND status = 'RUNNING'",
                (_json(records), _json(summary), "COMPLETE" if ready else "INCOMPLETE", _when(end)),
            )
            if result.rowcount != 1:
                raise ValueError("筛选批次状态无法提交")

    @staticmethod
    def _enqueue(db, key: str, kind: str, group: str, part: int, payload: dict):
        db.execute("INSERT INTO outbox(key, kind, group_key, part, payload) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(key) DO NOTHING", (key, kind, group, part, _json(payload)))

    def record_instant(self, pending: dict):
        identity = schedule.event_identity(pending["event"])
        payload = {key: value for key, value in pending.items() if key != "recorded_seconds"}
        with self._write() as db:
            key = "instant:" + identity
            self._enqueue(db, key, "instant", key, 1, {**payload, "event_id": identity})

    def freeze_cctv(self, day: date, sections: list[dict]):
        if not sections or any(not section["title"] or not section["content"] for section in sections):
            raise ValueError("需要有序且完整的新闻联播原稿")
        with self._write() as db:
            existing = db.execute("SELECT sections FROM cctv WHERE day = ?", (day.isoformat(),)).fetchone()
            if existing and existing[0] != _json(sections):
                raise ValueError("本日新闻联播原稿已冻结")
            db.execute("INSERT INTO cctv VALUES (?, ?) ON CONFLICT DO NOTHING",
                       (day.isoformat(), _json(sections)))

    def live_start(self, default: datetime) -> datetime:
        with self._write() as db:
            db.execute("INSERT INTO live_anchor VALUES (1, ?) ON CONFLICT DO NOTHING", (_when(default),))
            return datetime.fromisoformat(db.execute("SELECT start_at FROM live_anchor WHERE key = 1").fetchone()[0])

    def seen_live(self, start: datetime, end: datetime) -> set[str]:
        with closing(sqlite3.connect(self.path)) as db:
            return {row[0] for row in db.execute(
                "SELECT source_key FROM live_seen WHERE published_at >= ? AND published_at < ?",
                (_when(start), _when(end)),
            )}

    def read_live_input(self, end: datetime):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT checksum, content, observed FROM live_input WHERE end_at = ?",
                              (_when(end),)).fetchone()

    def stage_live_input(self, end: datetime, digest: str, content: bytes, rows: list[dict], observed: dict):
        with self._write() as db:
            db.execute("INSERT INTO live_input VALUES (?, ?, ?, ?)", (_when(end), digest, content, _json(observed)))
            db.executemany("INSERT INTO live_seen VALUES (?, ?)", (
                (row["id"], _when(datetime.fromisoformat(row["published_at"]))) for row in rows
            ))

    def materialized_live_input(self, end: datetime):
        with self._write() as db:
            db.execute("UPDATE live_input SET content = NULL WHERE end_at = ?", (_when(end),))

    def observe_cctv(self, day: date, count: int):
        with self._write() as db:
            db.execute("INSERT INTO cctv_observation VALUES (?, ?) ON CONFLICT(day) "
                       "DO UPDATE SET row_count = excluded.row_count", (day.isoformat(), count))

    def _finalize_slot(self, db, slot: schedule.DigestSlot, through: datetime):
        group = "digest:" + slot.key
        if slot.name == "cctv":
            edition = db.execute("SELECT sections FROM cctv WHERE day = ?", (slot.due.date().isoformat(),)).fetchone()
            if edition is None:
                observation = db.execute("SELECT row_count FROM cctv_observation WHERE day = ?",
                                         (slot.due.date().isoformat(),)).fetchone()
                detail = "待完整有序的原稿"
                if observation is not None:
                    detail += f"（来源可见 {observation[0]} 段）"
                db.execute("UPDATE digest SET detail = ? WHERE key = ?", (detail, slot.key))
                return
            parts = schedule.cctv_parts(slot.title, json.loads(edition[0]))
        else:
            anchor = db.execute("SELECT start_at FROM live_anchor WHERE key = 1").fetchone()
            if anchor and slot.start < datetime.fromisoformat(anchor[0]):
                db.execute("UPDATE digest SET status = 'SKIPPED', detail = ? WHERE key = ?",
                           ("启用时间晚于本档起点", slot.key))
                return
            rows = db.execute("SELECT * FROM batch WHERE end_at > ? AND end_at <= ? ORDER BY end_at",
                              (_when(slot.start), _when(through))).fetchall()
            by_end = {row["end_at"]: row for row in rows}
            missing = [end for end in map(_when, schedule.batch_ends(slot.start, slot.end))
                       if end not in by_end or by_end[end]["status"] != "COMPLETE"]
            if missing:
                db.execute("UPDATE digest SET detail = ? WHERE key = ?", (_json(missing), slot.key))
                return
            accepted = {json.loads(row[0])["event_id"] for row in db.execute(
                "SELECT payload FROM outbox WHERE kind = 'instant' AND status = 'ACCEPTED'")}
            items = schedule.digest_items(
                (item for row in rows if row["status"] == "COMPLETE" for item in json.loads(row["records"])),
                slot, accepted,
            )
            parts = [{"title": slot.title, "start_at": _when(slot.start), "end_at": _when(slot.end),
                      "items": items}] if items else []
            if any("category" in item for item in items):
                parts[0]["sections"] = schedule.digest_sections(items)
        for part, payload in enumerate(parts, 1):
            self._enqueue(db, f"{group}:{part}", "digest", group, part, payload)
        db.execute("UPDATE digest SET status = ?, detail = NULL WHERE key = ?",
                   ("READY" if parts else "EMPTY", slot.key))

    def frozen_card(self, key: str, build):
        with self._write() as db:
            row = db.execute("SELECT payload FROM feishu_card WHERE message_key = ?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
            payload = build()
            db.execute("INSERT INTO feishu_card VALUES (?, ?)", (key, _json(payload)))
            return payload

    def attempt_next(self, now: datetime, simulate, *, delay: timedelta, max_attempts: int) -> str | None:
        """Claim, send and record one outcome. The caller supplies the transport and retry policy."""
        at = _when(now)
        with self._write() as db:
            row = db.execute("""
                SELECT o.* FROM outbox o
                WHERE o.status IN ('PENDING', 'RETRY') AND (o.next_at IS NULL OR o.next_at <= ?)
                  AND NOT EXISTS (
                    SELECT 1 FROM outbox earlier WHERE earlier.group_key = o.group_key
                    AND earlier.part < o.part AND earlier.status <> 'ACCEPTED'
                  )
                ORDER BY CASE WHEN o.kind = 'instant' THEN 0 ELSE 1 END, o.rowid LIMIT 1
            """, (at,)).fetchone()
            if row is None:
                return None
            key, number = row["key"], row["attempts"] + 1
            db.execute("UPDATE outbox SET status = 'SENDING', attempts = ? WHERE key = ?", (number, key))
            db.execute("INSERT INTO attempt VALUES (?, ?, ?, NULL)", (key, number, at))
        try:
            receipt = simulate(key, json.loads(row["payload"]))
        except (TimeoutError, ConnectionError):
            receipt = SimulatedReceipt("UNKNOWN")
        outcome = receipt.outcome
        if outcome not in {"ACCEPTED", "RETRY", "REJECTED", "UNKNOWN"}:
            raise ValueError("投递回执无效")
        next_at = None
        status = outcome
        if outcome == "RETRY":
            if number >= max_attempts:
                status = "REJECTED"
            else:
                next_at = _when(now + max(receipt.retry_after, delay * 2 ** (number - 1)))
        with self._write() as db:
            changed = db.execute(
                "UPDATE outbox SET status = ?, next_at = ? WHERE key = ? AND status = 'SENDING' AND attempts = ?",
                (status, next_at, key, number),
            )
            if changed.rowcount:
                db.execute("UPDATE attempt SET outcome = ? WHERE message_key = ? AND number = ?",
                           (outcome, key, number))
        return key

    def recover_interrupted_sends(self, through: datetime):
        with self._write() as db:
            keys = db.execute("""
                SELECT message_key, number FROM attempt JOIN outbox ON message_key = key AND number = attempts
                WHERE status = 'SENDING' AND outcome IS NULL AND started <= ?
            """, (_when(through),)).fetchall()
            db.executemany("UPDATE outbox SET status = 'UNKNOWN' WHERE key = ? AND attempts = ?", keys)
            db.executemany("UPDATE attempt SET outcome = 'UNKNOWN' WHERE message_key = ? AND number = ?", keys)

    def unfinished_batch_ends(self, after: datetime, through: datetime):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT end_at FROM batch WHERE status <> 'COMPLETE' "
                              "AND end_at > ? AND end_at <= ? ORDER BY end_at",
                              (_when(after), _when(through))).fetchall()
        return [datetime.fromisoformat(row[0]) for row in rows]

    def report(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            batches = [dict(row) for row in db.execute("SELECT end_at, status, summary FROM batch ORDER BY end_at")]
            outbox = [dict(row) for row in db.execute("SELECT * FROM outbox ORDER BY rowid")]
            for row in batches:
                if row["summary"]:
                    row["summary"] = json.loads(row["summary"])
            for row in outbox:
                row["payload"] = json.loads(row["payload"])
            return {"batches": batches, "outbox": outbox, "digests": [
                dict(row) for row in db.execute("SELECT * FROM digest ORDER BY due")
            ], "attempts": [dict(row) for row in db.execute("SELECT * FROM attempt ORDER BY rowid")]}
