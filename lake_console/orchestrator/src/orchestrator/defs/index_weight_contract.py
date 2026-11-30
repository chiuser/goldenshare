"""Index-month partitions and physical Raw schema for Tushare index weight."""

import csv
import hashlib
import json
import re
from calendar import monthrange
from datetime import date
from functools import cache
from pathlib import Path
from types import MappingProxyType

from orchestrator.defs.run_contracts.column_schema import ColumnContract
from orchestrator.tushare_download.contract_registry import content_digest
from orchestrator.tushare_download.contracts.index_weight import INDEX_WEIGHT_CONTRACT

INDEX_WEIGHT_ASSET = "raw_tushare_index_weight"
INDEX_WEIGHT_JOB = "raw_tushare_index_weight_update_job"
INDEX_WEIGHT_PARTITIONS = "index_weight_index_months"
INDEX_WEIGHT_CHECKS = (
    "raw_tushare_index_weight_source_contract_check",
    "raw_tushare_index_weight_partition_coverage_check",
)
INDEX_WEIGHT_DATA_CONTRACT = "tushare_index_weight_by_index_month"
INDEX_WEIGHT_HISTORY_MONTHS = 12

RAW_INDEX_WEIGHT_SCHEMA = tuple(
    ColumnContract(
        field.name,
        "DECIMAL(20,8)" if field.name == "weight" else "VARCHAR",
        field.description,
    )
    for field in INDEX_WEIGHT_CONTRACT.fields
)
INDEX_WEIGHT_COLUMN_TYPES = {
    column.name: column.type for column in RAW_INDEX_WEIGHT_SCHEMA
}
INDEX_WEIGHT_FIELDS = tuple(INDEX_WEIGHT_COLUMN_TYPES)


def index_weight_month_bounds(month: str) -> tuple[date, date]:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
        raise ValueError(f"指数月份必须使用 YYYY-MM：{month}")
    start = date.fromisoformat(f"{month}-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])


@cache
def index_weight_indices() -> MappingProxyType:
    seed = Path(__file__).resolve().parents[1] / "seeds/market/index_weight_indices.csv"
    indices = {}
    with seed.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != ["index_code", "first_month"]:
            raise ValueError("指数成分权重清单字段错误")
        for row in rows:
            code, first_month = row["index_code"], row["first_month"]
            if not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", code) or code in indices:
                raise ValueError(f"指数成分权重清单代码非法或重复：{code}")
            index_weight_month_bounds(first_month)
            indices[code] = first_month
    return MappingProxyType(indices)


def split_index_weight_partition(partition_key: str) -> tuple[str, str]:
    code, separator, month = partition_key.partition("__")
    first_month = index_weight_indices().get(code)
    if not separator or first_month is None:
        raise ValueError(f"不支持的指数成分权重分区：{partition_key}")
    index_weight_month_bounds(month)
    if month < first_month:
        raise ValueError(f"{partition_key} 早于该指数的首月 {first_month}")
    return code, month


def index_weight_history_plan(partitions: tuple[str, ...], through: str) -> dict:
    index_weight_month_bounds(through)
    if not partitions or len(set(partitions)) != len(partitions):
        raise ValueError("历史计划必须包含非空且不重复的指数月份")
    ordered = sorted(partitions)
    for partition in ordered:
        _, month = split_index_weight_partition(partition)
        if month > through:
            raise ValueError(f"{partition} 晚于已确认截止月 {through}")
    return {
        "contract_digest": content_digest(INDEX_WEIGHT_CONTRACT),
        "through": through,
        "partitions": ordered,
    }


def index_weight_batch_id(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
