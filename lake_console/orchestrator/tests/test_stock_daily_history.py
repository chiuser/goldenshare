"""Isolated synthetic inputs. Counts from migration LLD §6; values and codes are synthetic.
Raw and Silver schemas are literal projections of run_contracts/asset_column_schemas.py.
The standalone Dagster instance uses local storage, never the workspace configuration.
"""

import hashlib
import io
import zipfile
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_history as history
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.bootstrap import stock_daily_history_files as files
from orchestrator.defs.bootstrap import stock_daily_history_plan as plan
from orchestrator.defs.daily_data_audit.evidence import verified_stock_daily
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import stock_silver_publication as pub

DAY = "2025-04-07"
OP = "test-repair"
PRIOR = {"id": None}
ITEM = {"raw": 3, "old": 1, "total": 3, "codes": ["000002.SZ", "000003.SZ"]}
DAYS = {"2025-04-03": 5393, DAY: 5391, "2025-04-08": 5392}
STORAGE = "postgresql://fake@127.0.0.1:5432/isolated"


@pytest.fixture
def db(tmp_path):
    with connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=tmp_path),
        temp_policy="existing_no_spill",
    ) as connection:
        yield connection


@pytest.fixture
def lab(tmp_path, monkeypatch, db):
    root, staging = tmp_path / "lake", tmp_path / "staging"
    root.mkdir()
    staging.mkdir()
    for module in (pub, paths):
        monkeypatch.setattr(module, "DEFAULT_LAKE_ROOT", str(root))
        monkeypatch.setattr(module, "DEFAULT_LAKE_STAGING_ROOT", str(staging))
    directory = plan.work_directory(staging, OP)
    directory.mkdir(parents=True)
    fragment = directory / "2025-04.json"
    plan.save(fragment, {DAY: ITEM})
    basic = paths.silver_stock_basic_path(root)
    basic.parent.mkdir(parents=True)
    basic.write_bytes(b"freshness checked via separate Dagster adapter")
    monkeypatch.setattr(
        files, "assert_silver_stock_basic_fresh_for_stock_daily", lambda *_: None
    )
    return SimpleNamespace(
        root=root,
        staging=staging,
        directory=directory,
        db=db,
        fragment=fragment,
        snapshots=files.Snapshots(db, None, DAY),
    )


def write(db, path, query):
    path.parent.mkdir(exist_ok=True, parents=True)
    db.execute(copy_query_to_parquet(query, path))


def seed(lab, day=DAY, total=3, old=1, *, fault="", life=True):
    db = lab.db
    if life:
        write(
            db,
            paths.silver_stock_lifecycle_path(lab.root),
            f"""
            SELECT printf('%06d.SZ',i) ts_code, DATE '2014-01-02' list_date,
            CASE WHEN i>{old} THEN DATE '2026-01-01' END delist_date, true is_cny_stock
            FROM range(1,{total + 1}) t(i)""",
        )
    raw = f"""SELECT printf('%06d.SZ',i) ts_code, '{day.replace("-", "")}' trade_date,
        10.0::DOUBLE AS open, 11::DOUBLE high, 9::DOUBLE low, 9::DOUBLE AS close,
        10::DOUBLE pre_close, -1::DOUBLE AS change, -10::DOUBLE pct_chg,
        2::DOUBLE vol, 1.8::DOUBLE amount FROM range(1,{total + 1}) t(i)"""
    silver = f"""SELECT ts_code, DATE '{day}' trade_date, open, high, low, close, pre_close,
        change AS change_amount, pct_chg, vol, amount FROM ({raw}) WHERE ts_code<='{old:06}.SZ'"""
    if fault == "price":
        raw = raw.replace("11::DOUBLE high", "8::DOUBLE high")
        silver = silver.replace("11::DOUBLE high", "8::DOUBLE high")
    if fault == "date":
        raw = raw.replace("20250407", "20250408")
    if fault == "schema":
        raw = raw.replace("2::DOUBLE vol", "2::INTEGER vol")
    if fault in ("conflict", "duplicate"):
        change = " REPLACE(3::DOUBLE AS vol)" if fault == "conflict" else ""
        raw += f" UNION ALL SELECT *{change} FROM ({raw}) WHERE ts_code='000001.SZ'"
    if fault == "changed":
        silver = silver.replace("2::DOUBLE vol", "3::DOUBLE vol")
    if fault == "wrongday":
        silver = silver.replace("DATE '2025-04-07'", "DATE '2025-04-08'")
    write(db, paths.raw_stock_daily_path(lab.root, day), raw)
    write(db, paths.silver_stock_daily_path(lab.root, day), silver)
    write(
        db,
        paths.silver_stock_suspend_daily_path(lab.root, day),
        """
        SELECT NULL::VARCHAR ts_code, NULL::DATE trade_date,
               NULL::VARCHAR suspend_timing, NULL::VARCHAR suspend_type WHERE FALSE""",
    )


