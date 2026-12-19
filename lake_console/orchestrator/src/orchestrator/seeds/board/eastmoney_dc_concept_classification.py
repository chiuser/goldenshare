"""Approved Eastmoney board classification versions and their frozen inputs."""

import csv
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from pathlib import Path

SEED_COLUMNS = ("ts_code", "name", "board_type")
BOARD_TYPES = ("概念板块", "风格板块", "特殊板块")
BOARD_CODE = re.compile(r"BK[0-9]{4}\.DC")
ClassificationRow = tuple[str, str, str]
ConceptMemberCount = tuple[str, int]
IndustryTagRow = tuple[str, int, str, str, int, Decimal, bool]
MEMBER_COUNT_COLUMNS = ("concept_ts_code", "member_stock_count")
INDUSTRY_TAG_FIELDS = (
    "industry_ts_code",
    "industry_name",
    "member_stock_count",
    "member_share_percent",
    "is_reference",
)
INDUSTRY_TAG_COLUMNS = ("concept_ts_code", "industry_level", *INDUSTRY_TAG_FIELDS)


@dataclass(frozen=True, slots=True)
class IndustryTagVersion:
    reference_date: date
    hierarchy_version: str
    signed_table_sha256: str
    source_sha256s: tuple[tuple[str, str], ...]
    member_counts_path: Path
    tags_path: Path
    member_counts_sha256: str
    tags_sha256: str
    level_2_qualified: int
    level_2_reference: int
    level_3_qualified: int
    concepts_with_reference: int
    concepts_without_level_3: int
    minimum_member_count: int = 3
    share_denominator: int = 20

    @property
    def tag_count(self) -> int:
        return self.level_2_qualified + self.level_2_reference + self.level_3_qualified


@dataclass(frozen=True, slots=True)
class ClassificationVersion:
    version: str
    csv_path: Path
    previous_version: str | None
    reference_date: date
    type_counts: tuple[tuple[str, int], ...]
    reference_sha256: str
    content_sha256: str
    industry_tags: IndustryTagVersion | None = None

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
V2 = replace(
    V1,
    version="eastmoney_dc_concept_classification.cn_a.v2",
    previous_version=V1.version,
    industry_tags=IndustryTagVersion(
        reference_date=date(2026, 12, 10),
        hierarchy_version="eastmoney_dc_industry_hierarchy.cn_a.v1",
        signed_table_sha256="3b0771633b3f42c0dbd2826441de13cab01ec9acba3431371ca7e51c4634af45",
        source_sha256s=(
            (
                "silver_dc_member",
                "8aaa2d808267e6788a513a50b307f4d7532b52b76ab75683c4e1e61a463ac8fa",
            ),
            (
                "silver_stock_lifecycle",
                "a56523c8cc7ff4ae6d2becf1fc4bb369cba571eadab29fd4ef5a7ba08fcf2c73",
            ),
            (
                "silver_dc_industry_hierarchy",
                "35f7b622338d1b6dc153aa88335330a0888e0de634bfa97df5872a58554579b5",
            ),
        ),
        member_counts_path=Path(__file__).with_name(
            "eastmoney_dc_concept_classification.cn_a.v2.member-counts.csv"
        ),
        tags_path=Path(__file__).with_name(
            "eastmoney_dc_concept_classification.cn_a.v2.industry-tags.csv"
        ),
        member_counts_sha256="2781704474cd95292c36a0dfd5bc7dcf7002de7d8b6f077930ec2c69ef6a7a00",
        tags_sha256="fd6c8ba09b569f50a4fa552d04462d3c5b318a52aeae406299cbaa9c5cb730b5",
        level_2_qualified=1576,
        level_2_reference=36,
        level_3_qualified=1365,
        concepts_with_reference=9,
        concepts_without_level_3=33,
    ),
)
V3 = ClassificationVersion(
    version="eastmoney_dc_concept_classification.cn_a.v3",
    csv_path=Path(__file__).with_name(
        "eastmoney_dc_concept_classification.cn_a.v3.csv"
    ),
    previous_version=V2.version,
    reference_date=date(2026, 12, 17),
    type_counts=tuple(zip(BOARD_TYPES, (433, 125, 18), strict=True)),
    reference_sha256="08b6ce19a1ec5dc49d89fcbbeb086b14528e3bddfbd6c3f5b8d40c34fdc6feeb",
    content_sha256="563b323f48e107725b909d018a0c7e7aaae264ff93601df69813aab1f542b8f6",
    industry_tags=IndustryTagVersion(
        reference_date=date(2026, 12, 17),
        hierarchy_version="eastmoney_dc_industry_hierarchy.cn_a.v2",
        signed_table_sha256="60fd54d0a446302aa031f785717012286395c37e54b9dff3c98b7358120c22a0",
        source_sha256s=(
            (
                "silver_dc_member",
                "839dc0edb7635acd175414ea67047f8db6ca1188265308e88919151f969010d0",
            ),
            (
                "silver_stock_lifecycle",
                "4994332e95fff4a31050d407bc5b80692b05cc64bae3ae030857f9b4bed380fc",
            ),
            (
                "silver_dc_industry_hierarchy",
                "4407276f28ca0e4034678e8f4bdc281bc987f1cedee8411315366d82a0df1457",
            ),
        ),
        member_counts_path=Path(__file__).with_name(
            "eastmoney_dc_concept_classification.cn_a.v3.member-counts.csv"
        ),
        tags_path=Path(__file__).with_name(
            "eastmoney_dc_concept_classification.cn_a.v3.industry-tags.csv"
        ),
        member_counts_sha256="e5760c8c554b7f48e9e3e20e74128f469911c73427b7d4e87892c20744646725",
        tags_sha256="66473ec23f7efc777ce793ec254412f39c2e11a6e3cd318b4ab331f94b883953",
        level_2_qualified=1575,
        level_2_reference=35,
        level_3_qualified=1390,
        concepts_with_reference=8,
        concepts_without_level_3=31,
    ),
)
APPROVED_VERSIONS = {version.version: version for version in (V1, V2, V3)}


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


