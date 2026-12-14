"""Isolated stock-minute paths using the two approved trading facts (LLD 34.38)."""

from functools import partial
from types import SimpleNamespace

import pytest

from orchestrator.defs import paths
from orchestrator.defs.asset_guards import stk_mins_lake_readiness as readiness
from orchestrator.defs.assets import stk_mins as producer
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.checks import stk_mins_checks as checks
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.stock_daily_universe import apply_trading_exceptions

from . import test_stock_daily_history as fixtures

db, lab, write = fixtures.db, fixtures.lab, fixtures.write
HALT = ("2018-08-28", "000979.SZ")
RESUME = ("2025-06-10", "603003.SH")
PEER = "000001.SZ"


@pytest.fixture
def isolated(lab, tmp_path, monkeypatch):
    connect = partial(
        connect_configured_duckdb,
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    )
    for module in (producer, checks):
        monkeypatch.setattr(module, "connect_configured_duckdb", connect)
    # Only the upstream daily receipt is simulated. MinuteDay reads real temp files.
    monkeypatch.setattr(
        minutes.gold, "pair", lambda *a, **kw: {minutes.gold.BREADTH: {"sources": {}}}
    )
    return lab


def _stops(lab, day, code, *, timing="NULL", resume=False):
    # silver_stock_suspend_daily. Peer S+R must not qualify another stock.
    path = paths.silver_stock_suspend_daily_path(lab.root, day)
    rows = f"('{code}','S',{timing}),('{PEER}','S',NULL),('{PEER}','R',NULL)"
    if resume:
        rows += f",('{code}','R',NULL)"
    write(
        lab.db,
        path,
        f"""SELECT ts_code, DATE '{day}' trade_date, suspend_type,
            timing::VARCHAR suspend_timing
            FROM (VALUES {rows}) r(ts_code,suspend_type,timing)""",
    )
    return path


def _references(lab, day, code, *other_codes, daily_open=None):
    codes = (code, *other_codes)
    values = ",".join(f"('{item}')" for item in (*codes, PEER, "000002.SZ"))
    stocks = f"(VALUES {values}) s(ts_code)"
    write(
        lab.db,
        paths.silver_stock_lifecycle_path(lab.root),
        f"""SELECT ts_code, DATE '2010-01-01' list_date, NULL::DATE delist_date,
            true is_cny_stock FROM {stocks}""",
    )
    write(
        lab.db,
        paths.silver_stock_identity_map_path(lab.root),
        f"""SELECT ts_code source_ts_code, ts_code latest_ts_code,
            DATE '2010-01-01' valid_from, NULL::DATE valid_to FROM {stocks}""",
    )
    daily = paths.silver_stock_daily_path(lab.root, day)
    for path in (daily, lab.directory / day / "projection.parquet"):
        opening = ""
        if path == daily and daily_open is not None:
            # SILVER_STOCK_DAILY_SCHEMA. The monthly projection omits open.
            opening = f",IF(ts_code='{code}',{daily_open},66.0)::DOUBLE AS open"
        write(
            lab.db,
            path,
            f"SELECT ts_code, DATE '{day}' trade_date{opening} FROM {stocks} WHERE ts_code<>'{PEER}'",
        )
    batch = SimpleNamespace(lake=lab.root, directory=lab.directory, monthly=True)
    entry = {
        "impact": {"codes": list(codes)},
        "frozen": [],
        "version": minutes.work.files.required_version(
            paths.silver_stock_daily_path(lab.root, day)
        ),
    }
    return minutes.MinuteDay(lab.db, batch, day, entry)


@pytest.mark.parametrize("day,code", [HALT, RESUME])
def test_offline_reuses_resolved_stops(isolated, day, code):
    stop = _stops(isolated, day, code, resume=(day, code) == RESUME)
    before = stop.read_bytes()
    unit = _references(isolated, day, code)
    unit._references()
    assert unit.conflicts == []
    assert unit.aliases == {code: [code]}
    rows = isolated.db.execute(
        "SELECT suspend_type,suspend_timing FROM ds_stops WHERE ts_code=?", [code]
    ).fetchall()
    assert rows == ([("S", "10:37-")] if (day, code) == HALT else [("R", None)])
    # A second frequency must reuse the same references without re-reading the file.
    stop.rename(stop.with_suffix(".held"))
    unit._references()
    assert stop.with_suffix(".held").read_bytes() == before


