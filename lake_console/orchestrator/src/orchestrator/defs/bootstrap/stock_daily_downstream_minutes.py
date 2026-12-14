"""Exact stock/time gaps for repaired trading days. This module cannot publish files."""

import json
from pathlib import Path

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs import paths
from orchestrator.defs.assets import stk_mins as producer
from orchestrator.defs.bootstrap import stk_mins_gap_recovery as recovery
from orchestrator.defs.bootstrap import stk_mins_gap_recovery_source as source
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap.stk_mins_gap_aggregation_plan import core_bad
from orchestrator.defs.bootstrap.stk_mins_gap_recovery_raw import inspect_relation
from orchestrator.defs.bootstrap.stock_daily_history_checks import _schema
from orchestrator.defs.checks.daily_audit_coverage import (
    stock_minute_coverage,
    version_string,
)
from orchestrator.defs.checks.stk_mins_checks import SILVER_STK_MINS_CHECK_NAMES
from orchestrator.defs.run_contracts.asset_column_schemas import SILVER_STK_MINS_SCHEMA
from orchestrator.defs.run_contracts.stk_mins_silver_policy import (
    SILVER_STK_MINS_FREEZE_POLICY_VERSION,
)
from orchestrator.defs.stock_daily_universe import apply_trading_exceptions


def _read(path):
    return sql.read_parquet(path, hive_partitioning=False)


def _count(db, query):
    return db.execute("SELECT count(*) FROM " + query).fetchone()[0]


def _group(db, relation):
    return dict(
        db.execute(f"""SELECT ts_code,list(strftime(trade_time,'%H:%M:%S') ORDER BY trade_time)
        FROM {relation} GROUP BY ts_code ORDER BY ts_code""").fetchall()
    )


RAW_LIST = "本次股票分钟线取数名单"


def _raw_coverage(db, freq, added, suspend_version):
    """Count in-memory rows now. Only publication can confirm the prior request list."""
    original = {
        row[0]
        for row in db.execute("SELECT DISTINCT ts_code FROM ds_raw_old").fetchall()
    }
    suspended = {
        row[0]
        for row in db.execute(
            "SELECT ts_code FROM ds_stops WHERE suspend_type='S' AND suspend_timing IS NULL"
        ).fetchall()
    }
    counts = db.execute("""SELECT ts_code,countif(trade_time::TIME<=TIME '15:00:00'),
        countif(trade_time::TIME>TIME '15:00:00') FROM ds_decoded GROUP BY ts_code""").fetchall()
    requested = original.union(added)
    coverage = stock_minute_coverage(
        requested - suspended,
        {
            code: regular
            for code, regular, _ in counts
            if regular and code not in suspended
        },
        freq,
    )
    coverage.update(
        post_close_count=sum(row[2] for row in counts),
        inputs={
            RAW_LIST: producer.stk_mins_stock_code_set_hash(sorted(requested)),
            "silver_stock_suspend_daily": version_string(suspend_version),
        },
    )
    return {
        "old_list": producer.stk_mins_stock_code_set_hash(sorted(original))
        if original
        else None,
        "coverage": coverage,
    }


def _silver_checks(db, table, day, freq):
    _schema(db, table, SILVER_STK_MINS_SCHEMA)
    n, dup, invalid = db.execute(
        f"""SELECT count(*),count(*)-count(DISTINCT(ts_code,trade_time)),
        countif(ts_code IS NULL OR trade_date IS DISTINCT FROM ?::DATE OR freq IS DISTINCT FROM ?
        OR trade_time::DATE IS DISTINCT FROM trade_date OR trade_time::TIME>TIME '15:00:00'
        OR {core_bad()} OR low<=0 OR amount IS NULL OR NOT isfinite(amount) OR amount<0
        OR vol=0 AND amount<>0 OR vol>0 AND (vol<100 OR amount<=0)
        OR exchange IS NULL OR exchange IS DISTINCT FROM
            CASE WHEN ends_with(ts_code,'.SH') THEN 'SSE' WHEN ends_with(ts_code,'.SZ') THEN 'SZSE'
            WHEN ends_with(ts_code,'.BJ') THEN 'BSE' END) FROM {table}""",
        [day, freq],
    ).fetchone()
    if not n or dup or invalid:
        raise ValueError(f"Silver 分钟合同、主键或值域不符 {n, dup, invalid}")
    if _count(
        db,
        f"(SELECT DISTINCT ts_code FROM {table}) ANTI JOIN ds_tradable USING(ts_code)",
    ):
        raise ValueError("Silver 分钟与日线、停牌或上市区间不符")
    return n


def _decode(db, folder, relation):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "candidate.parquet"
    db.execute(
        sql.copy_query_to_parquet(
            f"SELECT * FROM {relation} ORDER BY ts_code,trade_time", path
        )
    )
    db.execute(
        f"CREATE OR REPLACE TEMP TABLE ds_decoded AS SELECT * FROM {_read(path)}"
    )
    if _count(
        db,
        f"""((SELECT * FROM {relation} EXCEPT ALL SELECT * FROM ds_decoded)
        UNION ALL (SELECT * FROM ds_decoded EXCEPT ALL SELECT * FROM {relation}))""",
    ):
        raise ValueError("候选逐列对账失败")
    return path


def _base(db, day, relation, prefix, is_one):
    for suffix in ("raw", "corrected", "mapped", "filtered"):
        db.execute(f"DROP TABLE IF EXISTS temp.{prefix}_{suffix}")
    producer._create_silver_stk_mins_base_relations(
        connection=db,
        relation=relation,
        identity_relation="ds_alias",
        suspend_relation="ds_stops",
        partition_key=day,
        source_prefix=prefix,
        apply_price_corrections=is_one,
    )
    table = f"{prefix}_filtered"
    if _count(
        db,
        f"""(SELECT ts_code,trade_time FROM {table} GROUP BY ALL
        HAVING count(DISTINCT (open,high,low,close,vol,amount))>1)""",
    ):
        raise ValueError("有效别名同一时点取值冲突")
    db.execute(f"""CREATE OR REPLACE TEMP TABLE {table} AS SELECT * FROM {table}
        QUALIFY row_number() OVER(PARTITION BY ts_code,trade_time ORDER BY source_ts_code)=1""")


def _finish(db, freq):
    for name in (
        "one_minute_standard_rows",
        "complete_one_minute_code_days",
        "missing_coarse_source_rows",
        "coarse_anomaly_rows",
        "coarse_recomputed_rows",
        "silver_final_rows",
    ):
        db.execute(f"DROP TABLE IF EXISTS temp.{name}")
    return producer._create_silver_stk_mins_final_rows(connection=db, freq=freq)


PILOT_DATES = ("2025-04-03", "2025-04-07", "2025-04-08")


class PilotPages:
    """Only the reviewed April partitions. Share verified native pages across days."""

    def __init__(self, batch, view, manifest):
        if batch.operation != "stock-daily-downstream-20261212-01" or not set(
            batch.dates
        ) <= set(PILOT_DATES):
            raise ValueError("不在三日分钟试点范围")
        self.dates = batch.dates
        self.units = {}
        self.loaded = {}
        for day in self.dates:
            for freq in view["frequencies"]:
                unit = manifest[day][str(freq)]
                for layer in ("raw", "silver"):
                    key = f"{layer}_stk_mins_{freq}m"
                    if view["days"][day]["targets"][key] != unit[layer]:
                        raise ValueError("分钟试点输入版本已变")
                pages = unit["pages"]
                if not pages:
                    raise ValueError("缺少试点缓存")
                for page in pages:
                    recovery.bounded_path(page["path"], batch.staging)
                self.units[day, freq] = pages

    def relation(self, db, pages, versions):
        new = []
        for page in pages:
            path = page["path"]
            version = work.files.required_version(Path(path))
            if path not in self.loaded:
                if work.io._digest(Path(path)) != page["sha256"]:
                    raise ValueError("源页摘要不符")
                new.append(path)
                self.loaded[path] = (version, page["sha256"])
            elif self.loaded[path] != (version, page["sha256"]):
                raise ValueError("复用的源页已变化")
            versions[path] = version
        if new:
            db.execute(
                "CREATE TEMP TABLE IF NOT EXISTS pilot_cache AS "
                "SELECT *, '' AS filename FROM ds_raw_old WHERE false"
            )
            db.execute(
                """INSERT INTO pilot_cache BY NAME
                SELECT * FROM read_parquet(?,hive_partitioning=false,filename=true)
                WHERE trade_time::DATE IN (SELECT unnest(?::DATE[]))""",
                [new, list(self.dates)],
            )
        db.execute(
            """CREATE OR REPLACE TEMP TABLE pilot_sources AS
            SELECT unnest(?::VARCHAR[]) filename, unnest(?::VARCHAR[]) ts_code""",
            [[p["path"] for p in pages], [p["source"] for p in pages]],
        )
        return "SELECT * EXCLUDE(filename) FROM pilot_cache SEMI JOIN pilot_sources USING(filename,ts_code)"


