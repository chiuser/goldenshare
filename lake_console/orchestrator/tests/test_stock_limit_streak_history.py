"""Offline cross-year history. Real temporary Dagster events, substitute Silver and source."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import dagster as dg
import pytest
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
)

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_limit_streak_history as h
from orchestrator.defs.bootstrap import stock_limit_streak_history_events as events
from orchestrator.defs.bootstrap import stock_limit_streak_history_inputs as inputs
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.run_contracts import stock_limit_streak as c
from tests.test_stock_limit_streak import write

FIRST = "2024-01-02"
NEXT = "2024-02-01"
PRIOR = "2023-12-29"


def active():
    return False


def upstream(instance, key, day, path, *, legacy=False, passed=True):
    asset = dg.AssetKey(key)
    instance.report_runless_asset_event(
        dg.AssetMaterialization(
            asset_key=asset,
            partition=day,
            metadata={}
            if legacy
            else {"goldenshare/audit_file_version": stat_version(path)},
        )
    )
    rec = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=asset, asset_partitions=[day] if day else None),
        limit=1,
    ).records[0]
    ref = events.Target(
        storage_id=rec.storage_id, run_id=rec.run_id, timestamp=rec.timestamp
    )
    names = (
        events.OLD_SUSPEND
        if legacy
        else events.get_lake_asset_catalog_entry(key).blocking_check_names
    )
    for name in names:
        instance.report_runless_asset_event(
            AssetCheckEvaluation(
                asset_key=asset,
                partition=None if legacy else day,
                check_name=name,
                passed=passed,
                blocking=True,
                target_materialization_data=ref,
            )
        )


def samples(root, db):
    # Compressed calendar and synthetic stocks. Price, flags and seven-field source match
    # LLD 6.2. A prior 10.00 hit followed by a 9.00 close against a 10.00 cap gives 1.
    write(
        db,
        paths.silver_trade_calendar_path(root),
        f"""SELECT 'SSE' exchange,d::DATE trade_date,
        d::DATE IN (DATE '2023-12-28',DATE '{PRIOR}',DATE '{FIRST}',DATE '{NEXT}') is_open
        FROM generate_series(DATE '2023-11-01',DATE '{NEXT}',INTERVAL 1 DAY) t(d)""",
    )
    write(
        db,
        paths.silver_stock_lifecycle_path(root),
        """SELECT unnest(['A','B','C']) ts_code,
        unnest([DATE '2010-01-01',DATE '2015-01-01',DATE '2025-01-01']) list_date,
        NULL::DATE delist_date""",
    )
    write(
        db,
        paths.silver_stock_identity_map_path(root),
        """SELECT unnest(['A','B']) source_ts_code,
        unnest(['A','B']) latest_ts_code,DATE '2010-01-01' valid_from,NULL::DATE valid_to,
        DATE '2010-01-01' effective_list_date,'stock_lifecycle' identity_source,'confirmed' confidence""",
    )
    for d, close in [("2023-12-28", 9), (PRIOR, 10), (FIRST, 10), (NEXT, 11)]:
        write(
            db,
            paths.silver_stock_daily_path(root, d),
            f"""SELECT DATE '{d}' trade_date,'A' ts_code,{close}::DOUBLE AS close
          UNION ALL SELECT DATE '{d}','B',9.0 WHERE '{d}'<>'{FIRST}'""",
        )
        write(
            db,
            paths.silver_stock_suspend_daily_path(root, d),
            f"""SELECT DATE '{d}' trade_date,
          unnest(['B','C']) ts_code,'S' suspend_type,NULL::VARCHAR suspend_timing WHERE '{d}'='{FIRST}'""",
        )
        if d < FIRST:
            continue
        write(
            db,
            paths.silver_stk_limit_path(root, d),
            f"""SELECT DATE '{d}' trade_date,
            unnest(['A','B']) ts_code,{close}::DECIMAL(18,4) up_limit,'STK' asset_type""",
        )
        write(
            db,
            paths.silver_limit_list_d_path(root, d),
            f"""SELECT DATE '{d}' trade_date,'A' ts_code,
            '样本' AS name,'U' AS "limit" """,
        )
        write(
            db,
            paths.silver_limit_list_ths_path(root, d),
            f"""SELECT DATE '{d}' trade_date,'A' ts_code,
            '样本' AS name,'涨停池' limit_type,'首板' tag""",
        )


@pytest.fixture
def local(tmp_path):
    root = tmp_path / "data_lake"
    root.mkdir()
    (tmp_path / "data_lake_staging").mkdir()
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    ) as db:
        samples(root, db)
        yield root, db


def download(day, *, cancelled):
    return (
        [
            {
                "ts_code": code,
                "trade_date": day.replace("-", ""),
                "pre_close": Decimal("9.09"),
                "up_limit": Decimal("10.00"),
                "down_limit": Decimal("8.18"),
                "exchange": "SSE",
                "asset_type": "STK",
            }
            for code in ("A", "B")
        ],
        0,
        SimpleNamespace(request_count=1, retry_count=0),
    )


def test_prefix_and_replay(local, tmp_path):
    root, db = local
    prefix, _ = h.calendar(db, root, NEXT)
    folder = tmp_path / "seed"

    def run(fetch):
        return inputs.initial_state(db, root, folder, prefix, active, download=fetch)

    with pytest.raises(ValueError, match="缺少前序"):
        run(None)
    with pytest.raises(ValueError, match="缺少涨停价格"):
        run(lambda *a, **kw: ([], 0, SimpleNamespace(request_count=1, retry_count=0)))
    seed = run(download)
    assert db.execute("select ts_code,n,halted from carry order by 1").fetchall() == [
        ("A", 1, False),
        ("B", 0, True),
    ]
    assert run(None) == seed
    with pytest.raises(ValueError, match="未确定"):
        inputs.initial_state(db, root, folder, prefix[-1:], active)
    with pytest.raises(InterruptedError):
        inputs.initial_state(db, root, folder, prefix, lambda: True)
    (folder / f"{PRIOR}.json").write_text('{"detail": {}, "digest":"wrong"}')
    with pytest.raises(ValueError, match="版本"):
        run(None)


def test_legacy_checks_and_missing_partition(local):
    root, db = local
    assert events._check_set(
        c.DAILY[0], events.OLD_DAILY | {"silver_stock_daily_current_listed_only"}
    )
    with pytest.raises(ValueError, match="缺少检查"):
        events._check_set(c.DAILY[0], events.OLD_DAILY)
    with pytest.raises(ValueError, match="分区"):
        inputs.verify_silver(db, root, FIRST, set(), recheck_daily=False)
    for types in (["S", "S"], ["invalid"]):
        write(
            db,
            paths.silver_stock_suspend_daily_path(root, FIRST),
            f"""SELECT DATE '{FIRST}' trade_date,
            'A' ts_code,unnest({types}) suspend_type,NULL::VARCHAR suspend_timing""",
        )
        with pytest.raises(ValueError, match="停复牌"):
            inputs.verify_silver(db, root, FIRST, {FIRST}, recheck_daily=False)


def test_monthly_history_and_event_resume(local, tmp_path, monkeypatch):
    root, db = local
    calls = []

    def fetch(day, **kw):
        calls.append(day)
        return download(day, **kw)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        storage = instance.event_log_storage

        def run(command, *, apply=None, first=False, month=None):
            args = SimpleNamespace(
                command=command,
                first=first,
                all_months=not first and not month,
                month=month,
                apply=apply,
                end=date.fromisoformat(NEXT),
            )
            return h._history(
                db,
                root,
                storage,
                args,
                active,
                writer=instance if command == "events" and apply else None,
                download=fetch,
            )

        for key, path in inputs.load_snapshots(db, root).items():
            upstream(instance, key, None, path)
        with pytest.raises(ValueError, match="缺少股票交易日分区"):
            run("plan")
        instance.add_dynamic_partitions(cn_a_stock_trade_days.name, [FIRST, NEXT])
        for d in (FIRST, NEXT):
            files = io.input_paths(root, d, PRIOR)
            for k in c.DAILY:
                upstream(
                    instance, k, d, files[k], legacy=k == c.DAILY[2] and d == FIRST
                )
        plan = run("plan")
        token = plan["plan_id"]
        run("publish", first=True)
        assert not calls and not h.directory(root, plan).exists()
        with pytest.raises(ValueError, match="摘要"):
            run("publish", first=True, apply="wrong")
        assert run("publish", first=True, apply=token) == (2, 1)
        with pytest.raises(ValueError, match="文件未齐"):
            run("events", first=True)
        assert run("publish", apply=token) == (4, 2)
        assert run("publish", apply=token, month="2024-02") == (2, 1)
        assert calls == [PRIOR, "2023-12-28"]
        assert run("audit") == (4, 2)
        assert run("events") == (4, 2)
        assert events.gold_events(storage, [FIRST, NEXT]) == ({}, {})
        with pytest.raises(ValueError, match="缺少连板天梯物化"):
            run("events", apply=token)
        extra = paths.gold_stock_limit_streak_path(root, "2024-01-06")
        extra.parent.mkdir(parents=True)
        extra.touch()
        with pytest.raises(ValueError, match="计划外"):
            run("events", apply=token, first=True)
        extra.unlink()
        actual = instance.report_runless_asset_event

        def interrupt(event):
            if isinstance(event, AssetCheckEvaluation):
                raise InterruptedError
            return actual(event)

        with monkeypatch.context() as patch:
            patch.setattr(instance, "report_runless_asset_event", interrupt)
            with pytest.raises(InterruptedError):
                run("events", first=True, apply=token)
        mats, checks = events.gold_events(storage, [FIRST])
        assert FIRST in mats and not checks
        assert run("events", first=True, apply=token) == (2, 1)
        run("events", apply=token)
        run("events", apply=token)
        assert run("verify") == (4, 2)
        mats, checks = events.gold_events(storage, [FIRST, NEXT])
        assert len(checks) == 2
        assert c.ASSET not in events.metadata(mats[FIRST][1])["input_publications"]
        assert (
            events.metadata(mats[NEXT][1])["input_publications"][c.ASSET]
            == mats[FIRST][0].storage_id
        )
        assert checks[NEXT].target_materialization_data == mats[NEXT][0]
        from datetime import datetime, timedelta

        from orchestrator.defs.asset_guards.stock_limit_streak import (
            checked_id,
            load_batch,
            target,
        )

        item = target(c.ASSET, NEXT)
        evidence = load_batch(
            instance, (item,), datetime.now(inputs.SHANGHAI) + timedelta(days=1)
        )
        assert checked_id(item, evidence[c.ASSET, NEXT]) == mats[NEXT][0].storage_id
        # A new file after reconciliation must not inherit the previously verified check.
        output = paths.gold_stock_limit_streak_path(root, NEXT)
        original = output.read_bytes()
        output.write_bytes(b"invalid after publish")
        with pytest.raises(ValueError, match="检查点"):
            run("verify")
        output.write_bytes(original)
        with pytest.raises(ValueError, match="事件版本"):
            run("verify")
        upstream(
            instance,
            c.DAILY[2],
            FIRST,
            paths.silver_stock_suspend_daily_path(root, FIRST),
            passed=False,
        )
        with pytest.raises(ValueError, match="检查失败"):
            run("audit")
        paths.silver_stock_identity_map_path(root).touch()
        with pytest.raises(ValueError, match="原物化"):
            run("verify")


def test_misbound_gold_check_is_not_repaired(tmp_path):
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        storage = instance.event_log_storage
        for day in (FIRST, NEXT):
            instance.report_runless_asset_event(
                dg.AssetMaterialization(asset_key=c.ASSET, partition=day)
            )
        mats, _ = events.gold_events(storage, [FIRST, NEXT])
        instance.report_runless_asset_event(
            AssetCheckEvaluation(
                asset_key=events.GOLD,
                partition=NEXT,
                check_name=c.CHECK,
                passed=True,
                blocking=True,
                target_materialization_data=mats[FIRST][0],
            )
        )
        with pytest.raises(ValueError, match="错绑"):
            events.gold_events(storage, [FIRST, NEXT])
        instance.report_runless_asset_event(
            dg.AssetMaterialization(asset_key=c.ASSET, partition="2024-01-06")
        )
        with pytest.raises(ValueError, match="计划内"):
            events.gold_events(
                storage, [FIRST], through=h._through([FIRST, NEXT], FIRST)
            )


def test_prefix_requires_actual_trade_or_full_day_halt(local, tmp_path):
    root, db = local
    write(
        db,
        paths.silver_stock_daily_path(root, PRIOR),
        f"SELECT DATE '{PRIOR}' trade_date,'A' ts_code,10::DOUBLE AS close",
    )
    with pytest.raises(ValueError, match="缺停牌依据"):
        inputs.initial_state(
            db,
            root,
            tmp_path / "seed",
            ["2023-12-28", PRIOR],
            active,
            download=download,
        )
    write(
        db,
        paths.silver_stock_suspend_daily_path(root, PRIOR),
        f"SELECT DATE '{PRIOR}' trade_date,'B' ts_code,'S' suspend_type,NULL::VARCHAR suspend_timing",
    )
    inputs.initial_state(
        db, root, tmp_path / "seed", ["2023-12-28", PRIOR], active, download=download
    )
    assert db.execute("SELECT n FROM carry WHERE ts_code='B'").fetchone() == (0,)