def repair(lab, item=ITEM, **kwargs):
    return files.RepairDay(
        lab.root,
        DAY,
        item,
        "plan",
        lab.fragment,
        files.required_version(lab.fragment),
        lab.snapshots,
        kwargs.get("registered", {DAY}),
        "2026-12-12",
        PRIOR,
        kwargs.get("cancel", lambda: None),
    )


def read(lab):
    return files.read_receipt(
        lab.staging, paths.silver_stock_daily_path(lab.root, DAY), OP, "plan", DAY
    )


def test_add_only_and_reentry(lab, monkeypatch):
    seed(lab)
    calls = []
    original = pub._digest
    monkeypatch.setattr(
        pub, "_digest", lambda path: calls.append(path) or original(path)
    )
    first = repair(lab).publish(OP)
    assert first["codes"] == ITEM["codes"] and len(first["failures"]) == 6
    assert first["downstream"]["buckets"]["down_7_10_count"] == 2
    assert first["downstream"]["down"] == 2
    assert not any(first["failures"].values()) and first["decodes"] == 4
    target = paths.silver_stock_daily_path(lab.root, DAY)
    assert len(calls) == 2 and calls[1] == target
    assert lab.db.execute(
        f"SELECT ts_code,change_amount FROM {read_parquet(target)} ORDER BY 1"
    ).fetchall() == [("000001.SZ", -1.0), ("000002.SZ", -1.0), ("000003.SZ", -1.0)]
    again = repair(lab)
    assert again.publish(OP) == first and not again.reads and len(calls) == 2


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("date", "日期"),
        ("schema", "schema"),
        ("price", "value_domain"),
        ("conflict", "冲突"),
        ("changed", "原值"),
        ("wrongday", "旧键"),
        ("wrongkey", "新增键"),
        ("partial", "新增键"),
        ("unregistered", "partition_allowed"),
        ("missing", "part-000"),
        ("extra", "新增键"),
    ],
)
def test_reject_changes(lab, fault, reason):
    seed(lab, old=2 if fault == "partial" else 1, fault=fault)
    target = paths.silver_stock_daily_path(lab.root, DAY)
    if fault == "missing":
        target.unlink()
    before = pub._identity(target)
    item = dict(ITEM, raw=4) if fault == "conflict" else ITEM
    if fault == "wrongkey":
        item = dict(ITEM, codes=["000002.SZ", "000004.SZ"])
    if fault == "extra":
        item = dict(ITEM, codes=["000003.SZ"])
    with pytest.raises((ValueError, FileNotFoundError), match=reason):
        repair(
            lab, item, registered=set() if fault == "unregistered" else {DAY}
        ).publish(OP)
    assert pub._identity(target) == before


def test_exact_duplicate_and_equivalent_never_replaced(lab):
    seed(lab, old=3, fault="duplicate")
    target = paths.silver_stock_daily_path(lab.root, DAY)
    before = pub._identity(target)
    result = repair(lab, dict(ITEM, raw=4)).publish(OP)
    assert result["equivalent"] and not result["codes"] and result["decodes"] == 3
    assert pub._identity(target) == before
    assert read(lab)["status"] == "equivalent"
    with pytest.raises(ValueError, match="待确认"):
        history.confirmed_receipts(lab.root, lab.staging, OP, "plan", {DAY: ITEM})


