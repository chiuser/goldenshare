from contextlib import nullcontext
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.io.stk_limit import (
    BEIJING,
    StkLimitInvalid,
    StkLimitPending,
    StkLimitStore,
    audit_file,
    file_hash,
    save_receipt,
    validated_rows,
)
from orchestrator.defs.paths import silver_stock_lifecycle_path
from orchestrator.defs.run_contracts.stk_limit import FIELDS
from orchestrator.defs.sensors import stk_limit_sensor
from orchestrator.defs.source_readiness.stk_limit import StkLimitProbe

DAY = "2026-12-02"


def row(code, before, upper, lower, exchange="SSE", kind="STK"):
    return dict(
        zip(
            FIELDS,
            ("20261202", code, before, upper, lower, exchange, kind),
            strict=True,
        )
    )


# Native quotes were confirmed in the bounded Tushare/Prod source audit.
STOCKS = [
    row("688845.SH", Decimal("18.18"), Decimal("99999.999"), Decimal("0.01")),
    row("920092.BJ", Decimal("30.73"), Decimal("39.94"), Decimal("21.52"), "BSE"),
]
# Dec 2 source key and exchange from the stk_limit LLD, synthetic prices.
OUTSIDE_B_SHARE = row("900901.BJ", 1, 2, 0, "SSE")


def source(rows, fields=FIELDS, complete=True):
    return SimpleNamespace(
        termination=SimpleNamespace(all_scopes_complete=complete),
        observed_field_sets=(fields,),
        records=tuple(
            SimpleNamespace(as_mapping=lambda item=item: item) for item in rows
        ),
    )


def test_validation_preserves_extreme_and_excludes_confirmed_fund():
    etf = row("510300.SH", Decimal(4), Decimal("4.4"), Decimal("3.6"), kind="ETF")
    assert validated_rows(DAY, source([*STOCKS, etf])) == (STOCKS, 1)


@pytest.mark.parametrize(
    "result",
    [
        source([STOCKS[0], STOCKS[0]]),
        source(STOCKS, fields=FIELDS[:-1]),
        source(STOCKS, complete=False),
        source([{**STOCKS[0], "trade_date": "20261201"}]),
        source([{**STOCKS[0], "asset_type": None}]),
        source([{**STOCKS[0], "up_limit": Decimal("3.12345")}]),
    ],
)
def test_invalid_source_cannot_become_candidate(result):
    with pytest.raises(StkLimitInvalid):
        validated_rows(DAY, result)


def test_valid_empty_is_pending():
    with pytest.raises(StkLimitPending):
        validated_rows(DAY, source([]))


@pytest.fixture()
def store(tmp_path):
    root = (tmp_path / "lake").resolve()
    staging = root.parent / "data_lake_staging"
    staging.mkdir()
    path = silver_stock_lifecycle_path(root)
    path.parent.mkdir(parents=True)
    with duckdb.connect(":memory:") as db:
        db.execute("""CREATE TABLE expected AS SELECT * FROM (VALUES
            ('688845.SH', TRUE, DATE '2026-12-02', NULL::DATE),
            ('920092.BJ', TRUE, DATE '2026-01-01', DATE '2027-01-01'),
            ('other.SH', TRUE, DATE '2020-01-01', DATE '2026-12-02')
        ) AS t(ts_code,is_cny_stock,list_date,delist_date)""")
        db.table("expected").write_parquet(str(path))
    return StkLimitStore(root)


def test_files_are_lossless_and_checkpoint_recovers_after_replace(store):
    with duckdb.connect(":memory:") as db, store.lock(DAY):
        with pytest.raises(StkLimitPending):
            store.build(db, "partial", DAY, "raw", rows=STOCKS[:1])
        assert not store.target(DAY, "raw").exists()
        _, metadata = store.build(db, "run1", DAY, "raw", rows=STOCKS)
        evidence = store.commit(db, "run1", DAY, "raw", base=None, metadata=metadata)
        work = store.work("run1", DAY, "raw")
        save_receipt(work / "checkpoint.json", {**evidence, "state": "prepared"})
        assert (
            store.commit(db, "run1", DAY, "raw", base=None, metadata={})["sha"]
            == evidence["sha"]
        )
        _, metadata = store.build(db, "run1", DAY, "silver")
        store.commit(db, "run1", DAY, "silver", base=None, metadata=metadata)
        assert audit_file(db, store.target(DAY, "silver"), DAY, "silver") == 2
        result = db.read_parquet(
            str(store.target(DAY, "silver")), hive_partitioning=False
        )
        assert result.order("ts_code").project("up_limit, down_limit").fetchall() == [
            (Decimal("99999.9990"), Decimal("0.0100")),
            (Decimal("39.9400"), Decimal("21.5200")),
        ]
        _, metadata = store.build(db, "run2", DAY, "silver")
        base = file_hash(store.target(DAY, "silver"))
        store.target(DAY, "silver").write_bytes(b"concurrent writer")
        with pytest.raises(StkLimitInvalid, match="其他写入"):
            store.commit(db, "run2", DAY, "silver", base=base, metadata=metadata)


