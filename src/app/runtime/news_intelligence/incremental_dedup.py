"""Isolated persistence and model wiring for fixed-slot deduplication."""
from __future__ import annotations

from contextlib import closing
from itertools import islice
import json
from pathlib import Path
import sqlite3

from src.biz.services.wealth.news_intelligence import incremental_dedup as rules


REVIEW_BATCH_SIZE = 6
EMBEDDING_BATCH_SIZE = 8


class DedupCache:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS vector (
                    version TEXT, text_sha TEXT, value TEXT,
                    PRIMARY KEY (version, text_sha));
                CREATE TABLE IF NOT EXISTS review (
                    version TEXT, left_sha TEXT, right_sha TEXT, verdict TEXT,
                    PRIMARY KEY (version, left_sha, right_sha));
            """)

    def vectors(self, reports, embed, *, version, budget, profile):
        version = f"{version}:{rules.EMBEDDING_INPUT_VERSION}"
        keyed = {key: row.vector_identity for key, row in reports.items()}
        texts = {keyed[key]: row.vector_text for key, row in reports.items()}
        with closing(sqlite3.connect(self.path)) as db:
            cached = {key: json.loads(row[0]) for key in texts
                      if (row := db.execute("SELECT value FROM vector WHERE version=? AND text_sha=?",
                                            (version, key)).fetchone()) is not None}
        missing = {key: text for key, text in texts.items() if key not in cached}
        if missing:
            output = embed(missing.items(), timeout_seconds=budget(), batch_size=EMBEDDING_BATCH_SIZE,
                           profile=profile)
            if output.keys() != missing.keys():
                raise ValueError("向量回包与输入身份不一致")
            with closing(sqlite3.connect(self.path)) as db, db:
                db.executemany("INSERT OR IGNORE INTO vector VALUES (?, ?, ?)",
                               ((version, key, json.dumps(vector)) for key, vector in output.items()))
            cached.update(output)
        return {key: cached[digest] for key, digest in keyed.items()}, len(missing)

    def load_reviews(self, version, keys):
        with closing(sqlite3.connect(self.path)) as db:
            return {pair: row[0] for pair, key in keys.items()
                    if (row := db.execute("SELECT verdict FROM review WHERE version=? AND left_sha=? AND right_sha=?",
                                          (version, *key)).fetchone()) is not None}

    def save_reviews(self, version, keys, outcomes):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT OR IGNORE INTO review VALUES (?, ?, ?, ?)",
                           ((version, *keys[pair], verdict) for pair, verdict in outcomes.items()))


def review_pairs(cache, reports, pairs, infer, *, version):
    """Commit complete sub-batches individually, so a later failed request can resume."""
    version = f"{version}:{rules.RULE_VERSION}"
    keys = {pair: rules.pair_key(*(reports[key].review_identity for key in pair)) for pair in pairs}
    outcomes = cache.load_reviews(version, keys)
    reused = len(outcomes)
    pending = []
    for pair in pairs:
        if pair not in outcomes:
            if rules.known_different_stage(*(reports[key] for key in pair)):
                outcomes[pair] = rules.UNKNOWN
            else:
                pending.append(pair)
    runner = iter(pending)
    while batch := list(islice(runner, REVIEW_BATCH_SIZE)):
        returned = infer(reports, batch)
        if returned.keys() != set(batch) or not set(returned.values()) <= set(rules.VERDICTS):
            raise ValueError("原文复核回包未完整覆盖配对")
        cache.save_reviews(version, keys, returned)
        outcomes.update(returned)
    return outcomes, reused, len(pending)


def review_components(cache, reports, pairs, infer, *, version, previous=None):
    verdicts = dict(previous or {})
    pending = [pair for pair in pairs if pair not in verdicts]
    checked, reused, submitted = review_pairs(cache, reports, pending, infer, version=version)
    reused += len(pairs) - len(pending)
    verdicts.update(checked)
    supplements = rules.missing_checks(verdicts)
    if supplements:
        checked, extra_reused, extra_submitted = review_pairs(cache, reports, supplements, infer, version=version)
        verdicts.update(checked)
        reused += extra_reused
        submitted += extra_submitted
    return verdicts, reused, submitted


def prepare_vectors(cache, reports, index, embed, *, version, budget, profile):
    """A fixed-slot index only sees reports already admitted to this replay."""
    fresh = {key: report for key, report in reports.items() if key not in index.vectors}
    vectors, encoded = cache.vectors(fresh, embed, version=version, budget=budget, profile=profile)
    return vectors, encoded, len(fresh)
