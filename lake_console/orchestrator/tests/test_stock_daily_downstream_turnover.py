"""Temporary Lake, real SQL and local Dagster. Only PostgreSQL transport is simulated."""

from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import stock_daily_downstream_cli as cli
from orchestrator.defs.bootstrap import stock_daily_downstream_turnover as pilot
from orchestrator.defs.bootstrap.stock_daily_downstream_turnover import (
    events,
    wmt,
    work,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.paths import (
    gold_wealth_market_turnover_path,
    silver_stk_mins_path,
    silver_stock_daily_path,
)

from . import test_stock_daily_history as fixtures
from .test_gold_wealth_market_turnover_prod_core_sync import _FakeCursor

db, lab, instance = fixtures.db, fixtures.lab, fixtures.instance
DAY = "2025-04-03"


def noop():
    pass


def _materialize(instance, asset):
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=dg.AssetKey(asset), partition=DAY)
    )
    return events.materialization_id(
        events.evidence(instance, [DAY], {asset: ()})[asset, DAY]
    )


@pytest.fixture
def sample(lab, instance):
    # Source fields follow SILVER_STK_MINS_SCHEMA and stock_daily_downstream_breadth.prepare.
    # One lot on each exchange at the open. The BSE daily total includes a second
    # lot of 100 shares for CNY 1000 which must be assigned to 15:00 only.
    b = work.Batch(
        lab.root, lab.staging, "stock-daily-downstream-20261212-01", "isolated", (DAY,)
    )
    instance.add_dynamic_partitions(pilot.cn_a_stock_mins_silver_trade_days.name, [DAY])
    day_dir = b.directory / DAY
    daily = silver_stock_daily_path(lab.root, DAY)
    projection = day_dir / "projection.parquet"
    fixtures.write(
        lab.db,
        daily,
        f"""SELECT ts_code, DATE '{DAY}' trade_date, v::DOUBLE vol,v::DOUBLE amount
        FROM (VALUES ('000001.SZ',1),('920001.BJ',2)) t(ts_code,v)""",
    )
    fixtures.write(
        lab.db,
        projection,
        f"""SELECT ts_code,vol>0 has_volume,
         CASE WHEN ends_with(ts_code,'.BJ') THEN vol END bj_vol,
         CASE WHEN ends_with(ts_code,'.BJ') THEN amount END bj_amount
         FROM {read_parquet(daily, hive_partitioning=False)}""",
    )
    entry = {
        "daily_id": _materialize(instance, events.ASSET),
        "version": work.files.required_version(daily),
    }
    for f, n in [(1, 241), (5, 49), (15, 17), (30, 9), (60, 5)]:
        path = silver_stk_mins_path(lab.root, f, DAY)
        fixtures.write(
            lab.db,
            path,
            f"""WITH clocks AS (
           SELECT 0 AS m UNION ALL SELECT i FROM range({f},121,{f}) t(i)
           UNION ALL SELECT i FROM range({210 + f},331,{f}) t(i))
           SELECT ts_code,{f}::INTEGER freq,DATE '{DAY}' trade_date,
             TIMESTAMP '{DAY} 09:30:00'+m*INTERVAL '1 minute' trade_time,
             10::DOUBLE AS open,10::DOUBLE high,10::DOUBLE low,10::DOUBLE AS close,
             IF(m=0,100,0)::DOUBLE vol, IF(m=0,1000,0)::DOUBLE amount,exchange
           FROM clocks CROSS JOIN (VALUES ('000001.SZ','SZSE'),('920001.BJ','BSE')) v(ts_code,exchange)""",
        )
        # Only the upstream producer receipts are substituted; publish events
        # below are actually appended and read back from the temporary instance.
        p = day_dir / "minutes" / str(f)
        work.checkpoint(p / "latest.json", {"input": "seed", "digest": "approved"})
        checks = list(pilot.minutes.SILVER_STK_MINS_CHECK_NAMES)
        state = {
            "status": "promoted",
            "target": str(path),
            "after": work.files.required_version(path),
            "sources": {
                str(daily): entry["version"],
                str(projection): work.files.required_version(projection),
            },
            "result": {
                "input": "approved",
                "daily_id": entry["daily_id"],
                "freq": f,
                "layer": "silver",
                "checks": dict.fromkeys(checks, 0),
                "rows": n * 2,
                "coverage": {"actual_code_count": 2},
            },
        }
        folder = p / "seed" / "silver"
        work.checkpoint(folder / "file.json", state)
        work.checkpoint(
            folder / "events.json",
            {
                "verified": True,
                "missing": [],
                "checks": checks,
                "receipt": work.digest(state),
                "current": _materialize(instance, f"silver_stk_mins_{f}m"),
            },
        )
    target = gold_wealth_market_turnover_path(lab.root, DAY)
    query = wmt.wealth_market_turnover_select_sql(
        source_paths=wmt.wealth_market_turnover_source_paths(lab.root, DAY),
        partition_key=DAY,
    )
    # Intentionally stale business field; all five frequencies must be repaired.
    fixtures.write(
        lab.db,
        target,
        f"SELECT * REPLACE (1::INTEGER AS security_count) FROM ({query})",
    )
    _materialize(instance, pilot.ASSET)

    def start():
        return pilot.Pilot(instance, b, {DAY: entry}, lab.db, noop, lambda _: None)

    return SimpleNamespace(
        batch=b,
        entry=entry,
        start=start,
        target=target,
        folder=day_dir / pilot.ASSET,
        query=query,
    )


