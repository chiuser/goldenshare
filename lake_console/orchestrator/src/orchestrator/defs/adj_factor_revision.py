"""Stock adjustment factor revision dates, same-day requests and key-level decisions."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.paths import (
    silver_stock_suspend_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.tushare_api_io import TUSHARE_API_PAGE_LIMIT, iter_tushare_pages

FIELDS = ("ts_code", "trade_date", "adj_factor")
PAGE_SIZE = TUSHARE_API_PAGE_LIMIT
INTERVALS = (1, 14)


class RevisionCalendarError(ValueError):
    """The planned date is known, but the target dates cannot be selected."""


def source_pages(client, day: str):
    return iter_tushare_pages(
        tushare=client, api_name="adj_factor", api_params={"trade_date": day.replace("-", "")},
        field_names=FIELDS, limit=PAGE_SIZE,
    )


def revision_targets(connection, root: Path, planned: date) -> dict[str, int]:
    """Read through the 14th preceding open day, including intervening closed dates."""
    calendar = read_parquet(silver_trade_calendar_path(root), hive_partitioning=False)
    rows = connection.execute(f"""
        WITH sse AS (SELECT trade_date, is_open FROM {calendar}
                     WHERE exchange='SSE' AND trade_date <= ?),
        prior AS (SELECT trade_date FROM sse WHERE trade_date < ? AND is_open
                  ORDER BY trade_date DESC LIMIT ?)
        SELECT trade_date, is_open FROM sse
        WHERE trade_date = ? OR trade_date >= (SELECT min(trade_date) FROM prior)
        ORDER BY trade_date DESC
    """, [planned, planned, max(INTERVALS), planned]).fetchall()
    return revision_targets_from_days(planned, rows)


def revision_targets_from_days(planned: date, rows: list[tuple[date, bool]]) -> dict[str, int]:
    """Use descending SSE calendar days beginning at the plan date."""
    if not rows or rows[0][0] != planned or rows[0][1] is None:
        raise RevisionCalendarError(f"Unknown SSE calendar date: {planned}")
    if not rows[0][1]:
        return {}
    targets = {}
    count = 0
    for i, (day, is_open) in enumerate(rows[1:], 1):
        if day != planned - timedelta(days=i) or is_open is None:
            raise RevisionCalendarError(f"Incomplete SSE calendar through {planned}")
        if is_open:
            count += 1
            if count in INTERVALS:
                targets[day.isoformat()] = count
            if count == max(INTERVALS):
                return targets
    raise RevisionCalendarError(f"Insufficient SSE trading days before {planned}")


def observation(source: dict) -> dict:
    rows = source["rows"]
    # Page order is not a revision. Compare the validated same-day keys and DOUBLE values.
    factors = {row["ts_code"]: float(row["adj_factor"]) for row in rows}
    digest = hashlib.sha256(json.dumps(factors, sort_keys=True, separators=(",", ":")).encode())
    return {"pages": source["pages"], "rows": len(rows), "values_sha256": digest.hexdigest()}


def classify_revision(connection, lake: Path, day: str) -> dict:
    """Restrict BOTH actions before either candidate is built, including manual restore cases."""
    # The history writer omits the existence flags. Keep the cause before both
    # layer actions are collapsed into 'review', also for the fresh comparison.
    connection.execute("ALTER TABLE differences ADD COLUMN revision_reason VARCHAR")
    connection.execute("""
        UPDATE differences SET revision_reason = CASE
            WHEN NOT raw_exists AND NOT silver_exists THEN 'missing_both'
            WHEN NOT raw_exists THEN 'missing_raw'
            WHEN NOT silver_exists THEN 'missing_silver'
            WHEN list_date IS NULL THEN 'unknown_identity'
            WHEN list_date > trade_date OR silver_action='lifecycle_conflict' THEN 'lifecycle_conflict'
            WHEN raw_action='retain' THEN 'source_missing'
            WHEN raw_action='update' OR silver_action='update' THEN 'value'
        END
    """)
    connection.execute("""
        UPDATE differences SET raw_action='review', silver_action='review'
        WHERE revision_reason NOT IN ('source_missing', 'value')
    """)
    counts = connection.execute("""
        SELECT count(*) FILTER (WHERE raw_action='update' OR silver_action='update'),
               count(*) FILTER (WHERE raw_action='review'),
               count(*) FILTER (WHERE raw_action='retain')
        FROM differences
    """).fetchone()
    if counts[2]:
        # Record observable facts only. A missing suspension file does not establish trading.
        path = silver_stock_suspend_daily_path(lake, day)
        connection.execute("ALTER TABLE differences ADD COLUMN full_day_suspension_record BOOLEAN")
        if path.is_file():
            connection.execute(f"""
                UPDATE differences AS d SET full_day_suspension_record = EXISTS (
                  SELECT 1 FROM {read_parquet(path, hive_partitioning=False)} s
                  WHERE s.ts_code=d.ts_code AND s.trade_date=d.trade_date
                    AND s.suspend_type='S' AND s.suspend_timing IS NULL
                ) WHERE raw_action='retain'
            """)
    return dict(zip(("update", "review", "retain"), counts, strict=True))
