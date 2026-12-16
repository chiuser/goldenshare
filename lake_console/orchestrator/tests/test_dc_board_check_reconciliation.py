"""DC board LLD §19. Native partitioned failures, local storage and temporary Parquet."""

from contextlib import contextmanager
from time import monotonic
from types import SimpleNamespace

import dagster as dg
import pytest
from sqlalchemy import event

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import dc_board_check_reconciliation as review
from orchestrator.defs.checks.dc_board_silver_checks import (
    silver_dc_daily_core_check,
    silver_dc_member_core_check,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.resources import LakeRootResource
from tests.test_daily_data_audit_evidence import _materialize
from tests.test_dc_board_checks import _MemoryDuckDB

DAY = "2026-12-03"
MEM = "dc_member"
DAILY = "dc_daily"


def _copy(db, path, query):
    path.parent.mkdir(parents=True, exist_ok=True)
    db.execute(f"COPY ({query}) TO '{path}' (FORMAT PARQUET)")


def _rows(db, root, day, ds, n=1):
    # Raw contracts in dc_board_silver._SPECS. Independent literal Silver values
    # like test_dc_board_silver._daily_row; a second quote is legal outside the list.
    compact = day.replace("-", "")
    for silver in (False, True):
        d = f"DATE '{day}'" if silver else f"'{compact}'"
        if ds == MEM:
            code = "BK0001.DC" if silver else " bk0001.dc "
            query = f"""select {d} trade_date, '{code}' ts_code,
              printf('%06d.SZ',i+1) con_code,'甲' as name from range({n}) r(i)"""
            fn = paths.silver_dc_member_path if silver else paths.raw_dc_member_path
        else:
            query = f"""select printf('BK%04d.DC',i+1) ts_code, {d} trade_date,
              10::DOUBLE as close,9::DOUBLE as open,11::DOUBLE high,8::DOUBLE low,
              1::DOUBLE as change,10::DOUBLE pct_change,100::DOUBLE vol,
              1000::DOUBLE amount,3::DOUBLE swing,2::DOUBLE turnover_rate,
              '行业板块' category from range({n}) r(i)"""
            fn = paths.silver_dc_daily_path if silver else paths.raw_dc_daily_path
        _copy(db, fn(root, day), query)


def _index(db, root, day, n):
    # Silver schema, including optional level and leading_code.
    path = paths.silver_dc_index_path(root, day)
    _copy(
        db,
        path,
        f"""select printf('BK%04d.DC',i+1) ts_code,DATE '{day}' trade_date,
        '板块' as name,'甲' as "leading",'000001.SZ' leading_code,1::DOUBLE pct_change,
        2::DOUBLE leading_pct,100::DOUBLE total_mv,3::DOUBLE turnover_rate,
        10 up_num,2 down_num,'行业板块' idx_type,NULL::VARCHAR as level from range({n}) r(i)""",
    )
    return path


def _publish(instance, root, day, ds, n, *, pointer=True):
    # Use real checks while the list is absent. Stub only the producer bodies and Raw check.
    partitions = dg.StaticPartitionsDefinition([day])
    raw = "raw_tushare_" + ds
    silver = "silver_" + ds
    raw_path, silver_path, check = (
        (
            paths.raw_dc_member_path,
            paths.silver_dc_member_path,
            silver_dc_member_core_check,
        )
        if ds == MEM
        else (
            paths.raw_dc_daily_path,
            paths.silver_dc_daily_path,
            silver_dc_daily_core_check,
        )
    )
    result = check.node_def.compute_fn.decorated_fn(
        SimpleNamespace(partition_keys=(day,)),
        LakeRootResource(root_path=str(root)),
        _MemoryDuckDB(),
    )
    assert not result.passed
    assert (
        result.metadata["goldenshare/failure_samples"].value[0]["reason_code"]
        == "index_partition_missing"
    )

    @dg.asset(name=raw, partitions_def=partitions)
    def source():
        return dg.MaterializeResult(
            metadata={"dagster/uri": str(raw_path(root, day)), "dagster/row_count": n}
        )

    @dg.asset(name=silver, partitions_def=partitions, deps=[source] if pointer else [])
    def target():
        return dg.MaterializeResult(
            metadata={
                "dagster/uri": str(silver_path(root, day)),
                "dagster/row_count": n,
            }
        )

    @dg.asset_check(asset=source, name=raw + "_core_check", partitions_def=partitions)
    def raw_check():
        return dg.AssetCheckResult(passed=True)

    @dg.asset_check(
        asset=target,
        name=silver + "_core_check",
        partitions_def=partitions,
        blocking=True,
    )
    def failed():
        return result

    execution = dg.materialize(
        [source, target, raw_check, failed],
        partition_key=day,
        instance=instance,
        raise_on_error=False,
    )
    assert not execution.success


def _seed(instance, db, root, counts, index_sizes, *, pointer=True):
    for (day, ds), n in counts.items():
        _rows(db, root, day, ds, n)
        _publish(instance, root, day, ds, n, pointer=pointer)
        instance.add_dynamic_partitions(f"cn_a_{ds}_trade_days", [day])
    for day, n in index_sizes.items():
        index = _index(db, root, day, n)
        info = index.stat()
        version = [
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        ]
        instance.add_dynamic_partitions("cn_a_dc_index_trade_days", [day])
        _materialize(
            instance,
            key="silver_dc_index",
            partition=day,
            published={"dagster/uri": str(index), "dagster/row_count": n},
            check_metadata={
                "goldenshare/audit_board_classification_file_version": version
            }
            if day == DAY
            else {},
            checks=[("silver_dc_index_core_check", True)],
        )
    live = review.scoped_evidence(instance, review._scope(counts))
    return {
        (d, s): (
            live["raw_tushare_" + s, d].materialization.storage_id,
            live["silver_" + s, d].materialization.storage_id,
            live["silver_" + s, d].checks["silver_" + s + "_core_check"].id,
        )
        for d, s in counts
    }


@pytest.fixture
def lab(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    with (
        dg.DagsterInstance.local_temp(
            str(home), overrides={"telemetry": {"enabled": False}}
        ) as instance,
        connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=tmp_path),
            temp_policy="existing_no_spill",
        ) as db,
    ):
        yield instance, db, tmp_path / "lake"


