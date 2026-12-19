"""Isolated Raw and Silver replay. Only the calendar clock, readiness events and upstream API are replaced."""
from datetime import datetime
from types import SimpleNamespace

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.assets import adj_factor as assets
from orchestrator.defs.checks import adj_factor_checks as checks
from orchestrator.defs.jobs.stock_adj_factor_update import (
    raw_adj_factor_update_job,
    silver_adj_factor_update_job,
)
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.paths import (
    raw_adj_factor_path,
    silver_adj_factor_path,
    silver_stock_lifecycle_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import (
    DuckDBResource,
    LakeRootResource,
    TushareResource,
)
from orchestrator.defs.sensors import stock_adj_factor_sensor as sensors
from tests.adj_factor_test_support import isolated_factor_duckdb
from tests.test_adj_factor_m4_contracts import (
    _stock_basic_status,
    _stock_lifecycle_status,
)

pytestmark = pytest.mark.usefixtures(isolated_factor_duckdb.__name__)
DAY = "2026-12-18"
CODE = "920097.BJ"


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 19, 9, 35, tzinfo=tz)


def inputs(root, day, listed):
    # Raw and lifecycle schemas in asset_column_schemas.py. First-day keys per repair LLD §§28,31.
    # Other rows are synthetic: an existing value, one IPO tomorrow and one retirement today.
    raw = raw_adj_factor_path(root, day)
    lifecycle = silver_stock_lifecycle_path(root)
    calendar = silver_trade_calendar_path(root)
    for path in (raw, lifecycle, calendar):
        path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(":memory:") as db:
        db.execute(f"""COPY (SELECT 'SSE' exchange,true is_open,DATE '{day}' trade_date)
          TO '{calendar}' (FORMAT PARQUET)""")
        db.execute(f"""COPY (SELECT '000001.SZ' ts_code,'{day.replace("-", "")}' trade_date,
                    2.25::DOUBLE adj_factor) TO '{raw}' (FORMAT PARQUET)""")
        db.execute("CREATE TABLE stocks(code VARCHAR,status VARCHAR,listed DATE,retired DATE)")
        db.executemany("INSERT INTO stocks VALUES (?,?,?,?)", [
            ("000001.SZ", "L", "1991-04-03", None), ("000002.SZ", "D", "2001-01-01", day),
            ("920099.BJ", "L", "2026-12-21", None), *[(code, "L", start, None) for code, start in listed],
        ])
        db.execute(f"""COPY (SELECT code ts_code,left(code,6) symbol,'样本' AS name,
            CASE WHEN ends_with(code,'.BJ') THEN 'BSE' ELSE 'SZSE' END exchange,
            '主板' market,'CNY' curr_type,true is_cny_stock,status list_status,listed list_date,
            retired delist_date FROM stocks) TO '{lifecycle}' (FORMAT PARQUET)""")


@pytest.fixture
def setup_case(tmp_path, monkeypatch):
    root, stage = tmp_path / "lake", tmp_path / "stage"
    stage.mkdir()
    (root / "gold").mkdir(parents=True)
    monkeypatch.setattr(assets, "DEFAULT_LAKE_STAGING_ROOT", str(stage))
    monkeypatch.setattr(sensors, "datetime", Clock)
    monkeypatch.setattr(sensors, "stock_basic_ready_without_freshness", lambda _: _stock_basic_status(ready=True))
    monkeypatch.setattr(sensors, "silver_stock_lifecycle_ready_for_trade_date",
                        lambda _, day: _stock_lifecycle_status(ready=True, materialization_date=day))
    with dg.DagsterInstance.ephemeral() as instance:
        def setup(day=DAY, listed=((CODE, DAY),)):
            inputs(root, day, listed)
            instance.add_dynamic_partitions(cn_a_stock_current_trade_days.name, [day])
            return SimpleNamespace(instance=instance, resources=SimpleNamespace(
                lake_root=LakeRootResource(root_path=str(root)), duckdb=DuckDBResource(),
            ))
        yield setup


