"""Read-only operations on the DG assets selected in the Hermes catalog."""
import json
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb
from catalog import Dataset, load_datasets
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT

SNAPSHOT_KEYS = {
    "stock_basic": ("ts_code",),
    "stock_lifecycle": ("ts_code",),
    "namechange": ("ts_code",),
    "stock_identity_map": ("source_ts_code", "latest_ts_code"),
    "index_basic": ("ts_code",),
    "etf_basic": ("ts_code",),
    "dc_industry_hierarchy": ("ts_code",),
}
PERIODS = {
    "stock_weekly": "week",
    "stk_period_bar_adj_week": "week",
    "index_weekly": "week",
    "stock_monthly": "month",
    "stk_period_bar_adj_month": "month",
    "index_monthly": "month",
}
OPERATORS = {"eq": "=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
AGGREGATIONS = {
    "count": "count",
    "sum": "sum",
    "avg": "avg",
    "min": "min",
    "max": "max",
}


def normalize(value: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value).casefold())


def search_datasets(datasets: dict[str, Dataset], query: str, category: str | None = None) -> dict:
    term = normalize(query)
    qualifiers = {
        word: qualifier for word, qualifier in (
            ("东方财富", "东方财富"), ("东财", "东方财富"), ("同花顺", "同花顺"),
            ("etf", "etf"),
        ) if word in term
    }
    matches = []
    for entry in datasets.values():
        if category is not None and entry.category != category:
            continue
        if term == entry.id:
            matches.append(((4, len(term), 1), entry, f"精确 ID：{entry.id}"))
            continue
        searchable = normalize(entry.name + entry.grain + entry.source)
        if any(qualifier not in searchable for qualifier in qualifiers.values()):
            continue
        if term and term == normalize(entry.name):
            matches.append(((3, len(term), 1), entry, f"精确名称：{entry.name}"))
            continue
        aliases = [word for word in entry.aliases if normalize(word) in term]
        if aliases:
            rank = 2 if any(normalize(word) == term for word in aliases) else 1
            score = (rank, max(len(normalize(word)) for word in aliases), len(aliases))
            matches.append((score, entry, "命中中文词：" + "、".join(aliases)))
    matches.sort(key=lambda match: match[0], reverse=True)
    if matches and matches[0][0][0] >= 2:
        rank = matches[0][0][0]
        matches = [match for match in matches if match[0][0] == rank]
    result = {
        "datasets": [
            {
                "dataset_id": entry.id, "name": entry.name, "category": entry.category,
                "source": entry.source, "grain": entry.grain,
                "document": entry.document, "match_reason": reason,
            }
            for _, entry, reason in matches
        ],
    }
    if "行业上涨家数" in term:
        result["explanation"] = "dc_daily 可数上涨的行业板块；dc_index 有板块内上涨成分的源统计。"
    if any(word in term for word in ("macd", "boll", "kdj", "技术指标", "前复权分钟线", "九转", "肯特纳通道")):
        result["next_tool"] = "list_indicators"
    return result


def dataset_variant(entry: Dataset, frequency: int | None):
    if len(entry.assets) == 1 and frequency is None:
        return entry.assets[0]
    for asset in entry.assets:
        if asset.asset_key.endswith(f"_{frequency}m"):
            return asset
    raise ValueError("该数据集要求使用详情中列出的频率，或省略非分钟数据集的频率")


def scope_fields(entry: Dataset) -> list[str]:
    path = entry.assets[0].path_template
    fields = []
    if entry.id == "index_weight":
        fields.extend(("partition_key (YYYY-MM)", "index_code"))
    elif "{snapshot_id}" in path:
        fields.append("snapshot_id")
    elif "{partition_key}" in path or entry.id == "trade_cal" or entry.id in PERIODS:
        fields.append("partition_key (YYYY-MM-DD)")
    if len(entry.assets) > 1:
        fields.append("frequency")
    return fields


def describe_dataset(entry: Dataset) -> dict:
    return {
        "dataset_id": entry.id, "name": entry.name, "category": entry.category,
        "source": entry.source, "grain": entry.grain, "keys": entry.keys,
        "note": entry.note, "document": entry.document,
        "scope": scope_fields(entry), "snapshot_filter_keys": SNAPSHOT_KEYS.get(entry.id, ()),
        "assets": [{
            "asset": asset.asset_key, "layer": asset.layer.value,
            "partition_model": asset.partition_model.value,
            "frequency": int(asset.asset_key.rsplit("_", 1)[1][:-1]) if len(entry.assets) > 1 else None,
            "fields": [
                {"name": item.name, "type": item.type, "description": item.description}
                for item in asset.column_schema
            ],
        } for asset in entry.assets],
    }


def iso_day(value: str | None) -> date:
    if not value or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请输入 YYYY-MM-DD 日期")
    return date.fromisoformat(value)


