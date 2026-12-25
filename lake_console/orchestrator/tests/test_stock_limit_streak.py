"""Offline tests. Silver projections and literal cases come from the streak LLD §2, §4.4."""

from datetime import date, datetime, timedelta
from functools import partial
from types import SimpleNamespace

import dagster as dg
import pytest
import sqlalchemy as sa
from dagster._core.storage.event_log.schema import AssetCheckExecutionsTable as Checks

from orchestrator.defs import paths
from orchestrator.defs.asset_guards.stock_limit_streak import target
from orchestrator.defs.assets import stock_limit_streak as assets
from orchestrator.defs.checks import stock_limit_streak_checks as checks
from orchestrator.defs.daily_data_audit import registry
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io import stock_limit_streak as io
from orchestrator.defs.jobs.stock_limit_streak import gold_stock_limit_streak_update_job
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import stock_limit_streak as c
from orchestrator.defs.sensors import stock_limit_streak as sensor
from tests.test_daily_data_audit_evidence import _materialize

PREV = "2025-10-21"
DAY = "2025-10-22"
DATE = date.fromisoformat(DAY)


@pytest.fixture
def lake(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    connection = partial(
        connect_configured_duckdb, DuckDBConnectionSettings(temp_directory=tmp_path)
    )
    for module in (sensor, assets, checks):
        monkeypatch.setattr(module, "connect_configured_duckdb", connection)
    with connection(temp_policy="existing_no_spill") as db:
        yield root, db


def write(db, path, sql):
    path.parent.mkdir(parents=True, exist_ok=True)
    db.sql(sql).write_parquet(str(path))


def setup_day(lake, day=DAY, previous=PREV, *, seed=True, price=19.1, tag="2天2板"):
    root, db = lake
    files = io.input_paths(root, day, previous)
    write(
        db,
        paths.silver_trade_calendar_path(root),
        f"SELECT 'SSE' exchange,unnest([DATE '{previous}',DATE '{day}']) trade_date,true is_open",
    )
    # Only columns consumed by the Gold calculation. ST华通 closed at its limit on both days.
    if seed:
        write(
            db,
            files[c.ASSET],
            f"""SELECT DATE '{previous}' trade_date,'002602.SZ' ts_code,
            1::INTEGER sealed_days,false sealed_days_is_lower_bound,1::INTEGER price_limit_days""",
        )
    write(
        db,
        files[c.IDENTITY],
        """SELECT '002602.SZ' source_ts_code,'002602.SZ' latest_ts_code,
        DATE '2011-07-28' valid_from,NULL::date valid_to,DATE '2011-07-28' effective_list_date,
        'stock_lifecycle' identity_source,'confirmed' confidence""",
    )
    for key, sql in zip(
        c.DAILY,
        [
            f"SELECT '002602.SZ' ts_code,{price}::DOUBLE AS close",
            f"SELECT '002602.SZ' ts_code,{price}::DECIMAL(18,4) up_limit,'STK' asset_type",
            "SELECT '' ts_code,'S' suspend_type,NULL::VARCHAR suspend_timing WHERE false",
            """SELECT '' ts_code,'' AS name,'U' AS "limit" WHERE false""",
            f"""SELECT '002602.SZ' ts_code,'ST华通' AS name,unnest(['涨停池','连扳池']) limit_type,'{tag}' tag""",
        ],
        strict=True,
    ):
        write(db, files[key], f"SELECT DATE '{day}' trade_date,* FROM ({sql})")
    return files


def result(db, files, day=DAY, previous=PREV):
    io.prepare(db, files, day, previous)
    return db.execute("""SELECT ts_code,seal_status,sealed_days,sealed_days_is_lower_bound,
        price_limit_days,ladder_days,ths_tag,ths_days,ths_boards
        FROM expected_streak ORDER BY ts_code""").fetchall()


def test_st_two_boards_and_publication_restart(lake):
    root, db = lake
    files = setup_day(lake)
    assert result(db, files) == [("002602.SZ", "封板", 2, False, 2, 2, "2天2板", 2, 2)]

    def run(op, cancelled=False, record=1):
        return io.publish(
            db,
            root,
            DAY,
            PREV,
            op,
            {c.ASSET: record},
            lambda: cancelled,
            published_versions={},
        )

    with pytest.raises(InterruptedError):
        run("first", True)
    assert not paths.gold_stock_limit_streak_path(root, DAY).exists()
    with pytest.raises(ValueError, match="版本冲突"):
        run("first", record=2)
    path, info = run("first")
    assert info["file_sha256"] == io.fingerprint(path)
    assert info["published"] and info["ladder_rows"] == 1
    assert run("first")[1] == info
    with pytest.raises(ValueError, match="已有文件"):
        run("other")
    for i, sql in enumerate(
        (
            "FROM expected_streak UNION ALL FROM expected_streak",
            "FROM expected_streak WHERE false",
            "SELECT * REPLACE (1 AS ladder_days) FROM expected_streak",
            "SELECT * REPLACE (DATE '2025-10-21' AS trade_date) FROM expected_streak",
            "SELECT * EXCLUDE(sealed_days) FROM expected_streak",
        )
    ):
        bad = root.parent / f"bad-{i}.parquet"
        write(db, bad, sql)
        with pytest.raises(ValueError):
            io.validate(db, bad, DAY)


def test_known_zero_survives_a_day_without_ladder_and_new_connection(lake):
    root, db = lake
    # Synthetic no-limit-hit day, then the first confirmed board of a new month.
    first, next_day = "2024-01-31", "2024-02-01"
    files = setup_day(lake, first, "2024-01-30")
    write(
        db,
        files[c.DAILY[0]],
        f"SELECT DATE '{first}' trade_date,'002602.SZ' ts_code,18.0::DOUBLE AS close",
    )
    write(
        db,
        files[c.DAILY[4]],
        f"""SELECT DATE '{first}' trade_date,'' ts_code,
        '' AS name,'' limit_type,NULL::VARCHAR tag WHERE false""",
    )
    output, info = io.publish(
        db, root, first, "2024-01-30", "jan", {}, lambda: False, published_versions={}
    )
    assert (info["output_rows"], info["ladder_rows"]) == (1, 0)
    assert db.execute(
        """SELECT sealed_days,sealed_days_is_lower_bound,price_limit_days
        FROM read_parquet(?, hive_partitioning=false)""",
        [str(output)],
    ).fetchone() == (0, False, 0)
    # Prepare only the new day's Silver files. The prior input must be January's actual output.
    following = setup_day(lake, next_day, first, seed=False)
    assert following[c.ASSET] == output
    write(
        db,
        following[c.DAILY[4]],
        f"""SELECT DATE '{next_day}' trade_date,'002602.SZ' ts_code,
        '样本' AS name,'涨停池' limit_type,'首板' tag""",
    )
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=root.parent),
        temp_policy="existing_no_spill",
    ) as fresh:
        assert result(fresh, following, next_day, first) == [
            ("002602.SZ", "封板", 1, False, 1, None, "首板", 1, 1)
        ]


