from __future__ import annotations

import argparse
from collections import Counter
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import signal
import time
from urllib.error import URLError

from src.biz.services.wealth.news_intelligence import screening_agent as policy
from src.biz.services.wealth.news_intelligence import interest_screening


BATCHES = (
    ("m1-review-v3-demo2-20261003", "m1-qwen35-news-direct-20261204-prompt-v2",
     "ea67d6d29e51bf2ec05d15c6a5ab47a94cfde77aeed0793cec7e38addcde4b06"),
    ("m1-qwen35-news-direct-20261204-prompt-v2-new-batch/input",
     "m1-qwen35-news-direct-20261204-prompt-v3-new-batch",
     "81548a5fd98f532530016e6fa65eb53618ee1626c7abd7e82c0b7af7f45b0c9e"),
)
# Bounded response windows for the wire contracts, included in each tokenizer fit check.
REPLY_TOKENS = {"selection": 512, "event_review": 384, "trace": 384, "review": 160, "interest_facts": 384}


def archived_runtime(path: Path):
    spec = importlib.util.spec_from_file_location("archived_qwen_runtime", path)
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    return runtime


def read_frozen(runtime, input_dir: Path, expected_sha: str | None = None):
    runtime.verify_artifact_directory(input_dir)
    snapshot = input_dir / "source_snapshot.jsonl"
    digest = runtime.sha(snapshot)
    if expected_sha is not None and digest != expected_sha:
        raise ValueError("快照与冻结哈希不一致")
    news = [json.loads(line) for line in snapshot.read_text().splitlines() if line.strip()]
    if Counter(row["fields"]["source_type"] for row in news) != runtime.EXPECTED_SOURCES:
        raise ValueError("来源或数量不一致")
    bindings = runtime.case_bindings(news)
    if len({identity["id"] for identity in bindings}) != len(bindings):
        raise ValueError("批次内样本重复")
    return digest, list(zip(news, bindings, strict=True))


def inputs(runtime, only: tuple[int, int] | None = None, frozen_input: Path | None = None):
    if frozen_input is not None:
        digest, news = read_frozen(runtime, frozen_input)
        return [(3, number, row, identity, None)
                for number, (row, identity) in enumerate(news, 1)], [digest]
    items = []
    for batch, (source, baseline, sha256) in enumerate(BATCHES, 1):
        if only is not None and batch != only[0]:
            continue
        _, news = read_frozen(runtime, runtime.ROOT / "m1" / source, sha256)
        for number, (row, identity) in enumerate(news, 1):
            if only is not None and (batch, number) != only:
                continue
            old = runtime.load_json(runtime.ROOT / "m1" / baseline / "cases" / f"{number:02}.json")
            if identity != old["input"]:
                raise ValueError(f"批次 {batch} 第 {number} 条与历史结果身份不一致")
            items.append((batch, number, row, identity, old))
    if len({item[3]["id"] for item in items}) != len(items):
        raise ValueError("发现跨批样本重复")
    return items, [batch[2] for batch in BATCHES]


def model_call(runtime, server, deadline, call_log, stage, instructions, materials):
    response = runtime.post(server.base_url, "/apply-template", {
        "messages": [{"role": "system", "content": instructions},
                     {"role": "user", "content": materials}],
        "chat_template_kwargs": {"enable_thinking": False},
    }, deadline)
    prompt = response["prompt"]
    used = runtime.tokenize(server.base_url, prompt, deadline, True)
    limit = REPLY_TOKENS[stage]
    if used + limit > runtime.QWEN_CTX_SIZE:
        return None
    started = time.monotonic()
    grammar = interest_screening.GRAMMAR if stage == "interest_facts" else policy.GRAMMARS[stage]
    result = server.completion(prompt=prompt, grammar=grammar, max_tokens=limit,
                               timeout_seconds=runtime.remaining(deadline))
    truncated = bool(result.get("truncated") or result.get("stopped_limit") or result.get("stop_type") == "limit")
    call_log.append({"stage": stage, "seconds": round(time.monotonic() - started, 2),
                     "input_tokens": used, "completion_tokens": result.get("tokens_predicted"),
                     "truncated": truncated, "response": result.get("content")})
    if truncated:
        raise policy.ModelReplyTruncated(f"{stage} 的模型回复截断")
    try:
        return json.loads(result["content"])
    except (KeyError, TypeError, ValueError) as exc:
        if result.get("tokens_predicted") == limit:
            call_log[-1]["truncated"] = True
            raise policy.ModelReplyTruncated(f"{stage} 的模型回复到达上限且未完整返回") from exc
        raise policy.EvidenceError(f"{stage} 的模型输出未完整返回或无法解析") from exc