@pytest.mark.parametrize(
    ("hour", "registered", "has_run", "reason", "expect_probe", "expect_run"),
    [
        (8, True, False, "ready", False, False),
        (9, False, False, "ready", False, False),
        (9, True, True, "ready", False, False),
        (9, True, False, "source_not_published", True, False),
        (9, True, False, "date_mismatch", True, False),
        (9, True, False, "ready", True, True),
    ],
)
def test_sensor_only_submits_matching_day_after_probe(
    monkeypatch,
    hour,
    registered,
    has_run,
    reason,
    expect_probe,
    expect_run,
):
    monkeypatch.setattr(stk_limit_sensor, "is_sse_open_day", lambda *_: True)
    monkeypatch.setattr(stk_limit_sensor, "ready_for_price", lambda *_: True)
    monkeypatch.setattr(
        stk_limit_sensor,
        "load_expected_trade_date_window",
        lambda *_, **__: SimpleNamespace(expected_trade_dates=(DAY,)),
    )
    monkeypatch.setattr(
        stk_limit_sensor, "delivery_states", lambda *args: {DAY: ["missing", "missing"]}
    )
    context = SimpleNamespace(
        cursor=None,
        instance=SimpleNamespace(
            get_dynamic_partitions=lambda _: [DAY] if registered else [],
            get_run_records=lambda **_: (
                [SimpleNamespace(dagster_run=SimpleNamespace(status=dg.DagsterRunStatus.STARTED, tags={}))]
                if has_run
                else []
            ),
        ),
        resources=SimpleNamespace(
            duckdb=SimpleNamespace(connect=lambda: nullcontext(None)),
            lake_root=SimpleNamespace(
                root=lambda: Path("/private/tmp"), ensure_available_for_run=lambda: None
            ),
        ),
    )
    seen = []

    def probe(day, *, deadline):
        seen.append(day)
        return StkLimitProbe(reason)

    result = stk_limit_sensor.evaluate_stk_limit(
        context, datetime(2026, 12, 2, hour, tzinfo=BEIJING), probe=probe
    )
    assert bool(seen) == expect_probe
    runs = getattr(result, "run_requests", None)
    assert bool(runs) == expect_run
    if runs:
        assert runs[0].partition_key == DAY
        assert runs[0].run_key == "raw_stk_limit:2026-12-02"


@pytest.mark.parametrize(
    ("hour", "minute", "attempts", "expected"),
    [
        (9, 9, 0, None),
        (9, 10, 0, 1),
        (9, 50, 4, 5),
        (9, 59, 5, None),
        (10, 0, 0, None),
    ],
)
def test_retry_interval_and_cutoff(monkeypatch, hour, minute, attempts, expected):
    from orchestrator.defs.asset_guards import stk_limit_recovery as recovery

    # Timing and budget are based on finished runs. No cursor is needed after restart.
    ended = datetime(2026, 12, 2, 9, 0, tzinfo=BEIJING).timestamp()
    record = SimpleNamespace(end_time=ended)
    monkeypatch.setattr(recovery, "latest_price_run", lambda *_: record)
    monkeypatch.setattr(recovery, "pending_reason", lambda *_: recovery.MISSING_CODES)
    runs = [
        SimpleNamespace(tags={"dagster/run_key": f"raw_stk_limit:2026-12-02:{n}"})
        for n in range(1, attempts + 1)
    ]
    instance = SimpleNamespace(get_runs=lambda **kwargs: runs)
    result = recovery.price_attempt(
        instance, DAY, datetime(2026, 12, 2, hour, minute, tzinfo=BEIJING)
    )
    if expected:
        assert result == (expected, True)
    else:
        assert isinstance(result, dg.SkipReason)