def test_price_evidence_candidates_and_halting(lake):
    _, db = lake
    files = setup_day(lake)

    # Synthetic variants of 金富科技, ST花王 and the non-ST counterexample.
    def replace(key, sql):
        write(db, files[key], f"SELECT DATE '{DAY}' trade_date,* FROM ({sql})")

    ids = ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]
    write(
        db,
        files[c.ASSET],
        f"""SELECT DATE '{PREV}' trade_date,unnest({ids}) ts_code,
        1 sealed_days,false sealed_days_is_lower_bound,1 price_limit_days""",
    )
    replace(c.DAILY[0], f"SELECT unnest({ids[:8]}) ts_code,10.0::DOUBLE AS close")
    replace(
        c.DAILY[1],
        f"SELECT unnest({ids}) ts_code,10.0::DECIMAL(18,4) up_limit,'STK' asset_type",
    )
    replace(
        c.DAILY[2],
        """SELECT * FROM (VALUES ('h','S',NULL),('h','R',NULL),
         ('i','S',NULL),('j','S','09:30-10:00'),('no_prior','S',NULL)) s(ts_code,suspend_type,suspend_timing)""",
    )
    replace(
        c.DAILY[3],
        """SELECT * FROM (VALUES ('a','A','Z'),('c','C','U')) x(ts_code,name,"limit")""",
    )
    replace(
        c.DAILY[4],
        """SELECT * FROM (VALUES ('a','A','炸板池',NULL),('b','*ST花王','连扳池','2天2板'),
        ('c','C','炸板池',NULL),('d','D','连扳池','2天2板'),('e','E','涨停池','非标准'),
        ('f','F','冲刺涨停',NULL),('g','G','涨停池','首板')) t(ts_code,name,limit_type,tag)""",
    )
    rows = result(db, files)
    assert [r[0] for r in rows] == ids[:9]
    assert rows[0][1:6] == ("炸板", 0, False, 2, None)
    assert rows[1][1:6] == ("未知", 0, True, 2, 2)
    assert rows[2][1:6] == ("证据冲突", 0, True, 2, None)
    assert rows[3][5] is None
    assert rows[4][5:] == (2, "非标准", None, None)
    assert rows[5][1:6] == ("未知", 0, True, 2, None)
    assert rows[6][-2:] == (1, 1)
    assert rows[7][1] == "未知"
    assert rows[8][1:6] == ("全日停牌", 1, False, 1, None)


