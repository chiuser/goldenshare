from dataclasses import replace
from types import SimpleNamespace
import io
import json
import sys

import pytest

from src.app.runtime.news_intelligence import dedup_reviewer, model_worker
from src.app.runtime.news_intelligence.incremental_dedup import DedupCache, review_components, review_pairs
from src.biz.services.wealth.news_intelligence.incremental_dedup import (
    DIFFERENT, PROGRESS, SAME, UNKNOWN, NearestReports, Report, confirmed_groups,
)
from src.scripts.news_intelligence_dedup_replay import FixedSlotDedupReplay


def report(key, *, phase="", score=8):
    return Report(key, f"原稿 {key}", "2026-01-10T13:00:00+08:00", f"发布者 {key}",
                  f"证据 {key}", "", score, phase)


def test_incremental_index_only_changes_candidates_involving_new_reports():
    index = NearestReports()
    index.add({"a": (1, 0), "b": (0, 1)})
    assert list(index.pairs()) == [("a", "b")]
    index.add({"c": (1, 1)})
    assert set(index.pairs()) == {("a", "c"), ("b", "c")}
    assert set(index.vectors) == {"a", "b", "c"}


def test_reuses_vectors_by_evidence_and_model_revision(tmp_path):
    calls = []

    def embed(payload, *, timeout_seconds, batch_size, profile):
        texts = dict(payload)
        calls.append((timeout_seconds, batch_size, list(texts.values())))
        return dict.fromkeys(texts, (1.0, 0.0))

    cache = DedupCache(tmp_path / "vectors.sqlite3")
    kwargs = {"version": "model-v1", "budget": lambda: 23, "profile": lambda _: None}
    original = report("a")
    assert cache.vectors({"a": original}, embed, **kwargs)[1] == 1
    cache = DedupCache(cache.path)
    assert cache.vectors({"a": original, "b": replace(original, id="b", score=10)}, embed, **kwargs) == (
        {"a": [1.0, 0.0], "b": [1.0, 0.0]}, 0)
    assert calls == [(23, 8, ["原稿 a\n证据 a"])]
    cache.vectors({"a": replace(original, evidence="新增正文")}, embed, **kwargs)
    cache.vectors({"a": original}, embed, **dict(kwargs, version="model-v2"))
    cache.vectors({"a": replace(original, source_sha256="f" * 64)}, embed, **kwargs)
    assert len(calls) == 4


def test_requires_explicit_evidence_for_each_group_pair_and_retains_new_progress(tmp_path):
    reports = {key: report(key) for key in "abcd"}
    observed = []

    def infer(_, pairs):
        observed.append(pairs)
        return {pair: PROGRESS if pair == ("a", "d") else SAME for pair in pairs}

    cache = DedupCache(tmp_path / "pairs.sqlite3")
    first = [("a", "b"), ("a", "c"), ("a", "d")]
    verdicts, reused, count = review_components(cache, reports, first, infer, version="qwen")
    assert observed == [first, [("b", "c")]]
    assert reused == 0 and count == 4
    assert confirmed_groups(reports, verdicts) == [["a", "b", "c"], ["d"]]
    assert confirmed_groups(reports, {("a", "b"): SAME, ("a", "c"): SAME,
                                      ("b", "c"): DIFFERENT}) == [["a", "b"], ["c"], ["d"]]
    assert review_components(cache, reports, first, infer, version="qwen")[1:] == (4, 0)


def test_stage_difference_cannot_merge_and_score_is_preserved(tmp_path):
    reports = {"a": report("a", phase="PLANNED", score=7), "b": report("b", phase="UNDERWAY", score=10)}
    slot = FixedSlotDedupReplay(DedupCache(tmp_path / "slot.sqlite3"), embedding_version="e", review_version="q")
    slot.add(reports, {"a": (1.0, 0.0), "b": (1.0, 0.0)})
    verdicts, _, submitted = slot.review([("a", "b")], lambda *_: pytest.fail("已知不同阶段无需模型"))
    assert submitted == 0 and verdicts == {("a", "b"): UNKNOWN}
    assert [[row["score"] for row in group] for group in slot.groups(verdicts)] == [[10], [7]]


