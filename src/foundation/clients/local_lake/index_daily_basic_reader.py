"""Read the published DG Raw daily metrics for one index and trading date."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb

_DIRECTORY = Path("raw/tushare/index_daily_basic")
_SCHEMA = (
    ("trade_date", "VARCHAR"),
    ("pe", "DECIMAL(18,4)"),
    ("pe_ttm", "DECIMAL(18,4)"),
    ("pb", "DECIMAL(18,4)"),
    ("turnover_rate", "DECIMAL(12,4)"),
    ("float_mv", "DECIMAL(20,4)"),
    ("total_mv", "DECIMAL(20,4)"),
)
_COLUMNS = tuple(name for name, _ in _SCHEMA)


class IndexDailyBasicLakeSourceError(RuntimeError):
    """DG daily metrics could not be read under their published contract."""


class IndexDailyBasicLakeReader:
    def __init__(self, root: Path | None) -> None:
        self._root = root

    def read_daily_basic(
        self, ts_code: str, *, trade_date: date,
    ) -> dict[str, date | Decimal | None] | None:
        if self._root is None:
            raise IndexDailyBasicLakeSourceError("本机 DG 指数每日指标来源未配置。")
        day = trade_date.isoformat()
        path = self._root / _DIRECTORY / f"trade_date={day}" / "part-000.parquet"
        try:
            path.stat()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise IndexDailyBasicLakeSourceError(f"无法访问 DG 指数每日指标文件：{day}") from exc

        try:
            with duckdb.connect(database=":memory:") as connection:
                cursor = connection.execute(
                    f"""SELECT {', '.join(_COLUMNS)}
                        FROM read_parquet(?, hive_partitioning=false)
                        WHERE ts_code = ? LIMIT 2""",
                    [str(path), ts_code],
                )
                schema = tuple((column[0], str(column[1])) for column in cursor.description)
                if schema != _SCHEMA:
                    raise IndexDailyBasicLakeSourceError(f"DG 指数每日指标字段类型不符：{day}")
                rows = cursor.fetchall()
        except duckdb.Error as exc:
            raise IndexDailyBasicLakeSourceError(f"无法读取 DG 指数每日指标文件：{day}") from exc

        if not rows:
            return None
        if len(rows) != 1 or rows[0][0] != day.replace("-", ""):
            raise IndexDailyBasicLakeSourceError(f"{ts_code} 指数每日指标日期不符或存在重复记录：{day}")
        return dict(zip(_COLUMNS, (trade_date, *rows[0][1:]), strict=True))