def definitions(root):
    return dg.Definitions(
        assets=[*(dg.AssetSpec(k) for k in c.INPUTS), assets.gold_stock_limit_streak],
        asset_checks=[checks.gold_stock_limit_streak_partition_contract_check],
        jobs=[gold_stock_limit_streak_update_job],
        sensors=[sensor.gold_stock_limit_streak_update_job_sensor],
        resources={"lake_root": LakeRootResource(root_path=str(root))},
    )


def publish_events(instance, key, day, passed=True, path=None):
    # Substitute upstream jobs only. Real Dagster materializations and checks, including
    # the historical stock_daily check without its own partition (LLD §5.4).
    item = target(key, day)
    fields = {"as_of_trade_date": day}
    if path:
        fields["goldenshare/audit_file_version"] = io.stat_version(path)
        fields["goldenshare/file_sha256"] = io.fingerprint(path)
    return _materialize(
        instance,
        key=key,
        partition=item.partition,
        published=fields,
        checks=[(name, passed) for name in item.check_names],
        legacy_checks=key == "silver_stock_daily",
    )


def test_december_handover_and_first_two_open_days(lake, tmp_path, monkeypatch):
    from dagster._core.test_utils import freeze_time

    from orchestrator.defs.asset_guards import stock_limit_streak as guards

    # LLD §7.1: observed SSE calendar. The two stock rows are synthetic, with
    # one prior seal on Friday. Neither the price nor the tag is a forecast.
    root, db = lake
    assert c.FIRST_DAY == date(2026, 12, 14)
    prior, first, second = "2026-12-11", "2026-12-14", "2026-12-15"
    setup_day(lake, first, prior)
    setup_day(lake, second, first, seed=False, price=20.06, tag="3天3板")
    write(
        db,
        paths.silver_trade_calendar_path(root),
        """SELECT 'SSE' exchange, d::DATE trade_date, opened is_open FROM (VALUES
        ('2026-12-11',true),('2026-12-12',false),('2026-12-13',false),
        ('2026-12-14',true),('2026-12-15',true)) t(d,opened)""",
    )
    defs = definitions(root)
    job = defs.resolve_job_def(c.JOB)
    calendar = {date(2026, 12, n): n not in (12, 13) for n in range(11, 16)}
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        instance.add_dynamic_partitions(
            cn_a_stock_trade_days.name, [prior, first, second]
        )
        tick = partial(sensor.evaluate_stock_limit_streak, ctx)
        for day in calendar:
            key = day.isoformat()
            at = datetime(2026, 12, day.day, 19, 30, tzinfo=registry.SHANGHAI)
            audit = next(
                t
                for t in registry.targets_for_day(day, calendar)
                if t.asset_key == c.ASSET
            )
            if key not in (first, second):
                assert audit.requires_update is False
                assert not tick(at).run_requests
                continue
            assert audit.requires_update and audit.partition == key
            assert audit.deadline_at == datetime(
                2026, 12, day.day + 1, tzinfo=registry.SHANGHAI
            )
            if key == first:
                assert prior in str(tick(at).skip_reason)
                with freeze_time(at - timedelta(days=1)):
                    publish_events(instance, c.ASSET, prior)
            with freeze_time(at - timedelta(minutes=1)):
                for asset in c.INPUTS:
                    if asset != "silver_limit_list_ths":
                        publish_events(instance, asset, key)
            if key == second:
                assert "silver_limit_list_ths" in str(tick(at).skip_reason)
                at += timedelta(minutes=5)
            with freeze_time(at - timedelta(seconds=2)):
                publish_events(instance, "silver_limit_list_ths", key)
            if key == first:
                assert not tick(at - timedelta(seconds=1)).run_requests
            (request,) = tick(at).run_requests
            assert (request.partition_key, request.run_key) == (key, f"{c.ASSET}:{key}")
            # The guard reads the system clock independently of Dagster's clock.
            with freeze_time(at), monkeypatch.context() as clock:
                clock.setattr(guards, "datetime", SimpleNamespace(now=at.astimezone))
                run = job.execute_in_process(instance=instance, partition_key=key)
            (check,) = run.get_asset_check_evaluations()
            assert run.success and check.passed and check.partition == key
            assert "均已有通过检查" in str(tick(at + timedelta(minutes=1)).skip_reason)
            count = 2 if key == first else 3
            assert db.execute(
                "SELECT sealed_days,price_limit_days,ladder_days FROM read_parquet(?)",
                [str(paths.gold_stock_limit_streak_path(root, key))],
            ).fetchall() == [(count, count, count)]


