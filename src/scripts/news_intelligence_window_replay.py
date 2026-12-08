"""Run a bounded, filesystem-only cold and warm news screening replay."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
from threading import Event, Thread
import time

import httpx

from src.app.runtime.news_intelligence import qwen_server
from src.biz.services.wealth.news_intelligence import cleaning, evidence_recovery, importance_scoring, interest_screening, screening_agent
from src.biz.services.wealth.news_intelligence import window_screening as screen
from src.foundation.clients import public_news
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


@dataclass(frozen=True)
class LoadedWindow:
    digest: str
    articles: tuple[screen.Article, ...]
    seconds: float

    @property
    def has_visible_text(self):
        return any(article.cleaned.body_state != "NO_VISIBLE_TEXT" for article in self.articles)


def load_articles(snapshot: Path, digest: str):
    started = time.monotonic()
    contents = snapshot.read_bytes()
    if sha256(contents).hexdigest() != digest:
        raise ValueError("回放快照哈希变更")
    rows = json.loads(contents)
    if not isinstance(rows, list):
        raise ValueError("回放快照必须是稿件列表")
    text_fields = {"id", "published_at", "title", "body"}
    required_fields = text_fields | {"source", "representative"}
    for row in rows:
        if (not isinstance(row, dict)
                or not required_fields.issubset(row)
                or not all(isinstance(row[name], str) for name in text_fields)
                or not (row["source"] is None or isinstance(row["source"], str))
                or type(row["representative"]) is not bool):
            raise ValueError("回放快照字段类型不符")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("输入身份重复")
    articles = tuple(screen.Article.from_row(number, raw) for number, raw in enumerate(rows, 1))
    return LoadedWindow(digest, articles, time.monotonic() - started)


def inference(runtime, server, run_dir, deadline, calls):
    def call(instructions, payload, grammar, members):
        rendered = runtime.post(server.base_url, "/apply-template", {
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": payload}],
            "chat_template_kwargs": {"enable_thinking": False},
        }, deadline)["prompt"]
        used = runtime.tokenize(server.base_url, rendered, deadline, True)
        # Reserve two compact facts for extraction, or a fact with an extractive speaker for review.
        per_row = {importance_scoring.INSTRUCTION: 46, importance_scoring.VERIFY_INSTRUCTION: 58,
                   evidence_recovery.INSTRUCTION: 64}.get(instructions, 16)
        limit = per_row * members + 10
        if used + limit > runtime.QWEN_CTX_SIZE:
            return None
        when = time.monotonic()
        stage = {importance_scoring.VERIFY_INSTRUCTION: "verification",
                 evidence_recovery.INSTRUCTION: "source_recovery"}.get(instructions, "extraction")
        record = {"members": members, "input_tokens": used, "stage": stage}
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
            "source": article.source, "source_display": article.cleaned.source_display,
            "published_at": article.published_at,
            "original_url": article.original_url, "event": event,
        }
        runtime.write_json(run_dir / "pending.json", pending)
        if on_pending is not None:
            on_pending(pending[key])


def run_round(runtime, server, run_dir, snapshot, binding, started, model_ready, *, on_pending=None,
              news_reader=None, loaded=None):
    loaded = loaded if loaded is not None else load_articles(snapshot, binding["snapshot_sha256"])
    if loaded.digest != binding["snapshot_sha256"]:
        raise ValueError("已加载稿件和回放快照哈希不一致")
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
    articles = loaded.articles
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
    scored = binding.get("score_version") == importance_scoring.VERSION
    extract = importance_scoring.extract_batches if scored else screen.extract_batches
    route_article = importance_scoring.route_article if scored else screen.candidates_for_review
    conclusion = importance_scoring.conclusion if scored else screen.result
    phase_started = time.monotonic()
    failure = None

    def save(article, outcome, *, evidence_input_id=None):
        results[article.id] = {
            **outcome, "id": article.id, "number": article.number, "representative": article.representative,
            "title": article.display, "source": article.source, "source_display": article.cleaned.source_display,
            "cleaning": json.loads(json.dumps(asdict(article.cleaned), ensure_ascii=False)),
            "evidence_input_id": evidence_input_id or article.id,
        }

    def headline_evidence(events):
        return [{**event, "eligible": False, "urgency": "REGULAR", "confirmation": "待补证"}
                for event in events]

    def save_screening(article, events, route, reason, unresolved=False):
        outcome = conclusion(events, route, reason, unresolved)
        if article.title_only and not unresolved and not outcome["events"]:
            outcome["decision"] = "PENDING_EVIDENCE"
        save(article, outcome)

    try:
        for article in articles:
            if article.cleaned.body_state == "NO_VISIBLE_TEXT":
                save(article, {"decision": "NO_VISIBLE_TEXT", "route": "cleaning", "unresolved": False,
                               "reason": "标题和正文均无可用文字", "events": [],
                               **({"score": None} if scored else {})})
                continue
            identity = article.cleaned.compare_text
            if identity and identity in seen_text:
                duplicates[article.id] = seen_text[identity]
                continue
            if identity:
                seen_text[identity] = article.id
            previous = results.get(article.id)
            if previous and not previous["unresolved"]:
                pending_messages(article, previous["events"], pending, started, runtime, run_dir, on_pending)
                continue
            if previous:
                del results[article.id]
            if article.title_only:
                if not (scored and news_reader):
                    save_screening(article, [], "cleaning", "仅有标题，待补证")
                    continue
                article = replace(article, sections={1: article.display})
            events = screen.formal_events(article)
            route, reason = route_article(article, events)
            if scored:
                events = importance_scoring.direct_events(events)
                if article.title_only:
                    events = headline_evidence(events)
                    if any(evidence_recovery.needs_recovery(article, event) for event in events):
                        route = "qwen"
                elif news_reader and any(evidence_recovery.needs_recovery(article, event) for event in events):
                    # Headline-derived rules still need a checked source before generating a draft.
                    if route == "rule":
                        route = "qwen"
                    events = [event for event in events if not evidence_recovery.needs_recovery(article, event)]
            pending_messages(article, events, pending, started, runtime, run_dir, on_pending)
            if route == "rule":
                save_screening(article, events, route, reason)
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
            headings = {number: candidates[number][0].section_headings for number in batch}
            findings = {number: [] for number in batch}
            issues = set()
            for checked, bad, covered in extract(batch, infer, headings=headings):
                issues.update(number for number, _ in bad)
                for number, refs in covered.items():
                    remaining[number].difference_update(refs)
                    findings[number].extend(checked.get(number, []))
                ready = [number for number in covered if not remaining[number]]
                reviewed = {}
                if scored:
                    review_batch = {}
                    for number in ready:
                        article, direct, _ = candidates[number]
                        refs = importance_scoring.review_sections(article, findings[number], direct)
                        if refs:
                            review_batch[number] = refs
                    if review_batch:
                        for verified, failed, _ in importance_scoring.extract_batches(
                            review_batch, infer, verify=True, headings=headings,
                        ):
                            issues.update(number for number, _ in failed)
                            for number, events in verified.items():
                                reviewed.setdefault(number, []).extend(events)
                    assessments = {number: importance_scoring.reviewed_events(
                        candidates[number][0], candidates[number][1], findings[number], reviewed.get(number, []))
                        for number in ready}
                    for number in ready:
                        if candidates[number][0].title_only:
                            assessments[number] = headline_evidence(assessments[number])
                    if news_reader:
                        evidence_recovery.prefetch_evidence(
                            ((candidates[number][0], assessments[number]) for number in ready if number not in issues),
                            news_reader, deadline,
                        )
                for number in ready if scored else covered:
                    article, direct, reason = candidates[number]
                    if scored:
                        events = assessments[number]
                        if news_reader and number not in issues:
                            try:
                                events = evidence_recovery.recover_events(article, events, news_reader, infer, deadline)
                            except screening_agent.EvidenceError:
                                issues.add(number)
                            if number in issues:
                                events = [event for event in events if not evidence_recovery.needs_recovery(article, event)]
                    else:
                        from_model = [{**event, "origin": "qwen_and_evidence"}
                                      for event in screen.verify_model_events(article, findings[number])]
                        events = list({screen.pending_key(event): event for event in from_model + direct}.values())
                    pending_messages(article, events, pending, started, runtime, run_dir, on_pending)
                    if not remaining[number]:
                        save_screening(article, events, "qwen", reason, number in issues)
                        if news_reader:
                            runtime.write_json(state_file, results)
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
                save(article, {**original, "route": "duplicate", "duplicate_of": duplicate_id},
                     evidence_input_id=original["evidence_input_id"])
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
        "cleaning_seconds": round(loaded.seconds, 6),
        "no_visible_text": sum(row["decision"] == "NO_VISIBLE_TEXT" for row in readback.values()),
        "expected": len(expected), "recorded": len(readback), "unresolved": sum(r["unresolved"] for r in readback.values()),
        "routes_all": dict(Counter(r["route"] for r in readback.values())),
        "routes_representative": dict(Counter(r["route"] for r in readback.values() if r["representative"])),
        "requests": len(calls), "generation_seconds": round(sum(r.get("seconds", 0) for r in calls), 3),
        "prompt_tokens": sum(r["input_tokens"] for r in calls),
        "completion_tokens": sum((r.get("completion_tokens") or 0) for r in calls),
        "pending": len(pending_readback), "failure": failure,
        **({"scores": dict(Counter(str(row["score"]) for row in readback.values()
                                  if row["decision"] != "NO_VISIBLE_TEXT")),
            "evidence_pending": sum(row["decision"] == "PENDING_EVIDENCE" for row in readback.values())} if scored else {}),
        "within_target": (elapsed <= TARGET_SECONDS and len(readback) == len(expected)
                          and failure is None and not any(row["unresolved"] for row in readback.values())),
    }


def scoring_paths():
    return tuple(Path(module.__file__) for module in (importance_scoring, evidence_recovery, public_news))


@contextmanager
def evidence_reader(enabled):
    if enabled:
        with httpx.Client(trust_env=False, headers={"User-Agent": "Goldenshare-News/1.0"}) as client:
            yield public_news.PublicNewsReader(client)
    else:
        yield None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--importance-scoring", action="store_true", help="use the reviewed 10-point scoring policy")
    args = parser.parse_args()
    started = time.time()
    cold_window = load_articles(args.snapshot, args.snapshot_sha256)
    runtime = archived_runtime(args.runtime)
    runtime.verify_port()
    before = runtime.host_status()
    if before["llama_pids"] or any(service["ActiveState"] != "active" for service in before["services"]):
        raise RuntimeError("模型端口并非空闲，或 Web/Ops 状态异常")
    paths = scoring_paths() if args.importance_scoring else ()
    binding = {"snapshot_sha256": args.snapshot_sha256, "model_sha256": runtime.MODEL_SHA,
               "cleaning_version": cleaning.CLEANING_VERSION,
               **({"score_version": importance_scoring.VERSION} if args.importance_scoring else {}),
               "code": {path.name: runtime.sha(path) for path in (
                   Path(__file__), Path(screen.__file__), Path(interest_screening.__file__),
                   Path(screening_agent.__file__), Path(qwen_server.__file__), Path(cleaning.__file__),
                   args.runtime, args.runtime.with_name("run-llama.sh"), *paths
               )}}
    args.output.mkdir(mode=0o700, exist_ok=True)
    server = None
    if cold_window.has_visible_text:
        os.environ["NEWS_LLAMA_BINARY"] = str(runtime.ROOT / "runtime/llama.cpp/b11146/llama-server")
        server = runtime.QwenLoopbackServer(
            server_binary=args.runtime.with_name("run-llama.sh"), model_path=runtime.MODEL,
            lock_path=runtime.ROOT / "tmp/m1-model.lock", port=runtime.PORT,
        )
    receipts = {}
    try:
        with ExitStack() as lifetime, evidence_reader(args.importance_scoring and server is not None) as cold_reader:
            with (monitor(runtime, server) if server is not None else nullcontext()) as cold_memory:
                if server is not None:
                    runtime.verify_model(runtime.MODEL)
                    lifetime.enter_context(server)
                model_ready = time.time() if server is not None else started
                cold = run_round(runtime, server, args.output / "cold", args.snapshot, binding, started, model_ready,
                                 news_reader=cold_reader, loaded=cold_window)
            receipts["cold"] = {"started": started, **cold, "memory": cold_memory}
            runtime.write_json(args.output / "cold" / "summary.json", receipts["cold"])
            print("cold", json.dumps(receipts["cold"], ensure_ascii=False), flush=True)
            warm_start = time.time()
            warm_window = load_articles(args.snapshot, args.snapshot_sha256)
            with (monitor(runtime, server) if server is not None else nullcontext()) as warm_memory, \
                    evidence_reader(args.importance_scoring and server is not None) as warm_reader:
                warm = run_round(runtime, server, args.output / "warm", args.snapshot, binding, warm_start, model_ready,
                                 news_reader=warm_reader, loaded=warm_window)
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
