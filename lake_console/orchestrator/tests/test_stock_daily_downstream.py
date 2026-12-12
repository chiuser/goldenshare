"""Use the actual daily producer and Dagster local_temp. No live workspace or quote reads."""

from contextlib import nullcontext
from types import SimpleNamespace

import dagster as dg
import pytest
from sqlalchemy import text

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_downstream_cli as cli
from orchestrator.defs.bootstrap import stock_daily_downstream_clickhouse as ch
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minute_release as release
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.bootstrap import stock_daily_history_plan as plan
from orchestrator.defs.checks import clickhouse_serving_checks as local_checks
from orchestrator.defs.io import stock_silver_publication as io
from orchestrator.defs.jobs import (
    clickhouse_share_fact_market_breadth_update as local_jobs,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource

from . import test_stock_daily_history as fixtures
from .test_prod_clickhouse_market_breadth_batch_sync import (
    _FakeClickHouseClient,
    _FakeClickHouseResource,
)
from .test_stk_mins_gap_recovery import Provider, bars
from .test_stock_daily_history import DAY, ITEM, OP, repair, seed, write

lab, db, instance = fixtures.lab, fixtures.db, fixtures.instance


def noop():
    pass


@pytest.fixture
def prepared(lab, instance, monkeypatch):
    seed(lab)
    source = {
        "operation": lab.directory.name,
        "archive": plan.ARCHIVE_SHA,
        "keys": plan.KEYS_SHA,
        "algorithm": plan.ALGORITHM,
        "facts": plan.VERSION,
        "storage": "storage",
        "months": {"2025-04": {"sha": plan.digest({DAY: ITEM}), "dates": {DAY: 2}}},
    }
    sha = plan.digest(source)
    monkeypatch.setattr(work, "PARENT", OP)
    monkeypatch.setattr(work, "PARENT_SHA", sha)
    plan.save(lab.directory / "plan.json", source)
    r = repair(lab)
    r.plan = sha
    r.publish(OP)
    receipt = work.files.read_receipt(
        lab.staging, work.paths.silver_stock_daily_path(lab.root, DAY), OP, sha, DAY
    )
    pending, _ = events.inspect_events(instance, lab.directory, {DAY: receipt})
    confirmed = events.register(
        instance, lab.directory, {DAY: receipt}, plan.digest(pending), noop
    )
    plan.save(
        lab.directory / "verified.json",
        {"plan": sha, "days": {DAY: confirmed[DAY]["current"]}},
    )
    b = work.Batch(lab.root, lab.staging, "child", "storage", (DAY,))
    view = b.index()
    assert view["days"][DAY]["impact"]["down"] == 2
    assert not b.directory.exists()
    with pytest.raises(ValueError):
        b.prepare("stale")
    token = b.prepare(plan.digest(view))
    return b, token, b.inputs(token)[DAY]


def test_scope_and_input(prepared):
    batch, token, entry = prepared
    assert entry["total"] == 3
    assert work.eligible_assets(
        {"stocks": ["stopped", "active"], "other": ["off"]}, {"active", "calendar"}
    ) == ["stocks"]
    path = batch.directory / DAY / "input.json"
    v = plan.read_json(path)
    v["days"][DAY]["impact"]["codes"][0] = "000001.SZ"
    plan.save(path, v)
    with pytest.raises(ValueError):
        batch.inputs(token)
    with pytest.raises(ValueError):
        batch.prepare(token)


def test_candidate_recovery(tmp_path, monkeypatch):
    target = tmp_path / "old"
    target.write_bytes(b"before")
    directory = tmp_path / "staging"
    directory.mkdir()
    (directory / "candidate.parquet").write_bytes(b"after")
    work.seal_candidate(directory, target, {}, io._identity(target), {"input": "key"})

    def cancel():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        work.promote(directory, target, "key", cancel)
    assert target.read_bytes() == b"before"
    original = work.checkpoint

    def fail(path, state):
        if state["status"] == "promoted":
            raise InterruptedError
        original(path, state)

    monkeypatch.setattr(work, "checkpoint", fail)
    with pytest.raises(InterruptedError):
        work.promote(directory, target, "key", noop)
    assert target.read_bytes() == b"after"
    monkeypatch.setattr(work, "checkpoint", original)
    done = work.promote(directory, target, "key", noop)
    assert done == work.promote(directory, target, "key", noop)
    target.write_bytes(b"third")
    with pytest.raises(ValueError):
        work.promote(directory, target, "key", noop)


def make_gold(lab, *, update=False):
    for asset, fn in gold.QUERY.items():
        n = 3 if update and asset == gold.BREADTH else 1
        relation = (
            f"(SELECT DATE '{DAY}' trade_date,-10::DOUBLE pct_chg FROM range({n}))"
        )
        write(lab.db, gold.TARGET[asset](lab.root, DAY), fn(relation, DAY))


def test_pair_recovery(prepared, lab, monkeypatch):
    b, _, entry = prepared
    make_gold(lab)
    with pytest.raises(ValueError, match="分区"):
        gold.prepare(lab.db, b, DAY, entry, set(), noop)
    calls = []
    real = sql.read_parquet

    def reader(path, **kw):
        calls.append(path)
        return real(path, **kw)

    monkeypatch.setattr(sql, "read_parquet", reader)
    assert gold.prepare(lab.db, b, DAY, entry, {DAY}, noop)["rows"] == 3
    assert calls.count(work.paths.silver_stock_daily_path(b.lake, DAY)) == 1
    assert len(calls) == 5

    def stop():
        if (
            work.read_json(b.directory / DAY / gold.BREADTH / "file.json")["status"]
            == "promoted"
        ):
            raise InterruptedError

    with pytest.raises(InterruptedError):
        gold.promote_pair(b, DAY, entry, stop)
    with pytest.raises(ValueError, match="尚未完成"):
        gold.pair(b, DAY, entry)
    assert gold.prepare(None, b, DAY, entry, {DAY}, noop) == {"skipped": True}
    pair = gold.promote_pair(b, DAY, entry, noop)
    assert len(calls) == 5
    assert pair[gold.BREADTH]["result"]["row"] == {
        "trade_date": DAY,
        "up_count": 0,
        "down_count": 3,
        "flat_count": 0,
        "total_count": 3,
        "red_rate": 0,
    }
    assert pair[gold.DISTRIBUTION]["result"]["row"]["down_7_10_count"] == 3
    assert len(pair[gold.DISTRIBUTION]["result"]["checks"]) == 4


def published(prepared, lab, instance):
    b, token, entry = prepared
    make_gold(lab, update=True)
    gold.prepare(lab.db, b, DAY, entry, {DAY}, noop)
    items = b.inputs(token)
    pending = delivery.publication_view(instance, b, items)
    delivery.publish(instance, b, items, plan.digest(pending), noop, lambda _: None)
    assert gold.pair(b, DAY, entry)[gold.BREADTH]["status"] == "equivalent"
    return b, items


def register(instance, b, items):
    preview = delivery.inspect(instance, b, items)[0]
    return delivery.register(
        instance, b, items, plan.digest(preview), noop, lambda _: None
    )


def test_events_recovery(prepared, lab, instance, monkeypatch):
    b, items = published(prepared, lab, instance)
    submit = instance.report_runless_asset_event
    writes = []

    def crash(event):
        submit(event)
        writes.append(event)
        if len(writes) in (1, 4):
            raise InterruptedError

    monkeypatch.setattr(instance, "report_runless_asset_event", crash)
    for _ in range(2):
        with pytest.raises(InterruptedError):
            register(instance, b, items)
    result = register(instance, b, items)
    assert len(writes) == 10
    assert all(not e["missing"] and e["current"] for e in result[DAY].values())
    assert register(instance, b, items) == result
    assert len(writes) == 10


def test_serving(prepared, lab, instance, monkeypatch):
    b, items = published(prepared, lab, instance)
    with pytest.raises(ValueError, match="登记"):
        ch.preview(instance, b, items, {}, ch.LOCAL)
    register(instance, b, items)
    monkeypatch.setattr(
        ch.serving,
        "fetch_clickhouse_market_breadth_rows_for_partitions",
        lambda client, days: client,
    )
    local = ch.preview(instance, b, items, {ch.LOCAL: {}}, ch.LOCAL)[DAY]
    assert local["action"] == "sync"
    target = {**local["source"]["expected"], "updated_at": "2026-12-11 12:00:00"}
    assert target["down_7_10_count"] == target["down_count"] == 3
    clients = {ch.LOCAL: {DAY: [target]}, ch.PROD: {}}
    assert (
        ch.preview(instance, b, items, clients, ch.LOCAL)[DAY]["action"]
        == "evidence_pending"
    )
    assert (
        ch.preview(instance, b, items, clients, ch.PROD)[DAY]["action"] == "wait_local"
    )
    prior = dict(target, updated_at="2026-12-10 12:00:00")
    assert (
        ch.classify(ch.PROD, prior, local["source"]["expected"], True, target) == "sync"
    )
    assert (
        ch.classify(ch.PROD, target, local["source"]["expected"], None, target)
        == "evidence_pending"
    )
    with pytest.raises(ValueError, match="行数"):
        ch._row(DAY, {DAY: [prior, target]})
    runs = []
    monkeypatch.setattr(
        instance,
        "get_runs",
        lambda filters, limit: [r for r in runs if filters.tags == r.tags],
    )

    def launch(job, tags):
        assert job == ch.JOBS[ch.LOCAL] and tags["dagster/partition"] == DAY
        runs.append(
            SimpleNamespace(tags=tags, is_finished=False, run_id=str(len(runs)))
        )
        if len(runs) == 1:
            raise TimeoutError
        return runs[-1].run_id

    def advance(item):
        return ch.advance(instance, launch, b, item, plan.digest(item), noop)

    old = dict(local, before=prior)
    with pytest.raises(TimeoutError):
        advance(old)
    assert advance(local)["status"] == "running"
    runs[0].status = dg.DagsterRunStatus.FAILURE
    runs[0].is_finished = True
    assert advance(local)["status"] == "retry"
    assert advance(local)["status"] == "running"
    runs[1].status = dg.DagsterRunStatus.SUCCESS
    runs[1].is_finished = True
    done = dict(local, before=target, action="verified", proof={"id": 5, "run": "1"})
    assert advance(done) == advance(done)
    assert advance(done)["status"] == "verified" and len(runs) == 2
    with pytest.raises(ValueError, match="上游版本"):
        advance(dict(done, source={}))


class _LocalClient(_FakeClickHouseClient):
    def execute(self, query, params=None, data=None):
        # checks._fetch_clickhouse_rows selects the business columns without updated_at.
        if isinstance(params, dict) and "trade_date" in params:
            assert query.strip().startswith("SELECT ") and "updated_at" not in query
            assert params["trade_date"].isoformat() == DAY
            self.operations.append("select")
            return [r[:-1] for r in self.rows if r[0] == params["trade_date"]]
        return super().execute(query, params, data)


def test_local_native_check_partitions_and_recovery(
    prepared, lab, instance, monkeypatch
):
    """Run the original producer and both native checks against temporary Gold."""
    b, items = published(prepared, lab, instance)
    register(instance, b, items)
    client = _LocalClient([])
    for module in (ch.serving, local_checks):
        monkeypatch.setattr(
            module, "connect_configured_duckdb", lambda: nullcontext(lab.db)
        )
    monkeypatch.setattr(LakeRootResource, "ensure_available_for_run", lambda self: None)
    asset = ch.serving.ch_share_fact_market_breadth_daily
    checks = [
        local_checks.ch_share_fact_market_breadth_contract_check,
        local_checks.ch_share_fact_market_breadth_gold_reconciliation_check,
    ]
    update = local_jobs.clickhouse_share_fact_market_breadth_update_job
    resources = {
        "clickhouse": _FakeClickHouseResource(client),
        "lake_root": LakeRootResource(root_path=str(lab.root)),
        "duckdb": DuckDBResource(),
    }

    def run(job, tags):
        defs = dg.Definitions(
            assets=[asset], asset_checks=checks, jobs=[job], resources=resources
        )
        return defs.resolve_job_def(job.name).execute_in_process(
            instance=instance, partition_key=DAY, tags=tags
        )

    def preview():
        return ch.preview(instance, b, items, {ch.LOCAL: client}, ch.LOCAL)[DAY]

    def submit(name, tags):
        assert name == update.name
        result = run(update, tags)
        assert len(result.get_asset_materialization_events()) == 1
        return result.run_id

    before = preview()
    state = ch.advance(instance, submit, b, before, plan.digest(before), noop)
    original = state["run_id"]
    materialization = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=asset.key, asset_partitions=[DAY]), limit=1
    ).records[0]
    assert materialization.run_id == original
    assert client.rows[0][1:6] == (0, 3, 0, 3, 0.0)
    names = set(ch.CHECKS[ch.LOCAL])

    def assert_partition(run_id):
        evaluations = [
            entry.dagster_event.event_specific_data
            for entry in instance.all_logs(
                run_id, of_type=dg.DagsterEventType.ASSET_CHECK_EVALUATION
            )
        ]
        assert len(evaluations) == 2 and {e.check_name for e in evaluations} == names
        for e in evaluations:
            assert e.partition == DAY and e.blocking and e.passed
            assert (
                e.target_materialization_data.storage_id == materialization.storage_id
            )
            assert e.target_materialization_data.run_id == original
        with instance.event_log_storage.index_connection() as connection:
            rows = connection.execute(
                text(
                    "SELECT check_name, partition, materialization_event_storage_id "
                    "FROM asset_check_executions WHERE run_id = :run"
                ),
                {"run": run_id},
            ).all()
        assert len(rows) == 2
        assert set(rows) == {(name, DAY, materialization.storage_id) for name in names}
        return {e.check_name: SimpleNamespace(evaluation=e) for e in evaluations}

    assert_partition(original)
    assert asset.partitions_def == cli.cn_a_stock_trade_days
    assert all(check.partitions_def == asset.partitions_def for check in checks)
    refresh = local_jobs.clickhouse_share_fact_market_breadth_check_refresh_job
    assert not refresh.selection.resolve([asset])
    assert (
        refresh.config.partitions_def == refresh.partitions_def == asset.partitions_def
    )
    client.operations.clear()
    result = run(refresh, {})
    assert not result.get_asset_materialization_events()
    assert client.operations == ["select"] * 6
    records = assert_partition(result.run_id)
    name = checks[0].check_key.name
    good = records[name].evaluation
    for change in (
        {"partition": None},
        {"partition": "2025-04-03"},
        {"passed": False},
        {"target_materialization_data": SimpleNamespace(storage_id=-1)},
    ):
        # Mutate one check only. The other successful check cannot mask a bad binding.
        bad = SimpleNamespace(
            **{
                "partition": good.partition,
                "passed": good.passed,
                "blocking": good.blocking,
                "target_materialization_data": good.target_materialization_data,
                **change,
            }
        )
        bundle = SimpleNamespace(
            materialization=materialization,
            checks={**records, name: SimpleNamespace(evaluation=bad)},
        )
        assert ch._proof(ch.LOCAL, DAY, bundle) is None
    after = preview()
    assert after["proof"] == {"id": materialization.storage_id, "run": original}
    assert after["action"] == "verified"
    for _ in range(2):
        done = ch.advance(instance, pytest.fail, b, after, plan.digest(after), noop)
        assert done["status"] == "verified" and done["run_id"] == original


