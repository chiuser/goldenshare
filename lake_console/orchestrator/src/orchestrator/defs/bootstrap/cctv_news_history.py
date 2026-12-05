"""CCTV-only plan, capture, audit, promotion and recovery."""

import json
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from orchestrator.defs.io.cctv_news import (
    CctvNewsError,
    CctvNewsStore,
    fetch_transcript_batches,
    fingerprint,
    read_record,
    save_record,
)
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_BATCH_DAYS,
    CCTV_NEWS_CONTRACT_NAME,
    CCTV_NEWS_HISTORY_END,
    CCTV_NEWS_START,
    broadcast_days,
)
from orchestrator.tushare_download.download_errors import (
    DownloadCancelled,
    DownloadError,
)


def _digest(value) -> str:
    serialized = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return sha256(serialized.encode()).hexdigest()


def _bounds(start: date, end: date):
    if not CCTV_NEWS_START <= start < end <= CCTV_NEWS_HISTORY_END:
        raise ValueError("CCTV history is bounded to 2020-01-01 through 2026-12-03")
    while start < end:
        stop = min(start + timedelta(days=CCTV_NEWS_BATCH_DAYS), end)
        yield start, stop
        start = stop


def plan_history(
    store: CctvNewsStore,
    source,
    start: date,
    end: date,
) -> dict:
    if not store.root.is_dir():
        raise CctvNewsError("CCTV planning requires an existing lake root")
    batches = []
    for begin, stop in _bounds(start, end):
        days = broadcast_days(begin, stop)
        counts = source.counts(begin, stop)
        if not counts.keys() <= set(days) or any(
            type(count) is not int or count < 1 for count in counts.values()
        ):
            raise CctvNewsError("Invalid CCTV Prod inventory")
        batches.append(
            {
                "start": begin.isoformat(),
                "end": stop.isoformat(),
                "counts": counts,
                "baseline": {day: fingerprint(store.target(day)) for day in days},
            }
        )
    plan = {
        "contract": CCTV_NEWS_CONTRACT_NAME,
        "root": str(store.root),
        "staging": str(store.staging),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "batches": batches,
    }
    return {"plan_id": _digest(plan), **plan}