def interrupted():
    raise InterruptedError("stop")


def pause(lab, monkeypatch):
    with monkeypatch.context() as changes:
        changes.setattr(files.RepairDay, "before_replace", lambda *_: interrupted())
        with pytest.raises(InterruptedError):
            repair(lab).publish(OP)
    assert read(lab)["status"] == "promoting"


@pytest.mark.parametrize(
    "change", ["none", "snapshot", "projection", "raw", "candidate", "target"]
)
def test_resume_validated(lab, monkeypatch, change):
    seed(lab)
    pause(lab, monkeypatch)
    if change in ("snapshot", "projection"):
        new_date = "2015-01-01" if change == "snapshot" else "2026-01-01"
        write(
            lab.db,
            paths.silver_stock_lifecycle_path(lab.root),
            f"""
            SELECT printf('%06d.SZ',i) ts_code, DATE '{new_date}' list_date,
            NULL::DATE delist_date, true is_cny_stock FROM range(1,4) t(i)""",
        )
    if change == "candidate":
        from pathlib import Path

        Path(read(lab)["candidate"]).write_bytes(b"bad")
    if change == "raw":
        paths.raw_stock_daily_path(lab.root, DAY).touch()
    if change == "target":
        paths.silver_stock_daily_path(lab.root, DAY).touch()
    second = repair(lab)
    if change in ("candidate", "raw", "target", "projection"):
        with pytest.raises(ValueError):
            second.publish(OP)
        assert read(lab)["status"] == "promoting"
        return
    second.publish(OP)
    assert len(second.reads) == (4 if change == "snapshot" else 0)
    assert read(lab)["status"] == "promoted"


def test_post_rename_restart_without_source(lab, monkeypatch):
    seed(lab)
    target = paths.silver_stock_daily_path(lab.root, DAY)
    sync = pub._sync_directory
    with monkeypatch.context() as changes:
        changes.setattr(
            pub,
            "_sync_directory",
            lambda path: interrupted() if path == target.parent else sync(path),
        )
        with pytest.raises(InterruptedError):
            repair(lab).publish(OP)
    version = pub._identity(target)
    paths.raw_stock_daily_path(lab.root, DAY).unlink()
    resumed = repair(lab)
    resumed.publish(OP)
    assert not resumed.reads and read(lab)["after"] == version


def test_archive_and_month_filter(lab, monkeypatch):
    body = b"2025-04-07,000002.SZ\n2025-04-07,000003.SZ\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(
            "01_股票日线待恢复清单.csv", "交易日,股票代码\n".encode("utf-8-sig") + body
        )
        archive.writestr(
            "02_逐日核对.csv",
            (
                "交易日,Raw行数,正式Silver行数,重算行数,待增加,待删除,原值差异,交易状态核实后应有\n"
                "2025-04-07,3,1,3,2,0,0,3\n2026-04-22,5497,5497,5497,0,0,0,5497\n"
            ).encode("utf-8-sig"),
        )
        archive.writestr(
            "03_逐股核对.csv",
            (
                "股票代码,首次待恢复,末次待恢复,待恢复行数,其中2023年11月1日以来\n"
                "000002.SZ,2025-04-07,2025-04-07,1,1\n000003.SZ,2025-04-07,2025-04-07,1,1\n"
            ).encode("utf-8-sig"),
        )
    source = lab.root.parent / "original.zip"
    source.write_bytes(buf.getvalue())
    monkeypatch.setattr(plan, "ARCHIVE", source)
    with pytest.raises(ValueError, match="审计包"):
        plan.prepare(lab.db, lab.directory, STORAGE)
    monkeypatch.setattr(plan, "ARCHIVE_SHA", hashlib.sha256(buf.getvalue()).hexdigest())
    monkeypatch.setattr(plan, "KEYS_SHA", hashlib.sha256(body).hexdigest())
    sha = plan.prepare(lab.db, lab.directory, STORAGE)
    source.unlink()
    assert plan.prepare(lab.db, lab.directory, STORAGE) == sha
    frozen = plan.read_json(lab.directory / "plan.json")
    assert plan.read_batch(lab.directory, frozen, [DAY])[2] == {DAY: ITEM}
    for bad in (["2026-04-22"], [DAY, DAY], [DAY, "2025-05-01"], []):
        with pytest.raises(ValueError):
            plan.read_batch(lab.directory, frozen, bad)
    plan.save(lab.fragment, {})
    with pytest.raises(ValueError, match="片段"):
        plan.read_batch(lab.directory, frozen, [DAY])