class MonthPages:
    """Slice shared pages for the frozen plan, but only build the requested units."""

    def __init__(self, batch, manifest, freqs):
        self.batch = batch
        self.units = {}
        self.dates = {}
        for day, by_freq in manifest.items():
            for f, pages in by_freq.items():
                if day not in batch.plan_dates or int(f) not in freqs:
                    raise ValueError("来源超出本批日期或频率")
                if day in batch.dates:
                    self.units[day, int(f)] = pages
                for page in pages:
                    key = (page["path"], page["sha256"])
                    if key not in self.dates:
                        recovery.bounded_path(page["path"], batch.staging)
                        self.dates[key] = set()
                    self.dates[key].add(day)

    def select(self, db, page, day, versions, cancel):
        path = Path(page["path"])
        version = work.files.required_version(path)
        versions[str(path)] = version
        folder = (
            self.batch.directory / "pages" / work.digest([str(path), page["sha256"]])
        )
        receipt = folder / "slices.json"
        state = work.read_json(receipt) if receipt.exists() else {}
        if state.get("source") != version or day not in state.get("dates", {}):
            if work.io._digest(path) != page["sha256"]:
                raise ValueError("源页摘要不符")
            folder.mkdir(exist_ok=True, parents=True)
            db.execute(
                f"CREATE OR REPLACE TEMP TABLE ds_page AS SELECT * FROM {_read(path)}"
            )
            if _count(db, "ds_page") > recovery.BUDGET["page_limit"]:
                raise ValueError("源页超过原始分页合同")
            if state.get("source") != version:
                state = {"source": version, "dates": {}}
            dates = self.dates[page["path"], page["sha256"]]
            for d in sorted(dates - state["dates"].keys()):
                cancel()
                part = folder / (d + ".parquet")
                db.execute(
                    sql.copy_query_to_parquet(
                        f"SELECT * FROM ds_page WHERE trade_time::DATE=DATE {sql.duckdb_string(d)}",
                        part,
                    )
                )
                state["dates"][d] = work.files.required_version(part)
            work.unchanged({str(path): version})
            work.checkpoint(receipt, state)
        part = folder / (day + ".parquet")
        versions[str(part)] = state["dates"][day]
        work.unchanged({str(part): versions[str(part)]})
        return part


def _pilot_session(db, day, freq, *, monthly=False):
    # The historical files contain the BSE after-hours tail. No other row may move.
    db.execute(
        """CREATE OR REPLACE TEMP TABLE pilot_tail AS
        SELECT ts_code,trade_time FROM pilot_old WHERE trade_date=?::DATE
        AND trade_time::DATE=trade_date AND freq=? AND exchange='BSE' AND ends_with(ts_code,'.BJ')
        AND trade_time::TIME>TIME '15:00:00' AND trade_time::TIME<=TIME '15:30:00'
        AND (? OR ts_code NOT IN (SELECT ts_code FROM ds_codes))
        AND ts_code NOT IN (SELECT unnest(?::VARCHAR[]))""",
        [day, freq, monthly, sorted(work.FROZEN)],
    )
    counts = db.execute("""SELECT count(*),count(distinct ts_code),
        count(distinct (ts_code,trade_time)) FROM pilot_tail""").fetchone()
    expected = counts[0] if monthly else 264 * len(_pilot_tail_clocks(freq))
    if counts[2] != expected or (not monthly and counts != (expected, 264, expected)):
        raise ValueError("试点盘后记录与核实范围不一致")
    db.execute("""CREATE OR REPLACE TEMP TABLE ds_old AS SELECT * FROM pilot_old
        ANTI JOIN pilot_tail USING(ts_code,trade_time)""")
    if _count(db, "pilot_old") - _count(db, "ds_old") != expected:
        raise ValueError("盘后记录键重复")
    return expected


def _pilot_tail_clocks(freq):
    return [f"15:{n:02}:00" for n in range(min(freq, 30), 31, min(freq, 30))]


# LLD 34.16: exact additional daily codes outside the stock-daily repair list.
_BSE_MISSING = {
    "2024-11-28": (
        (1, 5, 15, 30, 60),
        "7bb1690d329fe1854a60c445e671a0787d3bab75ac1986061426c748e68c6f88",
    ),
    "2023-07-11": (
        (1,),
        "6d8c536a8fdcc149e53b795069e8232a58e8981677dab70736264f5c6aa68436",
    ),
    "2022-08-03": (
        (1,),
        "cb0bde0b789ecf40a6c899c9bdf7fcdb2a183c16cd51b38b55f52ff0e73c29e0",
    ),
    "2023-03-13": (
        (1, 5, 15, 30),
        "adb6eeb32023ea37dabfe4b39fe8a14f34ee32b259976eb01fabecb7644213a0",
    ),
}


def bse_supplement(day, freq, pages, supplement=None):
    if supplement is not None:
        codes = tuple(supplement["codes"])
        if (
            (pages and "bse_missing" in pages[0])
            or (day, freq) != (supplement["day"], supplement["freq"])
            or not codes
            or list(codes) != sorted(set(codes) - work.FROZEN)
            or not all(code.endswith(".BJ") for code in codes)
        ):
            raise ValueError("北交所补充名单的日期、频率或代码不符")
        return codes
    if not pages or "bse_missing" not in pages[0]:
        return ()
    codes = tuple(sorted(pages[0]["bse_missing"]))
    freqs, expected = _BSE_MISSING.get(day, ((), None))
    if freq not in freqs or work.digest(codes) != expected:
        raise ValueError("北交所补充名单与批准的日期、频率或股票不符")
    return codes


# LLD 34.45 and 34.47. Unique 09:30 price, one-minute shares and amount, daily shares.
_FLAT_OPENINGS = {
    "2015-10-12": {"300362.SZ": [32.29, 1000, 32290, 1255090]},
    "2015-08-04": {
        "002618.SZ": [27.55, 500, 13775, 3728361],
        "002621.SZ": [19.18, 0, 0, 4826808],
    },
    "2015-09-11": {
        "002143.SZ": [25.63, 0, 0, 1421226],
        "300023.SZ": [23.05, 500, 11525, 2155926],
        "600083.SH": [10.63, 0, 0, 3401700],
        "600766.SH": [12.82, 0, 0, 4875819],
    },
    "2015-11-20": {"300362.SZ": [44.05, 1000, 44050, 947223]},
    "2015-06-24": {"300312.SZ": [65.78, 0, 0, 3004512]},
    "2015-09-07": {"300372.SZ": [10.15, 0, 0, 3746498]},
    "2015-09-16": {"300362.SZ": [26.54, 2700, 71658, 1582476]},
    "2015-10-09": {
        "000418.SZ": [19.15, 0, 0, 2926676],
        "300362.SZ": [32, 0, 0, 663353],
    },
    "2015-11-03": {
        "000836.SZ": [18.22, 0, 0, 5219606],
        "300356.SZ": [33.59, 0, 0, 4279742],
        "600385.SH": [18.17, 0, 0, 2411326],
    },
}

# LLD 34.47. Daily reference price and 09:30 OHLC, shares, amount, daily shares.
_DAILY_OPENINGS = {
    "2015-06-24": {
        "code": "300064.SZ",
        "price": 17.42,
        "minute": [17.5, 17.5, 17.41, 17.5, 1600, 27915, 11705075],
    },
    "2015-09-07": {
        "code": "300362.SZ",
        "price": 33.15,
        "minute": [32.9, 33.15, 32.9, 32.9, 1200, 39580, 2675726],
    },
    "2015-09-16": {
        "code": "300392.SZ",
        "price": 63.58,
        "minute": [63.79, 63.79, 63.58, 63.79, 400, 25453, 1748821],
    },
    "2015-10-09": {
        "code": "300330.SZ",
        "price": 14.36,
        "minute": [14.45, 14.45, 14.36, 14.45, 9400, 135751, 5920209],
    },
    "2015-11-03": {
        "code": "002504.SZ",
        "price": 22.08,
        "minute": [22, 22.08, 22, 22, 1100, 24224, 5320122],
    },
    "2015-11-11": {
        "code": "300023.SZ",
        "price": 32.87,
        "minute": [33.13, 33.13, 32.5, 33.13, 3700, 121292, 2419575],
    },
    "2015-11-19": {
        "code": "300356.SZ",
        "price": 44.33,
        "minute": [44.34, 44.34, 44.33, 44.34, 1400, 62072, 4877808],
    },
}


