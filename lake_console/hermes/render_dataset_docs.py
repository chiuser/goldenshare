"""Generate the portable Skill references from the approved catalog and DG schemas."""
import argparse
from collections import defaultdict
from pathlib import Path

from catalog import SKILL, Dataset, load_datasets
from orchestrator.defs.catalog.lake_assets import PARTITION_MODEL_DEFINITIONS

GENERATED = "<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->"
PARTITION_MODELS = {definition.model: definition for definition in PARTITION_MODEL_DEFINITIONS}
FAMILIES = {
    "trade_date_partition": "交易日",
    "natural_date_partition": "自然日",
    "natural_week_partition": "自然周",
    "natural_month_partition": "自然月",
    "full_file": "快照或固定文件",
}
LAYOUTS = {
    "partition_file": "分区文件",
    "single_file": "单文件",
}


def table_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\n", "<br>")


def dataset_document(dataset: Dataset) -> str:
    schemas = defaultdict(list)
    lines = [
        GENERATED, f"# {dataset.name}（`{dataset.id}`）", "",
        f"- 分类　{dataset.category}",
        f"- 来源　{dataset.source}",
        f"- 单行粒度　{dataset.grain}",
        f"- 中文检索词　{'、'.join(dataset.aliases)}",
    ]
    if dataset.keys:
        lines.append("- 业务键　" + "、".join(f"`{key}`" for key in dataset.keys))
    lines.extend([
        "", dataset.note, "",
        "正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。", "",
        "| 资产 | 数据层 | 分区含义 | 存储方式 |",
        "| --- | --- | --- | --- |",
    ])
    for asset in dataset.assets:
        model = PARTITION_MODELS[asset.partition_model]
        lines.append(
            f"| `{asset.asset_key}` | {asset.layer.value} | "
            f"{FAMILIES[model.family.value]} | {LAYOUTS[model.physical_layout.value]} |"
        )
        schemas[asset.column_schema].append(asset.asset_key)

    for schema, assets in schemas.items():
        lines.extend([
            "", "### " + "、".join(f"`{asset}`" for asset in assets), "",
            "| 字段 | 类型 | 含义与单位 |",
            "| --- | --- | --- |",
        ])
        for column in schema:
            lines.append(f"| `{column.name}` | `{column.type}` | {table_cell(column.description)} |")
    lines.extend(["", "[返回数据集索引](../数据集索引.md)", ""])
    return "\n".join(lines)


def render_documents() -> dict[Path, str]:
    documents = {}
    index = [
        GENERATED,
        "# DG 数据集索引", "",
        "目录列出一期的数据集和正式字段合同。当前能查的范围由 MCP 的搜索、详情和查询返回确认。", "",
    ]
    categories = defaultdict(list)
    for dataset in load_datasets().values():
        categories[dataset.category].append(dataset)
        documents[SKILL / dataset.document] = dataset_document(dataset)
    for category, datasets in categories.items():
        index.extend([
            f"## {category}", "",
            "| 资料 | 数据集 ID | 粒度 | 中文检索词 |",
            "| --- | --- | --- | --- |",
        ])
        for dataset in datasets:
            index.append(
                f"| [{dataset.name}](数据集/{dataset.id}.md) | `{dataset.id}` | "
                f"{dataset.grain} | {'、'.join(dataset.aliases)} |"
            )
        index.append("")
    documents[SKILL / "references" / "数据集索引.md"] = "\n".join(index)
    return documents


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check that the generated references match DG")
    args = parser.parse_args()
    documents = render_documents()
    mismatches = []
    for path, content in documents.items():
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                mismatches.append(path.relative_to(SKILL))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    extra = set((SKILL / "references" / "数据集").glob("*.md")) - documents.keys()
    if mismatches or extra:
        parser.exit(1, f"资料与目录不符：{sorted(mismatches + [path.relative_to(SKILL) for path in extra])}\n")
    print(f"已核对 {len(documents) - 1} 项数据集和索引")


if __name__ == "__main__":
    main()