def test_incomplete_prices_never_remove_required_stocks(store):
    # A new listing and a stock with a future delisting date are both required.
    # The third is delisted on DAY, and is not required even if absent.
    for i in range(2):
        with (
            store.connect("incomplete", DAY, "raw") as db,
            pytest.raises(StkLimitPending) as pending,
        ):
            store.build(db, "incomplete", DAY, "raw", rows=[STOCKS[i]])
        assert pending.value.missing_count == 1
        assert pending.value.samples == [STOCKS[1 - i]["ts_code"]]
        assert not store.target(DAY, "raw").exists()
        assert not (store.work("incomplete", DAY, "raw") / "checkpoint.json").exists()


def test_equal_row_count_with_b_share_cannot_hide_missing_beijing_a_share(store):
    rows, _ = validated_rows(DAY, source([STOCKS[0], OUTSIDE_B_SHARE]))
    assert len(rows) == 2
    with (
        store.connect("replacement", DAY, "raw") as db,
        pytest.raises(StkLimitPending) as pending,
    ):
        store.build(db, "replacement", DAY, "raw", rows=rows)
    assert pending.value.missing_count == 1
    assert pending.value.samples == ["920092.BJ"]
    assert not store.target(DAY, "raw").exists()
    assert not (store.work("replacement", DAY, "raw") / "checkpoint.json").exists()


def test_valid_empty_and_real_missing_are_different():
    with pytest.raises(StkLimitPending) as error:
        validated_rows(DAY, source([]))
    assert error.value.missing_count == 0
    assert not error.value.samples


def test_event_replay_binds_checks_once(store, monkeypatch):
    from dagster import AssetMaterialization
    from dagster._core.instance.utils import RUNLESS_RUN_ID

    from orchestrator.defs.bootstrap import stk_limit_history_events as events

    mats, checks, count = {}, {}, []
    for layer in ("raw", "silver"):
        target = store.target(DAY, layer)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"mocked file")
    monkeypatch.setattr(
        events, "verified_delivery", lambda *_: {"sha": "doc-sample", "rows": 1}
    )

    def inspect(instance, key, check, days):
        return (
            {day: record for (asset, day), record in mats.items() if asset == key},
            {day: record for (asset, day), record in checks.items() if asset == key},
        )

    def report(event):
        count.append(event)
        identity = (event.asset_key, event.partition)
        if isinstance(event, AssetMaterialization):
            mats[identity] = SimpleNamespace(
                storage_id=len(count),
                asset_materialization=event,
                event_log_entry=SimpleNamespace(run_id=RUNLESS_RUN_ID, timestamp=42.0),
            )
        else:
            checks[identity] = SimpleNamespace(
                latest_execution_status=SimpleNamespace(value="SUCCEEDED"),
                latest_target_materialization_storage_id=event.target_materialization_data.storage_id,
            )

    monkeypatch.setattr(events, "inspect_events", inspect)
    instance = SimpleNamespace(
        get_dynamic_partitions=lambda _: [DAY], report_runless_asset_event=report
    )
    plan = {"days": [DAY]}
    first = events.reconcile_events(instance, store, "run", plan, [DAY], apply=False)
    assert first["raw"]["materializations"] == [DAY]
    assert not count
    events.reconcile_events(instance, store, "run", plan, [DAY], apply=True)
    assert len(count) == 4
    second = events.reconcile_events(instance, store, "run", plan, [DAY], apply=True)
    assert not any(days for layer in second.values() for days in layer.values())
    assert len(count) == 4


def test_history_binds_frozen_trading_dates_and_compares_prod(store):
    from orchestrator.defs.bootstrap.stk_limit_history import compare_prod, plan_history
    from orchestrator.defs.paths import silver_trade_calendar_path

    calendar = silver_trade_calendar_path(store.root)
    calendar.parent.mkdir(parents=True)
    instance = SimpleNamespace(get_dynamic_partitions=lambda _: [DAY])
    with duckdb.connect(":memory:") as db:
        db.execute("""CREATE TABLE open_days AS SELECT * FROM (VALUES
            ('SSE', DATE '2026-12-02', TRUE), ('SSE', DATE '2026-12-03', TRUE),
            ('SSE', DATE '2026-12-05', FALSE)
        ) AS t(exchange,trade_date,is_open)""")
        db.table("open_days").write_parquet(str(calendar))
        with pytest.raises(StkLimitInvalid, match="max-days"):
            plan_history(db, store, instance, DAY, "2026-12-06", max_days=1)
        frozen = plan_history(db, store, instance, DAY, "2026-12-06", max_days=2)
        assert frozen["days"] == [DAY, "2026-12-03"]
        assert frozen["unregistered"] == ["2026-12-03"]
        assert frozen["expected_files"] == 4
        store.build(db, "capture", DAY, "raw", rows=STOCKS)
        prod = calendar.with_name("prod-test.parquet")
        db.execute("""CREATE TABLE prod_input AS SELECT * FROM (VALUES
            (DATE '2026-12-02', '688845.SH', 18.1800, 99999.9990, 0.0100),
            (DATE '2026-12-02', '510300.SH', 4.0000, 4.4000, 3.6000),
            (DATE '2026-12-03', '920092.BJ', 30.7300, 39.9400, 21.5200)
        ) AS t(trade_date, ts_code, pre_close, up_limit, down_limit)""")
        db.table("prod_input").write_parquet(str(prod))
        assert compare_prod(db, prod, DAY) == (1, 1, 0)