def _july_tail(freq):
    # LLD 34.51. These six rejected source records have never been in formal Raw.
    rows = [("839680.BJ", "920680.BJ", -10313, -133021.95)]
    if freq == 1:
        rows.append(("831167.BJ", "920267.BJ", -25302, -244309.80))
    return sorted(rows)


def _isolate_july_tail(db, result):
    rows = db.execute("""SELECT ts_code,latest_ts_code,vol,amount,to_json(p)
        FROM ds_from_page p WHERE trade_time=TIMESTAMP '2023-07-11 15:30'
        AND ts_code IN ('831167.BJ','839680.BJ') AND (vol<0 OR amount<0)
        ORDER BY ts_code""").fetchall()
    if [r[:4] for r in rows] != _july_tail(result["freq"]):
        raise ValueError("北交所盘后负量额与核准记录不符")
    result["rejected_tail"] = [json.loads(r[-1]) for r in rows]
    # Only the in-memory selection is changed. Original pages and old Raw stay intact.
    db.execute("""DELETE FROM ds_from_page WHERE trade_time=TIMESTAMP '2023-07-11 15:30'
        AND ts_code IN ('831167.BJ','839680.BJ') AND (vol<0 OR amount<0)""")


def zero_rule(day, freq):
    if day == "2015-07-08" and freq in (5, 15, 30, 60):
        return {"halted_zero": "600837.SH", "halted_rebuild": "300216.SZ"}
    if (day, freq) == ("2015-07-24", 60):
        return {"retain_native_turnover": "002504.SZ 10:30:00"}
    if day == "2015-09-23" and freq in (5, 15, 30, 60):
        return {"opening_in_first_bar": "002504.SZ 09:30:00"}
    if day == "2015-07-01" and freq in (5, 15, 30, 60):
        # LLD 34.59. The 500-share difference is in the afternoon, not at open.
        return {
            "flat_opening_prices": {"002770.SZ": [10.85, 500, 5425, 11519]},
            "coarse_shares": 12019,
        }
    if day in _DAILY_OPENINGS and freq in (5, 15, 30, 60):
        return {
            "daily_opening_reference": _DAILY_OPENINGS[day],
            "flat_opening_prices": _FLAT_OPENINGS.get(day, {}),
        }
    if day in _FLAT_OPENINGS and freq in (5, 15, 30, 60):
        return {"flat_opening_prices": _FLAT_OPENINGS[day]}
    return {}


def _retain_hour_turnover(db, result):
    """LLD 34.42. Reconcile the single odd share before retaining native totals."""
    if not db.execute("""
        SELECT EXISTS (
            SELECT 1 FROM ds_zero z
            JOIN target_filtered t USING(ts_code,trade_time)
            JOIN coarse_recomputed_rows c USING(ts_code,trade_time)
            WHERE z.ts_code='002504.SZ' AND z.trade_time=TIMESTAMP '2015-07-24 10:30'
              AND t.open=0 AND t.low=0 AND t.high=c.high AND t.close=c.close
              AND t.high=18.34 AND t.close=18.34
              AND z.vol=3901 AND z.amount=71544.34 AND c.one_minute_row_count=60
              AND c.vol=3900 AND c.amount=71526
              AND EXISTS (
                  SELECT 1 FROM one_minute_filtered
                  WHERE ts_code=z.ts_code AND trade_time>z.trade_time-INTERVAL '60 minutes'
                    AND trade_time<=z.trade_time
                  HAVING sum(vol)=3901 AND sum(amount)=71544.34
                    AND countif(vol>0 AND vol<100)=1
                    AND countif(trade_time::TIME=TIME '10:24' AND vol=1 AND amount=18.34)=1
              )
        )
    """).fetchone()[0]:
        return
    db.execute("""
        UPDATE silver_final_rows AS s SET vol=z.vol, amount=z.amount
        FROM ds_zero z WHERE s.ts_code=z.ts_code AND s.trade_time=z.trade_time
          AND z.ts_code='002504.SZ' AND z.trade_time=TIMESTAMP '2015-07-24 10:30'
    """)
    result.update(zero_rule(result["day"], result["freq"]))


def _verify_opening_bucket(db, freq):
    """LLD 34.43. Compare each native first interval with 09:30 plus (09:30,end]."""
    opening = "TIMESTAMP '2015-09-23 09:30'"
    end = f"{opening} + INTERVAL '{freq} minutes'"
    return db.execute(f"""
        WITH ticks AS (
            SELECT sum(vol) AS day_vol,
                   sum(vol) FILTER (WHERE trade_time<={end}) AS first_vol,
                   sum(amount) FILTER (WHERE trade_time<={end}) AS first_amount,
                   count(*) FILTER (WHERE trade_time<={end}) AS n
            FROM one_minute_filtered WHERE ts_code='002504.SZ'
        ), native AS (
            SELECT *,sum(vol) OVER () AS day_vol FROM target_filtered
            WHERE ts_code='002504.SZ'
        )
        SELECT EXISTS (
            SELECT 1 FROM native a CROSS JOIN native b CROSS JOIN ticks t
            JOIN coarse_recomputed_rows c ON c.ts_code=a.ts_code AND c.trade_time=a.trade_time
            WHERE a.trade_time={opening} AND b.trade_time={end}
              AND a.open=0 AND a.high=0 AND a.low=0 AND a.close=0 AND a.vol=0 AND a.amount=0
              AND c.open=17.75 AND c.high=17.75 AND c.low=17.75 AND c.close=17.75
              AND c.vol=1000 AND c.amount=17750 AND t.n={freq + 1}
              AND b.vol=t.first_vol AND b.amount=t.first_amount
              AND t.day_vol=2978784 AND a.day_vol=t.day_vol
        )
    """).fetchone()[0]


def _apply_opening_prices(db, result, rule):
    """Use the reviewed price and preserve the native coarse volume and amount."""
    expected = {
        code: [price] * 4 + values
        for code, (price, *values) in rule["flat_opening_prices"].items()
    }
    reference = rule.get("daily_opening_reference")
    if reference:
        expected[reference["code"]] = reference["minute"]
    if result["corrected_zero"] != {code: ["09:30:00"] for code in expected}:
        raise ValueError("零价修正股票或时点与开盘清单不符")
    rows = db.execute(
        """
        WITH ticks AS (
            SELECT ts_code,sum(vol) AS shares FROM one_minute_filtered GROUP BY ts_code
        ), native AS (
            SELECT ts_code,sum(vol) AS shares FROM target_filtered
            SEMI JOIN ds_zero USING(ts_code) GROUP BY ts_code
        )
        SELECT z.ts_code,c.open,c.high,c.low,c.close,c.vol,c.amount,ticks.shares FROM ds_zero z
        JOIN target_filtered t USING(ts_code,trade_time)
        JOIN one_minute_filtered i USING(ts_code,trade_time)
        JOIN coarse_recomputed_rows c USING(ts_code,trade_time)
        JOIN ticks USING(ts_code)
        JOIN native USING(ts_code)
        WHERE z.trade_time=?::TIMESTAMP
          AND native.shares=coalesce(?::BIGINT,ticks.shares)
          AND t.open=0 AND t.high=0 AND t.low=0 AND t.close=0 AND t.vol=0 AND t.amount=0
          AND i.vol=c.vol AND i.amount=c.amount
          AND c.one_minute_row_count=1
        """,
        [result["day"] + " 09:30:00", rule.get("coarse_shares")],
    ).fetchall()
    if {code: values for code, *values in rows} != expected:
        raise ValueError("零价修正开盘价格、量额或全天股数与核准依据不符")
    db.execute("""
        UPDATE silver_final_rows AS s SET vol=z.vol, amount=z.amount
        FROM ds_zero z WHERE s.ts_code=z.ts_code AND s.trade_time=z.trade_time
    """)
    if reference:
        db.execute(
            """UPDATE silver_final_rows SET open=?, high=?, low=?, close=?
            WHERE ts_code=? AND trade_time=?::TIMESTAMP""",
            [reference["price"]] * 4 + [reference["code"], result["day"] + " 09:30:00"],
        )
    result.update(rule)