@pytest.mark.parametrize("day,code", [HALT, RESUME])
def test_raw_coverage_and_silver_production(isolated, day, code):
    root = isolated.root
    stop = _stops(isolated, day, code, resume=(day, code) == RESUME)
    before = stop.read_bytes()
    _references(isolated, day, code)
    # Synthetic single open, PROD_STK_MINS_SOURCE_COLUMNS. The raw file retains
    # the suspended peer. The single active bar cannot mean a complete day.
    for freq in (1, 5):
        result = producer._build_raw_stk_mins_rows_from_prod_db_source(
            duckdb=None,
            source_sql=f"""SELECT ts_code,{freq} freq,TIMESTAMP '{day} 09:30' trade_time,
                10 AS open,10 AS close,10 high,10 low,100 vol,1000 amount
                FROM (VALUES ('{code}'),('{PEER}')) t(ts_code)""",
            target_path=paths.raw_stk_mins_path(root, freq, day),
            stock_codes=(code, PEER),
            freq=freq,
            partition_key=day,
            load_postgres_extension=False,
            suspend_path=stop,
        )
        assert result["returned_stock_code_count"] == 2
        coverage = result["audit_comparison"]
        assert coverage["expected_code_count"] == coverage["actual_code_count"] == 1
        assert coverage["status"] == "gap" and coverage["actual_count"] == 1
        out = producer._build_silver_stk_mins_partition(
            lake_root=root, duckdb=None, freq=freq, partition_key=day
        )
        assert out.full_day_suspend_deleted_row_count == out.row_count == 1
        assert isolated.db.execute(
            "SELECT ts_code FROM read_parquet(?)", [str(out.silver_file_path)]
        ).fetchall() == [(code,)]
    assert stop.read_bytes() == before

    status = readiness.batch_silver_stk_mins_lake_readiness(
        connection=isolated.db,
        lake_root=root,
        expected_trade_dates=[day],
        registered_trade_days=[day],
        freqs=(1, 5),
    )
    assert status.status_for_trade_date(day).ready


@pytest.mark.parametrize("day,code", [HALT, RESUME])
def test_monthly_candidate_from_cached_pages_and_restart(isolated, day, code):
    _stops(isolated, day, code, resume=(day, code) == RESUME)
    unit = _references(isolated, day, code)
    # RAW_STK_MINS_SCHEMA. One opening lot per stock and zero-volume bars
    # thereafter, including the halted period. 000002.SZ is already present.
    for freq, count in ((1, 241), (5, 49), (15, 17), (30, 9), (60, 5)):
        bars = f"""WITH ticks AS (
            SELECT 0 m UNION ALL SELECT i FROM range({freq},121,{freq}) r(i)
            UNION ALL SELECT i FROM range({210 + freq},331,{freq}) r(i))
            SELECT ts_code,{freq} freq,TIMESTAMP '{day} 09:30' + m*INTERVAL '1 minute' trade_time,
            10::DOUBLE AS open,10::DOUBLE AS close,10::DOUBLE high,10::DOUBLE low,
            IF(m=0,100,0)::BIGINT vol,IF(m=0,1000,0)::DOUBLE amount,
            IF(ends_with(ts_code,'.SH'),'SSE','SZSE') exchange,IF(m=0,10,0)::DOUBLE vwap
            FROM ticks CROSS JOIN (VALUES ('000002.SZ'),('{code}')) s(ts_code)"""
        old = bars + " WHERE ts_code='000002.SZ'"
        write(isolated.db, paths.raw_stk_mins_path(isolated.root, freq, day), old)
        write(
            isolated.db,
            paths.silver_stk_mins_path(isolated.root, freq, day),
            f"""SELECT ts_code,freq,DATE '{day}' trade_date,trade_time,open,high,low,
                close,vol::DOUBLE vol,amount,exchange FROM ({old})""",
        )
        page = isolated.staging / f"{freq}.parquet"
        write(isolated.db, page, bars + f" WHERE ts_code='{code}'")
        pages = [
            {
                "source": code,
                "freq": freq,
                "path": str(page),
                "sha256": minutes.work.io._digest(page),
            }
        ]
        result = unit.build(freq, lambda: None, pages=pages)
        assert result["status"] == "candidate" and result["pending"] == 0
        assert result["raw_added"] == result["added"]
        assert list(result["added"]) == [code] and len(result["added"][code]) == count
        assert result["raw_comparison"]["coverage"]["status"] == "complete"
        assert result["coverage"]["status"] == "complete"
        restarted = minutes.MinuteDay(None, unit.batch, day, unit.entry)
        assert restarted.build(freq, lambda: None, pages=pages)["skipped"]


