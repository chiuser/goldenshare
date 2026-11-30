"""Recreate the deterministic D3 prices and read the independent numerical reference.

The retained reference uses the original rational EMA/K/D and rolling windows
for the fixture's rising/falling cents series.
"""

from datetime import date
import json
from pathlib import Path
from zoneinfo import ZoneInfo


DAILY_DATES = (
    "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09",
    "2026-01-12", "2026-01-13", "2026-01-14", "2026-01-15", "2026-01-16",
    "2026-01-19", "2026-01-20", "2026-01-21", "2026-01-22", "2026-01-23",
    "2026-01-26", "2026-01-27", "2026-01-28", "2026-01-29", "2026-01-30", "2026-02-02",
)


def _write_daily(state, con):
    for index, text in enumerate(DAILY_DATES):
        day = date.fromisoformat(text)
        path = state.root / f"silver/quote/stock_daily/trade_date={text}/part-000.parquet"
        path.parent.mkdir(parents=True)
        state.query(con, "fixture_daily", """COPY (SELECT '600000.SH'::VARCHAR AS ts_code,
            $day::DATE AS trade_date,10.0::DOUBLE AS open,11.0::DOUBLE AS high,
            9.0::DOUBLE AS low,10.0::DOUBLE AS close,10.0::DOUBLE AS pre_close,
            0.0::DOUBLE AS change_amount,0.0::DOUBLE AS pct_chg,
            100.0::DOUBLE AS vol,1000.0::DOUBLE AS amount)
            TO $target (FORMAT PARQUET)""", rows=1,
            bindings={"day": day, "target": str(path)})
        factor = state.root / f"silver/quote/adj_factor/trade_date={text}/part-000.parquet"
        factor.parent.mkdir(parents=True)
        state.query(con, "fixture_factor", """COPY (SELECT '600000.SH'::VARCHAR AS ts_code,
            $day::DATE AS trade_date,$factor::DOUBLE AS adj_factor)
            TO $target (FORMAT PARQUET)""", rows=1,
            bindings={"day": day, "factor": 1.0 if index<10 else 2.0, "target": str(factor)})
    state.fixture_rows += 42


def _write_literals(state, con):
    state.literal_root = state.root / "literal"
    for text, price in (("2026-01-05", 10.0), ("2026-01-06", 12.0), ("2026-01-07", 11.0)):
        path = state.literal_root / f"silver/quote/stock_daily/trade_date={text}/part-000.parquet"
        path.parent.mkdir(parents=True)
        state.query(con, "fixture_literal", """COPY (SELECT '600000.SH'::VARCHAR AS ts_code,
            $day::DATE AS trade_date,$price::DOUBLE AS open,$price::DOUBLE AS high,
            $price::DOUBLE AS low,$price::DOUBLE AS close,100.0::DOUBLE AS vol,
            1000.0::DOUBLE AS amount,$price::DOUBLE AS pre_close,
            0.0::DOUBLE AS change_amount,0.0::DOUBLE AS pct_chg)
            TO $target (FORMAT PARQUET)""", rows=1,
            bindings={"day": date.fromisoformat(text), "price": price, "target": str(path)})
    state.fixture_rows += 3


def build_fixture_and_reference(state):
    import duckdb

    con = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "128MiB",
                                            "max_temp_directory_size": "0B"})
    try:
        state.query(con, "fixture_numbered_prices", """CREATE TEMP TABLE d3_bars AS
          WITH numbered AS (
            SELECT i::BIGINT AS seq,10000+3*(i%11)-5*(i%7) AS cents,
                   DATE '2024-01-02'+CAST(floor((i-1)/240) AS INTEGER) AS day,
                   (i-1)%240 AS minute_index FROM range(1,10002) t(i)
          ) SELECT *,CAST(day AS TIMESTAMP)+CASE WHEN minute_index<120
            THEN INTERVAL 9 HOUR+INTERVAL 31 MINUTE+minute_index*INTERVAL 1 MINUTE
            ELSE INTERVAL 13 HOUR+INTERVAL 1 MINUTE+(minute_index-120)*INTERVAL 1 MINUTE
            END AS bar_time FROM numbered ORDER BY seq""", rows=10001)
        days = state.query(
            con, "fixture_days", "SELECT day, count(*) FROM d3_bars GROUP BY day ORDER BY day", rows=10001,
        )
        for day, count in days:
            path = state.root / f"gold/quote/major_index_mins/freq=1/trade_date={day}/part-000.parquet"
            path.parent.mkdir(parents=True)
            state.query(con, "fixture_minute_parquet", """COPY (SELECT '000001.SH'::VARCHAR AS ts_code,
                1::INTEGER AS freq,day::DATE AS trade_date,bar_time::TIMESTAMP AS trade_time,
                cents/100.0 AS open,(cents+100)/100.0 AS high,(cents-100)/100.0 AS low,
                cents/100.0 AS close,100.0::DOUBLE AS vol,1000.0::DOUBLE AS amount,
                'XSHG'::VARCHAR AS exchange,NULL::DOUBLE AS vwap
                FROM d3_bars WHERE day=$day ORDER BY seq) TO $target (FORMAT PARQUET)""", rows=count,
                bindings={"day": day, "target": str(path)})
        state.fixture_rows += 10001
        times = state.query(con, "fixture_times", "SELECT bar_time FROM d3_bars ORDER BY seq", rows=10001)
        state.times = tuple(row[0].replace(tzinfo=ZoneInfo("Asia/Shanghai")) for row in times)
        # D3 independently computed the rational EMA/KDJ and rolling references
        # from this same deterministic cents series. The snapshot is read-only.
        reference = Path(__file__).resolve().parents[3] / (
            "reports/technical_indicator_kernel_d3_20261025/independent_reference.json"
        )
        state.references = json.loads(reference.read_text())
        assert len(state.references["windows"]) == len(state.times) == 10001
        _write_daily(state, con)
        _write_literals(state, con)
    finally:
        con.close()