def test_real_job_and_check_binding(lake, tmp_path, monkeypatch, remount_lake):
    from dagster._core.test_utils import freeze_time

    root, _ = lake
    setup_day(lake)
    defs = definitions(root)
    assert (
        sensor.gold_stock_limit_streak_update_job_sensor.default_status
        == dg.DefaultSensorStatus.STOPPED
    )
    job = defs.resolve_job_def(c.JOB)
    at = datetime(2025, 10, 22, 21, tzinfo=registry.SHANGHAI)
    monkeypatch.setattr(registry.limit_list_ths, "FIRST_DAY", DATE)
    monkeypatch.setattr(c, "FIRST_DAY", None)

    def audit_targets():
        return tuple(
            t
            for t in registry.targets_for_day(DATE, {DATE: True})
            if t.asset_key in (c.ASSET, *c.INPUTS)
        )

    assert not next(
        t for t in audit_targets() if t.asset_key == c.ASSET
    ).requires_update
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )

        def evaluate():
            return sensor.evaluate_stock_limit_streak(ctx, at)

        assert not evaluate().run_requests
        monkeypatch.setattr(c, "FIRST_DAY", DATE)
        assert not sensor.evaluate_stock_limit_streak(
            ctx, at.replace(hour=19, minute=29)
        ).run_requests
        assert "分区" in str(evaluate().skip_reason)
        instance.add_dynamic_partitions(cn_a_stock_trade_days.name, [PREV, DAY])
        assert PREV in str(evaluate().skip_reason)
        with freeze_time(at - timedelta(minutes=10)):
            paths_by_key = io.input_paths(root, DAY, PREV)
            publish_events(instance, c.ASSET, PREV, path=paths_by_key[c.ASSET])
            assert "silver_stock_daily" in str(evaluate().skip_reason)
            for key in c.INPUTS:
                source = paths_by_key[key] if key == "silver_limit_list_ths" else None
                publish_events(instance, key, DAY, path=source)
        remount_lake(root)
        tick = evaluate()
        assert [r.partition_key for r in tick.run_requests] == [DAY], tick.skip_reason
        assert tick.run_requests[0].run_key == f"{c.ASSET}:{DAY}"
        with freeze_time(at - timedelta(minutes=5)):
            result = job.execute_in_process(
                instance=instance, partition_key=DAY, raise_on_error=False
            )
        assert result.success, [
            str(e.event_specific_data.error) for e in result.get_step_failure_events()
        ]
        (evaluation,) = result.get_asset_check_evaluations()
        assert (evaluation.check_name, evaluation.passed, evaluation.partition) == (
            c.CHECK,
            True,
            DAY,
        )
        with instance.event_log_storage.index_connection() as conn:
            assert (
                conn.execute(
                    sa.select(Checks.c.partition).where(
                        Checks.c.run_id == result.run_id
                    )
                ).scalar_one()
                == DAY
            )
        assert not evaluate().run_requests
        assert not sensor.evaluate_stock_limit_streak(
            ctx, at + timedelta(days=1)
        ).run_requests

        from orchestrator.defs.daily_data_audit import jobs

        monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(root))
        monkeypatch.setattr(
            jobs,
            "read_calendar",
            lambda *_: {date.fromisoformat(PREV): True, DATE: True},
        )
        monkeypatch.setattr(jobs, "targets_for_day", lambda *_: audit_targets())
        ctx.repository_def = defs.get_repository_def()

        def report(observed, *changed):
            config = jobs.SummaryConfig(
                business_date=DAY, changed_asset_keys=list(changed)
            )

            # Dagster's freeze_time controls events, while jobs reads datetime.now(SHANGHAI).
            class AuditTime(datetime):
                @classmethod
                def now(cls, tz=None):
                    return observed.astimezone(tz)

            with freeze_time(observed), monkeypatch.context() as clock:
                clock.setattr(jobs, "datetime", AuditTime)
                run = jobs.daily_data_audit_summary_job.execute_in_process(
                    instance=instance,
                    run_config=dg.RunConfig(
                        ops={"generate_data_audit_summary": config}
                    ),
                )
                assert run.success
                return jobs.read_summary(instance, DATE)

        initial = report(at)
        rows = {r["scope"]["asset_key"]: r for r in initial["rows"]}
        assert jobs._report_refresh_request(ctx, DATE, at, summary=initial) is None
        assert rows[c.ASSET]["completeness"]["status"] == "complete", rows[c.ASSET]
        assert (
            rows["silver_stock_suspend_daily"]["completeness"]["status"]
            == "not_applicable"
        )
        assert len(rows[c.ASSET]["version"]["inputs"]) == 7
        with freeze_time(at + timedelta(minutes=1)):
            publish_events(instance, c.ASSET, PREV)
        observed = at + timedelta(minutes=2)
        refresh = jobs._report_refresh_request(ctx, DATE, observed, summary=initial)
        assert refresh is not None
        changed = report(observed, c.ASSET)
        after = next(r for r in changed["rows"] if r["scope"]["asset_key"] == c.ASSET)
        assert after["completeness"]["reason"]["code"] == "version_mismatch"
        with freeze_time(at + timedelta(minutes=3)):
            publish_events(instance, "silver_stock_suspend_daily", DAY, passed=False)
        third = report(at + timedelta(minutes=4), "silver_stock_suspend_daily")
        stale = next(r for r in third["rows"] if r["scope"]["asset_key"] == c.ASSET)
        assert stale["completeness"]["status"] == "pending"
        assert (
            "silver_stock_suspend_daily" in stale["completeness"]["reason"]["message"]
        )
        # The new previous-day materialization has no check. Old passes cannot authorize it.
        with freeze_time(at + timedelta(minutes=5)):
            _materialize(instance, key=c.ASSET, partition=PREV)
        blocked = sensor.evaluate_stock_limit_streak(ctx, at + timedelta(minutes=6))
        assert PREV in str(blocked.skip_reason) and c.CHECK in str(blocked.skip_reason)


