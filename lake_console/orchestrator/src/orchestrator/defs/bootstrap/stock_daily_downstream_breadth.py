"""One Silver read per day, independent deltas and paired Gold publication."""

from datetime import datetime
from pathlib import Path

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs import paths
from orchestrator.defs.asset_guards import market_breadth_lake_readiness as guards
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap.stock_daily_history_checks import _schema
from orchestrator.defs.checks.stock_partition_checks import stock_partition_result
from orchestrator.defs.run_contracts.asset_column_schemas import (
    GOLD_MARKET_BREADTH_DAILY_SCHEMA,
    GOLD_STOCK_RETURN_DISTRIBUTION_SCHEMA,
)

BREADTH = "gold_market_breadth_daily"
DISTRIBUTION = "gold_stock_return_distribution"
CHECKS = {
    BREADTH: guards.GOLD_MARKET_BREADTH_LAKE_CHECK_NAMES,
    DISTRIBUTION: guards.GOLD_STOCK_RETURN_DISTRIBUTION_LAKE_CHECK_NAMES,
}
SCHEMA = {
    BREADTH: GOLD_MARKET_BREADTH_DAILY_SCHEMA,
    DISTRIBUTION: GOLD_STOCK_RETURN_DISTRIBUTION_SCHEMA,
}
QUERY = {
    BREADTH: sql.market_breadth_daily_relation,
    DISTRIBUTION: sql.stock_return_distribution_relation,
}
TARGET = {
    BREADTH: paths.gold_market_breadth_daily_path,
    DISTRIBUTION: paths.gold_stock_return_distribution_path,
}


def _row(db, asset, day, query):
    db.execute("CREATE OR REPLACE TEMP TABLE ds_row AS " + query)
    _schema(db, "ds_row", SCHEMA[asset])
    records = db.execute("SELECT * FROM ds_row").fetchmany(2)
    if len(records) != 1 or str(records[0][0]) != day:
        raise ValueError(f"{asset} {day} 分区日期或行数错误")
    row = dict(zip([c.name for c in SCHEMA[asset]], records[0], strict=True))
    row["trade_date"] = day
    total = row["total_count"]
    counts = [v for k, v in row.items() if k.endswith("_count") and k != "total_count"]
    if not total or any(v is None or v < 0 for v in counts) or sum(counts) != total:
        raise ValueError(f"{asset} {day} 计数不符")
    if asset == BREADTH and row["red_rate"] != _rate(db, row):
        raise ValueError(f"{day} 红盘率不符")
    return row


def _rate(db, row):
    return db.execute(
        "SELECT round(? * 100.0 / ?,2)", [row["up_count"], row["total_count"]]
    ).fetchone()[0]


def _expected(db, asset, old, entry):
    plus = entry["impact"]
    if old["total_count"] != entry["old"]:
        raise ValueError("旧表总数偏离日线清单")
    delta = (
        plus["buckets"]
        if asset == DISTRIBUTION
        else {
            **{k + "_count": plus[k] for k in ("up", "down", "flat")},
            "total_count": len(plus["codes"]),
        }
    )
    result = {**old, **{k: old[k] + v for k, v in delta.items()}}
    if asset == BREADTH:
        result["red_rate"] = _rate(db, result)
    return result


def _parquet(path):
    return "SELECT * FROM " + sql.read_parquet(path, hive_partitioning=False)


def receipt(batch, day, entry, asset, *, published=False):
    state = work.read_json(batch.directory / day / asset / "file.json")
    data = state["result"]
    if (
        data["input"] != work.digest(entry)
        or state["target"] != str(TARGET[asset](batch.lake, day))
        or data["checks"] != dict.fromkeys(CHECKS[asset], 0)
        or data["asset"] != asset
        or data["row"]["trade_date"] != day
    ):
        raise ValueError(f"{day} {asset} 回执或检查错误")
    work.unchanged(state["sources"])
    if state["status"] in ("equivalent", "promoted"):
        work.files.verify_target(state)
    elif published:
        raise ValueError(f"{day} 两份统计尚未完成")
    elif state["status"] == "validated":
        work.unchanged(
            {
                state["target"]: state["before"],
                str(batch.directory / day / asset / "candidate.parquet"): state[
                    "candidate_identity"
                ],
            }
        )
    elif state["status"] != "promoting":
        raise ValueError("未知状态")
    return state


