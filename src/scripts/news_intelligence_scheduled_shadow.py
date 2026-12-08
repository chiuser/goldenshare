"""Advance the news schedule and replay a frozen batch without external delivery."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import date, datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import signal
import time

from src.app.runtime.news_intelligence import scheduled_shadow
from src.biz.services.wealth.news_intelligence import scheduled_screening
from src.scripts import news_intelligence_window_replay as replay


class InjectedTimeout:
    """Stop before transmission after the requested number of real model calls."""

    def __init__(self, server, after: int):
        self.server = server
        self.base_url = server.base_url
        self.remaining = after

    def completion(self, **request):
        if self.remaining == 0:
            raise TimeoutError("shadow: injected before model request")
        self.remaining -= 1
        return self.server.completion(**request)


def run_frozen(args, ledger, started):
    end = scheduled_screening.beijing(args.window_end)
    if end.minute % 15 or end.second or end.microsecond:
        raise ValueError("筛选批次必须结束于北京时间的整刻钟")
    runtime = replay.archived_runtime(args.runtime)
    loaded = replay.load_articles(args.snapshot, args.snapshot_sha256)
    if not ledger.begin_batch(end, args.snapshot_sha256):
        return {"status": "REUSED", "batch": end.isoformat()}
    use_scores = getattr(args, "importance_scoring", False)
    scoring_paths = replay.scoring_paths() if use_scores else ()
    binding = {
        "snapshot_sha256": args.snapshot_sha256, "model_sha256": runtime.MODEL_SHA,
        "cleaning_version": replay.cleaning.CLEANING_VERSION,
        **({"score_version": replay.importance_scoring.VERSION} if use_scores else {}),
        "code": {path.name: runtime.sha(path) for path in (
            Path(__file__), Path(scheduled_shadow.__file__), Path(scheduled_screening.__file__),
            Path(replay.__file__), Path(replay.screen.__file__), Path(replay.interest_screening.__file__),
            Path(replay.screening_agent.__file__), Path(replay.qwen_server.__file__),
            Path(replay.cleaning.__file__),
            args.runtime, args.runtime.with_name("run-llama.sh"), *scoring_paths,
        )},
    }
    run_dir = args.output / end.strftime("%Y%m%d-%H%M")
    manifest = run_dir / "manifest.json"
    if manifest.exists():
        previous = runtime.load_json(manifest)
        if previous["binding"] != binding or "started" not in previous:
            raise ValueError("影子筛选或恢复制品不一致")
        if time.time() >= previous["started"] + replay.WALL_LIMIT_SECONDS:
            raise TimeoutError("影子筛选批次已达到 15 分钟总时限")
    runtime.verify_port()
    before = runtime.host_status()
    if before["llama_pids"] or any(service["ActiveState"] != "active" for service in before["services"]):
        raise RuntimeError("模型端口并非空闲，或 Web/Ops 状态异常")
    server = None
    if loaded.has_visible_text:
        os.environ["NEWS_LLAMA_BINARY"] = str(runtime.ROOT / "runtime/llama.cpp/b11146/llama-server")
        server = runtime.QwenLoopbackServer(
            server_binary=args.runtime.with_name("run-llama.sh"), model_path=runtime.MODEL,
            lock_path=runtime.ROOT / "tmp/m1-model.lock", port=runtime.PORT,
        )
    try:
        with (replay.monitor(runtime, server) if server is not None else nullcontext()) as memory:
            if server is not None:
                runtime.verify_model(runtime.MODEL)
            with server or nullcontext(), replay.evidence_reader(use_scores and server is not None) as reader:
                model = server if server is None or args.timeout_after is None else InjectedTimeout(server, args.timeout_after)
                ready = time.time() if server is not None else started
                summary = replay.run_round(runtime, model, run_dir, args.snapshot, binding, started, ready,
                                           on_pending=ledger.record_instant, news_reader=reader, loaded=loaded)
    finally:
        after = runtime.host_status()
        runtime.verify_port()
        if before["services"] != after["services"] or after["llama_pids"]:
            raise RuntimeError("影子运行后服务状态或模型进程异常")
    outcomes = runtime.load_json(run_dir / "results.json")
    records = [{**outcomes[item.id], "published_at": item.published_at, "original_url": item.original_url}
               for item in loaded.articles if item.id in outcomes]
    start_at = runtime.load_json(manifest)["started"]
    pending = runtime.load_json(run_dir / "pending.json")
    summary.update({
        "startup_seconds": round(ready - started, 3),
        "memory": memory, "port_closed": True, "services_unchanged": True,
        "pending_within_five_minutes": sum(item["recorded_seconds"] <= 300 for item in pending.values()),
    })
    ledger.finish_batch(end, records, summary)
    ledger.tick(end, end + timedelta(seconds=time.time() - start_at))
    summary["wall_seconds"] = round(time.time() - start_at, 3)
    runtime.write_json(run_dir / "latest-summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    tick = commands.add_parser("tick", help="advance the shadow clock and review due digests")
    tick.add_argument("--after", type=datetime.fromisoformat, required=True)
    tick.add_argument("--at", type=datetime.fromisoformat, required=True)
    tick.add_argument("--cctv-edition", type=Path, help="ordered, complete and frozen CCTV edition JSON")
    run = commands.add_parser("run", help="screen one scheduled frozen snapshot")
    run.add_argument("--window-end", type=datetime.fromisoformat, required=True)
    run.add_argument("--snapshot", type=Path, required=True)
    run.add_argument("--snapshot-sha256", required=True)
    run.add_argument("--runtime", type=Path, required=True)
    run.add_argument("--timeout-after", type=int, help="inject timeout after this many model calls")
    run.add_argument("--importance-scoring", action="store_true", help="use the reviewed 10-point scoring policy")
    commands.add_parser("report", help="read scheduled slots, shadow outbox and attempt history")
    args = parser.parse_args()
    if args.command == "run" and args.timeout_after is not None and args.timeout_after <= 0:
        parser.error("--timeout-after 须指定已完成的模型请求数")
    started = time.time()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger = scheduled_shadow.ShadowLedger(args.output / "schedule.sqlite3")
    if args.command == "tick":
        if args.cctv_edition:
            edition = json.loads(args.cctv_edition.read_bytes())
            if edition["complete"] is not True:
                parser.error("联播原稿须有明确完整性依据")
            ledger.freeze_cctv(date.fromisoformat(edition["date"]), edition["sections"])
        ledger.tick(args.after, args.at)
        result = ledger.report()
    elif args.command == "report":
        result = ledger.report()
    else:
        signal.signal(signal.SIGTERM, replay.stop)
        with (args.output / "screening.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = run_frozen(args, ledger, started)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