@pytest.fixture
def instance(tmp_path):
    (tmp_path / "instance").mkdir()
    with dg.DagsterInstance.local_temp(
        str(tmp_path / "instance"), overrides={"telemetry": {"enabled": False}}
    ) as local:
        local.add_dynamic_partitions(history.cn_a_stock_trade_days.name, list(DAYS))
        yield local


def test_three_day_chain(lab, instance, monkeypatch):
    # Sizes model the prior audit. Identifiers and price values are independent fixtures.
    items = {}
    for day, n in DAYS.items():
        seed(lab, day, n, n - 25, life=False)
        items[day] = {
            "raw": n,
            "old": n - 25,
            "total": n,
            "codes": [f"{i:06}.SZ" for i in range(n - 24, n + 1)],
        }
    # On April 3 the 5392nd stock trades too. Use a distinct suspension for April 7 instead.
    write(
        lab.db,
        paths.silver_stock_lifecycle_path(lab.root),
        """
        SELECT printf('%06d.SZ',i) ts_code, DATE '2014-01-02' list_date,
            CASE WHEN i=5393 THEN DATE '2025-04-07' END delist_date, true is_cny_stock
        FROM range(1,5394) t(i)""",
    )
    write(
        lab.db,
        paths.silver_stock_suspend_daily_path(lab.root, DAY),
        """
        SELECT '005392.SZ' ts_code, DATE '2025-04-07' trade_date, NULL::VARCHAR suspend_timing, 'S' suspend_type""",
    )
    plan.save(lab.fragment, items)
    frozen = {
        "algorithm": plan.ALGORITHM,
        "facts": plan.VERSION,
        "operation": lab.directory.name,
        "keys": plan.KEYS_SHA,
        "archive": plan.ARCHIVE_SHA,
        "storage": STORAGE,
        "months": {
            "2025-04": {"sha": plan.digest(items), "dates": dict.fromkeys(DAYS, 25)}
        },
    }
    plan.save(lab.directory / "plan.json", frozen)
    monkeypatch.setattr(
        history.storage, "existing_event_instance", lambda **_: nullcontext(instance)
    )
    monkeypatch.setattr(
        history, "connect_configured_duckdb", lambda **_: nullcontext(lab.db)
    )
    args = SimpleNamespace(
        operation=OP,
        plan=plan.digest(frozen),
        dates=list(DAYS),
        storage=STORAGE,
        environment_reviewed=True,
        confirm=None,
    )

    def run(action, confirm=None):
        args.action = action
        args.confirm = confirm
        return history.execute(args, lambda: None)

    snapshot = {path: pub._identity(path) for path in lab.root.rglob("*.parquet")}
    preview = run("preview")
    assert snapshot == {p: pub._identity(p) for p in snapshot}
    with pytest.raises(ValueError):
        run("publish", "wrong")
    result = run("publish", preview["confirmation"])
    assert result["snapshot_reads"] == {"life": 1}
    assert not instance.get_latest_materialization_event(dg.AssetKey(plan.ASSET))
    pending = run("preview-events")
    assert sum(len(item["missing"]) for item in pending["pending"].values()) == 21
    run("register", pending["confirmation"])
    for day in DAYS:
        assert verified_stock_daily(instance, lab.root, day)
    assert run("summary") == {
        "added": 75,
        "verified": 3,
        "equivalent_pending": 0,
        "pending": 0,
        "files": 3,
        "expected_dates": 3,
        "complete": True,
    }
    again = run("preview")
    assert run("publish", again["confirmation"])["snapshot_reads"] == {}
    pending = run("preview-events")
    assert all(not entry["missing"] for entry in pending["pending"].values())
    run("register", pending["confirmation"])


