"""Read Goldenshare news on Prod and write only the local shadow ledger."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, time as day_time, timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import time

from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.queries.wealth.news_intelligence.live_shadow_query import count_cctv, read_new_articles
from src.biz.services.wealth.news_intelligence import scheduled_screening as schedule
from src.scripts.news_intelligence_scheduled_shadow import run_frozen
from src.scripts.news_intelligence_window_replay import stop


def quarter_end(now: datetime) -> datetime:
    at = schedule.beijing(now)
    return at.replace(minute=at.minute // 15 * 15, second=0, microsecond=0)


def scan_start(end: datetime, activated: datetime) -> datetime:
    morning_start = datetime.combine(end.date(), day_time(), schedule.BEIJING) - timedelta(hours=2)
    return max(activated, morning_start)


@contextmanager
def readonly(database_env: Path):
    try:
        url = dotenv_values(database_env)["DATABASE_URL"]
        engine = create_engine(
            url, poolclass=NullPool, hide_parameters=True, isolation_level="REPEATABLE READ",
            connect_args={"connect_timeout": 10,
                          "options": "-c default_transaction_read_only=on -c statement_timeout=10000"},
        )
        try:
            with engine.connect() as connection, connection.begin():
                if connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() != "on":
                    raise RuntimeError("新闻影子连接未进入只读模式")
                yield connection
        finally:
            engine.dispose()
    except (KeyError, OSError, SQLAlchemyError, ValueError) as error:
        raise RuntimeError(f"新闻影子只读连接失败（{type(error).__name__}）") from None


def materialize(args, ledger: ShadowLedger, start: datetime, end: datetime):
    archived = ledger.read_live_input(end)
    if archived is None:
        seen = ledger.seen_live(start, end)
        with readonly(args.database_env) as connection:
            rows, observed = read_new_articles(connection, start, end, seen)
        content = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
        digest = sha256(content).hexdigest()
        ledger.stage_live_input(end, digest, content, rows, observed)
    else:
        digest, content, saved = archived
        observed = json.loads(saved)
    inputs = args.output / "inputs"
    inputs.mkdir(mode=0o700, exist_ok=True)
    path = inputs / end.strftime("%Y%m%d-%H%M.json")
    if content is not None:
        temporary = path.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        directory = os.open(inputs, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("真实新闻冻结快照哈希不一致")
    if content is not None:
        ledger.materialized_live_input(end)
    return path, digest, observed


def screen(args, ledger: ShadowLedger, now: datetime):
    end = quarter_end(now)
    started = time.time()
    activated = ledger.live_start(end - schedule.QUARTER)
    start = scan_start(end, activated)
    ledger.tick(start, end)
    path, digest, observed = materialize(args, ledger, start, end)
    rows = json.loads(path.read_bytes())
    if not rows:
        if ledger.begin_batch(end, digest):
            ledger.finish_batch(end, [], {"expected": 0, "recorded": 0, "failure": None,
                                          "unresolved": 0, "pending": 0, "observed": observed})
        ledger.tick(end, now)
        report = {"status": "COMPLETE", "recorded": 0, "pending": 0, "model_started": False}
    else:
        args.window_end, args.snapshot, args.snapshot_sha256 = end, path, digest
        args.timeout_after = None
        report = run_frozen(args, ledger, end.timestamp())
    by_source = {name: sum(item["source_type"] == name for item in rows) for name in observed}
    return {**report, "batch": end.isoformat(), "scan_start": start.isoformat(),
            "sources_visible": observed, "sources_new": by_source,
            "cycle_seconds": round(time.time() - started, 3)}


def digest(args, ledger: ShadowLedger, now: datetime):
    activated = ledger.live_start(quarter_end(now) - schedule.QUARTER)
    cctv_due = next(slot.due for slot in schedule.slots_on(now.date()) if slot.name == "cctv")
    observed = None
    if now >= cctv_due:
        with readonly(args.database_env) as connection:
            observed = count_cctv(connection, now.date())
        ledger.observe_cctv(now.date(), observed)
    ledger.tick(scan_start(quarter_end(now), activated), now)
    return {"at": now.isoformat(), "cctv_rows": observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--database-env", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("screen")
    runner.add_argument("--runtime", required=True, type=Path)
    runner.add_argument("--importance-scoring", action="store_true")
    commands.add_parser("digest")
    probe = commands.add_parser("probe")
    probe.add_argument("--end", required=True, type=datetime.fromisoformat)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    args.output = args.output.resolve()
    if args.command == "probe":
        end = schedule.beijing(args.end)
        with readonly(args.database_env) as connection:
            rows, counts = read_new_articles(connection, end - schedule.QUARTER, end, set())
        report = {"observed": counts, "mapped": len(rows), "with_body": sum(bool(row["body"]) for row in rows)}
    else:
        now = datetime.now(schedule.BEIJING)
        ledger = ShadowLedger(args.output / "schedule.sqlite3")
        signal.signal(signal.SIGTERM, stop)
        if args.command == "screen":
            with (args.output / "screening.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                report = screen(args, ledger, now)
        else:
            report = digest(args, ledger, now)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if report.get("failure"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