@pytest.fixture
def pilot(lab, monkeypatch):
    monkeypatch.setattr(
        review, "TARGETS", _seed(*lab, {(DAY, MEM): 1, (DAY, DAILY): 2}, {DAY: 1})
    )
    return lab


def test_native_resume(pilot, monkeypatch):
    instance, _, root = pilot
    original = instance.report_runless_asset_event
    calls = []

    def crash(event):
        calls.append(event)
        original(event)
        raise InterruptedError("committed")

    monkeypatch.setattr(instance, "report_runless_asset_event", crash)
    result = review.preview(*pilot)
    assert not calls
    assert result["counts"] == {"pending": 2}
    confirm = result["confirmations"]["pilot"]
    with pytest.raises(ValueError, match="预演"):
        review.apply(*pilot, "pilot", "not-the-confirmed-digest")
    assert not calls
    with pytest.raises(InterruptedError):
        review.apply(*pilot, "pilot", confirm)
    assert len(calls) == 1
    assert review.preview(*pilot)["counts"] == {"verified": 1, "pending": 1}
    monkeypatch.setattr(instance, "report_runless_asset_event", original)
    start = monotonic()
    assert review.apply(*pilot, "pilot", confirm)["written"] == 1
    print("DC_RESUME", round(monotonic() - start, 4))
    assert review.verify(*pilot)["counts"] == {"verified": 2}
    assert review.apply(*pilot, "pilot", confirm)["written"] == 0
    # Read the physical check table independently of the preview path.
    with instance.event_log_storage.index_connection() as con:
        rows = con.exec_driver_sql("""select check_name,run_id,execution_status,materialization_event_storage_id
             from asset_check_executions where partition='2026-12-03' and check_name in
             ('silver_dc_member_core_check','silver_dc_daily_core_check') order by id""").fetchall()
    assert len(rows) == 4
    for (_, ds), (_, mid, _) in review.TARGETS.items():
        before, after = [r for r in rows if r[0] == "silver_" + ds + "_core_check"]
        assert before[1] and before[2:] == ("FAILED", mid)
        assert after[1:] == ("", "SUCCEEDED", mid)
    for row in rows[:2]:
        assert instance.get_run_by_id(row[1]).status == dg.DagsterRunStatus.FAILURE
    # Native target run + timestamp, and the two distinct versions read by daily audit.
    live = review.scoped_evidence(instance, review._scope(review.TARGETS))
    for (_, ds), (_, mid, fid) in review.TARGETS.items():
        asset = "silver_" + ds
        published = live[asset, DAY].materialization
        ev = live[asset, DAY].checks[asset + "_core_check"].evaluation
        assert ev.blocking and ev.passed and ev.partition == DAY
        ref = ev.target_materialization_data
        assert (ref.storage_id, ref.run_id, ref.timestamp) == (
            mid,
            published.run_id,
            published.timestamp,
        )
        assert ev.metadata["goldenshare/original_check_execution"].value == fid
        if ds == DAILY:
            assert ev.metadata["goldenshare/missing_quote_count"].value == 0
            field = "goldenshare/audit_board_classification_file_version"
            file = paths.silver_dc_index_path(root, DAY)
        else:
            field = "goldenshare/audit_file_version"
            file = paths.silver_dc_member_path(root, DAY)
        info = file.stat()
        assert ev.metadata[field].value == [
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        ]


