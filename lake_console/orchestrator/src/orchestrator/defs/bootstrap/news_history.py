"""Freeze, capture and publish news flash history one Shanghai day at a time."""

import json
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256

from psycopg2.errors import QueryCanceled

from orchestrator.defs.io.news import (
    NewsError,
    fingerprint,
    read_record,
    save_record,
)
from orchestrator.defs.io.news_update import initialize_update
from orchestrator.defs.run_contracts.news import (
    NEWS_CONTRACT_NAME,
    date_keys,
    midnight,
    publication_day,
)


def _digest(value):
    return sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _day_bounds(day: str):
    start = midnight(publication_day(day))
    return start, start + timedelta(days=1)


def plan_history(store, source, start: date, end: date):
    if not store.root.is_dir() or start >= end:
        raise NewsError(
            "News flash planning requires an existing Lake and explicit date range"
        )
    begin, stop = midnight(start), midnight(end)
    days = date_keys(begin, stop)
    inventory = source.inventory(begin, stop)
    batches = {
        day: {
            "rows": inventory.get(day, 0),
            "before": fingerprint(store.target(day)),
        }
        for day in days
    }
    data = {
        "contract": NEWS_CONTRACT_NAME,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "root": str(store.root),
        "staging": str(store.staging),
        "batches": batches,
    }
    return {"plan_id": _digest(data), **data}