def test_june_low_corrections_keep_raw_and_turnover(isolated):
    # RAW_STK_MINS_SCHEMA, LLD 34.49. Two actual 09:32 bars, synthetic
    # surrounding quotes and an unrelated stock already in both layers.
    day = "2014-06-03"
    _stops(isolated, day, "000003.SZ")
    unit = _references(isolated, day, "600077.SH", "600806.SH")
    peer = f"""SELECT '000002.SZ' ts_code,1 freq,TIMESTAMP '{day} 09:32' trade_time,
        10::DOUBLE AS open,10::DOUBLE AS close,10::DOUBLE high,10::DOUBLE low,
        100::BIGINT vol,1000::DOUBLE amount,'SZSE' exchange,10::DOUBLE vwap"""
    write(isolated.db, paths.raw_stk_mins_path(isolated.root, 1, day), peer)
    write(
        isolated.db,
        paths.silver_stk_mins_path(isolated.root, 1, day),
        f"""SELECT ts_code,freq,DATE '{day}' trade_date,trade_time,open,high,low,
        close,vol::DOUBLE vol,amount,exchange FROM ({peer})""",
    )
    pages = []
    for code, price, last, shares, amount in (
        ("600077.SH", 3.76, 3.75, 6000, 22505),
        ("600806.SH", 4.24, 4.24, 2000, 8480),
    ):
        page = isolated.staging / f"{code}.parquet"
        write(
            isolated.db,
            page,
            f"""WITH ticks AS (SELECT i m FROM range(121) r(i)
                UNION ALL SELECT i FROM range(211,331) r(i))
            SELECT '{code}' ts_code,1 freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
                {price}::DOUBLE AS open,IF(m=2,{last},{price})::DOUBLE AS close,
                {price}::DOUBLE high,IF(m=2,0,{price})::DOUBLE low,
                IF(m=2,{shares},0)::BIGINT vol,IF(m=2,{amount},0)::DOUBLE amount,
                'SSE' exchange,IF(m=2,{amount}/{shares},0)::DOUBLE vwap FROM ticks""",
        )
        pages.append(
            {
                "source": code,
                "freq": 1,
                "path": str(page),
                "sha256": minutes.work.io._digest(page),
            }
        )
    result = unit.build(1, lambda: None, pages=pages)
    assert result["status"] == "candidate" and result["rows"] == 482
    for layer, path in result["candidates"].items():
        assert isolated.db.execute(
            """SELECT ts_code,open,high,low,close,vol,amount FROM read_parquet(?)
            WHERE trade_time::TIME=TIME '09:32' ORDER BY ts_code""",
            [path],
        ).fetchall() == [
            ("000002.SZ", 10, 10, 10, 10, 100, 1000),
            (
                "600077.SH",
                3.76,
                3.76,
                3.75 if layer == "silver" else 0,
                3.75,
                6000,
                22505,
            ),
            (
                "600806.SH",
                4.24,
                4.24,
                4.24 if layer == "silver" else 0,
                4.24,
                2000,
                8480,
            ),
        ]
    assert isolated.db.execute(
        """SELECT count(*) FROM read_parquet(?) r JOIN read_parquet(?) s USING(ts_code,trade_time)
        WHERE r.low<>s.low""",
        [result["candidates"]["raw"], result["candidates"]["silver"]],
    ).fetchone() == (2,)
    restarted = minutes.MinuteDay(None, unit.batch, day, unit.entry)
    assert restarted.build(1, lambda: None, pages=pages)["skipped"]