@pytest.mark.parametrize(
    "status",
    [
        dg.DagsterRunStatus.CANCELED,
        dg.DagsterRunStatus.STARTED,
        dg.DagsterRunStatus.QUEUED,
        dg.DagsterRunStatus.FAILURE,
    ],
)
def test_unclassified_and_active_runs_do_not_retry(status):
    from orchestrator.defs.asset_guards import stk_limit_recovery as recovery

    run = SimpleNamespace(
        status=status,
        run_id="prior",
        tags={"dagster/sensor_name": "raw_stk_limit_update_job_sensor"},
    )
    record = SimpleNamespace(dagster_run=run, end_time=0)
    # A legacy failure with just log text cannot authorize automatic recovery.
    instance = SimpleNamespace(
        get_run_records=lambda **kw: [record],
        get_records_for_run=lambda *a, **kw: SimpleNamespace(
            records=[], has_more=False
        ),
    )
    assert isinstance(
        recovery.price_attempt(
            instance, DAY, datetime(2026, 12, 2, 9, 20, tzinfo=BEIJING)
        ),
        dg.SkipReason,
    )


def test_probe_waits_for_snapshot_and_honors_backoff(monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr(stk_limit_sensor, "is_sse_open_day", lambda *_: True)
    monkeypatch.setattr(
        stk_limit_sensor,
        "load_expected_trade_date_window",
        lambda *a, **kw: SimpleNamespace(expected_trade_dates=(DAY,)),
    )
    monkeypatch.setattr(
        stk_limit_sensor, "delivery_states", lambda *_: {DAY: ["missing", "missing"]}
    )
    ctx = SimpleNamespace(
        cursor=None,
        instance=SimpleNamespace(
            get_dynamic_partitions=lambda _: [DAY], get_run_records=lambda **kw: []
        ),
        resources=SimpleNamespace(
            duckdb=SimpleNamespace(connect=lambda: nullcontext(None)),
            lake_root=SimpleNamespace(
                root=lambda: Path("/private/tmp"), ensure_available_for_run=lambda: None
            ),
        ),
    )
    now = datetime(2026, 12, 2, 9, 0, tzinfo=BEIJING)

    def no_request(*args, **kwargs):
        pytest.fail("should not request source")

    monkeypatch.setattr(stk_limit_sensor, "ready_for_price", lambda *_: False)
    assert isinstance(
        stk_limit_sensor.evaluate_stk_limit(ctx, now, probe=no_request), dg.SkipReason
    )
    monkeypatch.setattr(stk_limit_sensor, "ready_for_price", lambda *_: True)
    limited = stk_limit_sensor.evaluate_stk_limit(
        ctx, now, probe=lambda *a, **kw: StkLimitProbe("rate_limited", 0, 1200)
    )
    ctx.cursor = limited.cursor
    assert isinstance(
        stk_limit_sensor.evaluate_stk_limit(
            ctx, now + timedelta(minutes=10), probe=no_request
        ),
        dg.SkipReason,
    )
    late = stk_limit_sensor.evaluate_stk_limit(
        ctx, now + timedelta(hours=1), probe=lambda *a, **kw: StkLimitProbe("ready", 1)
    )
    assert late.run_requests[0].run_key == "raw_stk_limit:2026-12-02"
    monkeypatch.setattr(
        stk_limit_sensor, "delivery_states", lambda *_: {DAY: ["ready", "missing"]}
    )
    assert isinstance(
        stk_limit_sensor.evaluate_stk_limit(ctx, now, probe=no_request), dg.SkipReason
    )
