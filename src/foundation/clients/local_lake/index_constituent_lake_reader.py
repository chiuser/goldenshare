"""Read same-day DG ordinary stock bars and suspension records for index members."""

from collections.abc import Sequence
from datetime import date
from math import isfinite
from pathlib import Path

import duckdb


class IndexConstituentLakeSourceError(RuntimeError):
    """A DG constituent fact file could not be read under its contract."""


class IndexConstituentLakeReader:
    def __init__(self, root: Path | None) -> None:
        self._root = root

    def read_daily_changes(self, ts_codes: Sequence[str], *, trade_date: date) -> dict[str, float | None]:
        rows = self._read_day("stock_daily", "pct_chg", "DOUBLE", ts_codes, trade_date=trade_date)
        result: dict[str, float | None] = {}
        for ts_code, _, pct_chg in rows:
            if ts_code in result or (pct_chg is not None and not isfinite(pct_chg)):
                raise IndexConstituentLakeSourceError(f"DG 股票普通日线重复或涨跌幅无效：{ts_code} {trade_date}")
            result[ts_code] = pct_chg
        return result

    def read_suspended(self, ts_codes: Sequence[str], *, trade_date: date) -> set[str]:
        rows = self._read_day("stock_suspend_daily", "suspend_type", "VARCHAR", ts_codes, trade_date=trade_date)
        return {ts_code for ts_code, _, suspend_type in rows if suspend_type == "S"}

    def _read_day(
        self, dataset: str, column: str, column_type: str, ts_codes: Sequence[str], *, trade_date: date,
    ) -> list[tuple]:
        if not ts_codes:
            return []
        if self._root is None:
            raise IndexConstituentLakeSourceError("本机 DG 成分股行情来源未配置。")
        path = self._root / "silver" / "quote" / dataset / f"trade_date={trade_date}" / "part-000.parquet"
        try:
            path.stat()
            with duckdb.connect(database=":memory:") as connection:
                cursor = connection.execute(
                    f"""SELECT ts_code, trade_date, {column}
                        FROM read_parquet(?, hive_partitioning=false)
                        WHERE ts_code IN (SELECT unnest(?))""",
                    [str(path), list(ts_codes)],
                )
                schema = (("ts_code", "VARCHAR"), ("trade_date", "DATE"), (column, column_type))
                if tuple((field[0], str(field[1])) for field in cursor.description) != schema:
                    raise IndexConstituentLakeSourceError(f"DG 成分股文件字段类型不符：{dataset} {trade_date}")
                rows = cursor.fetchall()
        except FileNotFoundError:
            return []
        except (OSError, duckdb.Error) as exc:
            raise IndexConstituentLakeSourceError(f"无法读取 DG 成分股文件：{dataset} {trade_date}") from exc
        if any(day != trade_date for _, day, _ in rows):
            raise IndexConstituentLakeSourceError(f"DG 成分股文件日期不符：{dataset} {trade_date}")
        return rows