class NewsHistory:
    def __init__(self, store, plan):
        self.store = store
        self.plan = plan
        self.batches = plan["batches"]
        identity = {key: value for key, value in plan.items() if key != "plan_id"}
        start, stop = (
            midnight(publication_day(plan["start"])),
            midnight(publication_day(plan["end"])),
        )
        if (
            plan["plan_id"] != _digest(identity)
            or plan["contract"] != NEWS_CONTRACT_NAME
            or plan["root"] != str(store.root)
            or plan["staging"] != str(store.staging)
            or not self.batches
            or self.batches.keys() != set(date_keys(start, stop))
            or any(
                type(batch["rows"]) is not int or batch["rows"] < 0
                for batch in self.batches.values()
            )
        ):
            raise NewsError(
                "News flash frozen history plan does not match its roots or range"
            )

    def directory(self, day):
        if day not in self.batches:
            raise ValueError(f"News flash date is outside the frozen plan: {day}")
        return self.store.work("history", self.plan["plan_id"], day)

    def lock(self, day):
        self.directory(day)
        return self.store.lock(f"history-{self.plan['plan_id']}-{day}")

    def capture(self, day, source, *, slice_minutes=24 * 60):
        if not 1 <= slice_minutes <= 24 * 60:
            raise ValueError(
                "News flash capture slices must stay within one natural day"
            )
        directory = self.directory(day)
        stop_path = directory / "capture.json"
        files = {}
        total = 0
        begin, end = _day_bounds(day)
        with self.lock(day):
            sealed = read_record(stop_path)
            if sealed is not None:
                return sealed
            if self.batches[day]["rows"] == 0:
                result = {"rows": 0, "files": {}}
                # Still observe the source to detect a day added after planning.
                if source.count(begin, end):
                    raise NewsError(f"News flash Prod inventory changed: {day}")
                save_record(stop_path, result)
                return result
            with self.store.connection(directory) as connection:
                while begin < end:
                    part = directory / begin.strftime("%H%M")
                    receipt = part / "sealed.json"
                    current = read_record(receipt)
                    if current is None:
                        stop = min(end, begin + timedelta(minutes=slice_minutes))
                        rows, part_files = 0, {}
                        with closing(source.batches(begin, stop)) as frames:
                            for index, frame in enumerate(frames):
                                filename = f"capture-{index:04d}.parquet"
                                part_files[filename] = self.store.write_capture(
                                    connection, part, frame, filename
                                )
                                rows += len(frame)
                        current = {
                            "stop": stop.isoformat(),
                            "rows": rows,
                            "files": part_files,
                        }
                        save_record(receipt, current)
                    total += current["rows"]
                    files.update(
                        {
                            f"{part.name}/{name}": digest
                            for name, digest in current["files"].items()
                        }
                    )
                    stop = datetime.fromisoformat(current["stop"])
                    if not begin < stop <= end:
                        raise NewsError(f"Invalid sealed history slice: {day}")
                    begin = stop
            if total != self.batches[day]["rows"]:
                raise NewsError(
                    f"News flash Prod counts differ from the frozen plan: {day}"
                )
            result = {"rows": total, "files": files}
            save_record(stop_path, result)
            return result

    def build(self, day):
        directory = self.directory(day)
        with self.lock(day), self.store.connection(directory) as connection:
            capture = read_record(directory / "capture.json")
            if capture is None:
                raise NewsError(f"Capture news flash before building: {day}")
            prior = read_record(directory / "delivery.json")
            if prior is not None:
                return prior
            self.store.capture_relation(
                connection, directory, capture["files"], "raw_news", normalized=False
            )
            evidence = self.store.normalize(connection, "raw_news", *_day_bounds(day))
            if evidence["source_rows"] != capture["rows"]:
                raise NewsError(f"News flash history capture count mismatch: {day}")
            record = self.store.prepare(
                connection, directory, day, self.batches[day]["before"]
            )
            record |= {"source_rows": capture["rows"], "rejected": evidence["rejected"]}
            save_record(directory / "delivery.json", record)
            return record

    def _record(self, day):
        record = read_record(self.directory(day) / "delivery.json")
        if record is None or record["day"] != day:
            raise NewsError(f"News flash candidate has not been built: {day}")
        return record

    @staticmethod
    def _audit_identity(record):
        state = "prepared" if record["state"] == "committed" else record["state"]
        return _digest({**record, "state": state})

    def audit(self, day):
        directory = self.directory(day)
        with self.lock(day), self.store.connection(directory) as connection:
            record = self._record(day)
            self.store.audit(connection, directory, record)
            result = {
                "identity": self._audit_identity(record),
                "day": day,
                "state": record["state"],
            }
            save_record(directory / "audit.json", result)
            return result

    def verified_record(self, day):
        record = self._record(day)
        audit = read_record(self.directory(day) / "audit.json")
        if audit is None or audit["identity"] != self._audit_identity(record):
            raise NewsError(f"News flash candidate requires an up-to-date audit: {day}")
        return record

    def promote(self, day):
        directory = self.directory(day)
        with self.lock(day), self.store.lock(day):
            record = self.verified_record(day)
            result = self.store.promote(directory, record)
            save_record(directory / "delivery.json", result)
            return result

    def status(self, day=None):
        result = {"delivered": [], "gaps": [], "pending": [], "file_state_changes": []}
        for key in (day,) if day else sorted(self.batches):
            directory = self.directory(key)
            record = read_record(directory / "delivery.json")
            exists = self.store.target(key).is_file()
            if record is None or record["state"] == "prepared":
                result["pending"].append(key)
            elif record["state"] == "missing" and not exists:
                result["gaps"].append(key)
            elif record["state"] in ("committed", "existing") and exists:
                result["delivered"].append(key)
            else:
                result["file_state_changes"].append(key)
        return result

    def apply_range(self, source, *, slice_minutes=24 * 60, progress=None):
        for index, day in enumerate(sorted(self.batches), 1):
            status = self.status(day)
            if status["file_state_changes"]:
                raise NewsError(f"News flash delivery requires reconciliation: {day}")
            audit = read_record(self.directory(day) / "audit.json")
            if audit and (status["delivered"] or status["gaps"]):
                record = self.verified_record(day)
                if fingerprint(self.store.target(day)) != (
                    record["candidate"] or record["before"]
                ):
                    raise NewsError(f"News flash delivered file changed: {day}")
                outcome = "skipped"
            else:
                minutes = slice_minutes
                while True:
                    try:
                        self.capture(day, source, slice_minutes=minutes)
                        break
                    except QueryCanceled:
                        if minutes == 1:
                            raise
                        minutes = max(1, minutes // 2)
                self.build(day)
                self.audit(day)
                outcome = self.promote(day)["state"]
            if progress is not None:
                progress(
                    {
                        "day": day,
                        "state": outcome,
                        "completed": index,
                        "total": len(self.batches),
                    }
                )
        return self.status()

    def handoff(self):
        status = self.status()
        day = max(self.batches)
        if (
            status["pending"]
            or status["file_state_changes"]
            or day not in status["delivered"]
        ):
            raise NewsError(
                "Complete the history and verify the last day's file before handoff"
            )
        record = self.verified_record(day)
        if fingerprint(self.store.target(day)) != (
            record["candidate"] or record["before"]
        ):
            raise NewsError(f"News flash handoff target changed: {day}")
        return initialize_update(self.store, publication_day(day))