class CctvNewsHistory:
    def __init__(self, store: CctvNewsStore, plan: dict):
        self.store = store
        self.plan = plan
        body = {key: value for key, value in plan.items() if key != "plan_id"}
        if (
            plan["plan_id"] != _digest(body)
            or plan["contract"] != CCTV_NEWS_CONTRACT_NAME
            or plan["root"] != str(store.root)
            or plan["staging"] != str(store.staging)
        ):
            raise CctvNewsError("CCTV plan identity or roots do not match")
        start, end = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
        ranges = tuple(_bounds(start, end))
        for (left, right), batch in zip(ranges, plan["batches"], strict=True):
            days = set(broadcast_days(left, right))
            if (
                batch["start"] != left.isoformat()
                or batch["end"] != right.isoformat()
                or batch["baseline"].keys() != days
                or not batch["counts"].keys() <= days
                or any(type(n) is not int or n < 1 for n in batch["counts"].values())
            ):
                raise CctvNewsError("Invalid CCTV batch in plan")
        self.batches = {batch["start"]: batch for batch in plan["batches"]}

    def directory(self, batch_id: str) -> Path:
        if batch_id not in self.batches:
            raise ValueError(f"CCTV batch is not in this plan: {batch_id}")
        return self.store.work("history", self.plan["plan_id"], batch_id)

    def _lock(self, batch_id: str):
        self.directory(batch_id)
        return self.store.lock(f"history-{self.plan['plan_id']}-{batch_id}")

    def capture(self, batch_id: str, source):
        directory = self.directory(batch_id)
        batch = self.batches[batch_id]
        with self._lock(batch_id):
            return self.store.capture(
                directory,
                source.batches(
                    date.fromisoformat(batch_id), date.fromisoformat(batch["end"])
                ),
            )

    @staticmethod
    def _delivery(directory: Path, day: str) -> Path:
        return directory / f"{day}.json"

    def build(self, batch_id: str, download_factory):
        store = self.store
        directory = self.directory(batch_id)
        batch = self.batches[batch_id]
        days = tuple(sorted(batch["baseline"]))
        with self._lock(batch_id), store.connection(directory) as connection:
            capture = read_record(directory / "capture.json")
            if capture is None:
                raise CctvNewsError("Capture the CCTV batch before building candidates")
            rejected, total = store.normalize(
                connection, directory, capture, days, tushare=False
            )
            counts = dict(
                connection.execute(
                    "SELECT CAST(date AS VARCHAR), count(*) FROM transcripts GROUP BY date"
                ).fetchall()
            )
            for day, reasons in rejected.items():
                counts[day] = counts.get(day, 0) + sum(reasons.values())
            if counts != batch["counts"] or total != sum(batch["counts"].values()):
                raise CctvNewsError("CCTV Prod snapshot differs from the frozen plan")

            records = []
            downloader = None
            for day in days:
                receipt = self._delivery(directory, day)
                record = read_record(receipt)
                if record is None or record["state"] == "source_failed":
                    before = batch["baseline"][day]
                    if day in counts or before:
                        record = store.prepare(connection, directory, day, before)
                        record["source_rows"] = counts.get(day, 0)
                        record["reject_reasons"] = rejected.get(day, {})
                        record["rejected_rows"] = sum(record["reject_reasons"].values())
                        record["source"] = "prod" if day in counts else "existing"
                        if counts.get(day) and record["candidate"] is None:
                            raise CctvNewsError(
                                f"Every Prod CCTV row was rejected: {day}"
                            )
                    else:
                        if downloader is None:
                            downloader = download_factory()
                        record = self._build_gap(directory, day, downloader)
                    save_record(receipt, record)
                records.append(record)
        return dict(Counter(record["state"] for record in records))

    def _build_gap(self, directory: Path, day: str, downloader) -> dict:
        store = self.store
        target = store.target(day)
        if fingerprint(target) is not None:
            raise CctvNewsError(f"CCTV gap target was written after planning: {day}")
        gap = directory / "gaps" / day
        try:
            captured = store.capture(gap, fetch_transcript_batches(downloader, day))
        except DownloadCancelled:
            raise
        except DownloadError as error:
            return {
                "day": day,
                "before": None,
                "candidate": None,
                "row_count": None,
                "state": "source_failed",
                "reason": error.code.name,
                "source": "tushare",
                "observed_at": datetime.now(UTC).isoformat(),
            }
        with store.connection(gap) as connection:
            rejected, count = store.normalize(
                connection, gap, captured, (day,), tushare=True
            )
            reasons = rejected.get(day, {})
            if count and sum(reasons.values()) == count:
                raise CctvNewsError(f"Every CCTV gap source row was rejected: {day}")
            result = store.prepare(connection, directory, day, None)
        result |= {
            "source": "tushare",
            "source_rows": count,
            "rejected_rows": sum(reasons.values()),
            "reject_reasons": reasons,
            "observed_at": captured["captured_at"],
        }
        if result["state"] == "missing":
            result["reason"] = "source_returned_zero_rows"
        return result

    def _records(self, directory: Path, batch_id: str) -> list[dict]:
        days = sorted(self.batches[batch_id]["baseline"])
        entries = [read_record(self._delivery(directory, day)) for day in days]
        for day, record in zip(days, entries, strict=True):
            if record is None or record["day"] != day:
                raise CctvNewsError(f"CCTV candidate has not been built: {day}")
        return entries

    @staticmethod
    def _audit_identity(records: list[dict]) -> str:
        # Prepared and committed have identical delivery evidence.
        return _digest(
            [
                {**record, "state": "prepared"}
                if record["state"] == "committed"
                else record
                for record in records
            ]
        )

    def audit(self, batch_id: str) -> dict:
        directory = self.directory(batch_id)
        store = self.store
        with self._lock(batch_id), store.connection(directory) as connection:
            entries = self._records(directory, batch_id)
            for entry in entries:
                day = entry["day"]
                target = store.target(day)
                current = fingerprint(target)
                candidate = entry["candidate"]
                if candidate is not None:
                    if current == candidate:
                        path = target  # A completed atomic replace can precede its receipt.
                    elif current == entry["before"] and entry["state"] == "prepared":
                        path = directory / f"{day}.parquet"
                    else:
                        raise CctvNewsError(f"CCTV file changed since planning: {day}")
                    if (
                        fingerprint(path) != candidate
                        or store.audit_file(connection, path, day) != entry["row_count"]
                    ):
                        raise CctvNewsError(f"CCTV candidate failed readback: {day}")
                elif current != entry["before"]:
                    raise CctvNewsError(f"CCTV file changed for untouched date: {day}")
            summary = {
                "identity": self._audit_identity(entries),
                "counts": dict(Counter(e["state"] for e in entries)),
            }
            save_record(directory / "audit.json", summary)
            return summary

    def promote(self, batch_id: str, *, check=lambda: None) -> dict:
        directory = self.directory(batch_id)
        with self._lock(batch_id):
            entries = self._records(directory, batch_id)
            audit = read_record(directory / "audit.json")
            if audit is None or audit["identity"] != self._audit_identity(entries):
                raise CctvNewsError("An up-to-date CCTV candidate audit is required")
            updated = []
            for entry in entries:
                check()
                day = entry["day"]
                with self.store.lock(day):
                    if entry["state"] == "source_failed":
                        if fingerprint(self.store.target(day)) != entry["before"]:
                            raise CctvNewsError(f"CCTV failure target changed: {day}")
                    else:
                        entry = self.store.publish(directory, entry, check=check)
                        save_record(self._delivery(directory, day), entry)
                updated.append(entry)
        return dict(Counter(entry["state"] for entry in updated))

    def status(self, batch_id: str) -> dict:
        directory = self.directory(batch_id)
        counts = Counter()
        gaps, failed, pending, changed = [], [], [], []
        for day in sorted(self.batches[batch_id]["baseline"]):
            record = read_record(self._delivery(directory, day))
            exists = self.store.target(day).is_file()
            state = record["state"] if record is not None else "not_built"
            counts[state] += 1
            if exists:
                counts["files_present"] += 1
            if state == "missing" and not exists:
                gaps.append(
                    {
                        "day": day,
                        "reason": record["reason"],
                        "observed_at": record["observed_at"],
                    }
                )
            elif state == "source_failed":
                failed.append({"day": day, "reason": record["reason"]})
            elif state in ("prepared", "not_built"):
                pending.append(day)
            elif exists != (state in ("committed", "existing")):
                changed.append(day)
        return {
            "counts": dict(counts),
            "gaps": gaps,
            "source_failures": failed,
            "pending": pending,
            "file_state_changes": changed,
        }
