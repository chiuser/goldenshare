"""Assemble the enhanced fixed-slot deduplication for an isolated replay."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import time

from src.app.runtime.news_intelligence.dedup_reviewer import make_reviewer
from src.app.runtime.news_intelligence.incremental_dedup import DedupCache, prepare_vectors, review_components
from src.app.runtime.news_intelligence.model_runtime import FrozenModelPaths, FrozenModelRuntime
from src.biz.services.wealth.news_intelligence.incremental_dedup import NearestReports, Report, confirmed_groups
from src.scripts.news_intelligence_window_replay import WALL_LIMIT_SECONDS, archived_runtime


def read_reports(items):
    reports = {}
    for key, row in items.items():
        original = row.get("full_text", "")
        source_sha = row.get("source_sha256") or (sha256(original.encode()).hexdigest() if original else "")
        reports[key] = Report(id=row["id"], title=row["title"], published_at=row["published_at"],
                              source=row["source"], evidence=row["clue"], lead=row["lead"],
                              score=row.get("score"), phase=row.get("phase", ""),
                              confirmation=row.get("confirmation", ""), source_sha256=source_sha)
    return reports


class FixedSlotDedupReplay:
    def __init__(self, cache, *, embedding_version, review_version):
        self.cache = cache
        self.index = NearestReports()
        self.reports: dict[str, Report] = {}
        self.verdicts = {}
        self.embedding_version = embedding_version
        self.review_version = review_version

    def prepare(self, batch, embed, *, budget, profile):
        vectors, encoded, fresh = prepare_vectors(self.cache, batch, self.index, embed,
                                                  version=self.embedding_version, budget=budget, profile=profile)
        for key, report in batch.items():
            if key in self.reports and self.reports[key] != report:
                raise ValueError("固定档已冻结稿件发生变化，需要用新快照重建候选")
        return vectors, encoded, fresh

    def add(self, batch, vectors):
        self.index.add(vectors)
        self.reports.update(batch)
        return self.index.pairs()

    def review(self, pairs, infer):
        self.verdicts, reused, submitted = review_components(
            self.cache, self.reports, pairs, infer, version=self.review_version, previous=self.verdicts)
        return self.verdicts, reused, submitted

    def groups(self, verdicts):
        groups = confirmed_groups(self.reports, verdicts)
        rows = [[asdict(self.reports[key]) for key in sorted(group, key=self.rank)] for group in groups]
        return sorted(rows, key=lambda group: self.report_rank(group[0]))

    @staticmethod
    def report_rank(row):
        return (-(row["score"] or 0), row["published_at"], row["id"])

    def rank(self, key):
        row = self.reports[key]
        return (-(row.score or 0), row.published_at, row.id)


def run_frozen_window(runtime_path, output, snapshots):
    runtime = archived_runtime(runtime_path)
    now = time.time()
    deadline = min(now + WALL_LIMIT_SECONDS, (int(now) // WALL_LIMIT_SECONDS + 1) * WALL_LIMIT_SECONDS - 15)
    paths = FrozenModelPaths.from_root(runtime.ROOT)
    lock_path = runtime.ROOT / "tmp/m1-model.lock"
    embedding = FrozenModelRuntime(paths, lock_path=lock_path)
    replay = FixedSlotDedupReplay(DedupCache(output / "dedup.sqlite3"),
                                  embedding_version=paths.embedding_model.name, review_version=runtime.MODEL_SHA)
    os.environ["NEWS_LLAMA_BINARY"] = str(paths.llama_server)
    before = runtime.host_status()
    runtime.verify_port()
    if before["llama_pids"] or any(service["ActiveState"] != "active" for service in before["services"]):
        raise RuntimeError("正式模型正在使用或服务状态异常")
    summaries = []
    try:
        for snapshot in snapshots:
            raw = snapshot.read_bytes()
            # Rebuild from frozen snapshots, then reuse completed requests from this directory.
            batch = read_reports(json.loads(raw))
            profile = {}
            vectors, encoded, _ = replay.prepare(batch, embedding.embed,
                                                  budget=lambda: runtime.remaining(deadline), profile=profile.update)
            pairs = sorted(replay.add(batch, vectors))
            calls = []
            with ExitStack() as resources:
                reviewer = None

                def infer(reports, pending):
                    nonlocal reviewer
                    if reviewer is None:
                        runtime.remaining(deadline)
                        runtime.verify_model(runtime.MODEL)
                        server = resources.enter_context(runtime.QwenLoopbackServer(
                            server_binary=runtime_path.with_name("run-llama.sh"), model_path=runtime.MODEL,
                            lock_path=lock_path, port=runtime.PORT,
                            startup_timeout_seconds=min(60, runtime.remaining(deadline))))
                        reviewer = make_reviewer(runtime, server, deadline, calls.append)
                    return reviewer(reports, pending)

                verdicts, reused, submitted = replay.review(pairs, infer)
            summaries.append({"input_sha256": sha256(raw).hexdigest(), "encoded": encoded,
                              "reviews_reused": reused, "reviews_submitted": submitted,
                              "embedding": profile, "review_calls": calls})
            runtime.write_json(output / "grouped.json", {"groups": replay.groups(verdicts),
                                                        "windows": summaries, "feishu_calls": 0})
    finally:
        runtime.verify_port()
        after = runtime.host_status()
        if before["services"] != after["services"] or after["llama_pids"]:
            raise RuntimeError("回放后的服务状态或模型进程异常")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("snapshots", type=Path, nargs="+", help="同一固定档内按时间顺序的冻结快照")
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (args.output / "dedup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_frozen_window(args.runtime.resolve(), args.output.resolve(), args.snapshots)


if __name__ == "__main__":
    main()
