"""Approved Eastmoney board classification versions and their frozen inputs."""

import csv
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path

SEED_COLUMNS = ("ts_code", "name", "board_type")
BOARD_TYPES = ("概念板块", "风格板块", "特殊板块")
BOARD_CODE = re.compile(r"BK[0-9]{4}\.DC")
ClassificationRow = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class ClassificationVersion:
    version: str
    csv_path: Path
    previous_version: str | None
    reference_date: date
    type_counts: tuple[tuple[str, int], ...]
    reference_sha256: str
    content_sha256: str

    @property
    def row_count(self) -> int:
        return sum(count for _, count in self.type_counts)


V1 = ClassificationVersion(
    version="eastmoney_dc_concept_classification.cn_a.v1",
    csv_path=Path(__file__).with_name(
        "eastmoney_dc_concept_classification.cn_a.v1.csv"
    ),
    previous_version=None,
    reference_date=date(2026, 12, 9),
    type_counts=tuple(zip(BOARD_TYPES, (433, 121, 13), strict=True)),
    reference_sha256="90492722ea1375d598c85b37c91b602bf7fd93c2bb0b33740c4a7fa1b0b12d43",
    content_sha256="f613bb578884ef2ea78647adeb2966a6591f289d5e4f96a42a2a62d12424c8d4",
)
APPROVED_VERSIONS = {V1.version: V1}


def classification_version(version: str) -> ClassificationVersion:
    if version not in APPROVED_VERSIONS:
        raise ValueError(f"未批准的东方财富板块映射版本 {version!r}")
    return APPROVED_VERSIONS[version]


def canonical_sha256(rows: Iterable[tuple[str, ...]]) -> str:
    payload = "".join("\t".join(row) + "\n" for row in sorted(rows))
    return sha256(payload.encode("utf-8")).hexdigest()


def validate_code_names(rows: Iterable[tuple[str, str]], *, source: str) -> None:
    seen = set()
    for code, name in rows:
        if not code or not BOARD_CODE.fullmatch(code) or not name or not name.strip():
            raise ValueError(f"{source}含无效代码或空名称 {code!r}")
        if any(char in name for char in ("\t", "\n", "\r")):
            raise ValueError(f"{source}名称含制表符或换行符 {code}")
        if code in seen:
            raise ValueError(f"{source}代码重复 {code}")
        seen.add(code)


def validate_classification(
    rows: Sequence[ClassificationRow], version: ClassificationVersion, *, source: str
) -> None:
    validate_code_names(((code, name) for code, name, _ in rows), source=source)
    counts = Counter(board_type for _, _, board_type in rows)
    if counts.keys() - set(BOARD_TYPES):
        raise ValueError(f"{source}含未批准的板块分类")
    actual_counts = {board_type: counts[board_type] for board_type in BOARD_TYPES}
    if actual_counts != dict(version.type_counts):
        raise ValueError(f"{source}分类计数与批准版本不符 {actual_counts}")
    if canonical_sha256(rows) != version.content_sha256:
        raise ValueError(f"{source}分类内容与批准版本不符")


def load_classification_seed(version: ClassificationVersion) -> list[ClassificationRow]:
    rows: list[ClassificationRow] = []
    try:
        with version.csv_path.open(encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, []) != list(SEED_COLUMNS):
                raise ValueError("东方财富板块映射 CSV 表头不符")
            for row in reader:
                if len(row) != len(SEED_COLUMNS):
                    raise ValueError(
                        f"东方财富板块映射 CSV 第 {reader.line_num} 行列数不符"
                    )
                if len(rows) >= version.row_count:
                    raise ValueError("东方财富板块映射 CSV 超出批准行数")
                code, name, board_type = row
                rows.append((code, name, board_type))
    except csv.Error as error:
        raise ValueError("东方财富板块映射 CSV 格式不符") from error
    validate_classification(rows, version, source="CSV")
    return rows