def test_fixed_scope_and_read_only_cli():
    assert len(review.TARGETS) == 8 and len({d for d, _ in review.TARGETS}) == 7
    assert review.TARGETS[DAY, MEM] == (8599141, 8599169, 1930023)
    assert review.TARGETS[DAY, DAILY] == (8599197, 8599225, 1930025)
    assert all(d > "2026-07-21" for d, _ in review.TARGETS)
    for args in (
        ["preview", "--confirm", "foo"],
        ["verify", "--batch", "pilot"],
        ["apply", "--batch", "all", "--confirm", "x"],
        ["apply", "--batch", "pilot"],
    ):
        with pytest.raises(SystemExit):
            review.parse(["--storage", "local", *args])


def test_two_batches_at_observed_row_counts(lab, monkeypatch):
    # §19.1. Same row counts and schema, synthetic prices/identities, no production data.
    instance, _, root = lab
    counts = {
        ("2026-09-11", DAILY): 1031,
        ("2026-10-21", DAILY): 1043,
        ("2026-11-20", DAILY): 1081,
        ("2026-12-02", MEM): 110668,
        (DAY, MEM): 107275,
        (DAY, DAILY): 1089,
        ("2026-12-07", DAILY): 1094,
        ("2026-12-09", DAILY): 1094,
    }
    assert counts.keys() == review.TARGETS.keys()
    sizes = {d: n for (d, s), n in counts.items() if s == DAILY}
    sizes["2026-12-02"] = 1089
    monkeypatch.setattr(review, "TARGETS", _seed(*lab, counts, sizes))

    def no_history(*args, **kwargs):
        pytest.fail("unexpected quote history request")

    monkeypatch.setattr(
        "orchestrator.defs.resources.DuckDBResource.connect", no_history
    )
    metrics = {}
    reads = []

    storage = instance.event_log_storage
    original = storage.index_connection

    @contextmanager
    def track():
        with original() as connection:

            def collect(con, cursor, statement, *_):
                if statement.lstrip().upper().startswith(("SELECT", "WITH")):
                    reads.append(1)

            event.listen(connection, "before_cursor_execute", collect)
            yield connection

    monkeypatch.setattr(storage, "index_connection", track)

    def measure(name, fn, *args):
        reads.clear()
        start = monotonic()
        result = fn(*lab, *args)
        metrics[name] = (round(monotonic() - start, 4), len(reads))
        return result

    plan = measure("preview", review.preview)
    assert plan["counts"] == {"pending": 8}
    assert (
        len(
            {
                item[k]["path"]
                for item in plan["inputs"]
                for k in ("raw", "silver", "index")
            }
        )
        == 23
    )
    assert sum(row["silver"]["rows"] for row in plan["inputs"]) == 224375
    assert [
        x["index"]["recorded_version"]
        for x in plan["inputs"]
        if x["day"] == "2026-09-11"
    ] == [False]
    tokens = plan["confirmations"]
    with pytest.raises(ValueError, match="首批"):
        review.apply(*lab, "remaining", tokens["remaining"])
    assert measure("pilot", review.apply, "pilot", tokens["pilot"])["written"] == 2
    assert (
        measure("remaining", review.apply, "remaining", tokens["remaining"])["written"]
        == 6
    )
    assert measure("verify", review.verify)["counts"] == {"verified": 8}
    # Max event id, two scoped reads, slot occupancy, original failures, three partition sets.
    assert metrics["preview"][1] == metrics["verify"][1] == 8
    assert (
        measure("replay", review.apply, "remaining", tokens["remaining"])["written"]
        == 0
    )
    # A later file with a different physical date type must not hide behind the
    # first matching schema of a batch.
    late = paths.silver_dc_daily_path(root, "2026-12-09")
    lab[1].execute(
        f"create temp table bad_type as select * replace (trade_date::varchar as trade_date) from read_parquet('{late}',hive_partitioning=false)"
    )
    print(
        "DC_TEST",
        metrics,
        "file_bytes",
        sum(p.stat().st_size for p in root.rglob("*.parquet")),
    )
    _copy(lab[1], late, "select * from bad_type")
    with pytest.raises(ValueError, match="字段"):
        review.preview(*lab)