def _plan(lab, day, code, stop, freq=1):
    silver = paths.silver_stk_mins_path(lab.root, freq, day)
    write(
        lab.db,
        silver,
        f"""SELECT '{code}' ts_code,DATE '{day}' trade_date,
            TIMESTAMP '{day} 09:30' trade_time""",
    )
    return readiness._SilverPathPlan(
        day, freq, silver, paths.silver_stock_daily_path(lab.root, day), stop
    )


def _check(lab, plan):
    return checks._silver_no_full_day_suspend_structural_rows(
        context=SimpleNamespace(partition_key=plan.trade_date),
        lake_root=SimpleNamespace(root=lambda: lab.root),
        duckdb=None,
        freq=plan.freq,
    )


def test_checks_and_readiness_isolate_codes_and_days(isolated):
    plans, failed = [], {}
    for day, code in (HALT, RESUME, ("2018-08-29", HALT[1]), ("2025-06-11", RESUME[1])):
        stop = _stops(isolated, day, code, resume=code == RESUME[1])
        target = _plan(isolated, day, code, stop)
        peer = _plan(isolated, day, PEER, stop, 5)
        plans.extend((target, peer))
        failed[peer.path] = 1
        allowed = (day, code) in (HALT, RESUME)
        if not allowed:
            failed[target.path] = 1
        assert _check(isolated, target).passed == allowed
        assert not _check(isolated, peer).passed
    assert readiness._silver_full_day_suspend_counts(isolated.db, plans) == failed


def test_ordinary_days_do_not_query_or_rewrite_the_input():
    days = ("2018-08-27", "2018-08-29", "2025-06-09", "2025-06-11")
    assert apply_trading_exceptions(None, "stops", days, from_files=True) == "stops"


def test_existing_timing_and_resumed_only_do_not_change(db):
    # The final suspension Silver may already have been updated upstream.
    db.execute("""CREATE TEMP TABLE stops AS SELECT * FROM (VALUES
        ('000979.SZ', DATE '2018-08-28', 'S', '10:37-'),
        ('603003.SH', DATE '2025-06-10', 'R', NULL)
    ) t(ts_code, trade_date, suspend_type, suspend_timing)""")
    diagnostics = {"original_suspensions": []}
    source = apply_trading_exceptions(
        db, "stops", [RESUME[0], HALT[0], HALT[0]], diagnostics=diagnostics
    )
    assert diagnostics["original_suspensions"] == [
        ["000979.SZ", "S", "10:37-"],
        ["603003.SH", "R", None],
    ]
    assert db.execute(
        f"SELECT ts_code,suspend_type,suspend_timing FROM {source} ORDER BY ts_code"
    ).fetchall() == [("000979.SZ", "S", "10:37-"), ("603003.SH", "R", None)]


@pytest.mark.parametrize(
    "day,code,timing,error",
    [(*HALT, "'10:38-'", "停牌时段"), (*RESUME, "NULL", "复牌依据")],
)
def test_disputed_inputs_block_even_with_other_resumptions(
    isolated, day, code, timing, error
):
    stop = _stops(isolated, day, code, timing=timing)
    target = _plan(isolated, day, code, stop)
    other = "2025-06-11"
    adjacent = _plan(isolated, other, code, _stops(isolated, other, code, resume=True))
    with pytest.raises(ValueError, match=error):
        _references(isolated, day, code)._references()
    with pytest.raises(ValueError, match=error):
        _check(isolated, target)
    with pytest.raises(ValueError, match=error):
        readiness._silver_full_day_suspend_counts(isolated.db, [adjacent, target])