def period_window(day: date, period: str) -> tuple[date, date]:
    if period == "week":
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=6)
    first = day.replace(day=1)
    next_month = (first + timedelta(days=31)).replace(day=1)
    return first, next_month - timedelta(days=1)


def select_partition(entry: Dataset, asset, root: Path, scope: dict) -> tuple[Path, list, list]:
    template = asset.path_template.removeprefix("data_lake/")
    key = scope.get("partition_key")
    snapshot = scope.get("snapshot_id")
    index = scope.get("index_code")
    predicates, values = [], []
    if "{snapshot_id}" in template:
        if not snapshot or not re.fullmatch(r"[a-f0-9]{64}", snapshot):
            raise ValueError("此数据集需要 64 位十六进制 snapshot_id")
    elif snapshot is not None:
        raise ValueError("该数据集无 snapshot_id 参数")

    if entry.id == "index_weight":
        if not key or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", key):
            raise ValueError("指数成分权重需要 YYYY-MM 月份")
        date.fromisoformat(key + "-01")
        if not index or not re.fullmatch(r"[A-Za-z0-9]+\.[A-Za-z0-9]+", index):
            raise ValueError("指数成分权重需要带市场后缀的指数代码")
    elif index is not None:
        raise ValueError("index_code 参数只用于定位指数成分权重；其他表请使用字段筛选")
    elif entry.id in PERIODS:
        day = iso_day(key)
        start, end = period_window(day, PERIODS[entry.id])
        if "{partition_key}" in template:
            key = (start + timedelta(days=4)).isoformat() if PERIODS[entry.id] == "week" else start.strftime("%Y-%m")
        else:
            predicates.append('"trade_date" BETWEEN ? AND ?')
            values.extend((start, end))
    elif entry.id == "trade_cal":
        predicates.append('"trade_date" = ?')
        values.append(iso_day(key))
    elif "{partition_key}" in template:
        key = iso_day(key).isoformat()
    elif key is not None:
        raise ValueError("该数据集无 partition_key 参数")
    path = (root / template.format(partition_key=key, snapshot_id=snapshot, index_code=index, month=key)).resolve()
    if not path.is_relative_to(root):
        raise ValueError("资产路径超出正式 Lake")
    return path, predicates, values


def column_sql(name: str, schema: dict) -> str:
    if name not in schema:
        raise ValueError(f"字段不存在：{name}")
    return '"' + name.replace('"', '""') + '"'


def data_date_column(entry: Dataset, schema: dict) -> str | None:
    if entry.id in PERIODS and "end_date" in schema:
        return "end_date"
    if entry.id == "trade_cal" or entry.id not in SNAPSHOT_KEYS:
        return next((k for k in ("trade_date", "ann_date", "trade_time") if k in schema), None)
    return None


def json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"无法编码类型 {type(value).__name__}")


def conflicting_equalities(column_type: str, values: list) -> bool:
    if all(value == values[0] and type(value) is type(values[0]) for value in values[1:]):
        return False
    if column_type == "VARCHAR":
        # Keep existing numeric comparisons on text columns. Only compare literal strings here.
        return len({value for value in values if isinstance(value, str)}) > 1
    # Compare using the declared field type so equivalent numeric and date literal forms still work.
    casts = ", ".join(f"TRY_CAST(? AS {column_type})" for _ in values)
    with duckdb.connect(":memory:", config={"threads": "1"}) as connection:
        converted = connection.execute(f"SELECT {casts}", values).fetchone()
    comparable = [value for value in converted if value is not None]
    return any(value != comparable[0] for value in comparable[1:])