def candidate_token(
    day,
    entry,
    freq,
    aggregate,
    pages,
    pilot,
    *,
    monthly=False,
    correct_open=False,
    correct_zero=False,
    supplement=None,
):
    if bse_supplement(day, freq, pages, supplement) and (
        not monthly or aggregate or correct_open or correct_zero
    ):
        raise ValueError("北交所补充名单仅用于月批原生行情")
    return work.digest(
        {
            "day": day,
            "entry": entry,
            "freq": freq,
            "aggregate": aggregate,
            **({"correct_open": True} if correct_open else {}),
            **({"correct_zero": True} if correct_zero else {}),
            **(zero_rule(day, freq) if correct_zero and monthly else {}),
            **(
                {"july_tail": _july_tail(freq)}
                if monthly and day == "2023-07-11"
                else {}
            ),
            "pages": pages,
            **({"supplement": supplement} if supplement else {}),
            **({"pilot": "bse-session-20261212"} if pilot else {}),
            "policy": SILVER_STK_MINS_FREEZE_POLICY_VERSION,
            **({"monthly_rules": 1, "bse": "(15:00,15:30]"} if monthly else {}),
        }
    )


class MinuteDay:
    def __init__(
        self, db, batch, day, entry, *, pilot=None, cache=None, correction_code=None
    ):
        self.correction_code = correction_code
        self.cache = cache
        self.db, self.batch, self.day, self.entry = db, batch, day, entry
        self.pilot = pilot
        self.directory = batch.directory / day / "minutes"
        self.sources = {}
        self.snapshots = {}
        self.ready = False
        self.one = None
        self.one_candidate = None
        self.one_ready = False
        self.open_rows_ready = False
        self.zero_rows_ready = False

    def _references(self, supplement=()):
        if self.ready and self.supplement == supplement:
            return
        if self.ready:
            self.one = self.one_candidate = None
            self.one_ready = self.open_rows_ready = self.zero_rows_ready = False
        self.supplement = supplement
        db, day, root = self.db, self.day, self.batch.lake
        projection = self.batch.directory / day / "projection.parquet"
        pair = gold.pair(self.batch, day, self.entry, published=False)
        self.sources = {**pair[gold.BREADTH]["sources"]}
        work.unchanged(self.sources)
        identity = paths.silver_stock_identity_map_path(root)
        life = paths.silver_stock_lifecycle_path(root)
        stops = paths.silver_stock_suspend_daily_path(root, day)
        self.snapshots = {
            str(p): work.files.required_version(p) for p in (identity, life, stops)
        }
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE ds_stops AS SELECT * FROM {_read(stops)} WHERE trade_date=?::DATE",
            [day],
        )
        resolved = apply_trading_exceptions(db, "ds_stops", (day,))
        if resolved != "ds_stops":
            db.execute(
                f"CREATE OR REPLACE TEMP TABLE ds_stops AS SELECT * FROM {resolved}"
            )
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE ds_daily_codes AS SELECT ts_code FROM {_read(projection)}"
        )
        db.execute(
            f"""CREATE OR REPLACE TEMP TABLE ds_tradable AS
             SELECT DISTINCT d.ts_code FROM ds_daily_codes d
             JOIN ({sql.silver_cny_stock_lifecycle_select(life)}) l USING(ts_code)
             WHERE l.list_date<=?::DATE AND (l.delist_date IS NULL OR ?::DATE<l.delist_date)
             AND NOT EXISTS(SELECT 1 FROM ds_stops s WHERE s.ts_code=d.ts_code AND s.suspend_type='S'
                 AND nullif(trim(s.suspend_timing),'') IS NULL)""",
            [day, day],
        )
        selected = (
            [self.correction_code]
            if self.correction_code
            else self.entry["impact"]["codes"]
        )
        codes = set(selected).union(supplement) - work.FROZEN
        db.execute(
            "CREATE OR REPLACE TEMP TABLE ds_codes AS SELECT unnest(?::VARCHAR[]) ts_code",
            [sorted(codes)],
        )
        db.execute(
            f"""CREATE OR REPLACE TEMP TABLE ds_alias AS
            SELECT DISTINCT i.source_ts_code,i.latest_ts_code,i.valid_from,i.valid_to
            FROM {_read(identity)} i JOIN ds_codes c ON c.ts_code=i.latest_ts_code
            JOIN ds_tradable t ON t.ts_code=c.ts_code
            WHERE i.valid_from<=?::DATE AND (i.valid_to IS NULL OR i.valid_to>?::DATE)
            AND i.source_ts_code NOT IN (SELECT unnest(?::VARCHAR[]))""",
            [day, day, sorted(work.FROZEN)],
        )
        if _count(
            db, "(SELECT source_ts_code FROM ds_alias GROUP BY ALL HAVING count(*)>1)"
        ):
            raise ValueError("同日源代码身份不唯一")
        self.conflicts = [
            r[0]
            for r in db.execute("""SELECT ts_code FROM ds_codes c
            ANTI JOIN ds_alias a ON a.latest_ts_code=c.ts_code ORDER BY ts_code""").fetchall()
        ]
        self.aliases = dict(
            db.execute("""SELECT latest_ts_code,list(source_ts_code ORDER BY source_ts_code)
            FROM ds_alias GROUP BY latest_ts_code ORDER BY latest_ts_code""").fetchall()
        )
        self.reference = work.digest(
            [
                self.aliases,
                self.conflicts,
                db.execute(
                    "SELECT list(ts_code ORDER BY ts_code) FROM ds_tradable"
                ).fetchone()[0],
            ]
        )
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE stk_mins_price_corrections AS {producer._price_corrections_values_sql(day)}"
        )
        work.unchanged(self.snapshots)
        self.ready = True

    def _load_raw(self, freq, path):
        db = self.db
        table = f"ds_native_{freq}"
        db.execute(f"""CREATE OR REPLACE TEMP TABLE {table} AS SELECT r.* FROM {_read(path)} r
            SEMI JOIN ds_alias a ON a.source_ts_code=r.ts_code""")
        if _count(db, table):
            inspect_relation(db, table, freq, self.day)
        return table

    def _one_minute(self, versions):
        path = paths.raw_stk_mins_path(self.batch.lake, 1, self.day)
        if self.one is None:
            self.one = work.io._identity(path)
            if self.one:
                selected = path
                pointer = self.directory / "1" / "latest.json"
                if self.batch.monthly and pointer.exists():
                    value = work.read_json(pointer)
                    root = pointer.parent / value["input"]
                    parent = work.read_json(root / "result.json")
                    work.require_confirmation(parent, value["digest"])
                    if (
                        "raw" in parent["candidates"]
                        and not (root / "raw" / "file.json").exists()
                    ):
                        if parent["pending"]:
                            raise ValueError("一分钟来源未完成")
                        work.unchanged(parent["versions"])
                        selected = Path(parent["candidates"]["raw"])
                        self.one_candidate = (str(selected), parent["raw_sha256"])
                self._load_raw(1, selected)
        versions[str(path)] = self.one
        if not self.one:
            self.db.execute(
                "CREATE OR REPLACE TEMP TABLE one_minute_filtered AS SELECT * FROM target_filtered WHERE false"
            )
            return
        if self.one_ready:
            return
        _base(self.db, self.day, "ds_native_1", "one_minute", True)
        self.one_ready = True
        self.db.execute(
            """CREATE OR REPLACE TEMP TABLE one_minute_filtered AS
             SELECT * FROM one_minute_filtered WHERE trade_time::TIME IN (SELECT unnest(?::TIME[]))""",
            [sorted(source.expected_clocks(1))],
        )

    def _opening_inputs(self, versions, result):
        """Supply the producer only the opening ticks for newly covered invalid bars."""
        db = self.db
        db.execute("""CREATE OR REPLACE TEMP TABLE ds_bad_open AS
            SELECT ts_code, trade_time, vol, amount FROM target_filtered
            SEMI JOIN ds_gaps USING(ts_code,trade_time)
            WHERE trade_time::TIME=TIME '09:30:00' AND (open<low OR open>high)""")
        result["corrected_open"] = _group(db, "ds_bad_open")
        if not result["corrected_open"]:
            db.execute(
                "CREATE OR REPLACE TEMP TABLE one_minute_filtered AS SELECT * FROM target_filtered WHERE false"
            )
            self.one_ready = False
            return
        if not self.open_rows_ready:
            self._one_minute(versions)
            db.execute(
                """CREATE OR REPLACE TEMP TABLE ds_checked_open AS
                SELECT * FROM one_minute_filtered
                QUALIFY count(*) OVER (PARTITION BY ts_code)=?
                    AND trade_time::TIME=TIME '09:30:00'""",
                [len(source.expected_clocks(1))],
            )
            self.open_rows_ready = True
        versions[str(paths.raw_stk_mins_path(self.batch.lake, 1, self.day))] = self.one
        if self.one_candidate:
            result["minute_parent"] = self.one_candidate[1]
        db.execute("""CREATE OR REPLACE TEMP TABLE one_minute_filtered AS
            SELECT o.* FROM ds_checked_open o
            JOIN ds_bad_open b USING(ts_code,trade_time,vol,amount)""")
        self.one_ready = False
        if _count(db, "one_minute_filtered") != len(result["corrected_open"]):
            raise ValueError("开盘修正缺完整一分钟来源或量额不符")

    def _halted_july_inputs(self, versions, result):
        """LLD 34.51. Only replace newly added Silver bars, retaining both Raw series."""
        db, freq = self.db, result["freq"]
        if not self.zero_rows_ready:
            self._one_minute(versions)
            if not self.one_candidate:
                raise ValueError("停牌修正缺少一分钟父候选")
            stops = db.execute("""SELECT ts_code,suspend_timing FROM ds_stops
                WHERE suspend_type='S' AND ts_code IN ('600837.SH','300216.SZ')
                ORDER BY ts_code""").fetchall()
            if stops != [("300216.SZ", "13:00-15:00"), ("600837.SH", "09:30-13:00")]:
                raise ValueError("两股分时停牌记录变化")
            db.execute(f"""CREATE OR REPLACE TEMP TABLE ds_halt_ticks AS
                SELECT * FROM one_minute_filtered a
                WHERE ts_code IN ('600837.SH','300216.SZ') AND NOT {core_bad("a")}
                AND low>0 AND amount>=0 AND isfinite(amount)""")
            facts = db.execute("""SELECT count(*),arg_min(open,trade_time),max(high),min(low),
                arg_max(close,trade_time),sum(vol),round(sum(amount),2),
                countif(trade_time::TIME>TIME '13:00' AND (vol<>0 OR amount<>0)),
                countif(vol>0 AND vol<100)
                FROM ds_halt_ticks WHERE ts_code='300216.SZ'""").fetchone()
            morning = db.execute("""SELECT count(*),countif(trade_time::TIME<=TIME '11:30'
                AND open=20.89 AND high=20.89 AND low=20.89 AND close=20.89
                AND vol=0 AND amount=0),sum(vol)
                FROM ds_halt_ticks WHERE ts_code='600837.SH'""").fetchone()
            if facts != (
                241,
                31.25,
                33.99,
                31.25,
                32.94,
                50129606,
                1575561937.90,
                0,
                0,
            ) or (morning != (241, 121, 166705500)):
                raise ValueError("停牌修正一分钟时点、价格或量额不符")
            self.zero_rows_ready = True
            self.one_ready = False
        versions[str(paths.raw_stk_mins_path(self.batch.lake, 1, self.day))] = self.one
        result["minute_parent"] = self.one_candidate[1]
        clocks = sorted(source.expected_clocks(freq))
        zero = [t for t in clocks if t <= "11:30:00"] if freq != 15 else []
        if result["corrected_zero"] != ({"600837.SH": zero} if zero else {}) or _count(
            db,
            """ds_zero z JOIN target_filtered t USING(ts_code,trade_time)
            WHERE greatest(t.open,t.high,t.low,t.close)<>0 OR z.vol<>0 OR z.amount<>0""",
        ):
            raise ValueError("停牌零价范围或量额不符")
        # Native price normalization consumes only this stock's morning windows.
        db.execute("""CREATE OR REPLACE TEMP TABLE one_minute_filtered AS
            SELECT * FROM ds_halt_ticks WHERE ts_code='600837.SH'""")
        db.execute(f"""CREATE OR REPLACE TEMP TABLE ds_halt_windows AS
            SELECT t.ts_code,t.trade_time,arg_min(m.open,m.trade_time) AS open,
                max(m.high) high,min(m.low) low,arg_max(m.close,m.trade_time) AS close,
                sum(m.vol) vol,sum(m.amount) amount,count(*) n,
                any_value(t.vol) old_vol,any_value(t.amount) old_amount
            FROM target_filtered t SEMI JOIN ds_gaps USING(ts_code,trade_time)
            JOIN ds_halt_ticks m ON t.ts_code=m.ts_code
                AND m.trade_time>t.trade_time-INTERVAL '{freq} minutes' AND m.trade_time<=t.trade_time
            WHERE t.ts_code='300216.SZ' GROUP BY t.ts_code,t.trade_time""")
        if _group(db, "ds_halt_windows") != {"300216.SZ": clocks} or _count(
            db, f"ds_halt_windows WHERE n<>IF(trade_time::TIME=TIME '09:30',1,{freq})"
        ):
            raise ValueError("停牌重算需要完整的原生粗频与一分钟窗口")
        result["halted_windows"] = db.execute("""SELECT strftime(trade_time,'%H:%M:%S'),
            old_vol,old_amount,vol,amount FROM ds_halt_windows ORDER BY trade_time""").fetchall()
        db.execute("""UPDATE target_filtered t SET open=w.open,high=w.high,low=w.low,
            close=w.close,vol=w.vol,amount=w.amount FROM ds_halt_windows w
            WHERE t.ts_code=w.ts_code AND t.trade_time=w.trade_time""")

    def _zero_inputs(self, versions, result):
        db = self.db
        db.execute("""CREATE OR REPLACE TEMP TABLE ds_zero AS
            SELECT ts_code,trade_time,vol,amount FROM target_filtered
            SEMI JOIN ds_gaps USING(ts_code,trade_time)
            WHERE least(open,high,low,close)=0
            AND open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND close IS NOT NULL""")
        result["corrected_zero"] = _group(db, "ds_zero")
        if self.batch.monthly and self.day == "2015-07-08":
            self._halted_july_inputs(versions, result)
            return
        if not result["corrected_zero"]:
            db.execute(
                "CREATE OR REPLACE TEMP TABLE one_minute_filtered AS SELECT * FROM target_filtered WHERE false"
            )
            self.one_ready = False
            return
        if not self.zero_rows_ready:
            if self.batch.monthly and self.day in _DAILY_OPENINGS:
                reference = _DAILY_OPENINGS[self.day]
                if reference["code"] not in result["corrected_zero"]:
                    raise ValueError("零价修正股票与日线开盘清单不符")
                daily = paths.silver_stock_daily_path(self.batch.lake, self.day)
                opening = db.execute(
                    f"SELECT open FROM {_read(daily)} WHERE trade_date=?::DATE AND ts_code=?",
                    [self.day, reference["code"]],
                ).fetchall()
                if opening != [(reference["price"],)]:
                    raise ValueError("零价修正日线开盘价与核准依据不符")
            self._one_minute(versions)
            db.execute(
                f"""CREATE OR REPLACE TEMP TABLE ds_complete_ticks AS
                SELECT * FROM one_minute_filtered a
                WHERE NOT {core_bad("a")} AND low>0 AND amount>=0 AND isfinite(amount)
                AND NOT EXISTS (SELECT 1 FROM ds_stops s WHERE s.suspend_type='S'
                    AND s.ts_code IN (a.ts_code,a.source_ts_code))
                QUALIFY count(*) OVER (PARTITION BY ts_code)=?""",
                [len(source.expected_clocks(1))],
            )
            self.zero_rows_ready = True
        versions[str(paths.raw_stk_mins_path(self.batch.lake, 1, self.day))] = self.one
        if self.one_candidate:
            result["minute_parent"] = self.one_candidate[1]
        db.execute("""CREATE OR REPLACE TEMP TABLE one_minute_filtered AS
            SELECT * FROM ds_complete_ticks SEMI JOIN ds_zero USING(ts_code)""")
        self.one_ready = False
        if _count(db, "ds_zero ANTI JOIN one_minute_filtered USING(ts_code)"):
            raise ValueError("零价修正缺完整一分钟来源或停牌待核")

    def build(
        self,
        freq,
        cancel,
        *,
        pages=(),
        aggregate=False,
        correct_open=False,
        correct_zero=False,
        supplement=None,
    ):
        if freq not in recovery.FREQS:
            raise ValueError("不支持该分钟周期")
        db, day = self.db, self.day
        if self.pilot:
            pages = self.pilot.units[day, freq]
        cancel()
        monthly = self.batch.monthly
        if monthly:
            pointer = self.directory / str(freq) / "latest.json"
            if pointer.exists():
                current = work.read_json(pointer)
                base = pointer.parent / current["input"]
                if any(
                    (base / layer / "file.json").exists() for layer in ("raw", "silver")
                ):
                    saved = work.read_json(base / "result.json")
                    work.require_confirmation(saved, current["digest"])
                    return dict(saved, skipped=True)
        token = candidate_token(
            day,
            self.entry,
            freq,
            aggregate,
            pages,
            self.pilot,
            monthly=monthly,
            correct_open=correct_open,
            correct_zero=correct_zero,
            supplement=supplement,
        )
        if supplement and (
            not pointer.exists()
            or (current["input"] != token and current != supplement["prior"])
        ):
            raise ValueError("补充名单的原候选已变化")
        folder = self.directory / str(freq) / token
        state = folder / "result.json"
        if state.exists():
            result = work.read_json(state)
            if result["input"] != token:
                raise ValueError("分钟范围已变")
            work.unchanged(result["versions"])
            if any(
                work.io._identity(Path(p)) != v for p, v in result["snapshots"].items()
            ):
                self._references(bse_supplement(day, freq, pages, supplement))
                if result["reference"] != self.reference:
                    raise ValueError("当日有效身份、上市区间或停牌已变化")
            return dict(result, skipped=True)
        versions = {}
        result = {
            "day": day,
            "freq": freq,
            "input": token,
            "frozen": self.entry["frozen"],
            "versions": versions,
            "snapshots": {},
            "added": {},
            "missing": {},
            "conflicts": [],
            "candidates": {},
            "pending": 0,
            "rows": 0,
        }
        result.update(pages=list(pages), aggregate=aggregate)
        if supplement:
            result["supplement"] = supplement
        if correct_open:
            result["correct_open"] = True
        if correct_zero:
            result["correct_zero"] = True

        def finish(status):
            work.unchanged({**versions, **result["snapshots"]})
            result.update(
                status=status,
                pending=sum(map(len, result["missing"].values()))
                + len(result["conflicts"])
                + int(status in ("missing_silver", "missing_raw")),
                file_bytes=sum(v[2] for v in versions.values() if v),
            )
            work.checkpoint(state, result)
            return result

        if (
            not self.correction_code
            and not set(self.entry["impact"]["codes"]) - work.FROZEN
        ):
            return finish("frozen_only")
        self._references(bse_supplement(day, freq, pages, supplement))
        versions.update(self.sources)
        result.update(
            aliases=self.aliases,
            reference=self.reference,
            snapshots=self.snapshots,
            conflicts=self.conflicts,
        )
        if not self.aliases:
            return finish("conflict")
        target = paths.silver_stk_mins_path(self.batch.lake, freq, day)
        versions[str(target)] = before = work.io._identity(target)
        if not before:
            return finish("missing_silver")
        old_table = "pilot_old" if self.pilot or monthly else "ds_old"
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE {old_table} AS SELECT * FROM {_read(target)}"
        )
        if self.pilot or monthly:
            result["excluded_post_close"] = _pilot_session(
                db, day, freq, monthly=monthly
            )
            if monthly:
                result["excluded_keys"] = _group(db, "pilot_tail")
                result["monthly"] = True
        old = _silver_checks(db, "ds_old", day, freq)
        db.execute(
            """CREATE OR REPLACE TEMP TABLE ds_gaps AS
            SELECT ts_code,trade_time FROM (SELECT DISTINCT latest_ts_code ts_code FROM ds_alias)
            CROSS JOIN (SELECT ?::DATE + unnest(?::TIME[]) trade_time)
            ANTI JOIN ds_old USING(ts_code,trade_time)""",
            [day, sorted(source.expected_clocks(freq))],
        )
        result.update(old=old, missing=_group(db, "ds_gaps"))
        if monthly:
            result["required"] = result["missing"]
            if not result["missing"]:
                result["unchanged_counts"] = [
                    old,
                    _count(db, "(SELECT DISTINCT ts_code FROM ds_old)"),
                ]
        if not result["missing"] and not (monthly and pages):
            return finish("conflict" if self.conflicts else "covered")
        result["prod_empty_known"] = day == "2025-04-07"
        result["bse_unresolved"] = day == "2024-11-28" and any(
            k.endswith(".BJ") for k in result["missing"]
        )
        cancel()
        raw = paths.raw_stk_mins_path(self.batch.lake, freq, day)
        versions[str(raw)] = work.io._identity(raw)
        if not versions[str(raw)]:
            return finish("missing_raw")
        if freq == 1 and self.one and not pages:
            if versions[str(raw)] != self.one:
                raise ValueError("一分钟来源换版")
            native = "ds_native_1"
        elif pages or (freq != 1 and aggregate):
            db.execute(
                f"CREATE OR REPLACE TEMP TABLE ds_raw_old AS SELECT * FROM {_read(raw)}"
            )
            raw_checks = inspect_relation(db, "ds_raw_old", freq, day)
            if self.pilot or monthly:
                result["raw_old"] = raw_checks["rows"]
            native = f"ds_native_{freq}"
            db.execute(f"""CREATE OR REPLACE TEMP TABLE {native} AS SELECT * FROM ds_raw_old r
                SEMI JOIN ds_alias a ON r.ts_code=a.source_ts_code""")
        else:
            native = self._load_raw(freq, raw)
        if freq == 1:
            self.one = versions[str(raw)]
            self.one_ready = False
        if pages or (freq != 1 and aggregate):
            db.execute(
                "CREATE OR REPLACE TEMP TABLE ds_raw_add AS SELECT * FROM ds_raw_old WHERE false"
            )
            if pages:
                self._include_pages(native, pages, versions, result, cancel)
            if freq != 1 and aggregate:
                self._one_minute(versions)
                if self.one_candidate:
                    result["minute_parent"] = self.one_candidate[1]
                if self.one:
                    self._aggregate(native, result)
            if _count(db, "ds_raw_add"):
                cancel()
                native = self._raw_candidate(folder, native, versions, result)
                if monthly and freq == 1:
                    db.execute(
                        "CREATE OR REPLACE TEMP TABLE ds_native_1 AS SELECT * FROM ds_combined"
                    )
                    self.one_candidate = (
                        result["candidates"]["raw"],
                        result["raw_sha256"],
                    )
        _base(db, day, native, "target", freq == 1)
        if correct_open:
            self._opening_inputs(versions, result)
        elif correct_zero:
            self._zero_inputs(versions, result)
        elif freq != 1 and not aggregate:
            self.one_ready = False
            db.execute(
                "CREATE OR REPLACE TEMP TABLE one_minute_filtered AS SELECT * FROM target_filtered WHERE false"
            )
        counts = _finish(db, freq)
        rule = zero_rule(day, freq) if correct_zero and monthly else {}
        if "retain_native_turnover" in rule:
            _retain_hour_turnover(db, result)
        if "opening_in_first_bar" in rule and _verify_opening_bucket(db, freq):
            db.execute("""UPDATE silver_final_rows SET vol=0, amount=0
                WHERE ts_code='002504.SZ' AND trade_time=TIMESTAMP '2015-09-23 09:30'""")
            result.update(rule)
        if "flat_opening_prices" in rule:
            _apply_opening_prices(db, result, rule)
        zero_totals = "s" if rule else "c"
        if correct_zero and (
            counts["missing_source_fallback_row_count"]
            or counts["recomputed_row_count"] != _count(db, "ds_zero")
            or _count(
                db,
                f"""ds_zero z LEFT JOIN coarse_recomputed_rows c USING(ts_code,trade_time)
                {"LEFT JOIN silver_final_rows s USING(ts_code,trade_time)" if rule else ""}
                WHERE c.one_minute_row_count IS DISTINCT FROM
                    CASE WHEN z.trade_time::TIME=TIME '09:30:00' THEN 1 ELSE {freq} END
                OR z.vol IS DISTINCT FROM {zero_totals}.vol
                OR z.amount IS DISTINCT FROM {zero_totals}.amount""",
            )
        ):
            raise ValueError("零价修正时点、分钟条数或量额不符")
        if correct_open and (
            counts["missing_source_fallback_row_count"]
            or counts["recomputed_row_count"] != len(result["corrected_open"])
        ):
            raise ValueError("开盘修正不得填缺或重算其他时点")
        db.execute("""CREATE OR REPLACE TEMP TABLE ds_add AS SELECT r.* FROM silver_final_rows r
            SEMI JOIN ds_gaps USING(ts_code,trade_time)""")
        added = _count(db, "ds_add")
        result.update(
            added=_group(db, "ds_add"),
            rows=added,
            normalization=counts,
            missing=_group(
                db, "(SELECT * FROM ds_gaps ANTI JOIN ds_add USING(ts_code,trade_time))"
            ),
        )
        if monthly and not result["required"] and not result["candidates"]:
            return finish("conflict" if self.conflicts else "covered")
        if added:
            cancel()
            db.execute(
                "CREATE OR REPLACE TEMP VIEW ds_final AS SELECT * FROM ds_old UNION ALL SELECT * FROM ds_add"
            )
            candidate = _decode(db, folder / "silver", "ds_final")
            if _silver_checks(db, "ds_decoded", day, freq) != old + added:
                raise ValueError("分钟候选增量不符")
            if _count(
                db,
                "ds_add WHERE ts_code IN ("
                + ",".join(map(sql.duckdb_string, work.FROZEN))
                + ")",
            ):
                raise ValueError("冻结股不得变更")
            result["checks"] = dict.fromkeys(SILVER_STK_MINS_CHECK_NAMES, 0)
            result["candidates"]["silver"] = str(candidate)
            versions[str(candidate)] = work.files.required_version(candidate)
            result["silver_sha256"] = work.io._digest(candidate)
            if monthly:
                actual = dict(
                    db.execute(
                        "SELECT ts_code,count(*) FROM ds_decoded GROUP BY ts_code"
                    ).fetchall()
                )
                expected = {
                    r[0]
                    for r in db.execute("SELECT ts_code FROM ds_daily_codes").fetchall()
                }
                result["coverage"] = dict(
                    stock_minute_coverage(expected, actual, freq),
                    inputs={
                        "silver_stock_daily": version_string(self.entry["version"])
                    },
                )
        if result["missing"] or self.conflicts:
            result["prod_empty_known"] = day == "2025-04-07"
            result["bse_unresolved"] = day == "2024-11-28" and any(
                k.endswith(".BJ") for k in result["missing"]
            )
            return finish("partial" if added else "unresolved")
        if day == "2024-11-28":
            result["bse_unresolved"] = False
        return finish("candidate")

    def _aggregate(self, native, result):
        from orchestrator.defs.bootstrap.stk_mins_gap_aggregation import (
            calculate_missing_windows,
        )

        db = self.db
        freq = result["freq"]
        db.execute(
            """CREATE OR REPLACE TEMP TABLE one AS SELECT n.*,a.latest_ts_code
            FROM ds_native_1 n JOIN ds_alias a ON n.ts_code=a.source_ts_code
            WHERE n.trade_time::TIME IN (SELECT unnest(?::TIME[]))""",
            [sorted(source.expected_clocks(1))],
        )
        db.execute(
            f"""CREATE OR REPLACE TEMP TABLE missing AS
            WITH complete AS (SELECT latest_ts_code,min(ts_code) one_code FROM one
                GROUP BY latest_ts_code HAVING count(DISTINCT ts_code)=1
                AND count(*)=count(DISTINCT trade_time) AND count(*)=?
                AND countif({core_bad()} OR NOT isfinite(amount) OR (vol=0 AND amount<>0))=0),
            known AS (SELECT a.latest_ts_code,r.trade_time FROM
                (SELECT * FROM {native} UNION ALL SELECT * FROM ds_raw_add) r
                JOIN ds_alias a ON a.source_ts_code=r.ts_code)
            SELECT g.ts_code AS scope_id,g.ts_code AS latest_ts_code,c.one_code,{freq} AS freq,g.trade_time
            FROM ds_gaps g JOIN complete c ON c.latest_ts_code=g.ts_code
            ANTI JOIN known k ON k.latest_ts_code=g.ts_code AND k.trade_time=g.trade_time""",
            [len(source.expected_clocks(1))],
        )
        if not _count(db, "missing"):
            return
        for table in ("calculated", "additions"):
            db.execute(f"DROP TABLE IF EXISTS temp.{table}")
        calculate_missing_windows(db)
        db.execute("INSERT INTO ds_raw_add SELECT * FROM additions")
        result["derived"] = _group(db, "additions")
        result["parents"] = dict(
            db.execute("""SELECT ts_code,list(strftime(trade_time,'%H:%M:%S') ORDER BY trade_time)
           FROM one SEMI JOIN missing m ON m.one_code=one.ts_code AND ((m.trade_time::TIME=TIME '09:30:00'
           AND one.trade_time=m.trade_time) OR (m.trade_time::TIME<>TIME '09:30:00'
           AND one.trade_time>m.trade_time-m.freq*INTERVAL '1 minute' AND one.trade_time<=m.trade_time))
           GROUP BY ts_code""").fetchall()
        )

    def _include_pages(self, native, pages, versions, result, cancel):
        db = self.db
        freq = result["freq"]
        cancel()
        for page in pages:
            path = Path(page["path"])
            codes = page["sources"] if "sources" in page else [page["source"]]
            if (
                not set(codes) <= {a for group in self.aliases.values() for a in group}
                or page["freq"] != freq
            ):
                raise ValueError("源页范围错误")
            if self.pilot or self.cache:
                continue
            versions[str(path)] = work.files.required_version(path)
            if work.io._digest(path) != page["sha256"]:
                raise ValueError("源页摘要不符")
        gaps = "ds_gaps"
        if self.pilot:
            inputs = [self.pilot.relation(db, pages, versions)]
            gaps = "pilot_raw_gaps"
            db.execute(
                """CREATE OR REPLACE TEMP TABLE pilot_raw_gaps AS
                SELECT * FROM ds_gaps UNION ALL
                SELECT '920680.BJ', ?::DATE + unnest(?::TIME[])""",
                [self.day, _pilot_tail_clocks(freq)],
            )
        else:
            if self.batch.monthly:
                gaps = "monthly_raw_gaps"
                db.execute(
                    """CREATE OR REPLACE TEMP TABLE monthly_raw_gaps AS
                    SELECT ts_code,?::DATE + t AS trade_time FROM ds_codes
                    CROSS JOIN unnest(?::TIME[]) u(t)
                    UNION ALL SELECT ts_code,?::DATE + t FROM ds_codes
                    CROSS JOIN unnest(?::TIME[]) u(t) WHERE ends_with(ts_code,'.BJ')""",
                    [
                        self.day,
                        sorted(source.expected_clocks(freq)),
                        self.day,
                        _pilot_tail_clocks(freq),
                    ],
                )
            inputs = []
            for page in pages:
                codes = page["sources"] if "sources" in page else [page["source"]]
                inputs.append(
                    "SELECT * FROM "
                    + _read(
                        self.cache.select(db, page, self.day, versions, cancel)
                        if self.cache
                        else Path(page["path"])
                    )
                    + " WHERE ts_code IN ("
                    + ",".join(map(sql.duckdb_string, codes))
                    + ")"
                )
        db.execute(f"""CREATE OR REPLACE TEMP TABLE ds_from_page AS
            SELECT DISTINCT r.*,a.latest_ts_code FROM ({" UNION ALL ".join(inputs)}) r
            JOIN ds_alias a ON r.ts_code=a.source_ts_code JOIN {gaps} g
            ON g.ts_code=a.latest_ts_code AND g.trade_time=r.trade_time
            WHERE r.freq={freq} AND NOT EXISTS(SELECT 1 FROM {native} n JOIN ds_alias b
                ON n.ts_code=b.source_ts_code WHERE a.latest_ts_code=b.latest_ts_code AND n.trade_time=r.trade_time)""")
        if not _count(db, "ds_from_page"):
            return
        if _count(
            db,
            """(SELECT latest_ts_code,trade_time FROM ds_from_page GROUP BY ALL
            HAVING count(DISTINCT(open,high,low,close,vol,amount,vwap,exchange))>1)""",
        ):
            raise ValueError("有效来源别名冲突")
        if self.batch.monthly and self.day == "2023-07-11":
            _isolate_july_tail(db, result)
        db.execute("""CREATE OR REPLACE TEMP TABLE ds_raw_add AS SELECT * EXCLUDE(latest_ts_code)
            FROM ds_from_page QUALIFY row_number() OVER(PARTITION BY latest_ts_code,trade_time ORDER BY ts_code)=1""")

    def _raw_candidate(self, folder, native, versions, result):
        db, freq = self.db, result["freq"]
        inspect_relation(db, "ds_raw_add", freq, self.day)
        db.execute(
            "CREATE OR REPLACE TEMP VIEW ds_raw_final AS SELECT * FROM ds_raw_old UNION ALL SELECT * FROM ds_raw_add"
        )
        candidate = _decode(db, folder / "raw", "ds_raw_final")
        result["raw_checks"] = inspect_relation(db, "ds_decoded", freq, self.day)
        result["raw_added"] = _group(db, "ds_raw_add")
        if self.batch.monthly:
            stops = paths.silver_stock_suspend_daily_path(self.batch.lake, self.day)
            result["raw_comparison"] = _raw_coverage(
                db, freq, result["raw_added"], self.snapshots[str(stops)]
            )
        result["candidates"]["raw"] = str(candidate)
        versions[str(candidate)] = work.files.required_version(candidate)
        result["raw_sha256"] = work.io._digest(candidate)
        db.execute(
            f"CREATE OR REPLACE TEMP TABLE ds_combined AS SELECT * FROM {native} UNION ALL SELECT * FROM ds_raw_add"
        )
        return "ds_combined"


