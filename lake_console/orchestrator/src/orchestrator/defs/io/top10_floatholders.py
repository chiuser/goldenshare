"""Stage source pages and publish complete Raw Parquet files by report date."""

import os
from datetime import date

import pandas as pd

from orchestrator.defs.duckdb_sql import (
    copy_query_to_parquet,
    duckdb_string,
    read_parquet,
)
from orchestrator.defs.io.stock_period_raw import (
    atomic_json,
    file_digest,
    read_json,
    safe_path,
    sync_directory,
)
from orchestrator.defs.paths import (
    raw_top10_floatholders_path,
    silver_stock_identity_map_path,
)
from orchestrator.defs.run_contracts.top10_floatholders import HolderRequest
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
)

FIELDS = TOP10_FLOAT_HOLDERS_CONTRACT.field_names
_COLUMNS = ", ".join(FIELDS)
COLUMN_TYPES = tuple((field, "VARCHAR") for field in FIELDS)


def stock_codes(connection, root, snapshot, requested):
    identity = silver_stock_identity_map_path(root)
    query = f"""
        SELECT stock.ts_code, coalesce(identity.latest_ts_code, stock.ts_code)
        FROM {read_parquet(snapshot)} stock
        LEFT JOIN {read_parquet(identity)} identity
          ON stock.ts_code = identity.source_ts_code AND ends_with(stock.ts_code, '.BJ')
    """
    mapping = dict(connection.execute(query).fetchall())
    if not requested:
        return tuple(sorted(set(mapping.values())))
    canonical_codes = set(mapping.values())
    unknown = set(requested) - mapping.keys() - canonical_codes
    if unknown:
        raise ValueError(f"股票不在已批准清单中：{sorted(unknown)}")
    return tuple(sorted({mapping.get(code, code) for code in requested}))


def missing_requests(connection, root, codes, periods):
    coverage = {}
    for period in periods:
        path = raw_top10_floatholders_path(root, period)
        coverage[period] = (
            {
                row[0]
                for row in connection.execute(
                    f"SELECT DISTINCT ts_code FROM {read_parquet(path)} WHERE end_date = ?",
                    [period.replace("-", "")],
                ).fetchall()
            }
            if path.exists()
            else set()
        )
    count_covered = {
        period: len(coverage[period].intersection(codes)) for period in periods
    }
    requests = []
    for code in codes:
        missing = tuple(period for period in periods if code not in coverage[period])
        if missing:
            requests.append(HolderRequest(code, missing))
    return tuple(requests), count_covered


def stage_page(connection, rows):
    if not rows:
        return
    # Object dtype is needed before conversion to keep nullable integers exact.
    page = pd.DataFrame(rows, columns=FIELDS, dtype=object)
    for field in ("hold_amount", "hold_ratio", "hold_float_ratio", "hold_change"):
        page[field] = page[field].map(
            lambda value: str(value) if value is not None else None
        )
    connection.register("holder_page", page)
    try:
        connection.execute(
            f"INSERT INTO holder_staging.source_rows SELECT {_COLUMNS} FROM holder_page"
        )
    finally:
        connection.unregister("holder_page")


def validate_holder_file(connection, path, period):
    parquet = read_parquet(path)
    columns = connection.execute(f"DESCRIBE SELECT * FROM {parquet}").fetchall()
    if tuple((row[0], row[1]) for row in columns) != COLUMN_TYPES:
        raise ValueError(f"Raw 物理字段不符合契约：{period}")
    count, invalid = connection.execute(
        f"""SELECT count(*), count(*) FILTER (
              WHERE end_date IS DISTINCT FROM ? OR ts_code IS NULL OR ts_code = '')
            FROM {parquet}""",
        [period.replace("-", "")],
    ).fetchone()
    if not count or invalid:
        raise ValueError(f"Raw 报告日期或股票代码不符合契约：{period}")
    return count