def minute_setup(prepared, lab):
    b, _, entry = prepared
    make_gold(lab)
    gold.prepare(lab.db, b, DAY, entry, {DAY}, noop)
    # Historical code is valid until the exclusive alias end; 000002.SZ is now delisted.
    write(
        lab.db,
        work.paths.silver_stock_identity_map_path(b.lake),
        """SELECT * FROM (VALUES
        ('000002.SZ','000012.SZ',DATE '2014-01-01',DATE '2025-04-08'),
        ('000002.SZ','000002.SZ',DATE '2025-04-08',NULL),
        ('000003.SZ','000003.SZ',DATE '2014-01-01',NULL)
        ) v(latest_ts_code,source_ts_code,valid_from,valid_to)""",
    )
    return b, entry


def raw_sql(freq, code="000012.SZ", clock="09:30:00"):
    return f"""SELECT '{code}' ts_code,{freq}::INTEGER freq,TIMESTAMP '{DAY} {clock}' trade_time,
        10::DOUBLE AS open,11::DOUBLE AS close,11::DOUBLE high,10::DOUBLE low,
        100::BIGINT vol,1050::DOUBLE amount,'SZSE' exchange,10.5::DOUBLE vwap"""


def minute_files(lab, freq, query, code="000001.SZ", clock="09:30:00"):
    write(lab.db, work.paths.raw_stk_mins_path(lab.root, freq, DAY), query)
    write(
        lab.db,
        work.paths.silver_stk_mins_path(lab.root, freq, DAY),
        f"""SELECT ts_code,freq,DATE '{DAY}' trade_date,
        trade_time,open,high,low,close,vol::DOUBLE vol,amount,exchange FROM ({raw_sql(freq, code, clock)})""",
    )