def test_missing_and_occupied_are_not_candidates(pilot):
    instance, _, _ = pilot
    live, occupied = review._events(instance, review.TARGETS)
    originals = review._originals(instance, review.TARGETS)
    key = (DAY, MEM)
    name = "silver_dc_member_core_check"
    assert (
        review._state(key, live, {("silver_dc_member", DAY, name)}, originals)
        == "conflict"
    )
    assert review._state(key, live, occupied, {}) == "missing_check"
    # A later publication with no check cannot inherit an earlier check.
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key="silver_dc_member", partition=DAY)
    )
    assert review.preview(*pilot)["counts"] == {"missing_check": 1, "pending": 1}
    with pytest.raises(ValueError, match="预演"):
        review.apply(*pilot, "pilot", "x")


def test_incorrect_raw_link_and_absent_list(lab, monkeypatch):
    instance, db, root = lab
    _rows(db, root, DAY, MEM)
    _publish(instance, root, DAY, MEM, 1, pointer=False)
    scope = review._scope([(DAY, MEM)])
    live = review.scoped_evidence(instance, scope)
    member = live["silver_dc_member", DAY]
    monkeypatch.setattr(
        review,
        "TARGETS",
        {
            (DAY, MEM): (
                live["raw_tushare_dc_member", DAY].materialization.storage_id,
                member.materialization.storage_id,
                member.checks["silver_dc_member_core_check"].id,
            )
        },
    )
    assert review.preview(*lab)["counts"] == {"missing_materialization": 1}
    _materialize(
        instance,
        key="silver_dc_index",
        partition=DAY,
        checks=[("silver_dc_index_core_check", True)],
    )
    assert review.preview(*lab)["counts"] == {"conflict": 1}


def test_file_changes_and_unsupported_gaps(pilot):
    _, db, root = pilot
    before = review.preview(*pilot)
    path = paths.silver_dc_member_path(root, DAY)
    for field, pattern in (
        ("'乙' as name", "原始层"),
        ("1::INTEGER as name", "字段"),
        ("'甲' as name from range(2)", "标准层复核"),
    ):
        _copy(
            db,
            path,
            f"select date '{DAY}' trade_date,'BK0001.DC' ts_code,'000001.SZ' con_code,{field}",
        )
        with pytest.raises(ValueError, match=pattern):
            review.preview(*pilot)
    _copy(
        db,
        path,
        f"select date '{DAY}' trade_date,'BK9999.DC' ts_code,'000001.SZ' con_code,'甲' as name",
    )
    with pytest.raises(ValueError, match="标准层复核"):
        review.preview(*pilot)
    _rows(db, root, DAY, MEM, 1)
    with pytest.raises(ValueError, match="预演"):
        review.apply(*pilot, "pilot", before["confirmations"]["pilot"])
    daily = paths.silver_dc_daily_path(root, DAY)
    db.execute(
        f"create temp table changed as select * replace ('BK9999.DC' as ts_code) from read_parquet('{daily}',hive_partitioning=false)"
    )
    _copy(db, daily, "select * from changed")
    with pytest.raises(ValueError, match="行情覆盖变化"):
        review.preview(*pilot)


