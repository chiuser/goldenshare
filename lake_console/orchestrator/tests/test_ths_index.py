"""Public downloader with scripted transport, real Parquet and isolated Dagster events."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.assets.ths_index import raw_tushare_ths_index, silver_ths_index
from orchestrator.defs.checks.ths_index_checks import (
    raw_tushare_ths_index_partition_contract_check,
    silver_ths_index_partition_contract_check,
)
from orchestrator.defs.daily_data_audit import registry
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.daily_data_audit.evidence import (
    find_audit_changes,
    load_evidence,
)
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.io import ths_index as io
from orchestrator.defs.jobs.ths_index import raw_ths_index_update_job
from orchestrator.defs.partitions import cn_a_ths_index_trade_days
from orchestrator.defs.paths import (
    raw_ths_index_path,
    silver_ths_index_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_index as contract
from orchestrator.defs.sensors.ths_index_sensor import (
    evaluate_ths_index,
    raw_ths_index_update_job_sensor,
    ths_index_trade_day_partition_sensor,
)
from orchestrator.tushare_download import (
    DownloadError,
    DownloadErrorCode,
    DownloadMode,
    DownloadTask,
)
from orchestrator.tushare_download.configuration import ConfigurationSnapshot
from orchestrator.tushare_download.contract_registry import ContractRegistry
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_api import (
    TushareDownloader,
    _build_downloader,
)
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests.tushare_download.fixtures import FakeClock, ScriptTransport

DATE = date(2026, 12, 11)
DAY = "2026-12-11"
AT = datetime(2026, 12, 11, 9, 30, tzinfo=contract.SHANGHAI)
# Tushare doc 259 and 2026-12-12 sample shape. Synthetic codes and values allow
# additional classifications and unspecified markets without fixing source totals.
FIELDS = ("ts_code", "name", "count", "exchange", "list_date", "type")
ROWS = [
    ("A.TI", "新板块", None, "A", "20261211", "N"),
    ("B.TI", "港股", 2, "HK", "20190101", "I"),
    ("C.TI", "美股", 3, "US", None, "S"),
    ("D.TI", None, 0, None, None, None),
]


def scripted(monkeypatch, reply):
    clock = FakeClock()
    calls = []
    client = _build_downloader(
        ConfigurationSnapshot("fixture", "http://127.0.0.1:1"),
        ContractRegistry(CONTRACTS),
        DatasetTransportMapping(BINDINGS),
        lambda binding, clock: ScriptTransport(reply, calls),
        clock,
        clock.sleep,
    )
    monkeypatch.setattr(TushareDownloader, "load", classmethod(lambda cls: client))
    monkeypatch.setattr(io, "now", lambda: AT)
    return calls


def test_registered_snapshot_no_params_same_retry_and_cancel(monkeypatch):
    def reply(req, attempt):
        return AttemptFailure(DownloadErrorCode.RATE_LIMIT) if attempt == 1 else ROWS

    calls = scripted(monkeypatch, reply)
    rows, info = io.download_snapshot(DAY, lambda: False, None)
    assert info["retry_count"] == 1 and info["request_count"] == 2
    assert [tuple(row[k] for k in FIELDS) for row in rows] == ROWS
    assert calls[0] == calls[1] and calls[0].api_name == "ths_index"
    assert calls[0].fields == FIELDS and not calls[0].params
    with pytest.raises(DownloadError):
        io.download_snapshot(DAY, lambda: True, None)
    for task in (
        DownloadTask("ths_index", DownloadMode.BY_POINT, points=(DAY,)),
        DownloadTask("ths_index", DownloadMode.SNAPSHOT, filters={"exchange": "A"}),
    ):
        with (
            pytest.raises(DownloadError),
            TushareDownloader.load().download(task) as session,
        ):
            next(iter(session))
    assert len(calls) == 2


@pytest.mark.parametrize(
    "rows, error",
    [
        ([], "为空"),
        (
            SourcePage(FIELDS[:-1], (SourceRecord(FIELDS[:-1], ROWS[0][:-1], 0),)),
            "返回字段",
        ),
        ([("X", None, 1.5, "A", None, None)], "字段类型"),
    ],
)
def test_empty_missing_or_wrong_type(monkeypatch, rows, error):
    scripted(monkeypatch, lambda *_: rows)
    with pytest.raises(ValueError, match=error):
        io.download_snapshot(DAY, lambda: False, None)


def test_full_page_has_no_completeness_proof(monkeypatch):
    calls = scripted(
        monkeypatch,
        lambda *_: [(str(i), None, None, "A", None, None) for i in range(5000)],
    )
    with pytest.raises(DownloadError) as raised:
        io.download_snapshot(DAY, lambda: False, None)
    assert raised.value.code == DownloadErrorCode.SOURCE_PROTOCOL
    assert len(calls) == 1


def test_cannot_collect_old_partition_or_cross_midnight(monkeypatch):
    calls = scripted(monkeypatch, lambda *_: ROWS)
    with pytest.raises(ValueError, match="当日"):
        io.download_snapshot("2026-12-10", lambda: False, None)
    assert not calls
    times = iter([AT, AT + timedelta(days=1)])
    monkeypatch.setattr(io, "now", lambda: next(times))
    with pytest.raises(ValueError, match="跨日"):
        io.download_snapshot(DAY, lambda: False, None)


@pytest.fixture
def lake(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    settings = DuckDBConnectionSettings(temp_directory=tmp_path / "duckdb")
    monkeypatch.setattr(
        DuckDBResource, "connect", lambda self: connect_configured_duckdb(settings)
    )
    path = silver_trade_calendar_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with DuckDBResource().connect() as db:
        # SSE Silver calendar projection verified on 2026-12-12.
        db.sql("""SELECT * FROM (VALUES ('SSE',DATE '2026-12-11',true),
                 ('SSE',DATE '2026-12-12',false),
                 ('SSE',DATE '2026-12-14',true),
                 ('SSE',DATE '2026-12-15',true),
                 ('SSE',DATE '2026-12-19',false)) t(exchange,trade_date,is_open)""").write_parquet(
            str(path)
        )
    return root


def test_resume_after_replace_then_silver_failure(lake, monkeypatch):
    calls = scripted(monkeypatch, lambda *_: ROWS)
    with DuckDBResource().connect() as db:

        def run(raw_info=None, operation="original"):
            return io.publish(
                db,
                lake,
                operation,
                DAY,
                raw_info=raw_info,
                cancelled=lambda: False,
                progress=None,
            )

        replace = io.replace_file

        def interrupted(candidate, target):
            replace(candidate, target)
            raise InterruptedError

        with monkeypatch.context() as m:
            m.setattr(io, "replace_file", interrupted)
            with pytest.raises(InterruptedError):
                run()
        raw = raw_ths_index_path(lake, DAY)
        inode = raw.stat().st_ino
        monkeypatch.setattr(io, "now", lambda: AT + timedelta(days=1))
        _, info = run()
        assert info["published"] and raw.stat().st_ino == inode
        with pytest.raises(ValueError, match="原运行"):
            run(operation="unrelated")

        def stop_before_replace(*_):
            raise InterruptedError

        with monkeypatch.context() as m:
            m.setattr(io, "replace_file", stop_before_replace)
            with pytest.raises(InterruptedError):
                run(info)
        silver, _ = run(info)
        assert silver == silver_ths_index_path(lake, DAY)
        assert len(calls) == 1
        assert not raw_ths_index_path(lake, "2026-12-12").exists()
        bad = lake.parent / "different.parquet"
        db.read_parquet(str(silver), hive_partitioning=False).project(
            """ts_code, '改名' AS name, "count", exchange, list_date, "type" """
        ).write_parquet(str(bad))
        with pytest.raises(ValueError, match="不一致"):
            io.validate_file(db, bad, 4, raw=raw)
        raw.write_bytes(b"bad")
        with pytest.raises(ValueError, match="冲突"):
            run()


def test_duplicate_not_published(lake, monkeypatch):
    scripted(monkeypatch, lambda *_: ROWS + [ROWS[0]])
    with DuckDBResource().connect() as db, pytest.raises(ValueError, match="唯一"):
        io.publish(
            db,
            lake,
            "original",
            DAY,
            raw_info=None,
            cancelled=lambda: False,
            progress=None,
        )
    assert not raw_ths_index_path(lake, DAY).exists()


def isolated_definitions(root):
    return dg.Definitions(
        assets=[
            dg.AssetSpec("silver_trade_calendar"),
            raw_tushare_ths_index,
            silver_ths_index,
        ],
        asset_checks=[
            raw_tushare_ths_index_partition_contract_check,
            silver_ths_index_partition_contract_check,
        ],
        jobs=[raw_ths_index_update_job],
        sensors=[ths_index_trade_day_partition_sensor, raw_ths_index_update_job_sensor],
        resources={
            "lake_root": LakeRootResource(root_path=str(root)),
            "duckdb": DuckDBResource(),
        },
    )


def targets(open_day=True):
    return tuple(
        t
        for t in registry.targets_for_day(DATE, {DATE: open_day})
        if t.asset_key in ("raw_tushare_ths_index", "silver_ths_index")
    )


def test_scope_and_first_due_day(monkeypatch):
    assert len(targets()) == 2
    for target in targets():
        assert target.exact_as_of and target.partition == DAY
        assert target.requires_update is False
    monkeypatch.setattr(contract, "FIRST_DAY", DATE + timedelta(days=1))
    assert all(t.requires_update is False for t in targets())
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    assert all(t.requires_update is False for t in targets(False))
    assert all(
        t.requires_update is True
        and t.deadline_at == datetime(2026, 12, 12, tzinfo=contract.SHANGHAI)
        for t in targets()
    )


def test_job_and_audit(lake, monkeypatch, tmp_path, remount_lake):
    calls = scripted(monkeypatch, lambda *_: ROWS)
    defs = isolated_definitions(lake)
    dg.Definitions.validate_loadable(defs)
    job = defs.resolve_job_def("raw_ths_index_update_job")
    assert all(s.default_status == dg.DefaultSensorStatus.STOPPED for s in defs.sensors)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        assert evaluate_ths_index(ctx, AT).skip_reason
        monkeypatch.setattr(contract, "FIRST_DAY", DATE)
        assert evaluate_ths_index(
            ctx, AT + timedelta(days=1), register=True
        ).skip_reason
        assert evaluate_ths_index(ctx, AT).skip_reason
        reg = evaluate_ths_index(ctx, AT, register=True)
        assert reg.dynamic_partitions_requests[0].partition_keys == [DAY]
        instance.add_dynamic_partitions(cn_a_ths_index_trade_days.name, [DAY])
        assert evaluate_ths_index(ctx, AT - timedelta(minutes=1)).skip_reason
        assert evaluate_ths_index(ctx, AT).run_requests[0].partition_key == DAY
        assert not calls
        observed = max(
            datetime.now(contract.SHANGHAI), AT + timedelta(days=1)
        ) + timedelta(days=1)
        before = make_summary(
            DATE, datetime.now(contract.SHANGHAI) - timedelta(seconds=1), targets(), {}
        )
        assert job.execute_in_process(instance=instance, partition_key=DAY).success
        assert len(calls) == 1
        remount_lake(lake)
        assert "已交付" in str(evaluate_ths_index(ctx, AT).skip_reason)
        with DuckDBResource().connect() as db:
            raw = db.read_parquet(
                str(raw_ths_index_path(lake, DAY)), hive_partitioning=False
            )
            silver = db.read_parquet(
                str(silver_ths_index_path(lake, DAY)), hive_partitioning=False
            )
            assert tuple(raw.columns) == tuple(silver.columns) == FIELDS
            assert raw.order("ts_code").fetchall() == ROWS
            assert silver.filter("exchange='A'").fetchall() == [
                ("A.TI", "新板块", None, "A", DATE, "N")
            ]
        changed = find_audit_changes(
            instance,
            targets(),
            {r["scope"]["asset_key"]: r for r in before["rows"]},
            DATE,
            observed,
        )
        assert set(changed) == {"raw_tushare_ths_index", "silver_ths_index"}
        evidence = load_evidence(instance, targets(), DATE, observed)
        result = make_summary(
            DATE,
            observed,
            targets(),
            evidence,
            previous=before,
            changed=tuple(changed),
        )
        assert len(result["rows"]) == 2
        for row in result["rows"]:
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "complete"
        key = "silver_ths_index"
        evidence[key].checks.clear()
        again = make_summary(DATE, observed, targets(), evidence)
        assert (
            next(r for r in again["rows"] if r["scope"]["asset_key"] == key)[
                "completeness"
            ]["status"]
            == "pending"
        )
        silver_ths_index_path(lake, DAY).touch()
        assert "未完成" in str(evaluate_ths_index(ctx, AT).skip_reason)


def test_stale_collection_and_stale_check_cannot_prove_delivery(tmp_path, monkeypatch):
    key = "raw_tushare_ths_index"
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    target = next(t for t in targets() if t.asset_key == key)
    observed = max(datetime.now(contract.SHANGHAI), AT + timedelta(days=1)) + timedelta(
        days=1
    )
    assert (
        make_summary(DATE, AT, (target,), {})["rows"][0]["update"]["status"]
        == "unknown"
    )
    partitions = dg.StaticPartitionsDefinition([DAY])
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        # A successful outer join with no matching event is distinct from unavailable evidence.
        initial = load_evidence(instance, (target,), DATE, AT)
        assert key in initial and initial[key].materialization is None
        assert (
            make_summary(DATE, AT, (target,), initial)["rows"][0]["update"]["status"]
            == "not_due"
        )

        overdue = make_summary(
            DATE, AT.replace(hour=0, minute=0) + timedelta(days=1), (target,), initial
        )
        assert select_daily_audit_alerts(overdue, {DATE: True}) == {key: "overdue"}

        def report(as_of):
            @dg.asset(name=key, partitions_def=partitions)
            def snapshot():
                return dg.MaterializeResult(
                    metadata={
                        "goldenshare/as_of_trade_date": as_of,
                        "goldenshare/audit_file_version": [1, 2, 3, 4, 5],
                    }
                )

            @dg.asset_check(
                asset=snapshot, name=target.check_names[0], partitions_def=partitions
            )
            def stale_check():
                return dg.AssetCheckResult(
                    passed=True,
                    metadata={
                        "goldenshare/audit_coverage": {
                            "file_version": [1, 2, 3, 4, 6],
                            "status": "complete",
                            "inputs": {},
                            "rule_version": "ths_index_snapshot_v1",
                        }
                    },
                )

            assert dg.materialize(
                [snapshot, stale_check], instance=instance, partition_key=DAY
            ).success
            evidence = load_evidence(instance, (target,), DATE, observed)
            return make_summary(DATE, observed, (target,), evidence)["rows"][0]

        old = report("2026-12-10")
        assert old["update"]["status"] == "overdue"
        current = report(DAY)
        assert current["update"]["status"] == "updated"
        assert current["completeness"]["status"] == "pending"


def test_new_day_preserves_old_codes_and_nulls(lake, monkeypatch):
    new = [("E.TI", "新增", None, "A", "20261214", "other")]
    calls = scripted(monkeypatch, lambda *_: ROWS if len(calls) == 1 else new)
    with DuckDBResource().connect() as db:
        for at in (AT, AT + timedelta(days=3)):
            monkeypatch.setattr(io, "now", lambda at=at: at)
            day = at.date().isoformat()
            _, info = io.publish(
                db,
                lake,
                "collection",
                day,
                raw_info=None,
                cancelled=lambda: False,
                progress=None,
            )
            io.publish(
                db,
                lake,
                "collection",
                day,
                raw_info=info,
                cancelled=lambda: False,
                progress=None,
            )
        for day, codes in [
            (DAY, ["A.TI", "B.TI", "C.TI", "D.TI"]),
            ("2026-12-14", ["E.TI"]),
        ]:
            data = db.read_parquet(
                str(silver_ths_index_path(lake, day)), hive_partitioning=False
            )
            assert [row[0] for row in data.order("ts_code").fetchall()] == codes
    assert len(calls) == 2