@pytest.mark.parametrize(
    (
        "day",
        "prior",
        "code",
        "price",
        "old_price_count",
        "old_sealed",
        "old_unknown",
        "expected",
    ),
    [
        ("2026-05-18", "2026-05-15", "003018.SZ", 65.05, 2, 0, False, (1, False, 3, 3)),
        ("2024-01-02", "2023-12-29", "002952.SZ", 42.64, 8, 0, True, (1, True, 9, 9)),
        ("2026-01-05", "2025-12-31", "002931.SZ", 34.87, 6, 6, False, (7, False, 7, 7)),
        (
            "2024-02-01",
            "2024-01-31",
            "603960.SH",
            13.07,
            0,
            0,
            False,
            (1, False, 1, None),
        ),
    ],
)
def test_known_zero_cross_year_and_suspended_carry(
    lake, day, prior, code, price, old_price_count, old_sealed, old_unknown, expected
):
    _, db = lake
    files = setup_day(lake, day, prior)
    write(
        db,
        files[c.ASSET],
        f"""SELECT DATE '{prior}' trade_date,'{code}' ts_code,
        {old_sealed} sealed_days,{old_unknown} sealed_days_is_lower_bound,{old_price_count} price_limit_days""",
    )
    write(
        db,
        files[c.DAILY[0]],
        f"SELECT DATE '{day}' trade_date,'{code}' ts_code,{price}::DOUBLE AS close",
    )
    write(
        db,
        files[c.DAILY[1]],
        f"""SELECT DATE '{day}' trade_date,'{code}' ts_code,
        {price}::DECIMAL(18,4) up_limit,'STK' asset_type""",
    )
    tag = "3天2板" if code == "003018.SZ" else None
    literal = "'3天2板'" if tag else "NULL::VARCHAR"
    write(
        db,
        files[c.DAILY[4]],
        f"""SELECT DATE '{day}' trade_date,'{code}' ts_code,
        NULL::VARCHAR AS name,'涨停池' limit_type, {literal} AS tag""",
    )
    (row,) = result(db, files, day, prior)
    assert row[2:6] == expected
    if tag:
        assert row[-3:] == ("3天2板", 3, 2)
    with pytest.raises(ValueError, match="错日"):
        result(db, files, day, "2020-01-01")