def raw_tick(ctx):
    return sensors.raw_adj_factor_update_job_sensor._raw_fn(ctx)


def silver_tick(ctx):
    return sensors.silver_adj_factor_update_job_sensor._raw_fn(ctx)


@pytest.mark.parametrize("day,code", [("2026-12-03", "920319.BJ"), (DAY, CODE)])
def test_ipo_waits_for_raw_instead_of_launching_incomplete_silver(setup_case, day, code):
    ctx = setup_case(day, [(code, day)])
    result = silver_tick(ctx)
    assert not result.run_requests
    assert code in result.skip_reason.skip_message
    request, = raw_tick(ctx).run_requests
    assert request.partition_key == day
    assert request.run_key == f"raw_adj_factor_completion:{day}:1"
    assert raw_tick(ctx).run_requests[0].run_key == request.run_key


def execute(ctx, request, *, raw=True, success=True):
    definitions = dg.Definitions(
        assets=[assets.raw_tushare_adj_factor, assets.silver_adj_factor, dg.AssetSpec("silver_stock_lifecycle")],
        asset_checks=[
            checks.raw_adj_factor_contract_check, checks.raw_adj_factor_key_value_integrity_check,
            checks.raw_adj_factor_partition_allowed_check, checks.silver_adj_factor_contract_check,
            checks.silver_adj_factor_key_value_integrity_check, checks.silver_adj_factor_partition_allowed_check,
            checks.silver_adj_factor_lifecycle_coverage_check,
        ],
        jobs=[raw_adj_factor_update_job, silver_adj_factor_update_job],
        resources={"lake_root": ctx.resources.lake_root, "duckdb": ctx.resources.duckdb,
                   "tushare": TushareResource(token="isolated")},
    )
    job = definitions.resolve_job_def("raw_adj_factor_update_job" if raw else "silver_adj_factor_update_job")
    run = job.execute_in_process(
        instance=ctx.instance, partition_key=request.partition_key, run_config=request.run_config,
        tags={"dagster/run_key": request.run_key}, raise_on_error=success,
    )
    assert run.success == success
    return run


def response(code=CODE, day="20261218", value=1.0):
    return {"ts_code": code, "trade_date": day, "adj_factor": value}


@pytest.fixture
def source(monkeypatch):
    calls, replies = [], []

    def fetch(self, api_name, params, fields):
        assert api_name == "adj_factor"
        assert fields == ("ts_code", "trade_date", "adj_factor")
        assert params == {"ts_code": params["ts_code"], "trade_date": params["trade_date"],
                          "limit": 6000, "offset": 0}
        calls.append((params["ts_code"], params["trade_date"]))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(columns=fields, rows=reply)

    monkeypatch.setattr(TushareResource, "call", fetch)
    return calls, replies


def assert_delivery(result, expected):
    mats = result.get_asset_materialization_events()
    assert len(mats) == 1
    evaluations = result.get_asset_check_evaluations()
    assert len(evaluations) == expected
    assert all(e.passed and e.target_materialization_data.run_id == result.run_id for e in evaluations)


