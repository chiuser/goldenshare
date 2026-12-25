"""THS quote acceptance: real downloader, isolated storage and a scripted transport."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import dagster as dg
import pytest
import sqlalchemy as sa
from dagster._core.storage.event_log.schema import AssetCheckExecutionsTable as Checks

from orchestrator.defs.assets.ths_daily import raw_tushare_ths_daily, silver_ths_daily
from orchestrator.defs.checks.ths_daily_checks import (
    raw_tushare_ths_daily_partition_contract_check,
    silver_ths_daily_partition_contract_check,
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
from orchestrator.defs.io import ths_daily as io
from orchestrator.defs.io import ths_index
from orchestrator.defs.jobs.ths_daily import raw_ths_daily_update_job
from orchestrator.defs.partitions import cn_a_ths_daily_trade_days
from orchestrator.defs.paths import (
    raw_ths_daily_path,
    silver_ths_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts import ths_daily as contract
from orchestrator.defs.sensors import ths_daily_sensor
from orchestrator.defs.sensors.ths_daily_sensor import (
    evaluate_ths_daily,
    raw_ths_daily_update_job_sensor,
    ths_daily_trade_day_partition_sensor,
)
from orchestrator.tushare_download import (
    DownloadCancelled,
    DownloadError,
    DownloadErrorCode,
    DownloadMode,
    DownloadTask,
    TushareDownloader,
)
from orchestrator.tushare_download.contracts import CONTRACTS
from orchestrator.tushare_download.dataset_transport_mapping import BINDINGS
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests.tushare_download.fixtures import build

DAY = "2026-12-11"
DATE = date(2026, 12, 11)
AT = datetime(2026, 12, 11, 21, tzinfo=contract.SHANGHAI)
KEYS = {"raw_tushare_ths_daily", "silver_ths_daily"}
# Explicit 16-column HTTP sample, 2026-12-11, doc 260. The same-day board
# list classified these two codes as A and HK. No list is in these Definitions.
FIELDS = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "avg_price",
    "change",
    "pct_change",
    "vol",
    "turnover_rate",
    "total_mv",
    "float_mv",
    "pe_ttm",
    "pb_mrq",
)
A = (
    "703761.TI",
    "20261211",
    *map(
        Decimal,
        [
            "4838.09",
            "4911.502",
            "4796.169",
            "4895.828",
            "4958.351",
            "32.3367",
            "-62.523",
            "-1.261",
            "881538.9",
            "2.230672",
            "159080031502.06",
            "159079002067.06",
            "10.823555",
            "3.68791",
        ],
    ),
)
HK = (
    "875133.TI",
    "20261211",
    *map(
        Decimal,
        [
            "2296.966",
            "2298.942",
            "2261.634",
            "2264.64",
            "2290.143",
            "5.4792",
            "-25.503",
            "-1.1136",
            "302206",
            "0.210406",
            "122540643000",
            "50839382000",
            "15.027502",
            "1.763044",
        ],
    ),
)


def client(monkeypatch, reply):
    definition = next(c for c in CONTRACTS if c.contract_name == "ths_daily")
    (binding,) = [b for b in BINDINGS if b.dataset_id == "ths_daily"]
    assert binding.source_api_name == "ths_daily" and binding.adapter_key == "http_pro"
    downloader, calls, _, _ = build(reply, definition=definition)
    monkeypatch.setattr(TushareDownloader, "load", classmethod(lambda cls: downloader))
    return calls


@pytest.fixture
def lake(tmp_path, monkeypatch):
    root = tmp_path / "data_lake"
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    settings = DuckDBConnectionSettings(temp_directory=tmp_path / "duckdb")
    monkeypatch.setattr(
        DuckDBResource, "connect", lambda self: connect_configured_duckdb(settings)
    )
    cal = silver_trade_calendar_path(root)
    cal.parent.mkdir(parents=True)
    # Formal Silver SSE calendar projection checked 2026-12-12.
    with DuckDBResource().connect() as db:
        db.sql("""select * from (values ('SSE',date '2019-12-31',true),
        ('SSE',date '2020-01-01',false),('SSE',date '2020-01-02',true),
        ('SSE',date '2026-10-05',false),('SSE',date '2026-10-27',true),
        ('SSE',date '2026-12-11',true),('SSE',date '2026-12-12',false),
        ('SSE',date '2026-12-13',false),('SSE',date '2026-12-14',true),
        ('SSE',date '2026-12-15',true)) t(exchange,trade_date,is_open)""").write_parquet(
            str(cal)
        )
    return root


def publish(lake, day=DAY, *, raw=None, run="first"):
    with DuckDBResource().connect() as db:
        return io.publish(
            db, lake, run, day, raw_info=raw, cancelled=lambda: False, progress=None
        )


def isolated_definitions(root):
    return dg.Definitions(
        assets=[
            dg.AssetSpec("silver_trade_calendar"),
            raw_tushare_ths_daily,
            silver_ths_daily,
        ],
        asset_checks=[
            raw_tushare_ths_daily_partition_contract_check,
            silver_ths_daily_partition_contract_check,
        ],
        jobs=[raw_ths_daily_update_job],
        sensors=[ths_daily_trade_day_partition_sensor, raw_ths_daily_update_job_sensor],
        resources={
            "lake_root": LakeRootResource(root_path=str(root)),
            "duckdb": DuckDBResource(),
        },
    )


def targets(open_day=True):
    return tuple(
        t
        for t in registry.targets_for_day(DATE, {DATE: open_day})
        if t.asset_key in ("raw_tushare_ths_daily", "silver_ths_daily")
    )


def test_history_floor_closed_days_and_unlisted_quote(lake, monkeypatch):
    # 883434.TI has history before its current list_date. Synthetic prices,
    # NULL turnover and zero volume exercise the independent numeric rules.
    def reply(req, _):
        return [
            ("883434.TI", dict(req.params)["trade_date"], *A[2:10], 0, None, *A[12:])
        ]

    calls = client(monkeypatch, reply)
    for day in ("2019-12-31", "2020-01-01", "2026-10-05"):
        with pytest.raises(ValueError, match="非开市日"):
            publish(lake, day)
    assert not calls
    for day in ("2020-01-02", "2026-10-27"):
        _, raw = publish(lake, day)
        target, _ = publish(lake, day, raw=raw)
        with DuckDBResource().connect() as db:
            assert db.read_parquet(str(target), hive_partitioning=False).project(
                "ts_code,trade_date,vol,turnover_rate"
            ).fetchone() == ("883434.TI", date.fromisoformat(day), 0, None)
    assert [dict(c.params) for c in calls] == [
        {"trade_date": dt, "limit": 3000, "offset": 0}
        for dt in ("20200102", "20261027")
    ]
    assert all(c.fields == FIELDS and c.api_name == "ths_daily" for c in calls)


@pytest.mark.parametrize(
    "bad,reason",
    [
        ([], "待发布"),
        ([A, A], "唯一键"),
        ([("", "20261211", *A[2:])], "唯一键"),
        ([(A[0], "20261210", *A[2:])], "日期"),
        ([(*A[:2], "12.3", *A[3:])], "字段类型"),
        ([(*A[:-1], Decimal("2.0000001"))], "无损"),
        (SourcePage(FIELDS[:12], (SourceRecord(FIELDS[:12], A[:12], 0),)), "字段不符"),
    ],
)
def test_reject_bad_response_before_publish(lake, monkeypatch, bad, reason):
    client(monkeypatch, lambda *_: bad)
    with pytest.raises(ValueError, match=reason):
        publish(lake)
    assert not raw_ths_daily_path(lake, DAY).exists()


def test_full_page_retry_empty_tail_and_cancel(monkeypatch):
    # Synthetic distinct board keys force the documented 3000-row boundary.
    page = [(f"{i:06d}.TI", *A[1:]) for i in range(3000)]

    def reply(req, attempt):
        if dict(req.params)["offset"] == 0:
            return page
        if attempt == 1:
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        return []

    calls = client(monkeypatch, reply)
    rows, info = io.download_day(DAY, lambda: False, None)
    assert len(rows) == 3000 and info["page_count"] == 2 and info["retry_count"] == 1
    assert [dict(c.params)["offset"] for c in calls] == [0, 3000, 3000]
    with pytest.raises(ValueError, match="分页"):
        io.validate_pages({**info, "last_offset": 0, "page_count": 1})
    with pytest.raises(DownloadCancelled):
        io.download_day(DAY, lambda: len(calls) > 3, None)
    assert len(calls) == 4
    for task in (
        DownloadTask("ths_daily", DownloadMode.SNAPSHOT),
        DownloadTask(
            "ths_daily",
            DownloadMode.BY_POINT,
            points=(DAY,),
            filters={"ts_code": "703761.TI"},
        ),
    ):
        with (
            pytest.raises(DownloadError),
            TushareDownloader.load().download(task) as stream,
        ):
            next(iter(stream))
    assert len(calls) == 4


def test_repeated_page_keys_cannot_publish(lake, monkeypatch):
    page = [(f"{i:06d}.TI", *A[1:]) for i in range(3000)]
    calls = client(
        monkeypatch, lambda req, _: page if not dict(req.params)["offset"] else page[:1]
    )
    with pytest.raises(ValueError, match="唯一键"):
        publish(lake)
    assert len(calls) == 2 and not raw_ths_daily_path(lake, DAY).exists()


def test_resume_rename_and_silver_only(lake, monkeypatch):
    calls = client(monkeypatch, lambda *_: [A, HK])
    original = ths_index.replace_file

    def interrupted(candidate, target):
        original(candidate, target)
        raise InterruptedError

    with monkeypatch.context() as m:
        m.setattr(ths_index, "replace_file", interrupted)
        with pytest.raises(InterruptedError):
            publish(lake)
    raw = raw_ths_daily_path(lake, DAY)
    stamp = raw.stat().st_ino
    _, info = publish(lake)
    assert info["published"] and raw.stat().st_ino == stamp
    with pytest.raises(ValueError, match="原运行"):
        publish(lake, run="other")
    with monkeypatch.context() as m:
        m.setattr(ths_index, "replace_file", interrupted)
        with pytest.raises(InterruptedError):
            publish(lake, raw=info)
    with pytest.raises(ValueError, match="版本变化"):
        publish(lake, raw={**info, "file_sha256": "wrong"})
    path, receipt = publish(lake, raw=info)
    assert receipt["raw_sha256"] == info["file_sha256"] and path.exists()
    assert len(calls) == 1
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="冲突"):
        publish(lake, raw=info)


def test_daily_handover_and_next_open_day(lake, monkeypatch, tmp_path):
    # M5 ends on Friday, Dec 11. Replay its A/HK sample on the next two
    # SSE open dates without overriding the configured start or release time.
    def reply(req, _):
        return [(r[0], dict(req.params)["trade_date"], *r[2:]) for r in (A, HK)]

    calls = client(monkeypatch, reply)
    defs = isolated_definitions(lake)
    job = defs.resolve_job_def("raw_ths_daily_update_job")
    assert contract.FIRST_DAY == date(2026, 12, 14)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        for at in (AT, AT + timedelta(days=1), AT + timedelta(days=2)):
            assert not evaluate_ths_daily(
                ctx, at, register=True
            ).dynamic_partitions_requests
            assert not evaluate_ths_daily(ctx, at).run_requests
        assert not any(t.requires_update for t in targets())
        for day in (14, 15):
            at = datetime(2026, 12, day, 21, tzinfo=contract.SHANGHAI)
            key = at.date().isoformat()
            early = at - timedelta(seconds=1)
            (registration,) = evaluate_ths_daily(
                ctx, early, register=True
            ).dynamic_partitions_requests
            assert registration.partitions_def_name == "cn_a_ths_daily_trade_days"
            assert list(registration.partition_keys) == [key]
            assert not evaluate_ths_daily(ctx, at).run_requests
            instance.add_dynamic_partitions(registration.partitions_def_name, [key])
            assert not evaluate_ths_daily(ctx, early).run_requests
            (request,) = evaluate_ths_daily(ctx, at).run_requests
            assert request.partition_key == key
            assert request.run_key == f"raw_ths_daily:{key}"

            calendar = {at.date(): True}
            due = tuple(
                t
                for t in registry.targets_for_day(at.date(), calendar)
                if t.asset_key in KEYS
            )
            midnight = datetime(2026, 12, day + 1, tzinfo=contract.SHANGHAI)
            assert {t.asset_key for t in due} == KEYS
            assert all(t.requires_update and t.deadline_at == midnight for t in due)
            result = job.execute_in_process(instance=instance, partition_key=key)
            assert result.success
            assert "已交付" in str(evaluate_ths_daily(ctx, at).skip_reason)
            observed = max(midnight, datetime.now(contract.SHANGHAI))
            evidence = load_evidence(instance, due, at.date(), observed)
            report = make_summary(at.date(), observed, due, evidence)
            assert len(report["rows"]) == 2
            assert all(
                row["update"]["status"] == "updated"
                and row["completeness"]["status"] == "complete"
                for row in report["rows"]
            )
            assert not select_daily_audit_alerts(report, calendar)
    assert [dict(call.params) for call in calls] == [
        {"trade_date": "20261214", "limit": 3000, "offset": 0},
        {"trade_date": "20261215", "limit": 3000, "offset": 0},
    ]


def test_job_sensor_audit_and_late_refresh(lake, monkeypatch, tmp_path, remount_lake):
    defs = isolated_definitions(lake)
    dg.Definitions.validate_loadable(defs)
    assert all(s.default_status == dg.DefaultSensorStatus.STOPPED for s in defs.sensors)
    monkeypatch.setattr(contract, "FIRST_DAY", None)
    assert len(targets()) == 2 and not any(t.requires_update for t in targets())
    for asset, check in (
        (raw_tushare_ths_daily, raw_tushare_ths_daily_partition_contract_check),
        (silver_ths_daily, silver_ths_daily_partition_contract_check),
    ):
        (spec,) = check.check_specs
        assert spec.blocking and spec.asset_key == asset.key
        assert spec.partitions_def == asset.partitions_def == cn_a_ths_daily_trade_days
    job = defs.resolve_job_def("raw_ths_daily_update_job")
    calls = client(monkeypatch, lambda *_: [HK, A])
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )

        def evaluate(at=AT, *, register=False):
            return evaluate_ths_daily(ctx, at, register=register)

        assert evaluate(register=True).skip_reason and evaluate().skip_reason
        monkeypatch.setattr(contract, "FIRST_DAY", DATE)
        assert all(t.requires_update and t.exact_as_of for t in targets())
        assert not any(t.requires_update for t in targets(False))
        assert evaluate(AT + timedelta(days=1), register=True).skip_reason
        assert evaluate(AT - timedelta(seconds=1)).skip_reason
        assert "等待" in str(evaluate().skip_reason)
        assert evaluate(register=True).dynamic_partitions_requests[
            0
        ].partition_keys == [DAY]
        instance.add_dynamic_partitions(
            cn_a_ths_daily_trade_days.name, [DAY, "2026-12-14"]
        )
        monday = AT + timedelta(days=3)
        req = evaluate(monday).run_requests[0]
        assert (
            req.partition_key == DAY
            and evaluate().run_requests[0].run_key == req.run_key
        )
        assert not calls
        midnight = datetime(2026, 12, 12, tzinfo=contract.SHANGHAI)
        missing = load_evidence(instance, targets(), DATE, AT)
        before = make_summary(DATE, midnight, targets(), missing)
        assert select_daily_audit_alerts(before, {DATE: True}) == {
            k: "overdue" for k in KEYS
        }
        early = make_summary(DATE, midnight - timedelta(seconds=1), targets(), missing)
        assert not select_daily_audit_alerts(early, {DATE: True})
        unknown = make_summary(DATE, midnight, targets(), {})
        assert all(r["update"]["status"] == "unknown" for r in unknown["rows"])
        result = job.execute_in_process(instance=instance, partition_key=DAY)
        assert result.success
        evaluations = result.get_asset_check_evaluations()
        assert len(evaluations) == 2
        assert {
            (v.asset_key.to_user_string(), v.partition) for v in evaluations if v.passed
        } == {(key, DAY) for key in KEYS}
        with instance.event_log_storage.index_connection() as conn:
            checks = conn.execute(
                sa.select(Checks.c.check_name, Checks.c.partition).where(
                    Checks.c.run_id == result.run_id
                )
            ).fetchall()
        assert sorted(checks) == sorted(
            (f"{key}_partition_contract_check", DAY) for key in KEYS
        )
        remount_lake(lake)
        assert len(calls) == 1 and "已交付" in str(evaluate().skip_reason)
        assert evaluate(monday).run_requests[0].partition_key == "2026-12-14"
        with DuckDBResource().connect() as db:
            for path, day in (
                (raw_ths_daily_path(lake, DAY), "20261211"),
                (silver_ths_daily_path(lake, DAY), DATE),
            ):
                rel = db.read_parquet(str(path), hive_partitioning=False)
                assert tuple(rel.columns) == FIELDS
                assert rel.order("ts_code").fetchall() == [
                    (r[0], day, *r[2:]) for r in [A, HK]
                ]
        observed = max(datetime.now(contract.SHANGHAI), midnight) + timedelta(days=1)
        changed = find_audit_changes(
            instance,
            targets(),
            {r["scope"]["asset_key"]: r for r in before["rows"]},
            DATE,
            observed,
        )
        assert set(changed) == KEYS
        evidence = load_evidence(instance, targets(), DATE, observed)
        final = make_summary(
            DATE, observed, targets(), evidence, previous=before, changed=tuple(changed)
        )
        assert not select_daily_audit_alerts(final, {DATE: True})
        assert len(final["rows"]) == 2
        for row in final["rows"]:
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "complete"
        evidence["silver_ths_daily"].checks.clear()
        stale = make_summary(DATE, observed, targets(), evidence)
        assert (
            next(
                row
                for row in stale["rows"]
                if row["scope"]["asset_key"] == "silver_ths_daily"
            )["completeness"]["status"]
            == "pending"
        )
        raw_ths_daily_path(lake, DAY).touch()
        assert "未齐备" in str(evaluate(monday).skip_reason)
        assert len(calls) == 1


def test_empty_run_does_not_auto_resubmit_or_skip_a_gap(lake, tmp_path, monkeypatch):
    defs = isolated_definitions(lake)
    calls = client(monkeypatch, lambda *_: [])
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        instance.add_dynamic_partitions(
            cn_a_ths_daily_trade_days.name, [DAY, "2026-12-14"]
        )
        job = defs.resolve_job_def("raw_ths_daily_update_job")
        assert not job.execute_in_process(
            instance=instance, partition_key=DAY, raise_on_error=False
        ).success
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        result = evaluate_ths_daily(ctx, AT + timedelta(days=3))
        assert "已有运行" in str(result.skip_reason)
        assert not result.run_requests and len(calls) == 1
        assert not raw_ths_daily_path(lake, DAY).exists()
        assert not silver_ths_daily_path(lake, DAY).exists()


def test_sensor_ticks_limit_to_ten_days_and_pick_first_gap(lake, monkeypatch, tmp_path):
    # Synthetic SSE calendar with 11 open days, plus a weekend and a future day.
    # A single registration tick uses MAX_PARTITION_KEYS_PER_TICK (two).
    days = [
        "2026-11-27",
        "2026-11-30",
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-07",
        "2026-12-08",
        "2026-12-09",
        "2026-12-10",
        "2026-12-11",
    ]
    with DuckDBResource().connect() as db:
        db.sql(
            """select 'SSE' as exchange, d::date as trade_date, d <> '2026-12-05' as is_open
            from unnest(?::varchar[]) t(d)""",
            params=[days + ["2026-12-05", "2026-12-14"]],
        ).write_parquet(str(silver_trade_calendar_path(lake)))
    monkeypatch.setattr(contract, "FIRST_DAY", date(2026, 11, 27))
    monkeypatch.setattr(
        ths_daily_sensor, "datetime", SimpleNamespace(now=lambda tz: AT)
    )
    defs = isolated_definitions(lake)
    repo = defs.get_repository_def()
    calls = client(monkeypatch, lambda *_: [A])

    def tick(sensor):
        with (
            dg.partition_loading_context(dynamic_partitions_store=instance),
            dg.build_sensor_context(
                instance=instance, repository_def=repo, resources=defs.resources
            ) as ctx,
        ):
            return sensor.evaluate_tick(ctx)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        partition = cn_a_ths_daily_trade_days.name
        storage = instance.event_log_storage
        lookup = storage.get_existing_dynamic_partitions
        windows = []

        def bounded(name, keys):
            windows.append((name, tuple(keys)))
            return lookup(name, keys)

        monkeypatch.setattr(storage, "get_existing_dynamic_partitions", bounded)
        for i in (1, 3, 5, 7, 9):
            (req,) = tick(
                ths_daily_trade_day_partition_sensor
            ).dynamic_partitions_requests
            assert req.partitions_def_name == partition
            assert list(req.partition_keys) == days[i : i + 2]
            instance.add_dynamic_partitions(partition, req.partition_keys)
        assert not tick(
            ths_daily_trade_day_partition_sensor
        ).dynamic_partitions_requests
        requests = [
            tick(raw_ths_daily_update_job_sensor).run_requests for _ in range(2)
        ]
        assert all(
            len(batch) == 1 and batch[0].partition_key == "2026-11-30"
            for batch in requests
        )
        assert (
            requests[0][0].run_key
            == requests[1][0].run_key
            == "raw_ths_daily:2026-11-30"
        )
        # Five registration batches, one no-op and two update ticks.
        assert windows == [(partition, tuple(days[1:]))] * 8
        assert not calls


def test_silver_check_detects_one_changed_price(lake, monkeypatch, tmp_path):
    client(monkeypatch, lambda *_: [HK, A])
    raw, info = publish(lake)
    path, _ = publish(lake, raw=info)
    with DuckDBResource().connect() as db:
        corrupt = tmp_path / "wrong_price.parquet"
        db.read_parquet(str(path), hive_partitioning=False).project(
            "* replace ((case when ts_code='703761.TI' then 4895.829 else close end)::decimal(24,6) as close)"
        ).write_parquet(str(corrupt))
        with pytest.raises(ValueError, match="Silver 与 Raw 不一致"):
            io.validate_file(db, corrupt, DAY, 2, raw=raw)
        assert io.validate_file(db, path, DAY, 2, raw=raw) == 2
