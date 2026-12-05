"""Drive a bounded real-time shadow schedule using an approved frozen input list."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.services.wealth.news_intelligence.scheduled_screening import beijing
from src.scripts.news_intelligence_window_replay import WALL_LIMIT_SECONDS, stop


def advance(ledger, after, now, allowed_ends, screening_busy):
    ledger.tick(after, now)
    if screening_busy:
        return None
    due = ledger.unfinished_batch_ends(now - timedelta(seconds=WALL_LIMIT_SECONDS), now)
    return next((end for end in due if end in allowed_ends), None)


def read_inputs(path: Path):
    inputs = {}
    for entry in json.loads(path.read_bytes()):
        end = beijing(datetime.fromisoformat(entry["window_end"]))
        if end.minute % 15 or end.second or end.microsecond or end in inputs:
            raise ValueError("冻结输入须对应唯一的北京时间整刻钟")
        inputs[end] = (path.parent / entry["snapshot"], entry["snapshot_sha256"])
    return inputs


def run_clock(args, ledger, inputs):
    after, until = beijing(args.after), beijing(args.until)
    process = None
    deadline = None
    try:
        while True:
            now = min(datetime.now(timezone.utc), until)
            if now >= after:
                if process is not None and process.poll() is None and now >= deadline:
                    process.terminate()
                    process.wait()
                if process is not None and process.poll() is not None:
                    process.wait()
                    process = None
                end = advance(ledger, after, now, inputs, process is not None)
                after = now
                if end is not None and now < until:
                    snapshot, digest = inputs[end]
                    process = subprocess.Popen([
                        sys.executable, "-B", "-m", "src.scripts.news_intelligence_scheduled_shadow",
                        "--output", str(args.output), "run", "--runtime", str(args.runtime),
                        "--window-end", end.isoformat(), "--snapshot", str(snapshot),
                        "--snapshot-sha256", digest,
                    ])
                    deadline = end + timedelta(seconds=WALL_LIMIT_SECONDS)
            if now >= until:
                return
            time.sleep(min(args.poll_seconds, (until - now).total_seconds()))
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--after", required=True, type=datetime.fromisoformat)
    parser.add_argument("--until", required=True, type=datetime.fromisoformat)
    parser.add_argument("--poll-seconds", required=True, type=float)
    args = parser.parse_args()
    if beijing(args.after) >= beijing(args.until) or args.poll_seconds <= 0:
        parser.error("影子运行的时间范围和轮询间隔必须有效")
    inputs = read_inputs(args.inputs)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger = ShadowLedger(args.output / "schedule.sqlite3")
    signal.signal(signal.SIGTERM, stop)
    with (args.output / "clock.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_clock(args, ledger, inputs)


if __name__ == "__main__":
    main()