@pytest.mark.parametrize("after", [1, 4, 7])
def test_native_event_interruption_and_replay(lab, instance, monkeypatch, after):
    seed(lab)
    # Even if old data has materialized, a new file needs its own materialization.
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=plan.ASSET, partition=DAY)
    )
    work = repair(lab)
    work.previous_event = events.prior_events(instance, [DAY])[DAY]
    assert work.previous_event["id"]
    work.publish(OP)
    receipts = {DAY: read(lab)}

    def inspect():
        return events.inspect_events(instance, lab.directory, receipts)[0]

    def replay():
        events.register(
            instance, lab.directory, receipts, plan.digest(inspect()), lambda: None
        )

    assert len(inspect()[DAY]["missing"]) == 7
    sent = []
    report = instance.report_runless_asset_event

    def crash(event):
        report(event)
        sent.append(event)
        if len(sent) == after:
            interrupted()

    monkeypatch.setattr(instance, "report_runless_asset_event", crash)
    with pytest.raises(InterruptedError):
        replay()
    assert len(inspect()[DAY]["missing"]) == 7 - after
    replay()
    replay()
    assert len(sent) == 7
    assert verified_stock_daily(instance, lab.root, DAY)
    report(dg.AssetMaterialization(asset_key=plan.ASSET, partition=DAY))
    with pytest.raises(ValueError, match="最新物化"):
        replay()


@pytest.mark.parametrize("case", ["unbound", "failed", "uncertain"])
def test_event_rejects_conflict(lab, instance, case):
    seed(lab)
    repair(lab).publish(OP)
    receipt = read(lab)
    if case == "uncertain":
        plan.save(
            lab.directory / f"events-{DAY}.json",
            {"intent": "materialization", "receipt": plan.digest(receipt)},
        )
    else:
        instance.report_runless_asset_event(
            events._event(receipt, "materialization", None)
        )
        mat = events.evidence(instance, [DAY], {plan.ASSET: ()})[
            plan.ASSET, DAY
        ].materialization
        check = events.AssetCheckEvaluation(
            asset_key=dg.AssetKey(plan.ASSET),
            check_name=events.CHECKS[0],
            passed=case != "failed",
            blocking=True,
            partition=DAY,
            target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                run_id=mat.run_id,
                timestamp=mat.timestamp,
                storage_id=mat.storage_id + int(case == "unbound"),
            ),
        )
        instance.report_runless_asset_event(check)
    with pytest.raises(ValueError, match="未绑定|检查失败|不确定"):
        events.inspect_events(instance, lab.directory, {DAY: receipt})


def test_stage_and_instance_scope(lab):
    with pytest.raises(ValueError, match="试点"):
        history.enforce_order(["2025-05-05"], {}, {})
    with pytest.raises(ValueError, match="优先"):
        history.enforce_order(
            ["2014-01-02"],
            {"months": {"2025-05": {"dates": {"2025-05-05": 1}}}},
            dict.fromkeys(DAYS, 1),
        )
    with (
        pytest.raises(
            history.storage.contract.ConfirmedFactsError, match="instance_home_mismatch"
        ),
        history.storage.existing_event_instance(
            plan=SimpleNamespace(instance_home=str(lab.directory))
        ),
    ):
        pytest.fail("wrong instance accepted")


@pytest.mark.parametrize(
    "point", ["before_copy", "validated", "cross_device", "broken_candidate"]
)
def test_abort_before_commit(lab, monkeypatch, point):
    seed(lab)
    old = pub._identity(paths.silver_stock_daily_path(lab.root, DAY))
    with monkeypatch.context() as patch:
        error = InterruptedError
        if point == "before_copy":
            steps = iter([None, True])
            work = repair(lab, cancel=lambda: interrupted() if next(steps) else None)
        else:
            work = repair(lab)
        if point == "validated":
            save = pub._save_receipt

            def after(path, value):
                save(path, value)
                if value.get("status") == "validated":
                    interrupted()

            patch.setattr(pub, "_save_receipt", after)
        if point == "cross_device":
            error = OSError
            from pathlib import Path

            stat = Path.stat

            def different_device(path, *args, **kwargs):
                result = stat(path, *args, **kwargs)
                if path.name.startswith("attempt="):
                    return type(result)((*result[:2], -1, *result[3:]))
                return result

            patch.setattr(Path, "stat", different_device)
        if point == "broken_candidate":
            error = ValueError
            original = work.validate

            def bad(path):
                write(
                    lab.db,
                    path,
                    "SELECT * FROM repair_new UNION ALL SELECT * FROM repair_new LIMIT 4",
                )
                original(path)

            patch.setattr(work, "validate", bad)
        with pytest.raises(error):
            work.publish(OP)
    assert pub._identity(paths.silver_stock_daily_path(lab.root, DAY)) == old
    retry = repair(lab)
    retry.publish(OP)
    assert len(retry.reads) == (0 if point == "validated" else 4)