def test_empty_then_complete_and_deliver(setup_case, source):
    from hashlib import sha256

    from orchestrator.defs.daily_data_audit.jobs import _explain_missing_factors

    ctx = setup_case(listed=[(CODE, DAY), ("000003.SZ", "2008-01-02")])
    root = ctx.resources.lake_root.root()
    raw = raw_adj_factor_path(root, DAY)
    original = raw.read_bytes()
    calls, replies = source
    replies.extend([[response("000003.SZ", value=3.25)], []])
    first = execute(ctx, raw_tick(ctx).run_requests[0])
    assert not first.get_asset_materialization_events()
    assert not first.get_asset_check_evaluations()
    assert raw.read_bytes() == original and not silver_tick(ctx).run_requests
    assert not silver_adj_factor_path(root, DAY).exists()
    row = {"scope": {"asset_key": "silver_adj_factor"}, "update": {"status": "overdue", "reason": {}}}
    _explain_missing_factors(ctx.instance, {"rows": [row]}, datetime.fromisoformat(DAY).date())
    assert CODE in row["update"]["reason"]["message"] and row["update"]["status"] == "overdue"
    second, = raw_tick(ctx).run_requests
    assert second.run_key == f"raw_adj_factor_completion:{DAY}:2"
    replies.extend([[response("000003.SZ", value=3.25)], [response()]])
    assert_delivery(execute(ctx, second), 3)
    assert calls == [("000003.SZ", "20261218"), (CODE, "20261218")] * 2
    assert not raw_tick(ctx).run_requests
    silver, = silver_tick(ctx).run_requests
    assert silver.run_key == f"silver_adj_factor_update:{DAY}:{sha256(raw.read_bytes()).hexdigest()}"
    assert_delivery(execute(ctx, silver, raw=False), 4)
    with duckdb.connect(":memory:") as db:
        for path in (raw, silver_adj_factor_path(root, DAY)):
            assert db.execute("""SELECT ts_code,adj_factor FROM read_parquet(?,hive_partitioning=false)
              ORDER BY ts_code""", [str(path)]).fetchall() == [
                ("000001.SZ", 2.25), ("000003.SZ", 3.25), (CODE, 1.0),
            ]
    assert not raw_tick(ctx).run_requests
    assert not silver_tick(ctx).run_requests


@pytest.mark.parametrize("bad", [
    [response(value=0)], [response(value=-1)], [response(value=float("nan"))],
    [response(value=float("inf"))], [response(value=True)], [response(day="20261217")],
    [response(), response()], [response("000001.SZ", value=2.5)], PermissionError("forbidden"),
])
def test_reject_invalid_source_and_stop_retries(setup_case, source, bad):
    ctx = setup_case()
    root = ctx.resources.lake_root.root()
    path = raw_adj_factor_path(root, DAY)
    before = path.read_bytes()
    calls, replies = source
    replies.append(bad)
    run = execute(ctx, raw_tick(ctx).run_requests[0], success=False)
    assert calls == [(CODE, "20261218")]
    assert not run.get_asset_materialization_events()
    assert path.read_bytes() == before
    assert not silver_adj_factor_path(root, DAY).exists()
    for tick in (raw_tick, silver_tick):
        result = tick(ctx)
        assert not result.run_requests
        assert run.run_id in result.skip_reason.skip_message


def test_original_download_uses_day_then_repairs_only_one_code(setup_case, monkeypatch):
    from orchestrator.defs import tushare_api_io

    ctx = setup_case()
    root = ctx.resources.lake_root.root()
    raw = raw_adj_factor_path(root, DAY)
    raw.rename(root.parent / "fixture.parquet")
    monkeypatch.setattr(tushare_api_io, "connect_configured_duckdb", ctx.resources.duckdb.connect)
    calls = []

    def fetch(self, api_name, params, fields):
        calls.append(params)
        assert api_name == "adj_factor"
        return SimpleNamespace(columns=fields, rows=[
            response() if "ts_code" in params else response("000001.SZ", value=2.25),
        ])

    monkeypatch.setattr(TushareResource, "call", fetch)
    request, = raw_tick(ctx).run_requests
    assert request.run_key == f"raw_adj_factor_update:{DAY}" and not request.run_config
    assert_delivery(execute(ctx, request), 3)
    assert not silver_tick(ctx).run_requests
    assert_delivery(execute(ctx, raw_tick(ctx).run_requests[0]), 3)
    assert_delivery(execute(ctx, silver_tick(ctx).run_requests[0], raw=False), 4)
    day = {"trade_date": "20261218", "limit": 6000, "offset": 0}
    assert calls == [day, {**day, "ts_code": CODE}]