def test_other_failure_and_pre_send_change(pilot, monkeypatch):
    instance, _, root = pilot
    live, occupied = review._events(instance, review.TARGETS)
    originals = review._originals(instance, review.TARGETS)
    key = (DAY, MEM)
    # Replace just the original failure metadata to isolate classification from storage.
    original = review.metadata
    with monkeypatch.context() as patch:
        patch.setattr(
            review,
            "metadata",
            lambda event: {**original(event), "failed_rules": ["row_count_positive"]},
        )
        assert review._state(key, live, occupied, originals) == "conflict"
    token = review.preview(*pilot)["confirmations"]["pilot"]
    with monkeypatch.context() as patch:
        patch.setattr(
            instance,
            "get_runs",
            lambda **kw: [
                SimpleNamespace(
                    tags={"dagster/partition": DAY},
                    asset_selection=None,
                    job_name="silver_dc_member_update_job",
                    run_id="busy",
                )
            ],
        )
        with pytest.raises(ValueError, match="存在写入"):
            review.apply(*pilot, "pilot", token)

    def change(*_):
        paths.silver_dc_member_path(root, DAY).touch()

    monkeypatch.setattr(review, "_writers", change)
    with pytest.raises(ValueError, match="文件变更"):
        review.apply(*pilot, "pilot", token)
    assert review.preview(*pilot)["counts"] == {"pending": 2}


@pytest.mark.parametrize("wrong_target", [False, True])
def test_external_check_is_not_our_repair(pilot, wrong_target):
    instance, _, _ = pilot
    live = review.scoped_evidence(instance, review._scope(review.TARGETS))
    target = live[
        "silver_dc_daily" if wrong_target else "silver_dc_member", DAY
    ].materialization
    instance.report_runless_asset_event(
        dg.AssetCheckEvaluation(
            asset_key=dg.AssetKey("silver_dc_member"),
            partition=DAY,
            check_name="silver_dc_member_core_check",
            passed=True,
            blocking=True,
            target_materialization_data=review.AssetCheckEvaluationTargetMaterializationData(
                storage_id=target.storage_id,
                run_id=target.run_id,
                timestamp=target.timestamp,
            ),
        )
    )
    if wrong_target:
        with pytest.raises(ValueError, match="检查未绑定"):
            review.preview(*pilot)
    else:
        plan = review.preview(*pilot)
        assert plan["counts"] == {"passed": 1, "pending": 1}
        report = review.apply(*pilot, "pilot", plan["confirmations"]["pilot"])
        assert report["written"] == 1 and report["counts"] == {
            "passed": 1,
            "verified": 1,
        }
        with pytest.raises(ValueError, match="未核实"):
            review.verify(*pilot)


def test_partial_event_is_not_safe_to_repeat(pilot, monkeypatch):
    # Both PostgreSQL and SQLite call store_asset_check_event after committing the event.
    instance, _, _ = pilot
    store = instance.event_log_storage
    token = review.preview(*pilot)["confirmations"]["pilot"]

    def interrupt(*args):
        raise InterruptedError("event committed, evaluation missing")

    with monkeypatch.context() as patch:
        patch.setattr(store, "store_asset_check_event", interrupt)
        with pytest.raises(InterruptedError):
            review.apply(*pilot, "pilot", token)
    with store.index_connection() as con:
        assert (
            con.exec_driver_sql(
                "SELECT count(*) FROM event_logs WHERE run_id='' AND dagster_event_type='ASSET_CHECK_EVALUATION'"
            ).scalar_one()
            == 1
        )
        assert (
            con.exec_driver_sql(
                "SELECT count(*) FROM asset_check_executions WHERE run_id=''"
            ).scalar_one()
            == 0
        )
    with pytest.raises(ValueError, match="检查事件未完整登记"):
        review.apply(*pilot, "pilot", token)