def test_old_duplicate_remains_confirmed_if_new_different_progress_is_closer(tmp_path):
    slot = FixedSlotDedupReplay(DedupCache(tmp_path / "slot.sqlite3"), embedding_version="e", review_version="q")
    pairs = slot.add({key: report(key) for key in "ab"}, {"a": (1, 0), "b": (0, 1)})
    slot.review(sorted(pairs), lambda _, pending: dict.fromkeys(pending, SAME))
    pairs = slot.add({"c": report("c")}, {"c": (1, 1)})
    verdicts, _, _ = slot.review(sorted(pairs), lambda _, pending: dict.fromkeys(pending, PROGRESS))
    assert confirmed_groups(slot.reports, verdicts) == [["a", "b"], ["c"]]


def test_successful_review_batches_survive_timeout_and_partial_response_is_rejected(tmp_path):
    reports = {str(i): report(str(i)) for i in range(8)}
    pairs = [("0", str(i)) for i in range(1, 8)]
    path = tmp_path / "reviews.sqlite3"

    def stop_after_first(_, batch):
        if len(batch) != 6:
            raise TimeoutError
        return dict.fromkeys(batch, DIFFERENT)

    with pytest.raises(TimeoutError):
        review_pairs(DedupCache(path), reports, pairs, stop_after_first, version="q")
    with pytest.raises(ValueError, match="未完整覆盖"):
        review_pairs(DedupCache(path), reports, pairs, lambda *_: {}, version="q")
    _, hits, sent = review_pairs(DedupCache(path), reports, pairs,
                                 lambda _, remaining: dict.fromkeys(remaining, DIFFERENT), version="q")
    assert (hits, sent) == (6, 1)


def test_worker_encodes_multiple_reports_per_model_call(monkeypatch, capsys, tmp_path):
    calls = []

    class TestEncoder:
        def __init__(self, *_args, **_kwargs):
            pass

        def encode(self, texts, *, batch_size, **_kwargs):
            calls.append((texts, batch_size))
            return [(float(len(text)),) for text in texts]

    lines = ''.join(json.dumps({"request_id": key, "text": text}) + "\n"
                    for key, text in [("a", "甲"), ("b", "乙乙"), ("c", "丙丙丙")])
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=TestEncoder))
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    assert model_worker._run_embedding(tmp_path, 512, 2, True) == 0
    assert calls == [(["甲", "乙乙"], 2), (["丙丙丙"], 2)]
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(row["request_id"], row["embedding"]) for row in out[:-1]] == [("a", [1]), ("b", [2]), ("c", [3])]
    assert set(out[-1]["profile"]) == {"load_seconds", "encode_seconds"}


def test_reviewer_reuses_evidence_and_keeps_unanswered_cases_separate():
    prompts = []
    reports = {key: report(key) for key in "abc"}

    def template(_base, _path, body, _deadline):
        return {"prompt": body["messages"][-1]["content"]}

    def completion(**request):
        prompts.append(request["prompt"])
        return {"content": '["P"]'} if len(prompts) == 2 else {"content": '[]'}

    runtime = SimpleNamespace(post=template, tokenize=lambda *_: 20, QWEN_CTX_SIZE=2048, remaining=lambda _: 10)
    server = SimpleNamespace(base_url="http://127.0.0.1:9999", completion=completion)
    review = dedup_reviewer.make_reviewer(runtime, server, 90, lambda _: None)
    assert review(reports, [("a", "b"), ("a", "c")]) == {("a", "b"): PROGRESS, ("a", "c"): UNKNOWN}
    assert prompts[0].count("证据 a") == 1