@pytest.mark.parametrize("delivered", [True, False])
def test_ten_day_window_uses_only_one_target_for_gap_check(setup_case, monkeypatch, delivered):
    """Synthetic LLD §32.4 sample. Count statements and distinct referenced files, not physical reads."""
    from contextlib import contextmanager
    from time import perf_counter

    ctx = setup_case()
    root = ctx.resources.lake_root.root()
    days = [f"2026-12-{n:02}" for n in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18)]
    ctx.instance.add_dynamic_partitions(cn_a_stock_current_trade_days.name, days[:-1])
    lifecycle, calendar = silver_stock_lifecycle_path(root), silver_trade_calendar_path(root)
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE TABLE calendar AS SELECT 'SSE' exchange,true is_open,unnest(?::DATE[]) trade_date", [days])
        db.execute(f"COPY calendar TO '{calendar}' (FORMAT PARQUET)")
        db.execute(f"""CREATE TABLE stocks AS SELECT
            CASE WHEN i=5583 THEN '{CODE}' ELSE printf('%06d.SZ',i) END ts_code,
            printf('%06d',i) symbol,'样本' AS name,
            CASE WHEN i=5583 THEN 'BSE' ELSE 'SZSE' END exchange,'主板' market,
            'CNY' curr_type,true is_cny_stock,'L' list_status,
            CASE WHEN i=5583 THEN DATE '2026-12-18' ELSE DATE '2026-01-05' END list_date,
            NULL::DATE delist_date FROM range(1,5584) t(i)""")
        db.execute(f"COPY stocks TO '{lifecycle}' (FORMAT PARQUET)")
        for day in days:
            raw, silver = raw_adj_factor_path(root, day), silver_adj_factor_path(root, day)
            raw.parent.mkdir(parents=True, exist_ok=True)
            extra = "" if delivered else f"AND ts_code <> '{CODE}'"
            db.execute(f"""COPY (SELECT ts_code,'{day.replace('-', '')}' trade_date,1.5::DOUBLE adj_factor
                FROM stocks WHERE list_date <= DATE '{day}' {extra}) TO '{raw}' (FORMAT PARQUET)""")
            if day != DAY or delivered:
                silver.parent.mkdir(parents=True, exist_ok=True)
                db.execute(f"""COPY (SELECT ts_code,DATE '{day}' trade_date,1.5::DOUBLE adj_factor
                    FROM stocks WHERE list_date <= DATE '{day}') TO '{silver}' (FORMAT PARQUET)""")

    queries, lookups = [], []
    connect = ctx.resources.duckdb.connect
    lookup = ctx.instance.get_run_records

    class CountSQL:
        def __init__(self, db):
            self.db = db

        def execute(self, sql, *args):
            queries.append((sql, str(args)))
            return self.db.execute(sql, *args)

    @contextmanager
    def counted():
        with connect() as db:
            yield CountSQL(db)

    def records(*, filters, limit):
        lookups.append((filters.job_name, filters.tags, limit))
        return lookup(filters=filters, limit=limit)

    ctx.resources.duckdb = SimpleNamespace(connect=counted)
    monkeypatch.setattr(ctx.instance, "get_run_records", records)
    files = list(root.rglob("*.parquet"))
    for tick in (raw_tick, silver_tick):
        queries.clear()
        lookups.clear()
        start = perf_counter()
        result = tick(ctx)
        elapsed = (perf_counter() - start) * 1000
        used = {p for p in files if any(str(p) in sql or str(p) in args for sql, args in queries)}
        print(tick.__name__, delivered, len(queries), len(used), len(lookups), round(elapsed, 2))
        assert len(lookups) == (0 if delivered else 2)
        assert all(tags == {"dagster/partition": DAY} and limit == 1 for _, tags, limit in lookups)
        assert len([q for q, _ in queries if "ANTI JOIN" in q and "present USING" in q]) == int(not delivered)
        assert len(result.run_requests) == int(tick is raw_tick and not delivered)
        if result.run_requests:
            assert result.run_requests[0].partition_key == DAY
        assert len(result.cursor) < 3000


