"""Read the published DG files needed by the weekly review."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from stat import S_ISREG
from threading import Timer
from time import monotonic

import duckdb

from src.foundation.clients.local_lake.reference_data_reader import TRADE_CALENDAR_LOCATION, LakeTradeCalendarReader

_DUCKDB_CONFIG = {"threads": "1", "max_temp_directory_size": "0B"}
_DAILY = "silver/index_daily"
_WEEKLY = "silver/index_weekly/full/part-000.parquet"
_BASIC = "silver/index_basic/full/part-000.parquet"
_DAILY_COLUMNS = (
    ("ts_code", "VARCHAR"), ("trade_date", "DATE"),
    ("open", "DOUBLE"), ("high", "DOUBLE"), ("low", "DOUBLE"), ("close", "DOUBLE"), ("pre_close", "DOUBLE"),
)
_WEEKLY_COLUMNS = (
    ("ts_code", "VARCHAR"), ("period_start_date", "DATE"), ("trade_date", "DATE"),
    ("close", "DECIMAL(18,4)"), ("change_amount", "DECIMAL(18,4)"), ("pct_chg", "DECIMAL(12,4)"),
)


class IndexWeeklyReviewReadError(RuntimeError):
    """An expected DG source cannot be used."""


@dataclass(frozen=True, slots=True)
class IndexDailyBar:
    ts_code: str
    trade_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    pre_close: float | None


@dataclass(frozen=True, slots=True)
class IndexWeeklyBar:
    trade_date: date | None
    close: Decimal | None
    change_amount: Decimal | None
    pct_chg: Decimal | None


def remaining_weekly_review_seconds(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("主要指数周走势读取超时")
    return remaining


@contextmanager
def _connection(deadline: float, *, source: str) -> Iterator[duckdb.DuckDBPyConnection]:
    remaining_weekly_review_seconds(deadline)
    try:
        with duckdb.connect(database=":memory:", config=_DUCKDB_CONFIG) as connection:
            timer = Timer(remaining_weekly_review_seconds(deadline), connection.interrupt)
            timer.daemon = True
            timer.start()
            try:
                yield connection
                remaining_weekly_review_seconds(deadline)
            finally:
                timer.cancel()
                timer.join()
    except duckdb.InterruptException as exc:
        raise TimeoutError(f"{source}读取超时") from exc
    except duckdb.Error as exc:
        raise IndexWeeklyReviewReadError(f"无法读取{source}") from exc


def _read_rows(connection, sql, params, columns, *, source: str) -> list[tuple]:
    cursor = connection.execute(sql, params)
    actual = tuple((name, str(kind)) for name, kind, *_ in cursor.description)
    if actual != columns:
        raise IndexWeeklyReviewReadError(f"{source}字段类型与正式合同不一致")
    return cursor.fetchall()


class IndexWeeklyReviewReader:
    def __init__(self, root: Path | None) -> None:
        self.root = root
        self._calendar = LakeTradeCalendarReader(root, connection_config=_DUCKDB_CONFIG)

    @property
    def calendar(self) -> LakeTradeCalendarReader:
        self._location(f"{TRADE_CALENDAR_LOCATION}/full/part-000.parquet")
        return self._calendar

    def _location(self, relative: str) -> Path:
        if self.root is None:
            raise IndexWeeklyReviewReadError("未配置正式 DG 根目录")
        try:
            path = (self.root / relative).resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise IndexWeeklyReviewReadError(f"无法解析 DG 路径：{relative}") from exc
        if not path.is_relative_to(self.root):
            raise IndexWeeklyReviewReadError(f"DG 路径不在正式根目录：{relative}")
        return path

    def _daily_paths(self, dates: Sequence[date], *, deadline: float) -> dict[str, date]:
        directory = self._location(_DAILY)
        paths = {}
        try:
            if not directory.is_dir():
                raise IndexWeeklyReviewReadError("正式 DG 指数日线目录不可读")
            for day in dates:
                remaining_weekly_review_seconds(deadline)
                path = self._location(f"{_DAILY}/trade_date={day.isoformat()}/part-000.parquet")
                try:
                    mode = path.stat().st_mode
                except FileNotFoundError:
                    continue
                filename = str(path)
                if not S_ISREG(mode) or filename in paths:
                    raise IndexWeeklyReviewReadError(f"DG 指数日线分区文件无效：{day}")
                paths[filename] = day
        except OSError as exc:
            raise IndexWeeklyReviewReadError("无法定位正式 DG 指数日线文件") from exc
        return paths

    def daily(self, *, dates: Sequence[date], codes: Sequence[str], deadline: float) -> list[IndexDailyBar]:
        if not dates:
            return []
        paths = self._daily_paths(dates, deadline=deadline)
        if not paths:
            return []
        columns = [name for name, _ in _DAILY_COLUMNS]
        with _connection(deadline, source="DG 指数日线") as connection:
            # DuckDB uses the first file's types for a multi-file projection.
            # Check each file so an implicit cast cannot conceal schema drift.
            metadata = connection.execute(
                "SELECT file_name, name, duckdb_type FROM parquet_schema(?) WHERE name IN (SELECT unnest(?))",
                [list(paths), columns],
            ).fetchall()
            expected = {(path, name, kind) for path in paths for name, kind in _DAILY_COLUMNS}
            if len(metadata) != len(expected) or set(metadata) != expected:
                raise IndexWeeklyReviewReadError("DG 指数日线字段类型与正式合同不一致")
            rows = _read_rows(
                connection,
                """SELECT filename, ts_code, trade_date, open, high, low, close, pre_close
                FROM read_parquet(?, hive_partitioning=false, filename=true)
                WHERE ts_code IN (SELECT unnest(?)) LIMIT ?""",
                [list(paths), list(codes), len(paths) * len(codes) + 1],
                (("filename", "VARCHAR"), *_DAILY_COLUMNS), source="DG 指数日线",
            )
        keys = {(code, day) for _, code, day, *_ in rows}
        if len(keys) != len(rows) or any(day is None or paths.get(filename) != day for filename, _, day, *_ in rows):
            raise IndexWeeklyReviewReadError("DG 指数日线交易日与分区不一致或存在重复行情")
        return [IndexDailyBar(*row[1:]) for row in rows]

    def weekly(self, *, start: date, end: date, codes: Sequence[str], deadline: float) -> dict[str, IndexWeeklyBar]:
        with _connection(deadline, source="DG 指数周线") as connection:
            rows = _read_rows(
                connection,
                """SELECT ts_code, period_start_date, trade_date, close, change_amount, pct_chg
                FROM read_parquet(?, hive_partitioning=false)
                WHERE period_start_date BETWEEN ? AND ? AND ts_code IN (SELECT unnest(?)) LIMIT ?""",
                [str(self._location(_WEEKLY)), start, end, list(codes), len(codes) + 1],
                _WEEKLY_COLUMNS, source="DG 指数周线",
            )
        result = {code: IndexWeeklyBar(*values) for code, _, *values in rows}
        if len(result) != len(rows):
            raise IndexWeeklyReviewReadError("DG 指数周线同一周存在重复行情")
        return result

    def names(self, *, codes: Sequence[str], deadline: float) -> dict[str, str | None]:
        with _connection(deadline, source="DG 指数名称") as connection:
            rows = _read_rows(
                connection,
                """SELECT ts_code, name FROM read_parquet(?, hive_partitioning=false)
                WHERE ts_code IN (SELECT unnest(?)) LIMIT ?""",
                [str(self._location(_BASIC)), list(codes), len(codes) + 1],
                (("ts_code", "VARCHAR"), ("name", "VARCHAR")), source="DG 指数名称",
            )
        result = dict(rows)
        if len(result) != len(rows):
            raise IndexWeeklyReviewReadError("DG 指数名称存在重复代码")
        return result
