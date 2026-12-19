"""Fill only required stock/date pairs absent from a daily Raw partition."""

import math
from pathlib import Path
from uuid import UUID

from orchestrator.defs.duckdb_sql import (
    ADJ_FACTOR_RAW_REQUIRED_COLUMNS,
    adj_factor_required_stock_select,
    copy_query_to_parquet,
    read_parquet,
)
from orchestrator.defs.io.adj_factor_silver_publication import (
    _check_path,
    _check_roots,
    _publish_locked,
    silver_adj_factor_write_lock,
)
from orchestrator.defs.paths import (
    raw_adj_factor_path,
    silver_adj_factor_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.run_contracts.adj_factor import (
    ADJ_FACTOR_RETIRED_RETENTION_START_DATE,
)
from orchestrator.defs.stock_factor_price_checks import audit_adj_factor_candidate_rules
from orchestrator.defs.tushare_api_io import iter_tushare_pages
from orchestrator.defs.tushare_request_policy import classify_tushare_error


def missing_factor_codes(connection, raw: Path, lifecycle: Path, day: str) -> tuple[str, ...]:
    rows = connection.execute(f"""
        SELECT DISTINCT expected.ts_code
        FROM ({adj_factor_required_stock_select(lifecycle, day)}) expected
        ANTI JOIN (
          SELECT ts_code FROM {read_parquet(raw, hive_partitioning=False)} WHERE trade_date = ?
        ) present USING (ts_code)
        ORDER BY expected.ts_code
    """, [day.replace("-", "")]).fetchall()
    return tuple(code for code, in rows)


def _audit_raw(connection, raw: Path, lifecycle: Path, day: str) -> int:
    counts = audit_adj_factor_candidate_rules(connection, raw, day, raw=True, lifecycle_path=lifecycle)
    if not counts["rows"] or any(n for name, n in counts.items() if name != "rows"):
        raise ValueError(f"{day} 股票复权因子原始文件校验失败 {counts}")
    return counts["rows"]


def _fetch_factor(tushare, code: str, compact_day: str) -> tuple[float | None, str]:
    # A single code/date has at most one row. Even a full first page violates this contract.
    pages = iter_tushare_pages(
        tushare=tushare, api_name="adj_factor",
        api_params={"ts_code": code, "trade_date": compact_day},
        field_names=ADJ_FACTOR_RAW_REQUIRED_COLUMNS,
    )
    try:
        _, rows = next(pages)
    except Exception as error:
        reason, retryable = classify_tushare_error(error)
        if retryable:
            return None, reason
        raise
    if not rows:
        return None, "源端尚未返回"
    if len(rows) != 1:
        raise ValueError(f"{code} {compact_day} 股票复权因子返回多行")
    row = rows[0]
    value = row.get("adj_factor")
    if (row.get("ts_code") != code or row.get("trade_date") != compact_day
            or isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0):
        raise ValueError(f"{code} {compact_day} 股票复权因子代码、日期或数值错误")
    return value, ""


def _build_candidate(connection, tushare, raw: Path, lifecycle: Path, day: str, candidate: Path) -> dict:
    count = _audit_raw(connection, raw, lifecycle, day)
    codes = missing_factor_codes(connection, raw, lifecycle, day)
    if not codes:
        return {"unchanged": True, "reason": "已无缺失股票"}
    additions = []
    for code in codes:
        value, reason = _fetch_factor(tushare, code, day.replace("-", ""))
        if value is None:
            return {"unchanged": True, "reason": f"{code} {reason}", "requests": len(additions) + 1}
        additions.append((code, day.replace("-", ""), value))

    prior = f"SELECT ts_code, trade_date, adj_factor FROM {read_parquet(raw, hive_partitioning=False)}"
    connection.execute("CREATE TEMP TABLE factor_additions(ts_code VARCHAR, trade_date VARCHAR, adj_factor DOUBLE)")
    try:
        connection.executemany("INSERT INTO factor_additions VALUES (?, ?, ?)", additions)
        connection.execute(copy_query_to_parquet(f"{prior} UNION ALL SELECT * FROM factor_additions", candidate))
        rows = _audit_raw(connection, candidate, lifecycle, day)
        delta = connection.execute(f"""
            WITH old_rows AS ({prior}),
                 new_rows AS (SELECT ts_code, trade_date, adj_factor FROM {read_parquet(candidate)}),
                 added AS (SELECT * FROM new_rows EXCEPT ALL SELECT * FROM old_rows)
            SELECT EXISTS (SELECT * FROM old_rows EXCEPT ALL SELECT * FROM new_rows)
                OR EXISTS (SELECT * FROM added EXCEPT ALL SELECT * FROM factor_additions)
                OR EXISTS (SELECT * FROM factor_additions EXCEPT ALL SELECT * FROM added)
        """).fetchone()[0]
        if delta or rows != count + len(codes) or missing_factor_codes(connection, candidate, lifecycle, day):
            raise ValueError(f"{day} 股票复权因子补齐差异或覆盖校验失败")
    finally:
        connection.execute("DROP TABLE factor_additions")
    return {"unchanged": False, "rows": rows, "added": len(codes), "requests": len(codes)}


def complete_raw_adj_factor(connection, *, lake: Path, staging: Path, day: str,
                            publication_id: str, tushare) -> dict:
    _check_roots(lake, staging)
    raw, lifecycle = raw_adj_factor_path(lake, day), silver_stock_lifecycle_path(lake)
    directory = staging / "adj_factor" / "raw" / str(UUID(publication_id)) / f"trade_date={day}"
    control = directory / "publication.json"
    for path in (raw, lifecycle, control):
        _check_path(path)
    with silver_adj_factor_write_lock(staging, day):
        if day < ADJ_FACTOR_RETIRED_RETENTION_START_DATE or silver_adj_factor_path(lake, day).exists():
            raise ValueError(f"{day} 仅限尚未生成标准文件的日更股票复权因子")
        directory.mkdir(parents=True, exist_ok=True)
        result = _publish_locked(
            control=control, target=raw, sources=(lifecycle,),
            binding={"target": str(raw), "lifecycle": str(lifecycle), "trade_date": day},
            build_candidate=lambda path: _build_candidate(connection, tushare, raw, lifecycle, day, path),
        )
        if not result["unchanged"] and (
            _audit_raw(connection, raw, lifecycle, day) != result["rows"]
            or missing_factor_codes(connection, raw, lifecycle, day)
        ):
            raise ValueError(f"{day} 股票复权因子正式文件读回失败")
        return result