def windows(result):
    """Only uncovered keys. Re-plan after applying each earlier source or alias."""
    if result["status"] not in ("partial", "unresolved"):
        return []
    day = result["day"]
    return [
        {
            "day": day,
            "code": code,
            "freq": result["freq"],
            "clocks": keys,
            "aliases": result["aliases"][code],
            "input": result["input"],
            "prod_empty_known": result["prod_empty_known"],
            "fields": list(recovery.COLUMNS),
            "contract": source.SOURCE_RESPONSE_CONTRACT,
            "page_limit": recovery.BUDGET["page_limit"],
            "max_pages": recovery.BUDGET["max_pages"],
        }
        for code, keys in result["missing"].items()
    ]


class PageCache:
    """Use the existing bounded request and page protocol without its historic inventory."""

    def __init__(self, batch):
        self.root = batch.directory / "source"
        self.budget = dict(recovery.BUDGET)
        self.hash = work.digest(
            {
                "operation": batch.operation,
                "parent": work.PARENT_SHA,
                "fields": recovery.COLUMNS,
                "contract": source.SOURCE_RESPONSE_CONTRACT,
                "budget": self.budget,
            }
        )

    def db(self):
        return recovery.connection(self.root, budget=self.budget)

    def state(self, kind, key):
        path = recovery.bounded_path(self.root / kind / (key + ".json"), self.root)
        if not path.exists():
            return None
        data = work.read_json(path)
        if data["plan_hash"] != self.hash:
            raise ValueError("来源合同已变")
        if kind == "pages":
            self._verify(data)
        return data

    def _verify(self, page):
        path = recovery.bounded_path(Path(page["path"]), self.root)
        if (
            tuple(page.get("observed_columns", ())) != recovery.COLUMNS
            or page.get("response_contract") != source.SOURCE_RESPONSE_CONTRACT
            or page["raw_sha256"] != work.io._digest(path.with_name("response.json"))
            or page["sha256"] != work.io._digest(path)
        ):
            raise ValueError("分钟源页或响应合同不符")

    def checkpoint(self, kind, key, **values):
        if kind == "pages":
            values["sha256"] = work.io._digest(Path(values["path"]))
        record = dict(plan_hash=self.hash, **values)
        work.checkpoint(
            recovery.bounded_path(self.root / kind / (key + ".json"), self.root), record
        )
        return record

    def fetch(self, result, window, alias, confirmation, provider, cancelled, report):
        if (
            window not in windows(result)
            or alias not in window["aliases"]
            or alias in work.FROZEN
        ):
            raise ValueError("不在已核实缺项内")
        work.require_confirmation({"window": window, "alias": alias}, confirmation)
        work.unchanged({**result["versions"], **result["snapshots"]})
        cache = source.SourceCache(self, provider, cancelled=cancelled, progress=report)
        day = window["day"]
        files = cache.request(alias, window["freq"], day, day)
        pages = []
        for index, name in enumerate(files):
            page = self.state("pages", Path(name).parent.name)
            request = {
                "ts_code": alias,
                "freq": f"{window['freq']}min",
                "start_date": day + " 09:00:00",
                "end_date": day + " 19:00:00",
                "limit": window["page_limit"],
                "offset": index * window["page_limit"],
            }
            if (
                page["request"] != request
                or page["path"] != name
                or (index == len(files) - 1) != (page["rows"] < window["page_limit"])
            ):
                raise ValueError("分钟缓存分页不连续")
            pages.append(
                {
                    "source": alias,
                    "freq": window["freq"],
                    "path": name,
                    "sha256": page["sha256"],
                    "rows": page["rows"],
                }
            )
        return pages


