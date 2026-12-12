"""Approved announcement and 04/05 cases, projected onto isolated typed relations."""

from datetime import date

import pytest

from orchestrator.defs.corrections.stock_daily_trading import SUSPENSIONS
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.stock_daily_universe import stock_daily_universe
from orchestrator.defs.stock_trading_universe import trading_universe_from_relation

# Prior evidence 04. First and last trading dates in the gap, not notice dates.
GAPS = """000693.SZ 20140102 20140109 6
600087.SH 20140102 20140418 71
600385.SH 20140102 20140805 145
601268.SH 20140526 20150520 242
000594.SZ 20140717 20150528 211
000033.SZ 20150521 20170523 490
600656.SH 20150528 20160328 204
300372.SZ 20160906 20170714 206
600806.SH 20170523 20180529 249
600432.SH 20170526 20180529 246
000511.SZ 20170706 20180604 223
002070.SZ 20180515 20190524 251
600401.SH 20180529 20190524 241
600680.SH 20180529 20190522 239
000693.SZ 20180713 20190524 209
002680.SZ 20190315 20191015 142
000939.SZ 20190513 20201104 362
300028.SZ 20190513 20200617 270
300104.SZ 20190513 20200604 261
300216.SZ 20190513 20200804 302
002260.SZ 20190515 20220429 721
002604.SZ 20190515 20200529 255
600074.SH 20190524 20200409 215
300362.SZ 20200513 20210716 289
002711.SZ 20200515 20210601 255
600485.SH 20200515 20210531 254
600677.SH 20200529 20210317 195
600701.SH 20200529 20210312 192
000760.SZ 20200706 20210609 227
300431.SZ 20200708 20200918 53
002359.SZ 20200709 20210609 224
002450.SZ 20200710 20210413 185
600614.SH 20200717 20210601 212
600634.SH 20201209 20210601 115"""


def test_announcement_boundaries_cover_audited_periods():
    cases = [row.split() for row in GAPS.splitlines()]
    assert len(cases) == len(SUSPENSIONS) == 34
    assert sum(int(c[3]) for c in cases) == 7962
    for code, first, last, _ in cases:
        (match,) = [
            p
            for p in SUSPENSIONS
            if p.code == code
            and p.start <= date.fromisoformat(first)
            and p.until > date.fromisoformat(last)
        ]
        assert match.start_notice.startswith("http") and match.end_notice.startswith(
            "http"
        )


@pytest.fixture
def db(tmp_path):
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    ) as connection:
        connection.execute(
            "CREATE TEMP TABLE stops(ts_code VARCHAR, trade_date DATE, suspend_type VARCHAR, suspend_timing VARCHAR)"
        )
        yield connection


def expected(db, day, codes, *, stops=(), mapping=None, common=False):
    db.execute(
        "CREATE OR REPLACE TEMP TABLE life AS SELECT unnest(?::VARCHAR[]) ts_code, DATE '2000-01-01' list_date, NULL::DATE delist_date",
        [codes],
    )
    db.execute("DELETE FROM stops")
    if stops:
        db.executemany(
            "INSERT INTO stops VALUES (?,?,?,?)",
            [(code, day, kind, timing) for code, kind, timing in stops],
        )

    def identity():
        assert mapping is not None, "无关代码不应读取身份快照"
        return mapping

    if common:
        ctes = trading_universe_from_relation(
            trade_date=day,
            lifecycle_sql="SELECT * FROM life",
            suspensions="stops",
            listed_filter="TRUE",
        )
    else:
        ctes = stock_daily_universe(db, day, "SELECT * FROM life", "stops", identity)
    return [
        item[0]
        for item in db.execute(
            f"WITH {ctes} SELECT * FROM expected ORDER BY ts_code"
        ).fetchall()
    ]


@pytest.mark.parametrize(
    "day,retained",
    [
        ("2014-01-02", False),
        ("2014-01-10", True),
        ("2018-07-12", True),
        ("2018-07-13", False),
        ("2019-05-24", False),
        ("2019-05-27", True),
    ],
)
def test_two_disjoint_pauses(db, day, retained):
    assert expected(db, day, ["000693.SZ"]) == (["000693.SZ"] if retained else [])


@pytest.mark.parametrize(
    "day,n,absent,additional",
    [
        ("2014-01-02", 2351, ["000693.SZ", "600087.SH", "600385.SH"], []),
        (
            "2018-08-28",
            3433,
            ["002070.SZ", "600401.SH", "600680.SH", "000693.SZ"],
            ["000979.SZ"],
        ),
    ],
)
def test_historical_universe_exact_members(db, day, n, absent, additional):
    keep = [
        f"{i:06}.SH" for i in range(610000, 610000 + n - len(additional))
    ] + additional
    stops = [("000979.SZ", "S", None)] if additional else []
    assert expected(db, day, keep + absent, stops=stops) == sorted(keep)
    assert expected(db, day, keep + absent, stops=stops, common=True) != sorted(keep)


def test_trading_exceptions_do_not_generalize(db):
    code = "603003.SH"
    both = [(code, "S", None), (code, "R", None)]
    assert expected(db, "2025-06-10", [code], stops=both) == [code]
    assert expected(db, "2025-06-10", [code], stops=both, common=True) == []
    assert expected(db, "2025-06-10", [code], stops=both[1:]) == [code]
    with pytest.raises(ValueError, match="复牌依据"):
        expected(db, "2025-06-10", [code], stops=both[:1])
    # 05 includes 603897.SH on 11-04. Seven synthetic peers verify the same rule.
    others = ["603897.SH", *[f"61900{i}.SH" for i in range(7)]]
    assert (
        expected(
            db,
            "2025-11-04",
            others,
            stops=[(c, k, None) for c in others for k in ("S", "R")],
        )
        == []
    )
    assert expected(
        db, "2018-08-28", ["000979.SZ"], stops=[("000979.SZ", "S", "10:37-")]
    ) == ["000979.SZ"]
    with pytest.raises(ValueError, match="时段"):
        expected(db, "2018-08-28", ["000979.SZ"], stops=[("000979.SZ", "S", "10:00-")])


def test_old_alias_only_when_valid_and_relevant(db):
    code, alias = "920680.BJ", "839680.BJ"
    stop = [(alias, "S", None)]
    mapping = """SELECT '839680.BJ' source_ts_code,'920680.BJ' latest_ts_code,
        DATE '2025-04-30' valid_from, DATE '2025-09-11' valid_to"""
    assert expected(db, "2025-04-30", [code], stops=stop, mapping=mapping) == []
    assert (
        expected(
            db, "2025-04-30", [code], stops=stop + [(code, "S", None)], mapping=mapping
        )
        == []
    )
    assert expected(db, "2025-04-30", [alias], stops=stop) == []
    assert expected(db, "2025-04-30", ["000001.SZ"], stops=stop) == ["000001.SZ"]
    assert expected(db, "2025-09-11", [code], stops=[(code, "R", None)]) == [code]
    for invalid in (
        mapping + " WHERE FALSE",
        mapping + " UNION ALL " + mapping,
        mapping.replace("920680", "920681"),
    ):
        with pytest.raises(ValueError, match="身份映射"):
            expected(db, "2025-04-30", [code], stops=stop, mapping=invalid)
    with pytest.raises(ValueError, match="有效期"):
        expected(db, "2025-09-11", [code], stops=stop, mapping=mapping)
    assert expected(db, "2021-11-12", [code]) == []
    assert expected(db, "2021-11-15", [code]) == [code]
