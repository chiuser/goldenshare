"""Screen the monitored ETFs for share-unit changes using published DG data."""

import json
import math
import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

import dagster as dg
import duckdb

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.etf_share_size_contract import (
    EtfShareSizeError,
    etf_share_size_iso_day,
)
from orchestrator.defs.io.etf_share_size_delivery import etf_share_size_delivery_states
from orchestrator.defs.paths import (
    raw_etf_share_size_path,
    silver_etf_adj_factor_path,
    silver_trade_calendar_path,
)

_MIN_FOLD = Decimal("1.05")
_MIN_SCALE = Decimal("0.95")
_MAX_SCALE = Decimal("1.05")
_WATCHLIST = (
    Path(__file__).resolve().parents[6] / "config/wealth/major-etf-monitor-codes.json"
)


def load_major_etf_codes() -> tuple[str, ...]:
    codes = json.loads(_WATCHLIST.read_text(encoding="utf-8"))
    if (
        not isinstance(codes, list)
        or len(codes) != 14
        or any(
            not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code)
            for code in codes
        )
        or len(set(codes)) != 14
    ):
        raise ValueError("主要 ETF 名单必须包含 14 个不重复的场内代码")
    return tuple(codes)


def compare_etf_share_units(
    previous_share: Decimal,
    previous_nav: Decimal,
    share: Decimal,
    nav: Decimal,
) -> dict[str, str] | None:
    """Return evidence only when both valid source values meet the approved rule."""
    with localcontext() as precision:
        # DECIMAL(24,6) × DECIMAL(18,8) × DECIMAL(3,2).
        precision.prec = 45
        if (share - previous_share) * (nav - previous_nav) >= 0:
            return None
        if min(share, previous_share) * _MIN_FOLD > max(share, previous_share):
            return None
        if min(nav, previous_nav) * _MIN_FOLD > max(nav, previous_nav):
            return None
        previous_scale = previous_share * previous_nav
        scale = share * nav
        if not previous_scale * _MIN_SCALE <= scale <= previous_scale * _MAX_SCALE:
            return None
        return {
            "share_ratio": str(share / previous_share),
            "nav_ratio": str(nav / previous_nav),
            "scale_ratio": str(scale / previous_scale),
        }


def _dagster_lake_file(path: Path, lake_root: Path) -> Path:
    if not path.resolve().is_relative_to(lake_root.resolve()):
        raise EtfShareSizeError(f"ETF 筛查文件不在 DG 数据目录内：{path}")
    return path


def _get_open_neighbors(
    connection: duckdb.DuckDBPyConnection,
    calendar: Path,
    trade_date: str,
) -> tuple[date, date | None]:
    open_count, previous, recorded_previous, next_day = connection.execute(
        """
        WITH target AS (SELECT CAST(? AS DATE) AS day)
        SELECT count(*) FILTER (WHERE trade_date = day),
               max(trade_date) FILTER (WHERE trade_date < day),
               max(pretrade_date) FILTER (WHERE trade_date = day),
               min(trade_date) FILTER (WHERE trade_date > day)
        FROM read_parquet(?, hive_partitioning=false), target
        WHERE exchange = 'SSE' AND is_open
        """,
        [trade_date, str(calendar)],
    ).fetchone()
    if open_count != 1 or previous is None or previous != recorded_previous:
        raise EtfShareSizeError(f"SSE 日历不能确定 {trade_date} 和其前一开市日")
    return previous, next_day


def _read_partition_rows(
    connection: duckdb.DuckDBPyConnection,
    paths: dict[str, Path],
    codes: Sequence[str],
    fields: tuple[str, ...],
) -> dict[tuple[str, str], tuple]:
    partition_by_file = {str(path): day for day, path in paths.items()}
    columns = ", ".join(f"first({field})" for field in fields)
    rows = connection.execute(
        f"""
        SELECT filename, ts_code, count(*), first(trade_date), {columns}
        FROM read_parquet(?, filename=true, hive_partitioning=false)
        WHERE ts_code IN (SELECT unnest(?::VARCHAR[]))
        GROUP BY filename, ts_code
        """,
        [list(partition_by_file), list(codes)],
    ).fetchall()
    return {
        (partition_by_file[file], code): tuple(values) for file, code, *values in rows
    }


def _row_issue(row: tuple | None, expected_date: str | date) -> str | None:
    if row is None:
        return "missing_row"
    if row[0] != 1:
        return "duplicate_key"
    if row[1] != expected_date:
        return "date_mismatch"
    return None


def _share_issue(row: tuple | None, day: str) -> str | None:
    issue = _row_issue(row, day.replace("-", ""))
    if issue:
        return issue
    _, _, share, nav = row
    if not isinstance(share, Decimal) or not share.is_finite() or share <= 0:
        return "invalid_total_share"
    if not isinstance(nav, Decimal) or not nav.is_finite() or nav <= 0:
        return "invalid_nav"
    return None


