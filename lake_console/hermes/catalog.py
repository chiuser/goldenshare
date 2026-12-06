"""Business descriptions of the DG datasets selected for Hermes."""
import tomllib
from dataclasses import dataclass
from pathlib import Path

from orchestrator.defs.catalog.lake_assets import (
    LakeAssetCatalogEntry,
    get_lake_asset_catalog_entry,
)

DIRECTORY = Path(__file__).resolve().parent
SKILL = DIRECTORY / "skills" / "biz_dg_market_data"


@dataclass(frozen=True)
class Dataset:
    id: str
    category: str
    grain: str
    source: str
    aliases: tuple[str, ...]
    note: str
    keys: tuple[str, ...]
    assets: tuple[LakeAssetCatalogEntry, ...]

    @property
    def name(self) -> str:
        return self.assets[0].dataset_name

    @property
    def document(self) -> str:
        return f"references/数据集/{self.id}.md"


def load_datasets() -> dict[str, Dataset]:
    with (DIRECTORY / "datasets.toml").open("rb") as stream:
        categories = tomllib.load(stream)
    datasets = {}
    for category, entries in categories.items():
        for dataset_id, entry in entries.items():
            if not entry.get("published", True):
                continue
            if dataset_id in datasets:
                raise ValueError(f"重复的数据集 ID：{dataset_id}")
            assets = tuple(get_lake_asset_catalog_entry(key) for key in entry["assets"])
            keys = tuple(entry.get("keys", []))
            for asset in assets:
                if (
                    asset.dataset_id != dataset_id
                    or not (asset.path_template or "").startswith("data_lake/")
                    or not asset.column_schema
                    or not set(keys).issubset(column.name for column in asset.column_schema)
                ):
                    raise ValueError(f"{dataset_id} 的资产合同不匹配：{asset.asset_key}")
            datasets[dataset_id] = Dataset(
                id=dataset_id,
                category=category,
                grain=entry["grain"],
                source=entry["source"],
                aliases=tuple(entry["aliases"]),
                note=entry["note"],
                keys=keys,
                assets=assets,
            )
    return datasets