def test_minutes(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    minute_files(
        lab, 1, raw_sql(1) + " UNION ALL " + raw_sql(1, "000002.SZ", "09:31:00")
    )
    day = minutes.MinuteDay(lab.db, b, DAY, entry)
    result = day.build(1, noop)
    assert result["added"] == {"000002.SZ": ["09:30:00"]}
    assert (
        result["pending"] == 481
        and result["status"] == "partial"
        and result["prod_empty_known"]
    )
    assert len(result["checks"]) == 4 and "raw" not in result["candidates"]
    assert minutes.MinuteDay(None, b, DAY, entry).build(1, noop)["skipped"]
    page = lab.staging / "page.parquet"
    write(
        lab.db,
        page,
        raw_sql(1, "000003.SZ", "09:31:00")
        + " UNION ALL "
        + raw_sql(1, "000003.SZ", "15:05:00"),
    )
    pages = [
        {
            "source": "000003.SZ",
            "freq": 1,
            "path": str(page),
            "sha256": work.io._digest(page),
        }
    ]
    updated = day.build(1, noop, pages=pages)
    assert updated["raw_added"] == {"000003.SZ": ["09:31:00"]}
    assert updated["pending"] == 480 and updated["raw_checks"]["rows"] == 3
    assert updated["added"]["000003.SZ"] == ["09:31:00"]
    assert day.build(5, noop)["status"] == "missing_silver"
    frozen = sorted(work.FROZEN)
    limited = dict(entry, impact={"codes": frozen}, frozen=frozen)
    assert (
        minutes.MinuteDay(None, b, DAY, limited).build(5, noop)["status"]
        == "frozen_only"
    )


def test_cached_source(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    minute_files(lab, 30, raw_sql(30))
    day = minutes.MinuteDay(lab.db, b, DAY, entry)
    result = day.build(30, noop)
    cache = minutes.PageCache(b)
    provider = Provider(bars("000003.SZ", DAY))

    def fetch(w, alias):
        return cache.fetch(
            result,
            w,
            alias,
            plan.digest({"window": w, "alias": alias}),
            provider,
            lambda: False,
            lambda _: None,
        )

    first, second = minutes.windows(result)
    assert fetch(first, "000012.SZ")[0]["rows"] == 0
    pages = fetch(second, "000003.SZ")
    assert pages == fetch(second, "000003.SZ") and len(provider.calls) == 2
    assert day.build(30, noop, pages=pages)["pending"] == 8
    with pytest.raises(ValueError):
        fetch(first, "600355.SH")
    from pathlib import Path

    Path(pages[0]["path"]).write_bytes(b"damaged")
    with pytest.raises(ValueError, match="源页"):
        fetch(second, "000003.SZ")


def test_aggregation(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    clocks = sorted(minutes.source.expected_clocks(1))
    data = ",".join("'" + c + "'" for c in clocks)
    bars_query = f"""SELECT r.* REPLACE(DATE '{DAY}'+t::TIME AS trade_time) FROM ({raw_sql(1)}) r,
        unnest([{data}]) u(t)"""
    minute_files(lab, 1, bars_query)
    minute_files(lab, 60, raw_sql(60, "000001.SZ"))
    day = minutes.MinuteDay(lab.db, b, DAY, entry)
    assert day.build(60, noop)["status"] == "unresolved"
    done = day.build(60, noop, aggregate=True)
    assert done["added"] == {
        "000002.SZ": ["09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00"]
    }
    assert lab.db.execute(
        """SELECT vol FROM read_parquet(?,hive_partitioning=false)
        WHERE ts_code='000002.SZ' ORDER BY trade_time""",
        [done["candidates"]["silver"]],
    ).fetchall() == [(100,), (6000,), (6000,), (6000,), (6000,)]
    assert done["parents"]["000012.SZ"] == clocks
    # A native 30-minute open must win over the aggregate, even for an incomplete day.
    minute_files(lab, 30, raw_sql(30).replace("100::BIGINT", "200::BIGINT"))
    partial = day.build(30, noop, aggregate=True)
    assert "09:30:00" not in partial["derived"]["000012.SZ"]
    assert len(partial["derived"]["000012.SZ"]) == 8
    assert lab.db.execute(
        """SELECT vol FROM read_parquet(?,hive_partitioning=false)
        WHERE ts_code='000012.SZ' AND trade_time::TIME=TIME '09:30:00'""",
        [partial["candidates"]["raw"]],
    ).fetchone() == (200,)


def test_blocked_and_frozen(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    minute_files(lab, 5, raw_sql(5) + " UNION ALL " + raw_sql(5, "000003.SZ"))
    write(
        lab.db,
        work.paths.silver_stock_suspend_daily_path(b.lake, DAY),
        f"""
        SELECT '000002.SZ' ts_code,DATE '{DAY}' trade_date,NULL::VARCHAR suspend_timing,'S' suspend_type
        UNION ALL SELECT '000003.SZ', DATE '{DAY}', '10:00-10:30','S' """,
    )
    done = minutes.MinuteDay(lab.db, b, DAY, entry).build(5, noop)
    assert done["conflicts"] == ["000002.SZ"] and done["added"] == {
        "000003.SZ": ["09:30:00"]
    }
    minute_files(lab, 15, raw_sql(15), clock="15:05:00")
    with pytest.raises(ValueError, match="值域"):
        minutes.MinuteDay(lab.db, b, DAY, entry).build(15, noop)


def test_minute_pilot_native_and_session(prepared, lab, monkeypatch):
    b, entry = minute_setup(prepared, lab)
    db = lab.db
    # Synthetic 60m rows. Original 264 BSE stocks have one 15:30 point each
    # in the April pilot. Raw column order follows RAW_STK_MINS_SCHEMA.
    minute_files(lab, 60, raw_sql(60, "000001.SZ", "15:00:00"))
    old = work.paths.silver_stk_mins_path(lab.root, 60, DAY)
    write(
        db,
        old,
        f"""SELECT ts_code, freq, DATE '{DAY}' trade_date,trade_time,open,high,low,close,
            vol::DOUBLE vol,amount,exchange FROM (
            {raw_sql(60, "000001.SZ", "15:00:00")} UNION ALL
            {raw_sql(60, "300344.SZ", "15:00:00")} UNION ALL
            SELECT * EXCLUDE(i) REPLACE((920000+i)::VARCHAR||'.BJ' AS ts_code, 'BSE' AS exchange)
            FROM ({raw_sql(60, "920000.BJ", "15:30:00")}) CROSS JOIN range(264) t(i)
            )""",
    )
    page = lab.staging / "native.parquet"
    write(
        db,
        page,
        (
            raw_sql(60, "920680.BJ", "15:00:00")
            + " UNION ALL "
            + raw_sql(60, "920680.BJ", "15:30:00")
        ).replace("SZSE", "BSE"),
    )
    view = cli._files(b, {DAY: entry}, "minutes", (60,), False)
    targets = view["days"][DAY]["targets"]
    pages = [
        {
            "source": "920680.BJ",
            "freq": 60,
            "path": str(page),
            "sha256": work.io._digest(page),
        }
    ]
    unit = {
        "raw": targets["raw_stk_mins_60m"],
        "silver": targets["silver_stk_mins_60m"],
        "pages": pages,
    }
    manifest = {DAY: {"60": unit}}
    with pytest.raises(ValueError, match="试点范围"):
        minutes.PilotPages(b, view, manifest)
    scope = {"operation": "stock-daily-downstream-20261212-01", "staging": lab.staging}
    with pytest.raises(ValueError, match="试点范围"):
        minutes.PilotPages(
            SimpleNamespace(**scope, dates=("2025-04-09",)), view, manifest
        )
    scope = SimpleNamespace(**scope, dates=(DAY,))
    with pytest.raises(ValueError, match="输入版本"):
        minutes.PilotPages(scope, view, {DAY: {"60": dict(unit, raw=None)}})
    with pytest.raises(ValueError, match="outside"):
        minutes.PilotPages(
            scope,
            view,
            {DAY: {"60": dict(unit, pages=[dict(pages[0], path=str(old))])}},
        )
    with pytest.raises(ValueError, match="值域"):
        minutes.MinuteDay(db, b, DAY, entry).build(60, noop)
    pilot = minutes.PilotPages(scope, view, manifest)
    day = minutes.MinuteDay(db, b, DAY, entry, pilot=pilot)
    day._references()
    # Supply the pilot and frozen identities in this tiny synthetic trading universe.
    db.execute("INSERT INTO ds_tradable VALUES ('920680.BJ'), ('300344.SZ')")
    db.execute(
        "INSERT INTO ds_alias VALUES ('920680.BJ','920680.BJ',DATE '2014-01-01',NULL)"
    )
    day.aliases["920680.BJ"] = ["920680.BJ"]
    with pytest.raises(InterruptedError):
        day.build(60, lambda: (_ for _ in ()).throw(InterruptedError()))
    r = day.build(60, noop)
    assert r["raw_added"] == {"920680.BJ": ["15:00:00", "15:30:00"]}
    assert r["excluded_post_close"] == 264 and r["raw_checks"]["rows"] == 3
    assert r["added"] == {"920680.BJ": ["15:00:00"]}
    assert db.execute(
        """SELECT ts_code, trade_time::TIME::VARCHAR, amount
        FROM read_parquet(?,hive_partitioning=false) ORDER BY ts_code""",
        [r["candidates"]["silver"]],
    ).fetchall() == [
        (k, "15:00:00", 1050.0) for k in ("000001.SZ", "300344.SZ", "920680.BJ")
    ]
    assert work.files.required_version(old) == unit["silver"]["version"]
    db.execute("""CREATE OR REPLACE TEMP TABLE pilot_old AS
        SELECT * FROM pilot_old UNION ALL
        SELECT * REPLACE(TIMESTAMP '2025-04-07 15:30:00' AS trade_time)
        FROM pilot_old WHERE ts_code='300344.SZ'""")
    minutes._pilot_session(db, DAY, 60)
    with pytest.raises(ValueError, match="值域"):
        minutes._silver_checks(db, "ds_old", DAY, 60)
    with pytest.raises(ValueError, match="摘要"):
        minutes.PilotPages(scope, view, manifest).relation(
            db, [dict(pages[0], sha256="invalid")], {}
        )
    monkeypatch.setattr(work.io, "_digest", lambda _: pytest.fail("重复读取已验证缓存"))
    pilot.relation(db, pages, {})
    assert day.build(60, noop)["skipped"]
    page.write_bytes(b"changed page")
    with pytest.raises(ValueError, match="变化"):
        day.build(60, noop)


@pytest.fixture
def minute_batch(prepared, lab, instance, monkeypatch):
    # One frequency in the local instance. Real candidate builder, published daily
    # fixture, clock values from the five 60m session endpoints for this date.
    from dataclasses import replace

    old, token, entry = prepared
    b = replace(old, operation="stock-daily-downstream-20261212-01")
    old.directory.rename(b.directory)
    minute_setup((b, token, entry), lab)
    db = lab.db
    write(
        db,
        work.paths.silver_stock_identity_map_path(b.lake),
        """SELECT ts_code AS latest_ts_code,
        ts_code AS source_ts_code, DATE '2014-01-01' valid_from, NULL::DATE valid_to
        FROM (VALUES ('000002.SZ'),('000003.SZ')) t(ts_code)""",
    )
    clocks = ("09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00")

    def session(code):
        return " UNION ALL ".join(raw_sql(60, code, t) for t in clocks)

    old_rows = session("000001.SZ")
    write(db, work.paths.raw_stk_mins_path(b.lake, 60, DAY), old_rows)
    write(
        db,
        work.paths.silver_stk_mins_path(b.lake, 60, DAY),
        f"""
        SELECT ts_code, freq, DATE '{DAY}' trade_date,trade_time,open,high,low,close,
        vol::DOUBLE vol,amount,exchange FROM ({old_rows} UNION ALL
        SELECT * EXCLUDE(i) REPLACE((920000+i)::VARCHAR||'.BJ' AS ts_code,'BSE' AS exchange)
        FROM ({raw_sql(60, "920000.BJ", "15:30:00")}) CROSS JOIN range(264) t(i))""",
    )
    pages = []
    for code in ("000002.SZ", "000003.SZ"):
        path = b.staging / f"{code}.parquet"
        write(db, path, session(code))
        pages.append(
            {"source": code, "freq": 60, "path": str(path), "sha256": io._digest(path)}
        )
    items = {DAY: entry}
    view = cli._files(b, items, "minutes", (60,), False)
    targets = view["days"][DAY]["targets"]
    manifest = {
        DAY: {
            "60": {
                "raw": targets["raw_stk_mins_60m"],
                "silver": targets["silver_stk_mins_60m"],
                "pages": pages,
            }
        }
    }
    monkeypatch.setattr(release, "MANIFEST", work.digest(manifest))
    monkeypatch.setattr(minutes.recovery, "FREQS", (60,))
    work.checkpoint(
        b.directory / "reviews" / "minutes" / f"pilot-{release.MANIFEST}.json", manifest
    )
    pilot = minutes.PilotPages(b, view, manifest)
    r = minutes.MinuteDay(db, b, DAY, entry, pilot=pilot).build(60, noop)
    assert r["status"] == "candidate" and r["rows"] == 10
    work.checkpoint(
        b.directory / DAY / "minutes" / "60" / "latest.json",
        {"input": r["input"], "digest": work.digest(r)},
    )

    def load():
        return release.Release(instance, b, items, db, noop)

    with pytest.raises(ValueError, match="未登记"):
        load()
    for parts in (
        release.cn_a_stock_mins_trade_days,
        release.cn_a_stock_mins_silver_trade_days,
    ):
        instance.add_dynamic_partitions(parts.name, [DAY])
    return b, items, load


def test_minute_release_resume(minute_batch, instance, monkeypatch):
    b, items, load = minute_batch
    pilot = load()
    view = pilot.publication()
    assert (
        len(view[DAY]) == 2
        and not (pilot.folder(DAY, "raw_stk_mins_60m") / "file.json").exists()
    )
    with pytest.raises(ValueError, match="先发布"):
        pilot.inspect()
    checkpoint = work.checkpoint

    def interrupt(path, state):
        if path.name == "file.json" and state["status"] == "promoted":
            raise InterruptedError
        checkpoint(path, state)

    with monkeypatch.context() as patch:
        patch.setattr(work, "checkpoint", interrupt)
        with pytest.raises(InterruptedError):
            pilot.publish(view, lambda _: None)
    pilot = load()
    assert pilot.publication() == view
    pilot.publish(view, lambda _: None)
    assert load().publication() == {}
    assert cli._summary(b, items)["days"][DAY]["minutes_60"]["status"] == "promoted"
    submit = instance.report_runless_asset_event
    sent = []

    def crash(event):
        submit(event)
        sent.append(event)
        if len(sent) in (1, 4):
            raise InterruptedError

    monkeypatch.setattr(instance, "report_runless_asset_event", crash)

    def register_batch():
        p = load()
        return p.register(work.digest(p.inspect()[0]), lambda _: None)

    for _ in range(2):
        with pytest.raises(InterruptedError):
            register_batch()
    done = register_batch()
    assert register_batch() == done and len(sent) == 9
    assert all(not v["missing"] for v in done[DAY].values())
    assert [events.metadata(event)["dagster/row_count"] for event in sent[:2]] == [
        15,
        15,
    ]
    assert events.metadata(sent[-1])["audit_coverage"]["actual_count"] == 15
    assert cli._summary(b, items)["days"][DAY]["minutes_60"]["status"] == "verified"


def test_minute_release_conflicts(minute_batch, lab, instance):
    b, items, load = minute_batch
    with pytest.raises(ValueError, match="范围"):
        release.Release(instance, b, {"2025-04-09": items[DAY]}, lab.db, noop)
    with pytest.raises(ValueError, match="全部五频"):
        cli.execute(
            SimpleNamespace(stage="publish-minutes", freq=[30], aggregate=False), noop
        )
    p = load()
    instance.report_runless_asset_event(
        events.AssetCheckEvaluation(
            asset_key=dg.AssetKey("raw_stk_mins_60m"),
            partition=DAY,
            check_name="raw_stk_mins_contract_check",
            passed=True,
            blocking=True,
        )
    )
    with pytest.raises(ValueError, match="占用"):
        p.publication()
    (p.folder(DAY, "silver_stk_mins_60m") / "candidate.parquet").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="变化"):
        load()


def test_cli_separate_approvals(prepared, lab, instance, monkeypatch):
    b, token, _ = prepared
    make_gold(lab)
    monkeypatch.setattr(cli.storage, "_storage_identity", lambda _: "storage")
    monkeypatch.setattr(
        cli.storage, "existing_event_instance", lambda **_: nullcontext(instance)
    )
    monkeypatch.setattr(
        cli, "connect_configured_duckdb", lambda **_: nullcontext(lab.db)
    )
    if DAY not in instance.get_dynamic_partitions(cli.cn_a_stock_trade_days.name):
        instance.add_dynamic_partitions(cli.cn_a_stock_trade_days.name, [DAY])
    args = SimpleNamespace(
        operation=b.operation,
        dates=[DAY],
        plan=token,
        stage="gold",
        storage="",
        apply=False,
        environment_reviewed=False,
        confirm=None,
        freq=[1],
        aggregate=False,
    )

    def run():
        if args.apply and args.environment_reviewed:
            args.environment_reviewed = lab.staging / "review.json"
            plan.save(
                args.environment_reviewed,
                {
                    "operation": b.operation,
                    "storage": "storage",
                    "stage": args.stage,
                    "dates": [DAY],
                    "confirmation": args.confirm,
                    "conflicts": [],
                    "active_jobs": ["primary"],
                    "producers": {a: ["primary"] for a in gold.CHECKS},
                },
            )
        return cli.execute(args, noop, lambda _: None)

    view = run()
    assert (
        view["preview"]["candidate_only"]
        and not (b.directory / DAY / gold.BREADTH).exists()
    )
    args.apply = True
    with pytest.raises(ValueError, match="工作区"):
        run()
    args.environment_reviewed = True
    args.confirm = view["confirmation"]
    assert run()["completed"] == 1
    assert run()["skipped"] == 1
    for stage in ("publish", "register"):
        args.stage = stage
        args.apply = False
        args.confirm = run()["confirmation"]
        args.apply = True
        run()
    args.stage = "summary"
    args.apply = False
    assert run()["days"][DAY][gold.DISTRIBUTION] == "verified"
    assert run()["days"][DAY][ch.PROD] == "pending"


def test_prod_cache_and_no_repeat(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    minute_files(lab, 5, raw_sql(5))
    result = minutes.MinuteDay(lab.db, b, DAY, entry).build(5, noop)
    assert minutes.prod_pages(lab.db, b, result, None, None, noop) == []
    # Nine source columns from prod_db/stk_mins.py. Cursor, not a live transaction.
    from datetime import datetime

    other = dict(
        result,
        day="2025-04-08",
        prod_empty_known=False,
        missing={"000003.SZ": ["09:30:00", "09:35:00"]},
    )
    source = SimpleNamespace()
    calls = []

    def row(minute):
        return (
            "000003.SZ",
            5,
            datetime(2025, 4, 8, 9, minute, tzinfo=events.SHANGHAI).replace(
                tzinfo=None
            ),
            10.00001,
            11,
            11,
            10,
            100,
            1050,
        )

    chunks = iter([[row(30), row(35)], None, [row(35)]])

    def fetch(size):
        assert size == 2
        value = next(chunks)
        if value is None:
            raise ConnectionError
        return value

    source.connect_readonly_transaction = lambda: nullcontext(source)
    source.cursor = lambda name: nullcontext(source)
    source.execute = lambda q, args: calls.append((q, args))
    source.fetchmany = fetch
    sha = plan.digest({"windows": minutes.windows(other), "source_version": "source1"})

    def load(provider):
        return minutes.prod_pages(
            lab.db, b, other, provider, sha, noop, source_version="source1"
        )

    with pytest.raises(ConnectionError):
        load(source)
    pages = load(source)
    assert pages == load(None) and len(pages) == 2
    assert len(calls) == 2 and "raw_tushare.stk_mins" in calls[0][0]
    assert calls[1][1][1:] == ("000003.SZ", "2025-04-08 09:30:00")
    assert lab.db.execute(
        "SELECT open,vwap,exchange FROM read_parquet(?)", [pages[0]["path"]]
    ).fetchone() == (10, 10.5, "XSHE")


def test_ledger_guards_and_boundaries(prepared, lab):
    b, _, entry = prepared
    make_gold(lab)
    path = gold.TARGET[gold.BREADTH](b.lake, DAY)
    write(
        lab.db,
        path,
        f"""SELECT DATE '{DAY}' trade_date,0::BIGINT up_count,1::BIGINT down_count,
        0::BIGINT flat_count,1::BIGINT total_count,50::DOUBLE red_rate""",
    )
    with pytest.raises(ValueError, match="红盘率"):
        gold.prepare(lab.db, b, DAY, entry, {DAY}, noop)
    relation = f"(SELECT DATE '{DAY}' trade_date,unnest([-11,-10,-7,-5,-3,0,3,5,7,10,11]) AS pct_chg)"
    row = gold._row(
        lab.db,
        gold.DISTRIBUTION,
        DAY,
        sql.stock_return_distribution_relation(relation, DAY),
    )
    assert list(row.values())[1:] == [1] * 11 + [11]
    assert gold._rate(lab.db, {"up_count": 106, "total_count": 5391}) == 1.97
    with pytest.raises(ValueError):
        gold.prepare(
            lab.db,
            b,
            DAY,
            dict(entry, impact=dict(entry["impact"], codes=["000002.SZ", "000099.SZ"])),
            {DAY},
            noop,
        )


def test_serving_bound_checks_and_two_copies(prepared, lab, instance, monkeypatch):
    b, items = published(prepared, lab, instance)
    register(instance, b, items)
    monkeypatch.setattr(
        ch.serving,
        "fetch_clickhouse_market_breadth_rows_for_partitions",
        lambda client, days: client,
    )
    clients = {ch.LOCAL: {}, ch.PROD: {}}
    item = ch.preview(instance, b, items, clients, ch.LOCAL)[DAY]

    def add_proof(asset):
        key = dg.AssetKey(asset)
        instance.report_runless_asset_event(
            dg.AssetMaterialization(asset_key=key, partition=DAY)
        )
        record = instance.get_latest_materialization_event(key)
        mat = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=key, asset_partitions=[DAY]), limit=1
        ).records[0]
        for name in ch.CHECKS[asset]:
            instance.report_runless_asset_event(
                events.AssetCheckEvaluation(
                    asset_key=key,
                    partition=DAY,
                    check_name=name,
                    passed=True,
                    blocking=True,
                    target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                        storage_id=mat.storage_id,
                        run_id=record.run_id,
                        timestamp=record.timestamp,
                    ),
                )
            )

    correct = dict(item["source"]["expected"], updated_at="2026-12-11 12:00:00")
    clients[ch.LOCAL][DAY] = [correct]
    add_proof(ch.LOCAL)
    assert ch.preview(instance, b, items, clients, ch.PROD)[DAY]["action"] == "sync"
    clients[ch.PROD][DAY] = [correct]
    assert (
        ch.preview(instance, b, items, clients, ch.PROD)[DAY]["action"]
        == "evidence_pending"
    )
    add_proof(ch.PROD)
    matched = ch.preview(instance, b, items, clients, ch.PROD)[DAY]
    assert matched["action"] == "verified"
    assert ch.advance(instance, None, b, matched, plan.digest(matched), noop)[
        "equivalent"
    ]


def test_eligibility_and_changed_projection(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    minute_files(lab, 15, raw_sql(15))
    result = minutes.MinuteDay(lab.db, b, DAY, entry).build(15, noop)
    assert result["status"] == "partial"
    identity = work.paths.silver_stock_identity_map_path(b.lake)
    identity.touch()
    assert minutes.MinuteDay(lab.db, b, DAY, entry).build(15, noop)["skipped"]
    write(
        lab.db,
        work.paths.silver_stock_lifecycle_path(b.lake),
        f"""SELECT printf('%06d.SZ',i) ts_code,
        DATE '2014-01-01' list_date, CASE WHEN i=2 THEN DATE '{DAY}' END delist_date,true is_cny_stock
        FROM range(1,4) t(i)""",
    )
    with pytest.raises(ValueError, match="上市区间"):
        minutes.MinuteDay(lab.db, b, DAY, entry).build(15, noop)
    minute_files(lab, 5, raw_sql(5))
    assert minutes.MinuteDay(lab.db, b, DAY, entry).build(5, noop)["conflicts"] == [
        "000002.SZ"
    ]


def test_duplicate_alias_and_wrong_clock(prepared, lab):
    b, entry = minute_setup(prepared, lab)
    write(
        lab.db,
        work.paths.silver_stock_identity_map_path(b.lake),
        """SELECT * FROM (VALUES
        ('000002.SZ','000012.SZ',DATE '2014-01-01',NULL::DATE),
        ('000002.SZ','000002.SZ',DATE '2014-01-01',NULL::DATE),
        ('000003.SZ','000003.SZ',DATE '2014-01-01',NULL::DATE)
        ) v(latest_ts_code,source_ts_code,valid_from,valid_to)""",
    )
    minute_files(
        lab,
        5,
        raw_sql(5) + " UNION ALL " + raw_sql(5, "000002.SZ").replace("1050", "1500"),
    )
    with pytest.raises(ValueError, match="别名"):
        minutes.MinuteDay(lab.db, b, DAY, entry).build(5, noop)
    minute_files(lab, 60, raw_sql(60, "000001.SZ"))
    path = work.paths.silver_stk_mins_path(b.lake, 60, DAY)
    write(
        lab.db,
        path,
        f"""SELECT ts_code,freq,DATE '{DAY}' trade_date,DATE '{DAY}'+t::TIME trade_time,
        open,high,low,close,vol::DOUBLE vol,amount,exchange FROM ({raw_sql(60, "000002.SZ")}),
        unnest(['09:30','10:30','11:30','14:01','15:00']) u(t)""",
    )
    result = minutes.MinuteDay(lab.db, b, DAY, entry).build(60, noop)
    assert result["missing"]["000002.SZ"] == ["14:00:00"]
