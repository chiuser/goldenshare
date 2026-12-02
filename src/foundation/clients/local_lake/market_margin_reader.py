"""Bounded, read-only access to the DG files used by the market margin module."""

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from threading import Timer
from time import monotonic
from typing import Literal

import duckdb

from src.foundation.clients.local_lake.reference_data_reader import LakeTradeCalendarReader

MarginDataset = Literal["margin", "margin_detail", "daily_info", "sz_daily_info"]
_CALENDAR = "silver/calendar/trade_calendar/full/part-000.parquet"
_LIFECYCLE = "silver/basic/stock_lifecycle/full/part-000.parquet"
_IDENTITY = "silver/basic/stock_identity_map/part-000.parquet"
_DUCKDB_CONFIG = {"threads": "1", "max_temp_directory_size": "0B"}


class MarketMarginReadError(RuntimeError):
    pass


def remaining_market_margin_seconds(deadline: float) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError("本地 DG 两融读取超时")
    return seconds


class MarketMarginLakeReader:
    def __init__(self, root: Path | None) -> None:
        self.root = root

    def _required_root(self) -> Path:
        if self.root is None:
            raise MarketMarginReadError("未配置正式 DG Lake 根目录")
        return self.root

    @staticmethod
    def _check_path(root: Path, path: Path, *, directory: bool = False, optional: bool = False) -> bool:
        try:
            mode = path.stat().st_mode
            if not path.resolve().is_relative_to(root):
                raise MarketMarginReadError("两融输入路径超出正式 DG Lake")
        except FileNotFoundError as exc:
            if optional:
                return False
            raise MarketMarginReadError(f"缺少必需的两融输入：{path.name}") from exc
        except OSError as exc:
            raise MarketMarginReadError(f"无法访问两融输入：{path.name}") from exc
        if not (S_ISDIR(mode) if directory else S_ISREG(mode)):
            raise MarketMarginReadError(f"两融输入路径类型无效：{path.name}")
        return True

    def calendar(self, *, deadline: float) -> LakeTradeCalendarReader:
        remaining_market_margin_seconds(deadline)
        root = self._required_root()
        self._check_path(root, root / _CALENDAR)
        return LakeTradeCalendarReader(root, connection_config=_DUCKDB_CONFIG)

    def stock_reference_files(self, *, deadline: float) -> tuple[str, str]:
        remaining_market_margin_seconds(deadline)
        root = self._required_root()
        lifecycle, identity = root / _LIFECYCLE, root / _IDENTITY
        self._check_path(root, lifecycle)
        self._check_path(root, identity)
        return str(lifecycle), str(identity)

    def raw_files(
        self, dataset: MarginDataset, days: Sequence[date], *, deadline: float,
    ) -> list[str]:
        remaining_market_margin_seconds(deadline)
        root = self._required_root()
        directory = root / "raw" / "tushare" / dataset
        self._check_path(root, directory, directory=True)
        files = []
        for day in days:
            remaining_market_margin_seconds(deadline)
            path = directory / f"trade_date={day.isoformat()}" / "part-000.parquet"
            if self._check_path(root, path, optional=True):
                files.append(str(path))
        return files

    def szse_statistics_files(self, days: Sequence[date], *, deadline: float) -> list[str]:
        root = self._required_root()
        directory = root / "raw" / "szse" / "security_category_statistics"
        files = []
        for day in days:
            remaining_market_margin_seconds(deadline)
            path = directory / f"trade_date={day.isoformat()}" / "part-000.parquet"
            if self._check_path(root, path, optional=True):
                files.append(str(path))
        return files

    @staticmethod
    def query(sql: str, params: Sequence[object], *, deadline: float) -> list[tuple]:
        remaining_market_margin_seconds(deadline)
        try:
            with duckdb.connect(database=":memory:", config=_DUCKDB_CONFIG) as connection:
                timer = Timer(remaining_market_margin_seconds(deadline), connection.interrupt)
                timer.daemon = True
                timer.start()
                try:
                    rows = connection.execute(sql, params).fetchall()
                    remaining_market_margin_seconds(deadline)
                    return rows
                finally:
                    timer.cancel()
                    timer.join()
        except duckdb.InterruptException as exc:
            raise TimeoutError("本地 DG 两融读取超时") from exc
        except duckdb.Error as exc:
            raise MarketMarginReadError("本地 DG 两融文件查询失败") from exc