def _tag_csv_rows(path: Path, columns: tuple[str, ...], limit: int) -> list[list[str]]:
    rows = []
    try:
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, []) != list(columns):
                raise ValueError(f"概念行业标签文件表头不符 {path.name}")
            for row in reader:
                if len(row) != len(columns) or len(rows) >= limit:
                    raise ValueError(f"概念行业标签出现超量行或列数不符 {path.name}")
                rows.append(row)
    except csv.Error as error:
        raise ValueError(f"概念行业标签 CSV 格式不符 {path.name}") from error
    return rows


def validate_industry_tags(
    concepts: set[str],
    spec: IndustryTagVersion,
    counts: Sequence[ConceptMemberCount],
    tags: Sequence[IndustryTagRow],
) -> None:
    denominators = dict(counts)
    if (
        len(counts) != len(denominators)
        or denominators.keys() != concepts
        or any(type(count) is not int or count <= 0 for count in denominators.values())
    ):
        raise ValueError("概念成分股分母必须为完整、唯一且为正数的概念集合")

    groups: dict[tuple[str, int], list[tuple[int, bool]]] = {}
    industry_codes: dict[str, tuple[int, str]] = {}
    keys: set[tuple[str, int, str]] = set()
    tag_counts: Counter[tuple[int, bool]] = Counter()
    for concept, level, bk, name, count, share, reference in tags:
        key = (concept, level, bk)
        if concept not in concepts or level not in (2, 3) or key in keys:
            raise ValueError(f"概念行业标签的归属、等级或行业代码重复不符 {key}")
        if not bk or not BOARD_CODE.fullmatch(bk) or not name or not name.strip():
            raise ValueError(f"概念行业标签含无效行业代码或空名称 {key}")
        if industry_codes.setdefault(bk, (level, name)) != (level, name):
            raise ValueError(f"同一行业代码的等级或名称不一致 {bk}")
        total = denominators[concept]
        if type(count) is not int or not 0 < count <= total:
            raise ValueError(f"行业成分股数超出分母或无效 {key}")
        expected_share = (Decimal(count) * 100 / total).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if share != expected_share:
            raise ValueError(f"行业标签占比与成分数不符 {key}")
        qualifies = (
            count >= spec.minimum_member_count
            and spec.share_denominator * count > total
        )
        if (
            type(reference) is not bool
            or reference == qualifies
            or (reference and level != 2)
        ):
            raise ValueError(f"行业标签门槛或参考标识不符 {key}")
        keys.add(key)
        groups.setdefault((concept, level), []).append((count, reference))
        tag_counts[level, reference] += 1

    reference_concepts = 0
    for (concept, level), group in groups.items():
        if sum(count for count, _ in group) > denominators[concept]:
            raise ValueError(f"同级行业成分股数合计超过分母 {concept} {level}")
        if any(reference for _, reference in group):
            if len(set(group)) != 1:
                raise ValueError(f"二级参考项必须同为参考且并列 {concept}")
            reference_concepts += 1
    if any((concept, 2) not in groups for concept in concepts):
        raise ValueError("存在没有达标标签或补充参考的概念二级行业")
    if (
        tag_counts[2, False] != spec.level_2_qualified
        or tag_counts[2, True] != spec.level_2_reference
        or tag_counts[3, False] != spec.level_3_qualified
        or reference_concepts != spec.concepts_with_reference
        or sum((concept, 3) not in groups for concept in concepts)
        != spec.concepts_without_level_3
    ):
        raise ValueError("概念行业标签计数与批准版本不符")

    if (
        canonical_sha256((code, str(count)) for code, count in counts)
        != spec.member_counts_sha256
    ):
        raise ValueError("概念成分股分母内容摘要与批准版本不符")
    if (
        canonical_sha256(
            (
                concept,
                str(level),
                bk,
                name,
                str(count),
                f"{share:.2f}",
                str(int(reference)),
            )
            for concept, level, bk, name, count, share, reference in tags
        )
        != spec.tags_sha256
    ):
        raise ValueError("概念行业标签内容摘要与批准版本不符")