def test_stale_preview_and_snapshot_between_dates(lab):
    seed(lab)
    work = repair(lab)
    raw = paths.raw_stock_daily_path(lab.root, DAY)
    work.preview_versions = {str(raw): pub._identity(raw)}
    raw.touch()
    with pytest.raises(ValueError, match="preview"):
        work.publish(OP)
    assert not work.reads


def test_synthetic_plan_volume_without_quote_files(lab, monkeypatch):
    # Model 2,989 weekdays, 241 distinct codes, exactly 439,856 keys.
    # 147 per day + 473 extra. These are not historical trading dates.
    db = lab.db
    db.execute("""CREATE TEMP TABLE synthetic AS WITH weekdays AS (
        SELECT d::DATE AS day, row_number() OVER (ORDER BY d) AS i
        FROM generate_series(DATE '2014-01-01',DATE '2026-12-11',INTERVAL 1 DAY) series(d)
        WHERE isodow(d)<=5 ORDER BY day LIMIT 2989)
        SELECT day,printf('%06d.SZ',1+(i+j)%241) code FROM weekdays,range(148) keys(j)
        WHERE j<147 OR i<=473""")
    body = db.execute(
        """SELECT string_agg(day::VARCHAR||','||code||chr(10),'' ORDER BY day,code) FROM synthetic"""
    ).fetchone()[0]
    days = db.execute("""SELECT string_agg(printf('%s,%d,1,%d,%d,0,0,%d',day::VARCHAR,n+1,n+1,n,n+1),chr(10) ORDER BY day)
           FROM (SELECT day,count(*) n FROM synthetic GROUP BY day)""").fetchone()[0]
    stocks = db.execute("""SELECT string_agg(printf('%s,%s,%s,%d,%d',code,lo::VARCHAR,hi::VARCHAR,n,recent),chr(10) ORDER BY code)
        FROM (SELECT code,min(day) lo,max(day) hi,count(*) n,countif(day>=DATE '2023-11-01') recent
              FROM synthetic GROUP BY code)""").fetchone()[0]
    source = lab.root.parent / "sized.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "01_股票日线待恢复清单.csv",
            ("交易日,股票代码\n" + body).encode("utf-8-sig"),
        )
        archive.writestr(
            "02_逐日核对.csv",
            (
                "交易日,Raw行数,正式Silver行数,重算行数,待增加,待删除,原值差异,交易状态核实后应有\n"
                + days
                + "\n"
            ).encode("utf-8-sig"),
        )
        archive.writestr(
            "03_逐股核对.csv",
            (
                "股票代码,首次待恢复,末次待恢复,待恢复行数,其中2023年11月1日以来\n"
                + stocks
                + "\n"
            ).encode("utf-8-sig"),
        )
    monkeypatch.setattr(plan, "ARCHIVE", source)
    monkeypatch.setattr(
        plan, "ARCHIVE_SHA", hashlib.sha256(source.read_bytes()).hexdigest()
    )
    monkeypatch.setattr(plan, "KEYS_SHA", hashlib.sha256(body.encode()).hexdigest())
    plan.prepare(db, lab.directory, STORAGE)
    frozen = plan.read_json(lab.directory / "plan.json")
    counts = [item["dates"] for item in frozen["months"].values()]
    assert (
        sum(map(len, counts)) == 2989 and sum(sum(m.values()) for m in counts) == 439856
    )
    busiest = max(counts, key=len)
    assert len(busiest) == 23
    assert (
        plan.read_batch(lab.directory, frozen, list(busiest))[2].keys()
        == busiest.keys()
    )
    assert list(lab.root.rglob("*.parquet")) == [
        paths.silver_stock_basic_path(lab.root)
    ]


