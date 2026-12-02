"""Isolated reads from the DG Silver index and calendar contracts."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.foundation.clients.local_lake.index_daily_basic_reader import (
    IndexDailyBasicLakeReader,
    IndexDailyBasicLakeSourceError,
)
from src.foundation.clients.local_lake.index_daily_reader import (
    IndexDailyLakeReader,
    IndexDailyLakeSourceError,
)

duckdb = pytest.importorskip("duckdb")


def _write_parquet(root: Path, relative: str, query: str, params: list | None = None) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(database=":memory:") as connection:
        connection.execute(f"CREATE TABLE fixture AS {query}", params or [])
        connection.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(target)])


def test_daily_basic_reads_one_exact_partition_with_raw_units_and_null(tmp_path):
    day = date(2026, 12, 1)
    root = "raw/tushare/index_daily_basic"
    # DG publishes the physical date as YYYYMMDD VARCHAR and the metrics as DECIMAL.
    _write_parquet(tmp_path, f"{root}/trade_date={day}/part-000.parquet", """
        SELECT ts_code, '20261201' AS trade_date,
               pe::DECIMAL(18,4) AS pe, NULL::DECIMAL(18,4) AS pe_ttm,
               1.2345::DECIMAL(18,4) AS pb, 0.0123::DECIMAL(12,4) AS turnover_rate,
               100.5678::DECIMAL(20,4) AS float_mv, 123.4567::DECIMAL(20,4) AS total_mv
        FROM (VALUES ('000001.SH', 12.3456), ('000688.SH', 99.0)) t(ts_code, pe)
    """)
    other_day = tmp_path / root / "trade_date=2026-11-30" / "part-000.parquet"
    other_day.parent.mkdir()
    other_day.write_bytes(b"unrelated partition must never be opened")
    reader = IndexDailyBasicLakeReader(tmp_path)

    assert reader.read_daily_basic("000001.SH", trade_date=day) == {
        "trade_date": day, "pe": Decimal("12.3456"), "pe_ttm": None,
        "pb": Decimal("1.2345"), "turnover_rate": Decimal("0.0123"),
        "float_mv": Decimal("100.5678"), "total_mv": Decimal("123.4567"),
    }
    assert reader.read_daily_basic("899050.BJ", trade_date=day) is None
    assert reader.read_daily_basic("000001.SH", trade_date=date(2026, 12, 2)) is None


@pytest.mark.parametrize("failure", ["wrong_day", "duplicate", "wrong_type", "corrupt"])
def test_daily_basic_rejects_invalid_published_file(tmp_path, failure):
    day = date(2026, 12, 1)
    relative = f"raw/tushare/index_daily_basic/trade_date={day}/part-000.parquet"
    if failure == "corrupt":
        path = tmp_path / relative
        path.parent.mkdir(parents=True)
        path.write_bytes(b"bad parquet")
    else:
        physical_day = "20261130" if failure == "wrong_day" else "20261201"
        pe_type = "DOUBLE" if failure == "wrong_type" else "DECIMAL(18,4)"
        rows = 2 if failure == "duplicate" else 1
        _write_parquet(tmp_path, relative, f"""
            SELECT '000001.SH' AS ts_code, ?::VARCHAR AS trade_date,
                   12.3::{pe_type} AS pe, 11.9::DECIMAL(18,4) AS pe_ttm,
                   1.2::DECIMAL(18,4) AS pb, 0.01::DECIMAL(12,4) AS turnover_rate,
                   100.5::DECIMAL(20,4) AS float_mv, 120.4::DECIMAL(20,4) AS total_mv
            FROM range(?)
        """, [physical_day, rows])

    with pytest.raises(IndexDailyBasicLakeSourceError):
        IndexDailyBasicLakeReader(tmp_path).read_daily_basic("000001.SH", trade_date=day)


def test_factors_use_published_window_and_project_one_index(tmp_path):
    # DG idx_factor_pro Silver uses a DATE key and DOUBLE technical values.
    factors = "silver/index/index_factor_pro"
    start, missing, end = (date(2010, 1, day) for day in (4, 5, 6))
    for day, close in ((start, 100.0), (end, 101.0)):
        _write_parquet(
            tmp_path, f"{factors}/trade_date={day}/part-000.parquet",
            """
            SELECT ts_code, ?::DATE AS trade_date, close::DOUBLE AS close,
                   dif::DOUBLE AS macd_dif_bfq
            FROM (VALUES ('000001.SH', ?, -1.0), ('399001.SZ', 900.0, 10.0)) t(ts_code, close, dif)
            """,
            [day, close],
        )
    (tmp_path / factors / f"trade_date={missing}").mkdir()
    (tmp_path / factors / "trade_date=2009-12-31").mkdir()
    (tmp_path / factors / "trade_date=2009-12-31/part-000.parquet").write_bytes(b"outside requested window")

    reader = IndexDailyLakeReader(tmp_path)
    dates = reader.factor_dates(start=start, end=end)
    assert dates == (start, end)
    assert reader.factor_rows(
        ts_code="000001.SH", dates=dates, columns=("trade_date", "close", "macd_dif_bfq"), limit=3,
    ) == [
        {"trade_date": start, "close": 100.0, "macd_dif_bfq": -1.0},
        {"trade_date": end, "close": 101.0, "macd_dif_bfq": -1.0},
    ]
    assert reader.factor_rows(
        ts_code="399001.SZ", dates=dates, columns=("trade_date", "close"), limit=1, descending=True,
    ) == [{"trade_date": end, "close": 900.0}]


def test_sse_calendar_selects_recent_open_days_with_intervening_closed_days(tmp_path):
    # DG trade calendar Silver contains one DATE per natural day and exchange.
    _write_parquet(
        tmp_path, "silver/calendar/trade_calendar/full/part-000.parquet",
        """
        SELECT * FROM (VALUES
            ('SSE', DATE '2026-11-05', true, DATE '2026-11-04'),
            ('SSE', DATE '2026-11-06', true, DATE '2026-11-05'),
            ('SSE', DATE '2026-11-07', false, DATE '2026-11-06'),
            ('SSE', DATE '2026-11-08', false, DATE '2026-11-06'),
            ('SSE', DATE '2026-11-09', true, DATE '2026-11-06'),
            ('SZSE', DATE '2026-11-09', true, DATE '2026-11-06')
        ) t(exchange, trade_date, is_open, pretrade_date)
        """,
    )
    reader = IndexDailyLakeReader(tmp_path)
    friday, saturday, sunday, monday = (date(2026, 11, day) for day in (6, 7, 8, 9))
    expected = (
        (friday, True, date(2026, 11, 5)), (saturday, False, friday),
        (sunday, False, friday), (monday, True, friday),
    )
    assert reader.calendar_rows(end=monday, recent_open_days=2) == expected
    assert reader.calendar_rows(start=saturday, end=monday) == expected[1:]
    assert reader.calendar_rows(end=sunday, recent_open_days=1) == expected[:3]


def test_missing_reader_configuration_and_unreadable_source_are_errors(tmp_path):
    with pytest.raises(IndexDailyLakeSourceError, match="未配置"):
        IndexDailyLakeReader(None).calendar_rows(end=date(2026, 11, 6))
    with pytest.raises(IndexDailyLakeSourceError, match="无法读取"):
        IndexDailyLakeReader(tmp_path).index_identity("000001.SH")