def _hour(isolated, fault=""):
    # LLD 34.42. One opening lot of 3,900 shares and one odd share at 10:24
    # are the only trades in this synthetic 60-minute window.
    day = "2015-07-23" if fault == "date" else "2015-07-24"
    code = "002505.SZ" if fault == "code" else "002504.SZ"
    _stops(isolated, day, "000003.SZ")
    unit = _references(isolated, day, code)
    one = f"""WITH ticks AS (
        SELECT i AS m FROM range(121) r(i)
        UNION ALL SELECT i FROM range(211,331) r(i)),
        lots AS (SELECT m,CASE m WHEN 1 THEN 3900 WHEN {53 if fault == "time" else 54}
            THEN 1 ELSE 0 END v FROM ticks)
        SELECT '{code}' ts_code,1 freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
        18.34::DOUBLE AS open,18.34::DOUBLE AS close,18.34::DOUBLE high,18.34::DOUBLE low,
        v::BIGINT vol, (v*18.34)::DOUBLE amount,'SZSE' exchange,18.34::DOUBLE vwap
        FROM lots {"WHERE m<>2" if fault == "missing" else ""}"""
    write(isolated.db, paths.raw_stk_mins_path(isolated.root, 1, day), one)
    write(
        isolated.db,
        paths.raw_stk_mins_path(isolated.root, 60, day),
        f"""SELECT '{code}' ts_code,60 freq,TIMESTAMP '{day} 10:30' trade_time,
        0::DOUBLE AS open,18.34::DOUBLE AS close,
        {18.35 if fault == "price" else 18.34}::DOUBLE high,0::DOUBLE low,
        {3902 if fault == "volume" else 3901}::BIGINT vol,
        {71544.35 if fault == "amount" else 71544.34}::DOUBLE amount,
        'SZSE' exchange,18.34::DOUBLE vwap""",
    )
    write(
        isolated.db,
        paths.silver_stk_mins_path(isolated.root, 60, day),
        f"""SELECT '000002.SZ' ts_code,60 freq,DATE '{day}' trade_date,
        TIMESTAMP '{day} 10:30' trade_time,10::DOUBLE AS open,10::DOUBLE high,
        10::DOUBLE low,10::DOUBLE AS close,100::DOUBLE vol,1000::DOUBLE amount,'SZSE' exchange""",
    )
    return unit


def test_zero_hour_preserves_source_turnover_and_resumes(isolated):
    unit = _hour(isolated)
    result = unit.build(60, lambda: None, correct_zero=True)
    assert result["rows"] == 1 and result["status"] == "partial"
    assert isolated.db.execute(
        """SELECT open,high,low,close,vol,amount FROM read_parquet(?)
        WHERE ts_code='002504.SZ'""",
        [result["candidates"]["silver"]],
    ).fetchall() == [(18.34, 18.34, 18.34, 18.34, 3901, 71544.34)]
    assert isolated.db.execute(
        "SELECT vol,amount FROM coarse_recomputed_rows"
    ).fetchall() == [(3900, 71526)]
    restarted = minutes.MinuteDay(None, unit.batch, unit.day, unit.entry)
    assert restarted.build(60, lambda: None, correct_zero=True)["skipped"]


@pytest.mark.parametrize(
    "fault", ["volume", "amount", "time", "price", "missing", "code", "date"]
)
def test_zero_hour_rejects_other_differences(isolated, fault):
    unit = _hour(isolated, fault)
    with pytest.raises(ValueError, match="零价修正"):
        unit.build(60, lambda: None, correct_zero=True)