def test_transient_then_success_after_old_silver_failure(setup_case, source):
    ctx = setup_case("2026-12-03", [("920319.BJ", "2026-12-03")])
    old = dg.RunRequest(partition_key="2026-12-03", run_key="silver_adj_factor_update:2026-12-03")
    failed = execute(ctx, old, raw=False, success=False)
    assert not failed.get_asset_materialization_events()
    assert any("coverage_missing" in str(event.event_specific_data.error) for event in failed.get_step_failure_events())
    calls, replies = source
    replies.extend([TimeoutError(), [response("920319.BJ", "20261203")]])
    first = execute(ctx, raw_tick(ctx).run_requests[0])
    assert not first.get_asset_materialization_events()
    assert not silver_tick(ctx).run_requests
    assert_delivery(execute(ctx, raw_tick(ctx).run_requests[0]), 3)
    new, = silver_tick(ctx).run_requests
    assert new.run_key != old.run_key and new.run_key == silver_tick(ctx).run_requests[0].run_key
    assert_delivery(execute(ctx, new, raw=False), 4)
    assert calls == [("920319.BJ", "20261203")] * 2


def test_complete_day_never_requests_source(setup_case, source, monkeypatch):
    ctx = setup_case(listed=[])
    with monkeypatch.context() as patch:
        def unexpected(*args, **kwargs):
            pytest.fail("Raw should not fetch events for a complete partition")
        patch.setattr(sensors, "stock_basic_ready_without_freshness", unexpected)
        patch.setattr(sensors, "latest_factor_run", unexpected)
        assert not raw_tick(ctx).run_requests
    request, = silver_tick(ctx).run_requests
    assert request.run_key == f"silver_adj_factor_update:{DAY}"
    assert_delivery(execute(ctx, request, raw=False), 4)
    assert source[0] == []


@pytest.mark.parametrize("layer", ["raw", "silver"])
def test_wait_for_running_task(setup_case, monkeypatch, layer):
    ctx = setup_case()
    def latest(instance, day, *, layer: str):
        return SimpleNamespace(is_finished=False, run_config={}) if layer == running else None

    running = layer
    monkeypatch.setattr(sensors, "latest_factor_run", latest)
    for tick in (raw_tick, silver_tick):
        result = tick(ctx)
        assert not result.run_requests and "排队" in result.skip_reason.skip_message


def test_stale_lifecycle_does_not_authorize_fill(setup_case, monkeypatch):
    ctx = setup_case()
    monkeypatch.setattr(sensors, "silver_stock_lifecycle_ready_for_trade_date",
                        lambda _, day: _stock_lifecycle_status(ready=False, freshness_passed=False))
    assert not raw_tick(ctx).run_requests
    assert not silver_tick(ctx).run_requests


@pytest.mark.parametrize("phase", ["prepared", "committed"])
def test_resume_around_atomic_replace(setup_case, source, monkeypatch, phase):
    from uuid import uuid4

    from orchestrator.defs.io import adj_factor_silver_publication as publication
    from orchestrator.defs.io.adj_factor_completion import complete_raw_adj_factor

    ctx = setup_case()
    root = ctx.resources.lake_root.root()
    path = raw_adj_factor_path(root, DAY)
    before = path.read_bytes()
    request_id = str(uuid4())
    calls, replies = source
    replies.append([response()])
    save = publication._checkpoint

    def interrupt(control, state):
        if state["phase"] == phase:
            if phase == "prepared":
                save(control, state)
            raise InterruptedError("interrupted around replace")
        save(control, state)

    def run():
        with ctx.resources.duckdb.connect() as db:
            return complete_raw_adj_factor(
                db, lake=root, staging=root.parent / "stage", day=DAY,
                publication_id=request_id, tushare=TushareResource(token="isolated"),
            )

    with monkeypatch.context() as patch:
        patch.setattr(publication, "_checkpoint", interrupt)
        with pytest.raises(InterruptedError):
            run()
    assert (path.read_bytes() == before) == (phase == "prepared")
    assert run()["added"] == 1
    identity = path.stat().st_ino
    assert run()["rows"] == 2 and path.stat().st_ino == identity
    assert calls == [(CODE, "20261218")]