def prepare(db, batch, day, entry, registered, cancel):
    today = datetime.now(work.daily.events.SHANGHAI).date().isoformat()
    if not stock_partition_result(day, registered, today).passed:
        raise ValueError(f"{day} 未获分区许可")
    directory = batch.directory / day
    existing = {
        a: receipt(batch, day, entry, a)
        for a in CHECKS
        if (directory / a / "file.json").exists()
    }
    if len(existing) == len(CHECKS):
        return {"skipped": True}
    cancel()
    silver = paths.silver_stock_daily_path(batch.lake, day)
    sources = {str(silver): entry["version"]}
    work.unchanged(sources)
    db.execute(f"""CREATE OR REPLACE TEMP TABLE ds_daily AS
        SELECT trade_date, ts_code, pct_chg, vol, amount FROM {sql.read_parquet(silver, hive_partitioning=False)}""")
    n, unique, wrong, added = db.execute(
        """SELECT count(*),count(distinct ts_code),
        countif(trade_date IS DISTINCT FROM ?::DATE OR pct_chg IS NULL),
        list(ts_code ORDER BY ts_code) FILTER(ts_code IN (SELECT unnest(?::VARCHAR[]))) FROM ds_daily""",
        [day, entry["impact"]["codes"]],
    ).fetchone()
    if n != entry["total"] or unique != n or wrong or added != entry["impact"]["codes"]:
        raise ValueError(f"{day} 日线版本对应的代码或日期不符")
    work.unchanged(sources)
    # Save only the effective code set and BSE close inputs, never all OHLC columns.
    projection = directory / "projection.parquet"
    if not projection.exists():
        temp = directory / "projection.partial"
        db.execute(
            sql.copy_query_to_parquet(
                """SELECT ts_code,vol>0 has_volume,
            CASE WHEN ends_with(ts_code,'.BJ') THEN vol END bj_vol,
            CASE WHEN ends_with(ts_code,'.BJ') THEN amount END bj_amount FROM ds_daily""",
                temp,
            )
        )
        temp.replace(projection)
    sources[str(projection)] = work.files.required_version(projection)
    computed = {a: _row(db, a, day, fn("ds_daily", day)) for a, fn in QUERY.items()}
    left, right = computed.values()
    if (
        left["total_count"] != n
        or right["total_count"] != n
        or left["flat_count"] != right["flat_count"]
    ):
        raise ValueError("两份市场统计不一致")
    budget = silver.stat().st_size
    for asset, row in computed.items():
        cancel()
        if asset in existing:
            if existing[asset]["result"]["row"] != row:
                raise ValueError("先前计算值与当前日线不符")
            continue
        target = TARGET[asset](batch.lake, day)
        before = work.files.required_version(target)
        old = _row(db, asset, day, _parquet(target))
        budget += target.stat().st_size
        equivalent = old == row
        if not equivalent and _expected(db, asset, old, entry) != row:
            raise ValueError(f"{day} {asset} 清单增量与实际统计不符")
        folder = directory / asset
        folder.mkdir(exist_ok=True)
        candidate = folder / "candidate.parquet"
        if not equivalent:
            db.execute(
                sql.copy_query_to_parquet(QUERY[asset]("ds_daily", day), candidate)
            )
            if _row(db, asset, day, _parquet(candidate)) != row:
                raise ValueError("候选解码与计算不符")
            budget += candidate.stat().st_size
        result = {
            "input": work.digest(entry),
            "asset": asset,
            "row": row,
            "old": old,
            "daily_id": entry["daily_id"],
            "checks": dict.fromkeys(CHECKS[asset], 0),
        }
        work.seal_candidate(
            folder, target, sources, before, result, equivalent=equivalent
        )
    return {"rows": n, "file_bytes": budget}


def pair(batch, day, entry, *, published=True):
    return {a: receipt(batch, day, entry, a, published=published) for a in CHECKS}


def promote_pair(batch, day, entry, cancel):
    states = pair(batch, day, entry, published=False)
    for asset, state in states.items():
        if state["status"] in ("equivalent", "promoted"):
            continue
        cancel()
        target = Path(state["target"])
        with work.io._writer_lock(
            batch.staging / "stock_daily_downstream" / "locks" / asset / day
        ):
            work.promote(
                batch.directory / day / asset, target, work.digest(entry), cancel
            )
    return pair(batch, day, entry)