def _auction(isolated, fault=""):
    # LLD 34.43. Synthetic first bucket contains the 1,000-share auction
    # and 100 more shares. The balance trades at the close.
    day = "2015-09-22" if fault == "day" else "2015-09-23"
    code = "002505.SZ" if fault == "code" else "002504.SZ"
    _stops(isolated, day, "000003.SZ")
    unit = _references(isolated, day, code)
    write(
        isolated.db,
        paths.raw_stk_mins_path(isolated.root, 1, day),
        f"""
        WITH ticks AS (SELECT i m FROM range(121) r(i) UNION ALL SELECT i FROM range(211,331) r(i)),
        bars AS (SELECT m, CASE m WHEN 0 THEN 1000 WHEN 1 THEN 100 WHEN 330 THEN 2977684 ELSE 0 END v FROM ticks)
        SELECT '{code}' ts_code,1 freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
        17.75::DOUBLE AS open,17.75::DOUBLE AS close,17.75::DOUBLE high,17.75::DOUBLE low,
        v::BIGINT vol,(v*17.75)::DOUBLE amount,'SZSE' exchange,17.75::DOUBLE vwap FROM bars""",
    )
    first = {"missing": 100, "twice": 2100}.get(fault, 1100)
    for f in (5, 15, 30, 60):
        write(
            isolated.db,
            paths.raw_stk_mins_path(isolated.root, f, day),
            f"""
            WITH ticks AS (SELECT 0 m UNION ALL SELECT i FROM range({f},121,{f}) r(i)
                UNION ALL SELECT i FROM range({210 + f},331,{f}) r(i)),
            bars AS (SELECT m,IF(m=0,0,17.75)::DOUBLE p,
                CASE m WHEN {f} THEN {first} WHEN 330 THEN {2978784 - first + int(fault == "total")} ELSE 0 END v FROM ticks)
            SELECT '{code}' ts_code,{f} freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
            p AS open,p AS close,p high,p low,v::BIGINT vol,
            (v*17.75+IF(m={f},{int(fault == "amount")},0))::DOUBLE amount,'SZSE' exchange,p vwap FROM bars""",
        )
        write(
            isolated.db,
            paths.silver_stk_mins_path(isolated.root, f, day),
            f"""
            SELECT '000002.SZ' ts_code,{f} freq,DATE '{day}' trade_date,
            TIMESTAMP '{day} 09:30' trade_time,10::DOUBLE AS open,10::DOUBLE high,
            10::DOUBLE low,10::DOUBLE AS close,100::DOUBLE vol,1000::DOUBLE amount,'SZSE' exchange""",
        )
    return unit


def test_opening_is_already_in_the_first_bucket(isolated):
    unit = _auction(isolated)
    for f in (5, 15, 30, 60):
        result = unit.build(f, lambda: None, correct_zero=True)
        assert result["status"] == "candidate"
        assert isolated.db.execute(
            """SELECT open,high,low,close,vol,amount,sum(vol) over()
               FROM read_parquet(?) WHERE ts_code='002504.SZ' ORDER BY trade_time LIMIT 2""",
            [result["candidates"]["silver"]],
        ).fetchall() == [
            (17.75, 17.75, 17.75, 17.75, 0, 0, 2978784),
            (17.75, 17.75, 17.75, 17.75, 1100, 19525, 2978784),
        ]
        assert unit.build(f, lambda: None, correct_zero=True)["skipped"]


@pytest.mark.parametrize(
    "fault", ["day", "code", "total", "amount", "missing", "twice"]
)
def test_opening_bucket_counterexamples(isolated, fault):
    with pytest.raises(ValueError, match="零价修正"):
        _auction(isolated, fault).build(5, lambda: None, correct_zero=True)


def _flat_opening(lab, fault=""):
    # LLD 34.45, 300362.SZ. Real opening and daily shares, artificial
    # distribution afterwards. The first interval intentionally differs.
    day = "2015-10-09" if fault == "day" else "2015-10-12"
    code = "300363.SZ" if fault == "code" else "300362.SZ"
    _stops(lab, day, "000003.SZ")
    unit = _references(lab, day, code)
    for freq in (1, 5, 15, 30, 60):
        one = freq == 1
        opening = 1000 if one else int(fault == "volume") * 100
        first = 100 if one else 800
        last = 1255090 - opening - first + int(not one and fault == "total")
        zero = -1 if one else freq if fault == "time" else 0
        write(
            lab.db,
            paths.raw_stk_mins_path(lab.root, freq, day),
            f"""
            WITH ticks AS (SELECT i m FROM range(0,121,{freq}) r(i)
                UNION ALL SELECT i FROM range({210 + freq},331,{freq}) r(i)),
            bars AS (SELECT m,IF(m={zero},0,32.29)::DOUBLE p,
                CASE m WHEN 0 THEN {opening} WHEN {freq} THEN {first}
                    WHEN 330 THEN {last} ELSE 0 END v FROM ticks)
            SELECT '{code}' ts_code,{freq} freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
            p AS open,p AS close,IF(m=0 AND {one and fault == "range"},32.30,p) high,
            p low,v::BIGINT vol,(v*32.29+IF(m=0,{int(not one and fault == "amount")},0))::DOUBLE amount,
            'SZSE' exchange,p vwap FROM bars""",
        )
        if not one:
            write(
                lab.db,
                paths.silver_stk_mins_path(lab.root, freq, day),
                f"""SELECT '000002.SZ' ts_code,{freq} freq,DATE '{day}' trade_date,
                TIMESTAMP '{day} 09:30' trade_time,10::DOUBLE AS open,10::DOUBLE high,
                10::DOUBLE low,10::DOUBLE AS close,100::DOUBLE vol,1000::DOUBLE amount,'SZSE' exchange""",
            )
    return unit


