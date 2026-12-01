"""Index daily indicator identities, dates, and historical index coverage."""

import csv
import re
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from types import MappingProxyType

from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_INDEX_DAILY_BASIC_SCHEMA,
)

INDEX_DAILY_BASIC_ASSET = "raw_tushare_index_daily_basic"
INDEX_DAILY_BASIC_JOB = "raw_tushare_index_daily_basic_update_job"
INDEX_DAILY_BASIC_HISTORY_JOB = "raw_tushare_index_daily_basic_history_backfill_job"
INDEX_DAILY_BASIC_PARTITIONS = "cn_a_index_daily_basic_trade_days"
INDEX_DAILY_BASIC_CHECKS = (
    "raw_tushare_index_daily_basic_source_contract_check",
    "raw_tushare_index_daily_basic_partition_coverage_check",
)
INDEX_DAILY_BASIC_DATA_CONTRACT = "tushare_index_daily_basic_by_trade_date"
INDEX_DAILY_BASIC_START = "2020-01-02"
INDEX_DAILY_BASIC_COLUMN_TYPES = {
    column.name: column.type for column in RAW_INDEX_DAILY_BASIC_SCHEMA
}
INDEX_DAILY_BASIC_FIELDS = tuple(INDEX_DAILY_BASIC_COLUMN_TYPES)
INDEX_DAILY_BASIC_QUANTUM = Decimal("0.0001")
INDEX_DAILY_BASIC_ABS_LIMITS = {
    field: 10 ** (int(kind.removeprefix("DECIMAL(").split(",")[0]) - 4)
    for field, kind in INDEX_DAILY_BASIC_COLUMN_TYPES.items()
    if kind.startswith("DECIMAL(")
}


class IndexDailyBasicError(ValueError):
    """Invalid date, source data, or publication evidence for this dataset."""


def index_daily_basic_iso_day(value: str) -> str:
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise IndexDailyBasicError(f"指数每日指标日期必须使用 YYYY-MM-DD：{value}")


def index_daily_basic_source_day(value: str) -> str:
    return index_daily_basic_iso_day(value).replace("-", "")


def index_daily_basic_range_params(code: str, start: str, end: str) -> dict[str, str]:
    return {
        "ts_code": code,
        "start_date": index_daily_basic_source_day(start),
        "end_date": index_daily_basic_source_day(end),
    }


@cache
def index_daily_basic_history_indices():
    seed = (
        Path(__file__).resolve().parents[1]
        / "seeds/market/index_daily_basic_history_indices.csv"
    )
    indices = {}
    with seed.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["ts_code", "list_date"]:
            raise IndexDailyBasicError("指数每日指标历史代码清单字段不符")
        for row in reader:
            code = row["ts_code"]
            if not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) or code in indices:
                raise IndexDailyBasicError(f"历史代码非法或重复：{code}")
            indices[code] = index_daily_basic_iso_day(row["list_date"])
    if not indices:
        raise IndexDailyBasicError("指数每日指标历史代码清单为空")
    return MappingProxyType(dict(sorted(indices.items())))
