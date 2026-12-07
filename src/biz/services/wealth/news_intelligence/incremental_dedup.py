"""Find candidate reports and group only mutually confirmed copies of one development."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json
from math import isfinite, sqrt


Pair = tuple[str, str]
SAME, PROGRESS, DIFFERENT, UNKNOWN = "S", "P", "D", "U"
VERDICTS = (SAME, PROGRESS, DIFFERENT, UNKNOWN)
RULE_VERSION = "event-and-development-v1"
EMBEDDING_INPUT_VERSION = "title-evidence-lead-v1"


def pair_key(left: str, right: str) -> Pair:
    return (left, right) if left < right else (right, left)


@dataclass(frozen=True)
class Report:
    id: str
    title: str
    published_at: str
    source: str
    evidence: str
    lead: str
    score: int | None = None
    phase: str = ""
    confirmation: str = ""
    source_sha256: str = ""

    @property
    def vector_text(self) -> str:
        return "\n".join(dict.fromkeys(part for part in (self.title, self.evidence, self.lead) if part))

    @property
    def vector_identity(self) -> str:
        return sha256(json.dumps([self.vector_text, self.source_sha256], ensure_ascii=False).encode()).hexdigest()

    @property
    def review_text(self) -> str:
        lines = dict.fromkeys(part for part in (self.title, self.evidence, self.lead) if part)
        return f"{self.published_at} {self.source}\n" + "\n".join(lines)

    @property
    def review_identity(self) -> str:
        return sha256(json.dumps([self.review_text, self.phase, self.confirmation, self.source_sha256],
                                 ensure_ascii=False).encode()).hexdigest()


class NearestReports:
    """Update each report's first neighbour using only pairs involving a new report."""

    def __init__(self):
        self.vectors: dict[str, tuple[float, ...]] = {}
        self.nearest: dict[str, tuple[float, str]] = {}

    def add(self, vectors: dict[str, tuple[float, ...]]) -> None:
        if self.vectors.keys() & vectors.keys():
            raise ValueError("候选输入包含已加入的稿件身份")
        for key, vector in vectors.items():
            norm = sqrt(sum(value * value for value in vector))
            if not isfinite(norm) or norm <= 0:
                raise ValueError("稿件向量无效")
            normalized = tuple(value / norm for value in vector)
            for other, other_vector in self.vectors.items():
                similarity = sum(a * b for a, b in zip(normalized, other_vector, strict=True))
                self._offer(key, other, similarity)
                self._offer(other, key, similarity)
            self.vectors[key] = normalized

    def _offer(self, key: str, other: str, similarity: float) -> None:
        previous = self.nearest.get(key)
        if previous is None or (-similarity, other) < (-previous[0], previous[1]):
            self.nearest[key] = (similarity, other)

    def pairs(self) -> dict[Pair, float]:
        return {pair_key(key, other): similarity for key, (similarity, other) in self.nearest.items()}


def known_different_stage(left: Report, right: Report) -> bool:
    phases = {left.phase, right.phase}
    return "PLANNED" in phases and bool(phases & {"UNDERWAY", "EFFECTIVE", "COMPLETED"})


def missing_checks(verdicts: dict[Pair, str]) -> list[Pair]:
    same_neighbours = defaultdict(set)
    for (left, right), verdict in verdicts.items():
        if verdict == SAME:
            same_neighbours[left].add(right)
            same_neighbours[right].add(left)
    return sorted({pair for values in same_neighbours.values()
                   for pair in combinations(sorted(values), 2) if pair not in verdicts})


def confirmed_groups(report_ids, verdicts: dict[Pair, str]) -> list[list[str]]:
    membership = {key: [key] for key in report_ids}
    for (left, right), verdict in sorted(verdicts.items()):
        if verdict != SAME:
            continue
        a, b = membership[left], membership[right]
        if a is b or any(verdicts.get(pair_key(i, j)) != SAME for i in a for j in b):
            continue
        joined = sorted(a + b)
        for key in joined:
            membership[key] = joined
    return [group for key, group in membership.items() if key == group[0]]
