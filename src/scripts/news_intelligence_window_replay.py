"""Run a bounded, filesystem-only cold and warm news screening replay."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
from threading import Event, Thread
import time

from src.app.runtime.news_intelligence import qwen_server
from src.biz.services.wealth.news_intelligence import interest_screening, screening_agent
from src.biz.services.wealth.news_intelligence import window_screening as screen
from src.scripts.news_intelligence_agent_replay import archived_runtime


WALL_LIMIT_SECONDS = 15 * 60
TARGET_SECONDS = 10 * 60


def host_memory():
    meminfo = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    vmstat = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
    return {name: int(meminfo[name].split()[0]) for name in ("MemAvailable", "SwapFree")} | {
        name: int(vmstat[name]) for name in ("pswpin", "pswpout")
    }


@contextmanager
def monitor(runtime, server):
    start = host_memory()
    observations = {"model_hwm_kib": 0, "model_swap_kib": 0, "joint_rss_sample_kib": 0,
                    "min_available_kib": start["MemAvailable"]}
    stop = Event()

    def sample():
        measures = host_memory()
        proc = server._process
        if proc and proc.poll() is None:
            try:
                model = runtime.model_memory(proc.pid)
            except FileNotFoundError:
                model = {}
            observations["model_hwm_kib"] = max(observations["model_hwm_kib"], model.get("VmHWM", 0))
            observations["model_swap_kib"] = max(observations["model_swap_kib"], model.get("VmSwap", 0))
            process_rss = runtime.model_memory(os.getpid()).get("VmRSS", 0)
            observations["joint_rss_sample_kib"] = max(
                observations["joint_rss_sample_kib"], model.get("VmRSS", 0) + process_rss
            )
        observations["min_available_kib"] = min(observations["min_available_kib"], measures["MemAvailable"])

    def poll():
        while not stop.wait(1):
            sample()

    worker = Thread(target=poll, daemon=True)
    worker.start()
    try:
        yield observations
    finally:
        stop.set()
        worker.join()
        sample()
        end = host_memory()
        observations.update({name + "_pages": end[name] - start[name] for name in ("pswpin", "pswpout")})
        observations["runner_hwm_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        observations["start_available_kib"] = start["MemAvailable"]


def load_articles(snapshot: Path, digest: str):
    contents = snapshot.read_bytes()
    if sha256(contents).hexdigest() != digest:
        raise ValueError("回放快照哈希变更")
    rows = json.loads(contents)
    articles = [screen.Article.from_row(number, raw) for number, raw in enumerate(rows, 1)]
    if len({article.id for article in articles}) != len(articles):
        raise ValueError("输入身份重复")
    return articles


def inference(runtime, server, run_dir, deadline, calls):
    def call(instructions, payload, grammar, members):
        rendered = runtime.post(server.base_url, "/apply-template", {
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": payload}],
            "chat_template_kwargs": {"enable_thinking": False},
        }, deadline)["prompt"]
        used = runtime.tokenize(server.base_url, rendered, deadline, True)
        # Each row reserves its array/ID and space for at least two compact fact pairs.
        limit = 16 * members + 10
        if used + limit > runtime.QWEN_CTX_SIZE:
            return None
        when = time.monotonic()
        record = {"members": members, "input_tokens": used}
        calls.append(record)
        try:
            response = server.completion(prompt=rendered, grammar=grammar, max_tokens=limit,
                                         timeout_seconds=runtime.remaining(deadline))
            content = response.get("content", "")
            record.update({"seconds": round(time.monotonic() - when, 3), "response": content,
                           "completion_tokens": response.get("tokens_predicted"),
                           "stop": response.get("stop_type"), "timings": response.get("timings")})
            if response.get("truncated") or response.get("stopped_limit") or response.get("stop_type") == "limit":
                raise screening_agent.ModelReplyTruncated("合批回复截断")
            try:
                return json.loads(content)
            except (TypeError, ValueError) as error:
                raise screening_agent.EvidenceError("合批回复无法解析") from error
        finally:
            runtime.write_json(run_dir / "requests.json", calls)
    return call


def pending_messages(article, events, pending, started, runtime, run_dir, on_pending=None):
    for event in events:
        if event["urgency"] == "REGULAR":
            continue
        key = json.dumps(screen.pending_key(event), ensure_ascii=False)
        if key in pending:
            continue
        pending[key] = {
            "status": "PENDING_ONLY", "recorded_seconds": round(time.time() - started, 3),
            "input_id": article.id, "input_number": article.number, "title": article.display,
            "source": article.source, "published_at": article.published_at, "event": event,
        }
        runtime.write_json(run_dir / "pending.json", pending)
        if on_pending is not None:
            on_pending(pending[key])


def run_round(runtime, server, run_dir, snapshot, binding, started, model_ready, *, on_pending=None):
    run_dir.mkdir(mode=0o700, exist_ok=True)
    manifest = run_dir / "manifest.json"
    if manifest.exists():
        prior = runtime.load_json(manifest)
        if prior["binding"] != binding:
            raise ValueError("回放或恢复制品不一致")
        started = prior["started"]
    else:
        runtime.write_json(manifest, {"binding": binding, "started": started})
    deadline = started + WALL_LIMIT_SECONDS
    articles = load_articles(snapshot, binding["snapshot_sha256"])
    expected = {article.id for article in articles}
    state_file, pending_file, calls_file = (run_dir / name for name in ("results.json", "pending.json", "requests.json"))
    results = runtime.load_json(state_file) if state_file.exists() else {}
    pending = runtime.load_json(pending_file) if pending_file.exists() else {}
    calls = runtime.load_json(calls_file) if calls_file.exists() else []
    if not set(results) <= expected:
        raise ValueError("回放目录含其他范围的结果")
    if on_pending is not None:
        for recorded in pending.values():
            on_pending(recorded)
    candidates, duplicates, seen_text = {}, {}, {}
    infer = inference(runtime, server, run_dir, deadline, calls)
    phase_started = time.monotonic()
    failure = None

    def save(article, conclusion):
        results[article.id] = {
            "number": article.number, "representative": article.representative, "title": article.display,
            "source": article.source, **conclusion,
        }

    try:
        for article in articles:
            identity = screen.normalize(article.byline)
            if identity and identity in seen_text:
                duplicates[article.id] = seen_text[identity]
                continue
            seen_text[identity] = article.id
            previous = results.get(article.id)
            if previous and (on_pending is None or not previous["unresolved"]):
                pending_messages(article, previous["events"], pending, started, runtime, run_dir, on_pending)
                continue
            if previous:
                del results[article.id]
            events = screen.formal_events(article)
            route, reason = screen.candidates_for_review(article, events)
            pending_messages(article, events, pending, started, runtime, run_dir, on_pending)
            if route == "rule":
                save(article, screen.result(events, route, reason))
            else:
                candidates[article.number] = article, events, reason
        runtime.write_json(state_file, results)
        routing_elapsed = round(time.monotonic() - phase_started, 3)
        print(run_dir.name, "routed", Counter(row["route"] for row in results.values()),
              "review", len(candidates), "duplicates", len(duplicates), flush=True)
        for priority in range(3):
            batch = {number: article.sections for number, (article, _, _) in candidates.items()
                     if screen.priority(article) == priority}
            if not batch:
                continue
            remaining = {number: set(sections) for number, sections in batch.items()}
            findings = {number: [] for number in batch}
            issues = set()
            for checked, bad, covered in screen.extract_batches(batch, infer):
                for number, refs in covered.items():
                    article, direct, reason = candidates[number]
                    remaining[number].difference_update(refs)
                    findings[number].extend(checked.get(number, []))
                    issues.update(number for failed_number, _ in bad if failed_number == number)
                    from_model = [{**event, "origin": "qwen_and_evidence"}
                                  for event in screen.verify_model_events(article, findings[number])]
                    events = list({screen.pending_key(event): event for event in from_model + direct}.values())
                    pending_messages(article, events, pending, started, runtime, run_dir, on_pending)
                    if not remaining[number]:
                        save(article, screen.result(events, "qwen", reason, number in issues))
                runtime.write_json(state_file, results)
                print(run_dir.name, "processed", len(results), "requests", len(calls),
                      "seconds", round(time.time() - started, 1), flush=True)
    except (TimeoutError, OSError, runtime.ModelProcessError) as error:
        failure = type(error).__name__
    finally:
        for article in articles:
            duplicate_id = duplicates.get(article.id)
            if duplicate_id and duplicate_id in results:
                original = results[duplicate_id]
                save(article, {**original, "route": "duplicate", "duplicate_of": duplicate_id})
                results[article.id].update(number=article.number, representative=article.representative,
                                           title=article.display, source=article.source)
        runtime.write_json(state_file, results)
        runtime.write_json(pending_file, pending)
        readback = runtime.load_json(state_file)
        pending_readback = runtime.load_json(pending_file)
        if readback != results or pending_readback != pending:
            raise ValueError("回放结果写入和读回不一致")
        elapsed = round(time.time() - started, 3)

    return {
        "elapsed_seconds": elapsed, "startup_seconds": round(max(model_ready - started, 0), 3),
        "routing_seconds": locals().get("routing_elapsed"),
        "expected": len(expected), "recorded": len(readback), "unresolved": sum(r["unresolved"] for r in readback.values()),
        "routes_all": dict(Counter(r["route"] for r in readback.values())),
        "routes_representative": dict(Counter(r["route"] for r in readback.values() if r["representative"])),
        "requests": len(calls), "generation_seconds": round(sum(r.get("seconds", 0) for r in calls), 3),
        "prompt_tokens": sum(r["input_tokens"] for r in calls),
        "completion_tokens": sum((r.get("completion_tokens") or 0) for r in calls),
        "pending": len(pending_readback), "failure": failure,
        "within_target": (elapsed <= TARGET_SECONDS and len(readback) == len(expected)
                          and failure is None and not any(row["unresolved"] for row in readback.values())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    runtime = archived_runtime(args.runtime)
    runtime.verify_port()
    before = runtime.host_status()
    if before["llama_pids"] or any(service["ActiveState"] != "active" for service in before["services"]):
        raise RuntimeError("模型端口并非空闲，或 Web/Ops 状态异常")
    os.environ["NEWS_LLAMA_BINARY"] = str(runtime.ROOT / "runtime/llama.cpp/b11146/llama-server")
    binding = {"snapshot_sha256": args.snapshot_sha256, "model_sha256": runtime.MODEL_SHA,
               "code": {path.name: runtime.sha(path) for path in (
                   Path(__file__), Path(screen.__file__), Path(interest_screening.__file__),
                   Path(screening_agent.__file__), Path(qwen_server.__file__),
                   args.runtime, args.runtime.with_name("run-llama.sh")
               )}}
    args.output.mkdir(mode=0o700, exist_ok=True)
    server = runtime.QwenLoopbackServer(
        server_binary=args.runtime.with_name("run-llama.sh"), model_path=runtime.MODEL,
        lock_path=runtime.ROOT / "tmp/m1-model.lock", port=runtime.PORT,
    )
    receipts = {}
    started = time.time()
    try:
        with ExitStack() as lifetime:
            with monitor(runtime, server) as cold_memory:
                runtime.verify_model(runtime.MODEL)
                lifetime.enter_context(server)
                model_ready = time.time()
                cold = run_round(runtime, server, args.output / "cold", args.snapshot, binding, started, model_ready)
            receipts["cold"] = {"started": started, **cold, "memory": cold_memory}
            runtime.write_json(args.output / "cold" / "summary.json", receipts["cold"])
            print("cold", json.dumps(receipts["cold"], ensure_ascii=False), flush=True)
            warm_start = time.time()
            with monitor(runtime, server) as warm_memory:
                warm = run_round(runtime, server, args.output / "warm", args.snapshot, binding, warm_start, model_ready)
            receipts["warm"] = {"started": warm_start, **warm, "memory": warm_memory}
            runtime.write_json(args.output / "warm" / "summary.json", receipts["warm"])
            print("warm", json.dumps(receipts["warm"], ensure_ascii=False), flush=True)
    finally:
        after = runtime.host_status()
        runtime.verify_port()
        runtime.write_json(args.output / "receipt.json", {
            "binding": binding, "rounds": receipts, "same_services": before["services"] == after["services"],
            "before": before, "after": after, "port_closed": True,
            "total_elapsed_seconds": round(time.time() - started, 3),
        })


def stop(signum, frame):
    raise KeyboardInterrupt(f"收到停止信号 {signum}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    main()