def test_flat_opening_keeps_native_volume_and_amount(isolated):
    unit = _flat_opening(isolated)
    for freq in (5, 15, 30, 60):
        result = unit.build(freq, lambda: None, correct_zero=True)
        assert result["status"] == "candidate"
        assert result["corrected_zero"] == {"300362.SZ": ["09:30:00"]}
        assert isolated.db.execute(
            """SELECT open,high,low,close,vol,amount,sum(vol) over()
               FROM read_parquet(?) WHERE ts_code='300362.SZ' ORDER BY trade_time LIMIT 2""",
            [result["candidates"]["silver"]],
        ).fetchall() == [
            (32.29, 32.29, 32.29, 32.29, 0, 0, 1255090),
            (32.29, 32.29, 32.29, 32.29, 800, 25832, 1255090),
        ]
        assert isolated.db.execute(
            "SELECT vol,amount FROM coarse_recomputed_rows"
        ).fetchone() == (1000, 32290)
        assert unit.build(freq, lambda: None, correct_zero=True)["skipped"]


@pytest.mark.parametrize(
    "fault", ["day", "code", "time", "range", "volume", "amount", "total"]
)
def test_flat_opening_rejects_other_evidence(isolated, fault):
    with pytest.raises(ValueError, match="零价修正"):
        _flat_opening(isolated, fault).build(5, lambda: None, correct_zero=True)


def test_flat_opening_untraded_price_is_not_daily_open(isolated):
    # 34.45: 002621.SZ had no opening trade. Its 19.18 placeholder differs
    # from the first trade at 19.24. Only the closing volume is synthetic.
    day = "2015-08-04"
    _stops(isolated, day, "000003.SZ")
    unit = _references(isolated, day, "002618.SZ", "002621.SZ")
    for freq in (1, 5):
        write(
            isolated.db,
            paths.raw_stk_mins_path(isolated.root, freq, day),
            f"""WITH ticks AS (SELECT i m FROM range(0,121,{freq}) r(i)
                UNION ALL SELECT i FROM range({210 + freq},331,{freq}) r(i)),
            bars AS (SELECT ts_code,m,
                IF(m=0,IF({freq}=1,opening,0),price)::DOUBLE p,
                IF(m=0,IF({freq}=1,shares,0),
                   IF(m={freq},100,IF(m=330,total-100-IF({freq}=1,shares,0),0)))::BIGINT v
                FROM ticks CROSS JOIN (VALUES
                  ('002618.SZ',27.55,27.55,500,3728361),('002621.SZ',19.18,19.24,0,4826808)
                ) s(ts_code,opening,price,shares,total))
            SELECT ts_code,{freq} freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
                p AS open,p AS close,p high,p low,v vol,v*p amount,'SZSE' exchange,p vwap FROM bars""",
        )
    write(
        isolated.db,
        paths.silver_stk_mins_path(isolated.root, 5, day),
        f"""SELECT '000002.SZ' ts_code,5 freq,DATE '{day}' trade_date,
            TIMESTAMP '{day} 09:30' trade_time,10::DOUBLE AS open,10::DOUBLE high,
            10::DOUBLE low,10::DOUBLE AS close,100::DOUBLE vol,1000::DOUBLE amount,'SZSE' exchange""",
    )
    result = unit.build(5, lambda: None, correct_zero=True)
    assert isolated.db.execute(
        """SELECT ts_code,open,vol,amount FROM read_parquet(?)
        WHERE trade_time::TIME=TIME '09:30' AND ts_code<>'000002.SZ' ORDER BY ts_code""",
        [result["candidates"]["silver"]],
    ).fetchall() == [("002618.SZ", 27.55, 0, 0), ("002621.SZ", 19.18, 0, 0)]