def _read_factor_evidence(
    connection: duckdb.DuckDBPyConnection,
    lake_root: Path,
    days: Sequence[str],
    codes: Sequence[str],
) -> tuple[dict[str, list[dict]], str | None]:
    paths = {}
    file_issues = {}
    for day in days:
        path = silver_etf_adj_factor_path(lake_root, day)
        try:
            if _dagster_lake_file(path, lake_root).is_file():
                paths[day] = path
            else:
                file_issues[day] = "missing_file"
        except (OSError, EtfShareSizeError):
            file_issues[day] = "unreadable_file"

    rows = {}
    error = None
    if paths:
        try:
            rows = _read_partition_rows(connection, paths, codes, ("adj_factor",))
        except duckdb.Error as exc:
            error = str(exc).partition("\n")[0]
            file_issues.update(dict.fromkeys(paths, "unreadable_file"))

    evidence = {code: [] for code in codes}
    for day in days:
        for code in codes:
            row = rows.get((day, code))
            issue = file_issues.get(day) or _row_issue(row, date.fromisoformat(day))
            if issue:
                evidence[code].append({"trade_date": day, "reason": issue})
            else:
                value = row[2]
                if (
                    not isinstance(value, (float, int))
                    or not math.isfinite(value)
                    or value <= 0
                ):
                    evidence[code].append(
                        {"trade_date": day, "reason": "invalid_adj_factor"}
                    )
                else:
                    evidence[code].append({"trade_date": day, "adj_factor": value})
    return evidence, error


def screen_etf_share_units(
    connection: duckdb.DuckDBPyConnection,
    instance: dg.DagsterInstance,
    lake_root: Path,
    trade_date: str,
    codes: tuple[str, ...],
) -> dict:
    etf_share_size_iso_day(trade_date)
    calendar = _dagster_lake_file(silver_trade_calendar_path(lake_root), lake_root)
    previous, next_day = _get_open_neighbors(connection, calendar, trade_date)
    previous_date = previous.isoformat()
    next_date = next_day.isoformat() if next_day else None
    study_days = (previous_date, trade_date)
    paths = {
        day: _dagster_lake_file(raw_etf_share_size_path(lake_root, day), lake_root)
        for day in study_days
    }
    versions = {day: stat_version(path) for day, path in paths.items()}
    delivery = etf_share_size_delivery_states(instance, lake_root, study_days)
    if delivery[trade_date] != "ready":
        raise EtfShareSizeError(
            f"{trade_date} ETF 份额规模 Raw 尚未就绪：{delivery[trade_date]}"
        )

    report = {
        "schema_version": 1,
        "rule_version": 1,
        "trade_date": trade_date,
        "previous_trade_date": previous_date,
        "next_trade_date": next_date,
        "share_file_versions": {},
        "compared_count": 0,
        "suspected_count": 0,
        "not_comparable_count": 0,
        "details": [],
    }
    details = report["details"]
    if delivery[previous_date] != "ready":
        report["not_comparable_count"] = len(codes)
        for code in codes:
            details.append(
                {
                    "ts_code": code,
                    "status": "not_comparable",
                    "issues": [
                        {
                            "trade_date": previous_date,
                            "reason": "partition_not_ready",
                            "delivery_state": delivery[previous_date],
                        }
                    ],
                }
            )
        return report

    rows = _read_partition_rows(connection, paths, codes, ("total_share", "nav"))
    if any(versions[day] != stat_version(path) for day, path in paths.items()):
        raise EtfShareSizeError(
            f"{trade_date} 筛查期间份额文件版本变化，请按同一交易日重跑"
        )
    report["share_file_versions"] = versions
    suspects = []
    for code in codes:
        issues = []
        for day in study_days:
            issue = _share_issue(rows.get((day, code)), day)
            if issue:
                issues.append({"trade_date": day, "reason": issue})
        if issues:
            report["not_comparable_count"] += 1
            details.append(
                {"ts_code": code, "status": "not_comparable", "issues": issues}
            )
            continue

        report["compared_count"] += 1
        previous_share, previous_nav = rows[(previous_date, code)][2:]
        share, nav = rows[(trade_date, code)][2:]
        ratios = compare_etf_share_units(previous_share, previous_nav, share, nav)
        if ratios is None:
            continue
        suspect = {
            "ts_code": code,
            "status": "suspected",
            **ratios,
            "previous_total_share": str(previous_share),
            "previous_nav": str(previous_nav),
            "total_share": str(share),
            "nav": str(nav),
        }
        suspects.append(suspect)
        details.append(suspect)

    report["suspected_count"] = len(suspects)
    if suspects:
        factor_days = (*study_days, next_date) if next_date else study_days
        evidence, error = _read_factor_evidence(
            connection,
            lake_root,
            factor_days,
            [item["ts_code"] for item in suspects],
        )
        for item in suspects:
            item["factors"] = evidence[item["ts_code"]]
        if error:
            report["factor_read_error"] = error
    return report