def prod_pages(
    db, batch, result, resource, confirmation, cancel, *, source_version=None
):
    """A named cursor streams one approved window. Resume after the last sealed key."""
    from orchestrator.defs.prod_db.stk_mins import (
        PROD_STK_MINS_SOURCE_COLUMNS,
        build_prod_stk_mins_remote_query,
    )

    requests = windows(result)
    if not requests or result["day"] == "2025-04-07":
        return []
    if not source_version:
        raise ValueError("需确认生产分钟来源版本")
    work.require_confirmation(
        {"windows": requests, "source_version": source_version}, confirmation
    )
    work.unchanged({**result["versions"], **result["snapshots"]})
    day, freq = result["day"], result["freq"]
    aliases = sorted({a for w in requests for a in w["aliases"]})
    if work.FROZEN.intersection(aliases):
        raise ValueError("冻结股来源不可请求")
    directory = batch.directory / day / "prod_source" / confirmation
    receipt = directory / "pages.json"
    state = (
        work.read_json(receipt)
        if receipt.exists()
        else {
            "source_version": source_version,
            "versions": {},
            "pages": [],
            "after": None,
            "exhausted": False,
        }
    )
    work.unchanged(state["versions"])
    if state["exhausted"]:
        return state["pages"]
    size = max(len(w["clocks"]) for w in requests)
    query = build_prod_stk_mins_remote_query(
        stock_codes=aliases,
        freq=freq,
        start_datetime=day + " 09:30:00",
        end_datetime=day + " 15:00:01",
    )
    scoped = (
        """SELECT r.* FROM ("""
        + query
        + """) r JOIN
        jsonb_to_recordset(%s::jsonb) AS g(aliases text[],clocks time[])
        ON r.ts_code=ANY(g.aliases) AND r.trade_time::time=ANY(g.clocks)"""
    )
    params = [json.dumps(requests)]
    if state["after"]:
        scoped += " WHERE (r.ts_code,r.trade_time)>(%s,%s::timestamp)"
        params.extend(state["after"])
    scoped += " ORDER BY r.freq,r.trade_time::date,r.ts_code,r.trade_time"
    directory.mkdir(parents=True, exist_ok=True)
    select = ", ".join(
        f'unnest(?::{recovery.TYPES[k]}[]) AS "{k}"'
        for k in PROD_STK_MINS_SOURCE_COLUMNS
    )
    cancel()
    with (
        resource.connect_readonly_transaction() as conn,
        conn.cursor(name="stock_minute_gaps") as cursor,
    ):
        cursor.execute(scoped, tuple(params))
        carry = []
        while True:
            cancel()
            rows = cursor.fetchmany(size)
            if carry and rows and carry[0][:3] == rows[0][:3]:
                raise ValueError("生产来源跨批重复主键")
            # Retain the tail until the next key or EOF proves that it is complete.
            block = carry + rows
            if len(rows) == size:
                if len(block) > 1 and block[-1][:3] == block[-2][:3]:
                    raise ValueError("生产来源批尾重复主键")
                carry = block[-1:]
                block = block[:-1]
            else:
                carry = []
                state["exhausted"] = True
            if block:
                db.execute(
                    "CREATE OR REPLACE TEMP TABLE prod_stk_mins_source AS SELECT "
                    + select,
                    [list(col) for col in zip(*block, strict=True)],
                )
                path = directory / f"page-{len(state['pages'])}.parquet"
                db.execute(
                    sql.copy_query_to_parquet(
                        producer._prod_db_raw_stk_mins_output_sql(freq=freq), path
                    )
                )
                inspect_relation(db, _read(path), freq, day)
                state["versions"][str(path)] = work.files.required_version(path)
                state["pages"].append(
                    {
                        "sources": aliases,
                        "freq": freq,
                        "path": str(path),
                        "sha256": work.io._digest(path),
                        "rows": len(block),
                    }
                )
                state["after"] = [block[-1][0], str(block[-1][2])]
            work.checkpoint(receipt, state)
            cancel()
            if state["exhausted"]:
                return state["pages"]
