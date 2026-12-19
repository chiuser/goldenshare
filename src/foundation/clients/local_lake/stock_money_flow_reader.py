"""One stock on one published Silver moneyflow trading day."""

from datetime import date
from decimal import Decimal
from pathlib import Path

SIZES = ("elg", "lg", "md", "sm")
AMOUNT_COLUMNS = tuple(
    f"{side}_{size}_amount" for size in SIZES for side in ("buy", "sell")
) + ("net_mf_amount",)


class StockMoneyFlowLakeReader:
    def __init__(self, root: Path | None) -> None:
        self.root = root

    def read(self, ts_code: str, trade_date: date) -> dict[str, Decimal | None] | None:
        import duckdb

        if self.root is None or not self.root.is_dir():
            raise RuntimeError("正式 DG Lake 根目录不可用")
        path = self.root / "silver/moneyflow/moneyflow" / f"trade_date={trade_date.isoformat()}" / "part-000.parquet"
        if not path.resolve().is_relative_to(self.root):
            raise RuntimeError("资金文件不在正式 DG Lake 内")
        try:
            path.stat()
        except FileNotFoundError:
            return None

        with duckdb.connect(":memory:", config={"threads": "1", "max_temp_directory_size": "0B"}) as conn:
            row = conn.execute(
                f"SELECT {', '.join(AMOUNT_COLUMNS)} FROM read_parquet(?, hive_partitioning=false) "
                "WHERE ts_code = ? AND trade_date = ? LIMIT 1",
                [str(path), ts_code, trade_date],
            ).fetchone()
        return dict(zip(AMOUNT_COLUMNS, row, strict=True)) if row is not None else None