def _daily_opening(lab, *, daily=17.42, low=17.41):
    # LLD 34.47, 2015-06-24. Observed 09:30 and daily volume.
    # Later intervals are synthetic and deliberately have a different price.
    day = "2015-06-24"
    _stops(lab, day, "000003.SZ")
    unit = _references(lab, day, "300064.SZ", "300312.SZ", daily_open=daily)
    for freq in (1, 5, 15, 30, 60):
        write(
            lab.db,
            paths.raw_stk_mins_path(lab.root, freq, day),
            f"""WITH ticks AS (SELECT i m FROM range(0,121,{freq}) r(i)
                UNION ALL SELECT i FROM range({210 + freq},331,{freq}) r(i)),
            bars AS (SELECT ts_code,m,
                IF(m=0,IF({freq}=1,opening,0),price)::DOUBLE p,
                IF(m=0,IF({freq}=1,shares,0),
                   IF(m={freq},100,IF(m=330,total-100-IF({freq}=1,shares,0),0)))::BIGINT v
                FROM ticks CROSS JOIN (VALUES
                  ('300064.SZ',17.50,17.60,1600,11705075),('300312.SZ',65.78,66.00,0,3004512)
                ) s(ts_code,opening,price,shares,total))
            SELECT ts_code,{freq} freq,TIMESTAMP '{day} 09:30'+m*INTERVAL '1 minute' trade_time,
                p AS open,p AS close,p high,IF(v=1600,{low},p) low,v vol,
                IF(v=1600,27915,round(v*p,2)) amount,'SZSE' exchange,p vwap FROM bars""",
        )
        if freq != 1:
            write(
                lab.db,
                paths.silver_stk_mins_path(lab.root, freq, day),
                f"""SELECT '000002.SZ' ts_code,{freq} freq,DATE '{day}' trade_date,
                TIMESTAMP '{day} 09:30' trade_time,10::DOUBLE AS open,10::DOUBLE high,
                10::DOUBLE low,10::DOUBLE AS close,100::DOUBLE vol,1000::DOUBLE amount,'SZSE' exchange""",
            )
    return unit


def test_daily_opening_only_for_reviewed_stock(isolated):
    unit = _daily_opening(isolated)
    assert not minutes.zero_rule("2015-06-24", 1)
    assert not minutes.zero_rule("2015-07-01", 5)
    for freq in (5, 15, 30, 60):
        result = unit.build(freq, lambda: None, correct_zero=True)
        assert result["status"] == "candidate"
        assert isolated.db.execute(
            """SELECT ts_code,open,high,low,close,vol,amount FROM read_parquet(?)
            WHERE ts_code<>'000002.SZ' ORDER BY trade_time,ts_code LIMIT 3""",
            [result["candidates"]["silver"]],
        ).fetchall() == [
            ("300064.SZ", 17.42, 17.42, 17.42, 17.42, 0, 0),
            ("300312.SZ", 65.78, 65.78, 65.78, 65.78, 0, 0),
            ("300064.SZ", 17.60, 17.60, 17.60, 17.60, 100, 1760),
        ]
        assert isolated.db.execute(
            """SELECT open,high,low,close,vol,amount FROM one_minute_filtered
            WHERE ts_code='300064.SZ' ORDER BY trade_time LIMIT 1"""
        ).fetchone() == (17.50, 17.50, 17.41, 17.50, 1600, 27915)
        assert unit.build(freq, lambda: None, correct_zero=True)["skipped"]


@pytest.mark.parametrize("fault", [{"daily": 17.43}, {"low": 17.40}])
def test_daily_opening_rejects_changed_evidence(isolated, fault):
    with pytest.raises(ValueError, match="零价修正"):
        _daily_opening(isolated, **fault).build(5, lambda: None, correct_zero=True)