def compare(items, cases):
    output = []
    for batch, number, row, identity, old in items:
        title = row["fields"]["title"]
        record = cases[(batch, number)]
        new = record["result"]
        brief = {
            "batch": batch, "number": number, "title": " ".join(title.split())[:100],
            "new": new["decision"], "new_must_read": new.get("must_read", False),
            "note": new["reason"][:126], "status": record["status"],
        }
        if old is not None:
            previous = old.get("result", {})
            brief["old"] = previous.get("decision", old["status"])
            brief["old_must_read"] = previous.get("reason", "").startswith("【必看】")
            if (batch, number) in {(1, 7), (2, 4), (2, 10)}:
                brief["old_note"] = previous.get("reason", "")[:160]
                brief["claims"] = [{**claim, "statement": claim["statement"][:120]}
                                   for claim in new.get("claims", [])]
        output.append(brief)
    return output


def run(runtime, run_dir, runtime_path, only=None, frozen_input=None, interest_profile=False):
    items, sources = inputs(runtime, only, frozen_input)
    runtime.verify_port()
    before = runtime.host_status()
    if before["llama_pids"] or any(service["ActiveState"] != "active" for service in before["services"]):
        raise RuntimeError("已有模型运行或 Web/Ops 服务状态异常")
    cases_dir = run_dir / "cases"
    cases_dir.mkdir(exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    files = [Path(__file__), Path(policy.__file__), runtime_path, runtime_path.with_name("run-llama.sh")]
    files.extend(sorted(policy.SKILLS.glob("*/SKILL.md")))
    binding = {"model_sha256": runtime.MODEL_SHA, "sources": sources,
               "inputs": [item[3] for item in items], "code_sha256": [runtime.sha(path) for path in files]}
    if interest_profile:
        binding["profile"] = {"version": interest_screening.PROFILE_VERSION,
                              "code_sha256": runtime.sha(Path(interest_screening.__file__))}
    if manifest_path.exists():
        manifest = runtime.load_json(manifest_path)
        if manifest["binding"] != binding:
            raise ValueError("续跑的输入、模型或执行文件与首轮不一致")
    else:
        now = time.time()
        manifest = {"binding": binding, "first_started": now,
                    "deadline": now + runtime.WALL_BUDGET_SECONDS, "before": before}
        runtime.write_json(manifest_path, manifest)
    deadline = manifest["deadline"]
    cases = {}
    for batch, number, _, identity, _ in items:
        path = cases_dir / f"{batch}-{number:02}.json"
        if path.exists():
            saved = runtime.load_json(path)
            if saved["input"] != identity or saved["status"] not in {"RECORDED", "FAILED"}:
                raise ValueError(f"断点身份或状态有误 {path.name}")
            cases[(batch, number)] = saved
    if len(list(cases_dir.glob("*.json"))) != len(cases):
        raise ValueError("发现不属于本次回放的结果文件")

    os.environ["NEWS_LLAMA_BINARY"] = str(runtime.ROOT / "runtime/llama.cpp/b11146/llama-server")
    port_closed = False
    try:
        runtime.remaining(deadline)
        runtime.verify_model(runtime.MODEL)
        if len(cases) < len(items):
            with runtime.QwenLoopbackServer(
                server_binary=runtime_path.with_name("run-llama.sh"), model_path=runtime.MODEL,
                lock_path=runtime.ROOT / "tmp/m1-model.lock", port=runtime.PORT,
                startup_timeout_seconds=min(60.0, runtime.remaining(deadline)),
            ) as server:
                print("model ready", flush=True)
                for batch, number, row, identity, _ in items:
                    if (batch, number) in cases:
                        continue
                    runtime.remaining(deadline)
                    started = time.monotonic()
                    calls = []
                    fields = row["fields"]
                    title, body, _ = runtime.build_review_input(fields["title"], fields["content"])
                    status = "RECORDED"
                    try:
                        def infer(*args):
                            return model_call(runtime, server, deadline, calls, *args)

                        published_at = fields.get("business_time") or fields.get("content_date")
                        if interest_profile:
                            result = interest_screening.screen(title, body, infer, published_at=published_at,
                                                               source=fields["source_name"])
                        else:
                            result = policy.screen(title, body, infer, published_at=published_at)
                    except (policy.EvidenceError, URLError, runtime.ModelProcessError) as error:
                        runtime.remaining(deadline)
                        result = {"decision": "VERIFY", "reason": str(error)}
                        status = "FAILED"
                    record = {"input": identity, "status": status, "result": result, "calls": calls,
                              "elapsed_seconds": round(time.monotonic() - started, 2),
                              "model_memory_kib": runtime.model_memory(server._process.pid)}
                    runtime.write_json(cases_dir / f"{batch}-{number:02}.json", record)
                    cases[(batch, number)] = record
                    print(f"batch={batch} case={number} status={status} decision={result['decision']} "
                          f"calls={len(calls)} seconds={record['elapsed_seconds']}", flush=True)
                    if len(cases) == 1 and status == "FAILED":
                        raise RuntimeError("首条模型链路失败，已保存诊断")
    finally:
        after = runtime.host_status()
        try:
            runtime.verify_port()
            port_closed = True
        except OSError:
            pass
        runtime.write_json(run_dir / "summary.json", {
            "recorded": len(cases), "expected": len(items),
            "calls": Counter(call["stage"] for case in cases.values() for call in case["calls"]),
            "elapsed_seconds": round(time.time() - manifest["first_started"], 2),
            "vmhwm_kib": max((case["model_memory_kib"].get("VmHWM", 0) for case in cases.values()), default=0),
            "vmswap_kib": max((case["model_memory_kib"].get("VmSwap", 0) for case in cases.values()), default=0),
            "same_services": manifest["before"]["services"] == after["services"],
            "before": manifest["before"], "after": after, "loopback_port_closed": port_closed,
        })
    if len(cases) != len(items) or not port_closed or after["llama_pids"]:
        raise RuntimeError("回放尚未完整或隔离模型未正常回收")
    if manifest["before"]["services"] != after["services"]:
        raise RuntimeError("Web/Ops 服务状态有变化")
    runtime.remaining(deadline)
    runtime.write_json(run_dir / "comparison.json", compare(items, cases))


def stop(signum, frame):
    raise KeyboardInterrupt(f"收到停止信号 {signum}")


def parse_case(value: str) -> tuple[int, int]:
    try:
        batch, sample = map(int, value.split("-"))
    except ValueError as error:
        raise argparse.ArgumentTypeError("样本编号格式为 批次-序号，例如 1-07") from error
    if not 1 <= batch <= len(BATCHES) or not 1 <= sample <= 10:
        raise argparse.ArgumentTypeError("样本编号超出两批各十条的范围")
    return batch, sample


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-tool", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    batch = parser.add_mutually_exclusive_group()
    batch.add_argument("--case", type=parse_case)
    batch.add_argument("--fresh-batch", action="store_true", help="use the new batch frozen in RUN_DIR/input")
    parser.add_argument("--interest-profile", action="store_true", help="apply the six confirmed interest categories")
    args = parser.parse_args()
    runtime = archived_runtime(args.runtime_tool)
    if args.run_dir.resolve().parent != runtime.ROOT / "m1" or not args.run_dir.name.startswith("m1-news-agent-"):
        raise ValueError("回放目录必须是新闻智能专用 HDD 的 Agent 隔离目录")
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    with (args.run_dir / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen_input = args.run_dir / "input" if args.fresh_batch else None
        run(runtime, args.run_dir, args.runtime_tool, args.case, frozen_input, args.interest_profile)


if __name__ == "__main__":
    main()