def test_old_code_maps_evidence_without_inventing_ladder(lake):
    _, db = lake
    day, prior = "2024-10-14", "2024-10-11"
    files = setup_day(lake, day, prior)
    write(
        db,
        files[c.ASSET],
        f"""SELECT DATE '{prior}' trade_date,'302132.SZ' ts_code,
        0 sealed_days,false sealed_days_is_lower_bound,0 price_limit_days""",
    )
    write(
        db,
        files[c.IDENTITY],
        """SELECT '300114.SZ' source_ts_code,'302132.SZ' latest_ts_code,
        DATE '2010-08-27' valid_from,NULL::date valid_to,DATE '2010-08-27' effective_list_date,
        'namechange' identity_source,'inferred' confidence""",
    )
    write(
        db,
        files[c.DAILY[0]],
        f"SELECT DATE '{day}' trade_date,'302132.SZ' ts_code,69.67::DOUBLE AS close",
    )
    write(
        db,
        files[c.DAILY[1]],
        f"""SELECT DATE '{day}' trade_date,'302132.SZ' ts_code,
        69.67::DECIMAL(18,4) up_limit,'STK' asset_type""",
    )
    write(
        db,
        files[c.DAILY[4]],
        f"""SELECT DATE '{day}' trade_date,'300114.SZ' ts_code,
        '中航电测' AS name,'涨停池' limit_type,'首板' AS tag""",
    )
    assert result(db, files, day, prior)[0][:6] == (
        "302132.SZ",
        "封板",
        1,
        False,
        1,
        None,
    )
    assert io.mapped_evidence(db) == [
        {"source": "namechange", "confidence": "inferred", "count": 1}
    ]
    assert db.execute("SELECT source_ts_code,name FROM expected_streak").fetchone() == (
        "300114.SZ",
        "中航电测",
    )