def query_dataset(entry: Dataset, *, root: Path = Path(DEFAULT_LAKE_ROOT), **request) -> dict:
    scope = request["scope"]
    asset = dataset_variant(entry, scope.get("frequency"))
    schema = {item.name: item for item in asset.column_schema}
    path, predicates, values = select_partition(entry, asset, root.resolve(), scope)
    fields = request["fields"]
    filters = request.get("filters", [])
    aggregates = request.get("aggregations", [])
    ordering = request.get("order_by", [])
    limit = request["limit"]
    if not 0 < limit:
        raise ValueError("limit 必须为正数")
    if not fields and not aggregates:
        raise ValueError("请选择字段或聚合项")
    if len(fields) != len(set(fields)):
        raise ValueError("所选字段不得重复")
    if entry.id in SNAPSHOT_KEYS and not any(
        item["field"] in SNAPSHOT_KEYS[entry.id] and item["op"] == "eq" and isinstance(item.get("value"), str)
        and item["value"]
        for item in filters
    ):
        raise ValueError("查询此快照需要按详情所列的对象键精确筛选")

    projections = [column_sql(field, schema) for field in fields]
    equalities = {}
    for item in filters:
        column = item["field"]
        field = column_sql(column, schema)
        op, value = item["op"], item.get("value")
        if op == "is_null":
            predicates.append(f"{field} IS NULL")
        elif op == "in":
            if not isinstance(value, list) or not value or not all(type(item) in (str, bool, int, float) for item in value):
                raise ValueError("in 的 value 必须是非空列表，元素为字符串、数字或布尔值")
            placeholders = ", ".join("?" for _ in value)
            predicates.append(f"{field} IN ({placeholders})")
            values.extend(value)
        elif value is not None:
            predicates.append(f"{field} {OPERATORS[op]} ?")
            values.append(value)
            if op == "eq":
                equalities.setdefault(column, []).append(value)
        else:
            raise ValueError("请提供筛选值，查询空值用 is_null")
    for column, matches in equalities.items():
        if len(matches) > 1 and conflicting_equalities(schema[column].type, matches):
            raise ValueError(f"字段 {column} 的多个 eq 值互斥。要匹配其中任一值，请改用一项 op=in，value 传值列表。")
    output_names = list(fields)
    for item in aggregates:
        operation = AGGREGATIONS[item["op"]]
        field = item.get("field")
        expression = column_sql(field, schema) if field else "*"
        if expression == "*" and operation != "count":
            raise ValueError("只有 count 可省略字段")
        alias = f"{operation}_{field}" if field else "count"
        if alias in output_names:
            raise ValueError(f"聚合输出重名：{alias}")
        output_names.append(alias)
        projections.append(f'{operation}({expression}) AS "{alias}"')

    date_column = data_date_column(entry, schema)
    if date_column:
        expression = column_sql(date_column, schema)
        projections.extend([f"min({expression})", f"max({expression})"] if aggregates else [expression, expression])
    check_count = bool(aggregates and not fields)
    if check_count:
        projections.append("count(*)")
    where = " WHERE " + " AND ".join(predicates) if predicates else ""
    group = " GROUP BY " + ", ".join(str(i + 1) for i in range(len(fields))) if aggregates and fields else ""
    order = ""
    if ordering:
        parts = [f"{column_sql(item['field'], output_names)} {'DESC' if item.get('descending') else 'ASC'}" for item in ordering]
        order = " ORDER BY " + ", ".join(parts)

    result = {
        "dataset_id": entry.id, "asset": asset.asset_key, "source": entry.source,
        "scope": scope, "quality_status": "not_checked",
        "columns": output_names, "rows": [], "truncated": False, "data_date_range": None,
    }
    if not root.is_dir():
        raise ValueError("正式 DG Lake 不可访问")
    if not path.is_file():
        return result | {"status": "missing_partition"}
    result["file_bytes"] = path.stat().st_size
    with duckdb.connect(":memory:", config={"threads": "1", "max_temp_directory_size": "0B"}) as connection:
        # The selected directory locates the file. Its name must not override source columns.
        parquet = "read_parquet(?, hive_partitioning = false)"
        sql = f'SELECT {", ".join(projections)} FROM {parquet}{where}{group}{order} LIMIT ?'
        cursor = connection.execute(sql, [str(path), *values, limit + 1])
        rows = cursor.fetchmany(limit + 1)
        empty_match = not rows or (check_count and rows[0][-1] == 0)
        if empty_match:
            empty_file = connection.execute(f"SELECT count(*) FROM {parquet}", [str(path)]).fetchone()[0] == 0
            result["status"] = "empty_file" if empty_file else "no_match"
        else:
            result["status"] = "ok"
        result["truncated"] = len(rows) > limit
        rows = rows[:limit]
        result["rows"] = [dict(zip(output_names, row[:len(output_names)], strict=True)) for row in rows]
        if date_column:
            dates = [row[len(output_names):len(output_names) + 2] for row in rows]
            dates = [(lower, upper) for lower, upper in dates if lower is not None]
        if date_column and dates:
            result["data_date_range"] = [
                min(lower for lower, _ in dates),
                max(upper for _, upper in dates),
            ]
    return result


def main() -> None:
    request = json.load(sys.stdin)
    datasets = load_datasets()
    tool, arguments = request["tool"], request["arguments"]
    try:
        if tool == "search_datasets":
            result = search_datasets(datasets, **arguments)
        else:
            dataset_id = arguments.pop("dataset_id")
            if dataset_id not in datasets:
                raise ValueError(f"数据集未开放：{dataset_id}")
            entry = datasets[dataset_id]
            if tool == "describe_dataset":
                result = describe_dataset(entry)
            elif tool == "query_dataset":
                result = query_dataset(entry, **arguments)
            else:
                raise ValueError("未知数据工具")
    except ValueError as exc:
        result = {"error": str(exc)}
    print(json.dumps(result, default=json_value, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