def load_industry_tag_seed(
    spec: IndustryTagVersion,
    concepts: set[str],
) -> tuple[list[ConceptMemberCount], list[IndustryTagRow]]:
    counts = [
        (code, int(count))
        for code, count in _tag_csv_rows(
            spec.member_counts_path, MEMBER_COUNT_COLUMNS, len(concepts)
        )
    ]
    tags = []
    for concept, level, bk, name, count, share, reference in _tag_csv_rows(
        spec.tags_path,
        INDUSTRY_TAG_COLUMNS,
        spec.tag_count,
    ):
        if (
            level not in ("2", "3")
            or reference not in ("0", "1")
            or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{2}", share)
        ):
            raise ValueError(
                f"概念行业标签的等级、占比格式或参考标识不符 {concept} {bk}"
            )
        tags.append(
            (
                concept,
                int(level),
                bk,
                name,
                int(count),
                Decimal(share),
                reference == "1",
            )
        )
    validate_industry_tags(concepts, spec, counts, tags)
    return counts, tags


def industry_tag_metadata(version: ClassificationVersion) -> dict:
    spec = version.industry_tags
    if spec is None:
        return {}
    concept_count = dict(version.type_counts)["概念板块"]
    return {
        "industry_tag_reference_trade_date": spec.reference_date.isoformat(),
        "industry_hierarchy_version": spec.hierarchy_version,
        "industry_tag_signed_table_sha256": spec.signed_table_sha256,
        "industry_tag_source_sha256s": dict(spec.source_sha256s),
        "industry_tag_member_counts_sha256": spec.member_counts_sha256,
        "industry_tags_sha256": spec.tags_sha256,
        "industry_tag_minimum_member_count": spec.minimum_member_count,
        "industry_tag_share_denominator": spec.share_denominator,
        "industry_tag_concept_count": concept_count,
        "industry_tags_not_applicable_count": version.row_count - concept_count,
        "industry_level_2_qualified_count": spec.level_2_qualified,
        "industry_level_2_reference_count": spec.level_2_reference,
        "industry_level_2_reference_concept_count": spec.concepts_with_reference,
        "industry_level_3_qualified_count": spec.level_3_qualified,
        "industry_level_3_empty_concept_count": spec.concepts_without_level_3,
    }