def assemble_candidates(connection, work, root, periods, guard, log):
    if not periods:
        return []
    # Partition the downloaded rows once. An all-history batch would otherwise
    # scan the same table for every report date, including dates between quarters.
    partitioned = work / "source_by_period"
    connection.execute(
        f"""COPY (SELECT {_COLUMNS}, end_date AS report_day FROM holder_staging.source_rows)
            TO {duckdb_string(partitioned)} (FORMAT PARQUET, PARTITION_BY (report_day))"""
    )
    candidates = []
    for period in periods:
        guard()
        source_date = period.replace("-", "")
        candidate = work / f"{period}.parquet"
        target = safe_path(raw_top10_floatholders_path(root, period))
        parts = partitioned / f"report_day={source_date}" / "*.parquet"
        incoming = f"SELECT {_COLUMNS} FROM {read_parquet(parts)}"
        expected = incoming
        if target.exists():
            expected = f"""
                SELECT old.* FROM {read_parquet(target)} old
                ANTI JOIN (SELECT DISTINCT ts_code, end_date FROM ({incoming})) new
                USING (ts_code, end_date)
                UNION ALL {incoming}
            """
        connection.execute(
            f"CREATE OR REPLACE TEMP TABLE holder_expected AS {expected}"
        )
        connection.execute(
            copy_query_to_parquet("SELECT * FROM holder_expected", candidate)
        )
        count = validate_holder_file(connection, candidate, period)
        observed = f"SELECT * FROM {read_parquet(candidate)}"
        diff = connection.execute(
            f"""SELECT 1 FROM (
                  (SELECT * FROM holder_expected EXCEPT ALL {observed})
                  UNION ALL
                  ({observed} EXCEPT ALL SELECT * FROM holder_expected)
                ) LIMIT 1"""
        ).fetchone()
        if diff:
            raise ValueError(f"Raw 候选与应写记录不一致：{period}")
        candidates.append((period, candidate, target, count))
        log(f"候选 {len(candidates)}/{len(periods)}，{period}，{count} 行")
    return candidates


def publish_candidates(connection, work, candidates, guard, log):
    published = {}
    for _, candidate, target, _ in candidates:
        parent = next(parent for parent in target.parents if parent.exists())
        if candidate.stat().st_dev != parent.stat().st_dev:
            raise ValueError("候选和正式目标不在同一文件系统")
    for period, candidate, target, count in candidates:
        guard()
        proof = {
            "period": period,
            "candidate": str(candidate),
            "target": str(target),
            "sha256": file_digest(candidate),
            "row_count": count,
        }
        receipt = work / "publication" / f"{period}.json"
        atomic_json(receipt, proof)
        target.parent.mkdir(parents=True, exist_ok=True)
        with candidate.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(candidate, target)
        sync_directory(target.parent)
        if (
            validate_holder_file(connection, target, period) != count
            or file_digest(target) != proof["sha256"]
        ):
            raise ValueError(f"Raw 发布读回不一致：{period}")
        proof["published"] = True
        atomic_json(receipt, proof)
        published[period] = proof
        log(f"已发布 {len(published)}/{len(candidates)}，{period}，{count} 行")
    return published


def audit_previous_publication(work, root):
    outcomes = {}
    for receipt in sorted((work / "publication").glob("*.json")):
        proof = read_json(receipt)
        if not proof.get("published"):
            period = proof["period"]
            target = raw_top10_floatholders_path(root, period)
            outcomes[period] = (
                target.is_file() and file_digest(target) == proof["sha256"]
            )
    return outcomes


def result_counts(connection):
    rows = connection.execute(
        """SELECT end_date, count(DISTINCT ts_code), count(*), max(ann_date)
           FROM holder_staging.source_rows GROUP BY end_date ORDER BY end_date"""
    ).fetchall()
    return {
        date.fromisoformat(day).isoformat(): {
            "downloaded_stocks": codes,
            "new_rows": count,
            "latest_ann_date": latest_ann,
        }
        for day, codes, count, latest_ann in rows
    }
