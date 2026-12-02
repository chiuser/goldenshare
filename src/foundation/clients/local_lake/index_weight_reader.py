"""Read the latest published DG index weight batch on or before a trading day."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb

_DIRECTORY = Path("raw/tushare/index_weight")
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_SCHEMA = (
    ("index_code", "VARCHAR"),
    ("trade_date", "VARCHAR"),
    ("con_code", "VARCHAR"),
    ("weight", "DECIMAL(20,8)"),
)


class IndexWeightLakeSourceError(RuntimeError):
    """A published DG index weight file could not be read under its contract."""


class IndexWeightLakeReader:
    def __init__(self, root: Path | None) -> None:
        self._root = root

    def read_latest_batch(
        self, ts_code: str, *, trade_date: date,
    ) -> tuple[date, dict[str, Decimal | None]] | None:
        if self._root is None:
            raise IndexWeightLakeSourceError("本机 DG 指数成分权重来源未配置。")
        directory = self._root / _DIRECTORY
        target_month = trade_date.isoformat()[:7]
        try:
            target = directory / f"month={target_month}" / f"index_code={ts_code}" / "part-000.parquet"
            batch = self._read_if_published(target, ts_code=ts_code, month=target_month, trade_date=trade_date)
            if batch is not None:
                return batch

            try:
                months = sorted(
                    (entry.name[6:] for entry in directory.iterdir()
                     if entry.name.startswith("month=") and _MONTH.fullmatch(entry.name[6:])
                     and entry.name[6:] < target_month),
                    reverse=True,
                )
            except FileNotFoundError:
                return None
            for month in months:
                path = directory / f"month={month}" / f"index_code={ts_code}" / "part-000.parquet"
                batch = self._read_if_published(path, ts_code=ts_code, month=month, trade_date=trade_date)
                if batch is not None:
                    return batch
        except OSError as exc:
            raise IndexWeightLakeSourceError(f"无法访问 DG 指数成分权重文件：{ts_code} {trade_date}") from exc
        return None

    @staticmethod
    def _read_if_published(
        path: Path, *, ts_code: str, month: str, trade_date: date,
    ) -> tuple[date, dict[str, Decimal | None]] | None:
        try:
            path.stat()
        except FileNotFoundError:
            return None

        try:
            with duckdb.connect(database=":memory:") as connection:
                cursor = connection.execute(
                    """SELECT index_code, trade_date, con_code, weight
                       FROM read_parquet(?, hive_partitioning=false)""",
                    [str(path)],
                )
                if tuple((column[0], str(column[1])) for column in cursor.description) != _SCHEMA:
                    raise IndexWeightLakeSourceError(f"DG 指数成分权重字段类型不符：{ts_code} {month}")
                rows = cursor.fetchall()
        except duckdb.Error as exc:
            raise IndexWeightLakeSourceError(f"无法读取 DG 指数成分权重文件：{ts_code} {month}") from exc

        if not rows:
            raise IndexWeightLakeSourceError(f"已发布的 DG 指数成分权重文件为空：{ts_code} {month}")
        batches: dict[date, dict[str, Decimal | None]] = {}
        for index_code, raw_day, con_code, weight in rows:
            try:
                if not raw_day or not re.fullmatch(r"[0-9]{8}", raw_day):
                    raise ValueError("trade_date must be YYYYMMDD")
                day = date.fromisoformat(raw_day)
            except ValueError as exc:
                raise IndexWeightLakeSourceError(f"DG 指数成分权重日期无效：{ts_code} {month}") from exc
            if index_code != ts_code or not con_code or day.isoformat()[:7] != month:
                raise IndexWeightLakeSourceError(f"DG 指数成分权重不符分区：{ts_code} {month}")
            constituents = batches.setdefault(day, {})
            if con_code in constituents:
                raise IndexWeightLakeSourceError(f"DG 指数成分权重存在重复记录：{ts_code} {day} {con_code}")
            constituents[con_code] = weight

        selected = max((day for day in batches if day <= trade_date), default=None)
        return (selected, batches[selected]) if selected is not None else None