def test_crash_after_replace_and_input_replacement(lake, monkeypatch):
    from orchestrator.defs.io import ths_index

    root, db = lake
    files = setup_day(lake)

    def run():
        return io.publish(
            db, root, DAY, PREV, "interrupted", {}, lambda: False, published_versions={}
        )

    def crash(*args):
        raise InterruptedError

    with monkeypatch.context() as isolated:
        isolated.setattr(ths_index, "save_record", crash)
        with pytest.raises(InterruptedError):
            run()
    assert paths.gold_stock_limit_streak_path(root, DAY).exists()
    path, info = run()
    assert info["published"] and info["file_sha256"] == io.fingerprint(path)
    files[c.DAILY[1]].touch()
    with pytest.raises(ValueError, match="输入版本冲突"):
        run()


def test_sensor_window_cost_and_first_day_boundary(lake, monkeypatch):
    root, db = lake
    setup_day(lake)
    # Synthetic consecutive opens for a precise 10-day window plus predecessor.
    days = [(DATE + timedelta(days=n)).isoformat() for n in range(11)]
    write(
        db,
        paths.silver_trade_calendar_path(root),
        f"SELECT 'SSE' exchange,unnest({days})::date trade_date,true is_open",
    )
    monkeypatch.setattr(c, "FIRST_DAY", DATE)
    storage = SimpleNamespace(get_existing_dynamic_partitions=lambda name, keys: keys)
    instance = SimpleNamespace(event_log_storage=storage, get_runs=lambda **kwargs: [])
    ctx = SimpleNamespace(
        instance=instance,
        resources=SimpleNamespace(lake_root=LakeRootResource(root_path=str(root))),
    )
    seen = []
    missing = days[-1]
    failed = set()

    def batch(instance, items, at):
        seen.append((len(items), sum(len(i.check_names) for i in items)))
        response = {}
        for i, item in enumerate(items):
            checks = {
                k: SimpleNamespace(
                    evaluation=SimpleNamespace(passed=item.partition not in failed)
                )
                for k in item.check_names
            }
            materialization = SimpleNamespace(
                storage_id=i + 1,
                asset_materialization=SimpleNamespace(
                    metadata={"input_publications": dg.MetadataValue.json({c.ASSET: i})}
                ),
            )
            response[item.asset_key, item.partition] = SimpleNamespace(
                checks=checks,
                materialization=None
                if item.asset_key == c.ASSET and item.partition == missing
                else materialization,
            )
        return response

    monkeypatch.setattr(sensor, "load_batch", batch)
    at = datetime(2025, 11, 1, 20, tzinfo=registry.SHANGHAI)

    def tick():
        seen.clear()
        return sensor.evaluate_stock_limit_streak(ctx, at)

    first = tick()
    assert [r.partition_key for r in first.run_requests] == [days[-1]], (
        first.skip_reason
    )
    assert seen == [(11, 11), (6, 15)]
    missing = None
    assert not tick().run_requests and seen == [(11, 11)]
    missing = days[0]
    assert not tick().run_requests and seen == [(11, 11)]
    missing = days[-1]
    failed = {days[-2]}
    assert not tick().run_requests and seen == [(11, 11)]
    failed = {None}
    assert "silver_stock_identity_map" in str(tick().skip_reason)
    failed = set()
    instance.get_runs = lambda **kwargs: [SimpleNamespace(run_id="existing")]
    assert "existing" in str(tick().skip_reason)