def stage(sample, name, resource=None):
    preview = sample.start().execute(name, False, None, resource)
    return sample.start().execute(
        name, True, preview["confirmation"], resource, reviewed=preview["preview"]
    )


def test_turnover_publish_and_resume(sample, lab, instance, monkeypatch):
    with pytest.raises(ValueError, match="三日"):
        pilot.Pilot(
            instance,
            replace(sample.batch, operation="other"),
            {DAY: sample.entry},
            lab.db,
            noop,
            print,
        )
    with pytest.raises(ValueError, match="三日"):
        pilot.Pilot(
            instance, sample.batch, {"2025-04-09": sample.entry}, lab.db, noop, print
        )
    with pytest.raises(ValueError, match="五频"):
        cli.execute(SimpleNamespace(stage="turnover", freq=[1], aggregate=False), noop)
    with pytest.raises(ValueError, match="候选"):
        sample.start().publication()
    preview = sample.start().candidates()
    assert not sample.folder.exists() and set(preview) == {DAY}
    with pytest.raises(ValueError, match="摘要"):
        sample.start().execute("turnover", True, "stale")
    assert stage(sample, "turnover")["rows"] == 5
    candidate = sample.folder / "candidate.parquet"
    source = wmt.wealth_market_turnover_source_paths(lab.root, DAY)
    assert wmt.audit_gold_wealth_market_turnover_recomputed_from_sources(
        connection=lab.db, target_path=candidate, source_paths=source, partition_key=DAY
    ).passed
    # Literal independent expected totals and times.
    rows = wmt.wealth_market_turnover_canonical_rows(connection=lab.db, path=candidate)
    assert [len(rows[f]["points_json"]) for f in (1, 5, 15, 30, 60)] == [
        241,
        49,
        17,
        9,
        5,
    ]
    for row in rows.values():
        assert (
            row["total_amount"] == "3"
            and row["total_vol"] == 300
            and row["security_count"] == 2
        )
        assert row["points_json"][0]["amount"] == "2"
        assert (
            row["points_json"][-1]["amount"] == "1"
            and row["points_json"][-1]["vol"] == 100
        )
    monkeypatch.setattr(pilot, "_calculate", lambda *a: pytest.fail("重复计算"))
    assert stage(sample, "turnover")["total"] == 0
    save = work.checkpoint

    def fail(path, data):
        if path.name == "file.json" and data["status"] == "promoted":
            raise InterruptedError
        save(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(work, "checkpoint", fail)
        with pytest.raises(InterruptedError):
            stage(sample, "publish-turnover")
    assert stage(sample, "publish-turnover")["rows"] == 5
    assert stage(sample, "publish-turnover")["total"] == 0
    with pytest.raises(ValueError, match="未验收"):
        sample.start().serving(None)
    send = instance.report_runless_asset_event

    def crash(event):
        send(event)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(instance, "report_runless_asset_event", crash)
        with pytest.raises(InterruptedError):
            stage(sample, "register-turnover")
    verified = stage(sample, "register-turnover")
    assert verified[DAY][pilot.ASSET]["missing"] == []
    assert stage(sample, "register-turnover") == verified


class Cursor(_FakeCursor):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def executemany(self, sql, params):
        super().executemany(sql, params)
        self.read_back_rows = [
            tuple(getattr(x, "adapted", x) for x in row) for row in params
        ]


class Store:
    def __init__(self, rows):
        self.transport = Cursor(read_back_rows=rows)
        self.stop = False

    def cursor(self):
        return self.transport

    @contextmanager
    def connect(self):
        yield self
        if self.stop:
            self.stop = False
            raise InterruptedError

    @contextmanager
    def connect_readonly(self):
        yield self


@pytest.mark.parametrize("interrupted", [False, True])
def test_first_insert_after_verified_releases(
    request, monkeypatch, lab, instance, interrupted
):
    day = "2024-11-28"
    monkeypatch.setitem(globals(), "DAY", day)
    s = request.getfixturevalue("sample")
    batch = replace(s.batch, monthly=True)
    entry = dict(s.entry, impact={"codes": ["920001.BJ"]})
    # Bind the synthetic upstream proofs to actual monthly input digests.
    for freq in (1, 5, 15, 30, 60):
        base = batch.directory / day / "minutes" / str(freq)
        folder = base / "seed" / "silver"
        record = {
            "day": day,
            "freq": freq,
            "pending": 0,
            "status": "candidate",
            "candidates": {"silver": "used"},
            "rows": 1,
        }
        work.checkpoint(folder.parent / "result.json", record)
        digest = work.digest(record)
        work.checkpoint(base / "latest.json", {"input": "seed", "digest": digest})
        state = work.read_json(folder / "file.json")
        state["result"]["input"] = digest
        work.checkpoint(folder / "file.json", state)
        event = work.read_json(folder / "events.json")
        work.checkpoint(folder / "events.json", dict(event, receipt=work.digest(state)))
    s.start = lambda: pilot.Pilot(instance, batch, {day: entry}, lab.db, noop, print)
    before = pilot._rows(lab.db, read_parquet(s.target, hive_partitioning=False))
    for name in pilot.STAGES[:3]:
        stage(s, name)
    resource = Store([])
    name = "prod-turnover"
    view = s.start().execute(name, False, None, resource)
    assert view["preview"][day]["action"] == "insert"
    for rows in (before[:4], before):
        resource.transport.read_back_rows = rows
        assert stage(s, name, resource)["pending"] == 1
    with pytest.raises(ValueError, match="首次写入"):
        s.start().execute(
            name, True, view["confirmation"], resource, reviewed=view["preview"]
        )
    assert not resource.transport.executemany_calls
    resource.transport.read_back_rows = []
    resource.stop = interrupted
    if interrupted:
        with pytest.raises(InterruptedError):
            stage(s, name, resource)
        assert work.read_json(s.folder / "prod.json")["status"] == "intent"
        assert stage(s, name, resource)["skipped"] == 1
    else:
        resource.transport.execute_calls.clear()
        assert stage(s, name, resource)["rows"] == 5
        # Preview, in-transaction precondition, pre-commit and post-commit reads.
        assert len(resource.transport.execute_calls) == 4
    assert stage(s, name, resource)["total"] == 0
    [(sql, rows)] = resource.transport.executemany_calls
    assert sql == pilot.prod.PROD_CORE_WEALTH_MARKET_TURNOVER_INSERT_SQL
    assert [r[3] for r in rows] == [1, 5, 15, 30, 60]
    assert all("DELETE" not in sql for sql, _ in resource.transport.execute_calls)
    assert work.read_json(s.folder / "prod.json")["rows"] == 5


def test_prod_after_commit_and_conflict(sample, lab):
    data = pilot._rows(lab.db, read_parquet(sample.target, hive_partitioning=False))
    resource = Store(data)
    for name in pilot.STAGES[:3]:
        stage(sample, name)
    resource.transport.read_back_rows = [dict(r, total_vol=987) for r in data]
    with pytest.raises(ValueError, match="均不一致"):
        stage(sample, "prod-turnover", resource)
    resource.transport.read_back_rows = data
    prior = sample.start().execute("prod-turnover", False, None, resource)
    resource.transport.read_back_rows = [dict(r, total_vol=987) for r in data]
    with pytest.raises(ValueError, match="均不一致"):
        sample.start().execute(
            "prod-turnover",
            True,
            prior["confirmation"],
            resource,
            reviewed=prior["preview"],
        )
    assert not resource.transport.executemany_calls
    resource.transport.read_back_rows = data
    resource.stop = True
    with pytest.raises(InterruptedError):
        stage(sample, "prod-turnover", resource)
    assert work.read_json(sample.folder / "prod.json")["status"] == "intent"
    assert stage(sample, "prod-turnover", resource)["skipped"] == 1
    assert work.read_json(sample.folder / "prod.json")["status"] == "verified"
    assert stage(sample, "prod-turnover", resource)["total"] == 0
    assert len(resource.transport.executemany_calls) == 1


def test_reject_changed_source_and_missing_close(sample, lab):
    f = silver_stk_mins_path(lab.root, 60, DAY)
    table = read_parquet(f, hive_partitioning=False)
    lab.db.execute(f"CREATE TEMP TABLE old_bars AS FROM {table}")
    fixtures.write(
        lab.db,
        f,
        "SELECT * FROM old_bars WHERE NOT (ts_code='920001.BJ' AND trade_time::TIME=TIME '15:00:00')",
    )
    with pytest.raises(ValueError, match="变化"):
        sample.start()
    with pytest.raises(ValueError, match="唯一收盘"):
        pilot._calculate(
            lab.db,
            lab.root,
            sample.batch.directory / DAY / "projection.parquet",
            DAY,
            lab.root / "invalid.parquet",
            {},
            noop,
        )


def test_equal_business_rows_do_not_publish(sample, lab):
    fixtures.write(lab.db, sample.target, sample.query)
    before = work.files.required_version(sample.target)
    stage(sample, "turnover")
    assert stage(sample, "publish-turnover")["total"] == 0
    assert stage(sample, "register-turnover") == {}
    assert stage(sample, "prod-turnover", Store([]))["total"] == 0
    assert work.files.required_version(sample.target) == before
