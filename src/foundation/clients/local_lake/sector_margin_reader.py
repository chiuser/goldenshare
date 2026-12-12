"""Read the three same-day inputs to the sector margin rankings."""

from datetime import date

from src.foundation.clients.local_lake.market_margin_reader import (
    MarketMarginLakeReader,
    MarketMarginReadError,
    remaining_market_margin_seconds,
)

_DATASETS = ("raw/tushare/margin_detail", "silver/board/dc_index", "silver/board/dc_member")


class SectorMarginLakeReader(MarketMarginLakeReader):
    def candidate_files(self, day: date, *, deadline: float) -> tuple[str, ...]:
        root = self._required_root()
        paths = []
        for dataset in _DATASETS:
            remaining_market_margin_seconds(deadline)
            path = root / dataset / f"trade_date={day}" / "part-000.parquet"
            if self._check_path(root, path, optional=True):
                paths.append(str(path))
        return tuple(paths)

    def earlier_partition_days(self, target: date, *, deadline: float) -> set[date]:
        root = self._required_root()
        partitions = []
        for dataset in _DATASETS:
            remaining_market_margin_seconds(deadline)
            directory = root / dataset
            days = set()
            if self._check_path(root, directory, directory=True, optional=True):
                try:
                    for entry in directory.iterdir():
                        remaining_market_margin_seconds(deadline)
                        if not entry.name.startswith("trade_date="):
                            continue
                        suffix = entry.name.removeprefix("trade_date=")
                        try:
                            day = date.fromisoformat(suffix)
                        except ValueError:
                            continue
                        if day < target and day.isoformat() == suffix:
                            days.add(day)
                except OSError as exc:
                    raise MarketMarginReadError(f"无法枚举板块两融分区：{dataset}") from exc
            partitions.append(days)
        return set.intersection(*partitions)