def test_old_runless_key_stops_before_replacement_but_not_another_day(lab, instance):
    seed(lab)
    key = dg.AssetKey(plan.ASSET)
    target = paths.silver_stock_daily_path(lab.root, DAY)
    before = pub._identity(target)
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=key, partition=DAY)
    )
    mat = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=key), limit=1
    ).records[0]
    instance.report_runless_asset_event(
        events.AssetCheckEvaluation(
            asset_key=key,
            check_name=events.CHECKS[0],
            partition=DAY,
            passed=True,
            blocking=True,
            target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
            ),
        )
    )
    # An intervening publication hides the old check in the normal latest-only view.
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=key, partition=DAY)
    )
    lab.snapshots.instance = instance
    with pytest.raises(ValueError, match="既有无任务编号检查"):
        history.file_preview(
            lab.root, lab.staging, OP, "plan", {DAY: ITEM}, lab.snapshots
        )
    assert events.prior_events(instance, ["2025-04-08"])["2025-04-08"]["id"] is None
    assert pub._identity(target) == before and not read(lab)


def test_busy_month_resume_after_progress_write_failure(lab, instance, monkeypatch):
    # A synthetic 23-date month with one template, exercising real monthly SQL and runless events.
    days = [f"2025-07-{i:02d}" for i in range(1, 32) if date(2025, 7, i).weekday() < 5]
    assert len(days) == 23
    instance.add_dynamic_partitions(history.cn_a_stock_trade_days.name, days)
    lab.snapshots.instance = instance
    lab.snapshots.last_day = days[-1]
    for day in days:
        seed(lab, day=day, life=day == days[0])
    fragment = lab.directory / "2025-07.json"
    items = dict.fromkeys(days, ITEM)
    plan.save(fragment, items)

    def preview():
        return history.file_preview(
            lab.root, lab.staging, OP, "plan", items, lab.snapshots
        )

    def run(batch):
        history.publish_batch(
            lab.root,
            lab.directory,
            OP,
            batch,
            fragment,
            pub._identity(fragment),
            items,
            lab.snapshots,
            set(days),
            lambda: None,
        )

    save = plan.save
    with monkeypatch.context() as patch:

        def fail(path, value):
            if path.name.startswith("progress-"):
                interrupted()
            save(path, value)

        patch.setattr(plan, "save", fail)
        with pytest.raises(InterruptedError):
            run(preview())
    next_batch = preview()
    assert next_batch["dates"][days[0]]["status"] == "promoted"
    assert all(next_batch["dates"][d]["status"] == "new" for d in days[1:])
    run(next_batch)
    assert plan.read_json(lab.directory / f"progress-{days[0]}.json")["recovered"]
    receipts = history.confirmed_receipts(lab.root, lab.staging, OP, "plan", items)
    assert lab.snapshots.reads == {"life": 1}
    assert sum(v["result"]["decodes"] for v in receipts.values()) == 92
    pending, _ = events.inspect_events(instance, lab.directory, receipts)
    assert sum(len(v["missing"]) for v in pending.values()) == 161
    assert (
        len(
            events.register(
                instance, lab.directory, receipts, plan.digest(pending), lambda: None
            )
        )
        == 23
    )


def test_known_upstream_failure_does_not_use_absence_rule(instance):
    key = dg.AssetKey("raw_tushare_stock_daily")
    instance.report_runless_asset_event(
        dg.AssetMaterialization(asset_key=key, partition=DAY)
    )
    mat = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=key), limit=1
    ).records[0]
    instance.report_runless_asset_event(
        events.AssetCheckEvaluation(
            asset_key=key,
            check_name="raw_stock_daily_contract_check",
            partition=DAY,
            passed=False,
            blocking=True,
            target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
            ),
        )
    )
    with pytest.raises(ValueError, match="已有失败"):
        events.prior_events(instance, [DAY])
