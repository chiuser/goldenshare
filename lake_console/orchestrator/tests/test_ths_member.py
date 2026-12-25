"""THS member contract and real local-file integration with a scripted HTTP boundary."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.assets.ths_member import (
    raw_tushare_ths_member,
    silver_ths_member,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.checks.ths_member_checks import (
    raw_tushare_ths_member_partition_contract_check,
    silver_ths_member_partition_contract_check,
)
from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.daily_data_audit.evidence import (
    find_audit_changes,
    load_evidence,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.io import ths_index
from orchestrator.defs.io import ths_member as io
from orchestrator.defs.io import ths_member_download as download
from orchestrator.defs.jobs.ths_member import raw_ths_member_update_job
from orchestrator.defs.partitions import (
    cn_a_ths_index_trade_days,
    cn_a_ths_member_trade_days,
)
from orchestrator.defs.paths import (
    raw_ths_member_path,
    silver_ths_index_path,
    silver_ths_member_path,
)
from orchestrator.defs.resources import DuckDBResource
from orchestrator.defs.run_contracts import ths_index as listing
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.sensors import ths_index_sensor, ths_member_sensor
from orchestrator.defs.sensors.ths_member_sensor import (
    evaluate_ths_member,
    raw_ths_member_update_job_sensor,
    ths_member_trade_day_partition_sensor,
)
from orchestrator.tushare_download import (
    DownloadError,
    DownloadErrorCode,
    DownloadMode,
    DownloadTask,
)
from orchestrator.tushare_download.download_models import (
    AttemptFailure,
    SourcePage,
    SourceRecord,
)
from tests import test_ths_index as index_support
from tests.test_ths_index import AT, DATE, DAY, isolated_definitions, scripted

member_lake = index_support.lake

# Doc 261 and 20261221 five-column response. DATE here is the isolated
# calendar fixture, the non-null decimal tests the contract precision.
FIELDS = ("ts_code", "con_code", "con_name", "weight", "trade_date")
TRADE = "20261211"
BOARDS = [
    ("A.TI", "甲", None, "A", "20261211", "N"),
    ("B.TI", "乙", 9, "A", None, "I"),
    ("700320.TI", "能源Ⅱ(A股)", 87, "A", "20111230", "I"),
    ("Z.TI", "丙", 0, "A", None, "BB"),
    ("H.TI", "港", 1, "HK", None, "N"),
    ("U.TI", None, None, None, None, None),
]
FIRST = ("A.TI", "920113.BJ", "邦泽创科", None, TRADE)
SECOND = ("B.TI", "920113.BJ", "旧名", Decimal("0.123456"), TRADE)
MARKET = [
    FIRST,
    SECOND,
    ("H.TI", *FIRST[1:]),
    ("U.TI", *FIRST[1:]),
    ("X.TI", *FIRST[1:]),
]
EMPTY = ["700320.TI", "Z.TI"]
SNAPSHOT_KEYS = {
    "raw_tushare_ths_index",
    "silver_ths_index",
    "raw_tushare_ths_member",
    "silver_ths_member",
}


def client(monkeypatch, answer):
    calls = scripted(monkeypatch, answer)
    clock = download.TushareDownloader.load()._clock
    monkeypatch.setattr(download, "monotonic", clock.monotonic)
    monkeypatch.setattr(download, "sleep", clock.sleep)
    monkeypatch.setattr(download, "now", lambda: AT)
    return calls, clock


def reply(req, _):
    if req.api_name == "ths_index":
        return BOARDS
    args = dict(req.params)
    return (
        [] if "ts_code" in args else [(*row[:4], args["trade_date"]) for row in MARKET]
    )


def board_version(db, root, boards=BOARDS):
    path = silver_ths_index_path(root, DAY)
    path.parent.mkdir(parents=True, exist_ok=True)
    db.sql(
        "SELECT unnest(?::VARCHAR[]) AS ts_code,unnest(?::VARCHAR[]) AS exchange",
        params=[[r[0] for r in boards], [r[3] for r in boards]],
    ).write_parquet(str(path))
    return {
        "file_sha256": io.fingerprint(path),
        "audit_file_version": stat_version(path),
    }


def publish(db, root, upstream, raw=None, op="first", cancelled=lambda: False):
    return io.publish(
        db,
        root,
        op,
        DAY,
        upstream,
        raw_info=raw,
        cancelled=cancelled,
        log=lambda _: None,
    )


def test_cost_full_page_empty_tail_cross_session_retry(monkeypatch):
    times = []

    def respond(req, attempt):
        times.append(clock.seconds)
        args = dict(req.params)
        if attempt == 1 and (
            args.get("offset") == 6000 or args.get("ts_code") == "Z.TI"
        ):
            return AttemptFailure(DownloadErrorCode.RATE_LIMIT)
        if args.get("offset") == 0 and "ts_code" not in args:
            return [("A.TI", str(i), None, None, TRADE) for i in range(6000)]
        return []

    calls, clock = client(monkeypatch, respond)
    worker = download.MemberDownload(DAY, lambda: False, lambda _: None)
    assert len(worker.market().records) == 6000
    assert [key for key, _ in worker.confirm(EMPTY)] == EMPTY
    assert all(r.fields == FIELDS and r.api_name == "ths_member" for r in calls)
    assert [dict(r.params) for r in calls] == [
        {"trade_date": TRADE, "limit": 6000, "offset": 0},
        {"trade_date": TRADE, "limit": 6000, "offset": 6000},
        {"trade_date": TRADE, "limit": 6000, "offset": 6000},
        {"ts_code": "700320.TI", "trade_date": TRADE, "limit": 6000, "offset": 0},
        {"ts_code": "Z.TI", "trade_date": TRADE, "limit": 6000, "offset": 0},
        {"ts_code": "Z.TI", "trade_date": TRADE, "limit": 6000, "offset": 0},
    ]
    assert times == pytest.approx([0, 0.3, 1.3, 1.6, 1.9, 2.9])


def test_forbidden_dates_filters_and_cancel(monkeypatch):
    calls, _ = client(monkeypatch, reply)
    for task in [
        DownloadTask("ths_member", DownloadMode.SNAPSHOT),
        DownloadTask("ths_member", DownloadMode.SNAPSHOT, filters={"ts_code": "A.TI"}),
    ]:
        with (
            pytest.raises(DownloadError),
            download.TushareDownloader.load().download(task) as stream,
        ):
            next(stream)
    with pytest.raises(InterruptedError):
        download.MemberDownload(DAY, lambda: True, lambda _: None).market()
    assert calls == []
    calls, _ = client(monkeypatch, lambda *_: [FIRST] * 6000)
    with pytest.raises(DownloadError) as caught:
        download.MemberDownload(DAY, lambda: bool(calls), lambda _: None).market()
    assert caught.value.code == DownloadErrorCode.CANCELLED
    assert len(calls) == 1


def individual(req):
    return [r for r in (FIRST, SECOND) if r[0] == dict(req.params)["ts_code"]]


def test_single_wrong_board(member_lake, monkeypatch):
    calls, _ = client(
        monkeypatch, lambda req, n: [FIRST] if "ts_code" in dict(req.params) else MARKET
    )
    with DuckDBResource().connect() as db, pytest.raises(ValueError, match="错误板块"):
        publish(db, member_lake, board_version(db, member_lake))
    assert len(calls) == 2 and not raw_ths_member_path(member_lake, DAY).exists()


def test_market_missing_board_discards_batch(member_lake, monkeypatch):
    calls, _ = client(
        monkeypatch,
        lambda req, n: individual(req) if "ts_code" in dict(req.params) else [SECOND],
    )
    with DuckDBResource().connect() as db:
        path, proof = publish(
            db, member_lake, board_version(db, member_lake, BOARDS[:2])
        )
        assert io.read(db, path).fetchall() == [FIRST, SECOND]
        assert proof["collection_method"] == "boards"
        assert [dict(c.params).get("ts_code") for c in calls] == [
            None,
            "A.TI",
            "A.TI",
            "B.TI",
        ]


def test_sixth_page_equal_size_duplicate_outside_target(member_lake, monkeypatch):
    # Page six repeats one excluded board key instead of a distinct member.
    def respond(req, _):
        if "ts_code" in dict(req.params):
            return individual(req)
        offset = dict(req.params)["offset"]
        page = [
            ("H.TI", str(i), None, None, TRADE)
            for i in range(offset, min(offset + 6000, 36000))
        ]
        if offset == 30000:
            page[-1] = ("H.TI", "0", None, None, TRADE)
        return page

    calls, _ = client(monkeypatch, respond)
    with DuckDBResource().connect() as db:
        path, proof = publish(db, member_lake, board_version(db, member_lake))
        assert io.read(db, path).fetchall() == [FIRST, SECOND]
        assert proof["empty_codes"] == EMPTY
    assert [dict(r.params)["offset"] for r in calls[:7]] == list(range(0, 36001, 6000))
    assert [dict(r.params)["ts_code"] for r in calls[7:]] == [
        "700320.TI",
        "A.TI",
        "B.TI",
        "Z.TI",
    ]


@pytest.mark.parametrize(
    "bad,reason",
    [
        (("A.TI", "", None, None, TRADE), "组合键"),
        (("A.TI", "000001.SZ", None, Decimal("1.2345678"), TRADE), "无损"),
        (("A.TI", "000001.SZ", None, 1000000, TRADE), "无损"),
        ((*FIRST[:4], "20261210"), "交易日"),
        ((*FIRST[:4], None), "交易日"),
        (SourcePage(FIELDS[:3], (SourceRecord(FIELDS[:3], FIRST[:3], 0),)), "字段"),
    ],
)
def test_reject_bad_source(member_lake, monkeypatch, bad, reason):
    client(monkeypatch, lambda *_: bad if isinstance(bad, SourcePage) else [bad])
    with DuckDBResource().connect() as db, pytest.raises(ValueError, match=reason):
        publish(db, member_lake, board_version(db, member_lake))
    assert not raw_ths_member_path(member_lake, DAY).exists()


def test_resume_empty_confirmations_and_rename(member_lake, monkeypatch):
    def interrupted(req, attempt):
        if dict(req.params).get("ts_code") == "Z.TI":
            return AttemptFailure(DownloadErrorCode.SOURCE_PROTOCOL)
        return reply(req, attempt)

    calls, _ = client(monkeypatch, interrupted)
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake)
        with pytest.raises(DownloadError):
            publish(db, member_lake, info)
        assert len(calls) == 3 and not raw_ths_member_path(member_lake, DAY).exists()
        calls, _ = client(monkeypatch, reply)
        monkeypatch.setattr(download, "now", lambda: AT + timedelta(days=1))
        original = ths_index.replace_file

        def after_replace(candidate, target):
            original(candidate, target)
            raise InterruptedError

        with monkeypatch.context() as m:
            m.setattr(ths_index, "replace_file", after_replace)
            with pytest.raises(InterruptedError):
                publish(db, member_lake, info)
        assert [dict(r.params)["ts_code"] for r in calls] == ["Z.TI"]
        raw = raw_ths_member_path(member_lake, DAY)
        inode = raw.stat().st_ino
        monkeypatch.setattr(download, "now", lambda: AT + timedelta(days=1))
        _, proof = publish(db, member_lake, info)
        assert raw.stat().st_ino == inode and proof["empty_codes"] == EMPTY
        publish(db, member_lake, info, proof)
        assert len(calls) == 1
        with pytest.raises(ValueError, match="原运行"):
            publish(db, member_lake, info, op="other")
        with pytest.raises(ValueError, match="列表版本"):
            publish(db, member_lake, {**info, "file_sha256": "other"})


def test_cover_all_without_extra_queries_and_exact_value_comparison(
    member_lake, monkeypatch
):
    rows = [FIRST, SECOND, ("A.TI", "000001.SZ", "新增", 0, TRADE)]
    calls, _ = client(monkeypatch, lambda *_: rows)
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake, BOARDS[:2])
        raw, proof = publish(db, member_lake, info)
        assert len(calls) == 1 and proof["empty_codes"] == []
        silver, _ = publish(db, member_lake, info, proof)
        bad = member_lake.parent / "bad.parquet"
        io.read(db, silver).project(
            "ts_code,con_code,'错' as con_name,weight,trade_date"
        ).write_parquet(str(bad))
        with pytest.raises(ValueError, match="五列"):
            io.validate_file(db, bad, proof, {"A.TI", "B.TI"}, raw=raw)
        with pytest.raises(ValueError, match="空板块"):
            io.validate_file(db, raw, proof, {"A.TI", "B.TI", "Z.TI"})


def definitions(root):
    base = isolated_definitions(root)
    return dg.Definitions(
        assets=[*base.assets, raw_tushare_ths_member, silver_ths_member],
        asset_checks=[
            *base.asset_checks,
            raw_tushare_ths_member_partition_contract_check,
            silver_ths_member_partition_contract_check,
        ],
        jobs=[*base.jobs, raw_ths_member_update_job],
        sensors=[
            *base.sensors,
            raw_ths_member_update_job_sensor,
            ths_member_trade_day_partition_sensor,
        ],
        resources=base.resources,
    )


def test_morning_launch_and_next_open_day(member_lake, monkeypatch, tmp_path):
    # Use the configured contract values, including FIRST_DAY. Only the clock,
    # transport, local storage and Dagster instance are isolated.
    calls, _ = client(monkeypatch, reply)
    defs = definitions(member_lake)
    repo = defs.get_repository_def()
    at = datetime(2026, 12, 11, 9, 30, tzinfo=listing.SHANGHAI)
    for module in (ths_index, download, ths_index_sensor, ths_member_sensor):
        monkeypatch.setattr(module, "now", lambda: at)
    register = (
        ths_index_sensor.ths_index_trade_day_partition_sensor,
        ths_member_trade_day_partition_sensor,
    )
    index_job = ths_index_sensor.raw_ths_index_update_job_sensor
    member_job = raw_ths_member_update_job_sensor

    def tick(sensor):
        with (
            dg.partition_loading_context(dynamic_partitions_store=instance),
            dg.build_sensor_context(
                instance=instance, repository_def=repo, resources=defs.resources
            ) as context,
        ):
            return sensor.evaluate_tick(context)

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        for day, opened in ((11, True), (19, False)):
            at = at.replace(day=day)
            assert all(not tick(s).dynamic_partitions_requests for s in register)
            targets = targets_for_day(at.date(), {at.date(): opened})
            assert not any(
                t.requires_update for t in targets if t.asset_key in SNAPSHOT_KEYS
            )

        for day in (14, 15):
            start = len(calls)
            at = at.replace(day=day, hour=9, minute=10)
            business_day = at.date()
            partition = business_day.isoformat()
            calendar = {business_day: True}
            for sensor, name in zip(register, ("index", "member"), strict=True):
                [request] = tick(sensor).dynamic_partitions_requests
                assert request.partitions_def_name == f"cn_a_ths_{name}_trade_days"
                assert request.partition_keys == [partition]
                instance.add_dynamic_partitions(
                    request.partitions_def_name, [partition]
                )
                assert not tick(sensor).dynamic_partitions_requests
            assert not tick(member_job).run_requests
            at = at.replace(minute=29, second=59)
            assert not tick(index_job).run_requests
            at = at.replace(minute=30, second=0)
            assert not tick(member_job).run_requests  # yesterday's list cannot qualify
            assert len(calls) == start
            for sensor, name in ((index_job, "index"), (member_job, "member")):
                [request] = tick(sensor).run_requests
                assert request.run_key == f"raw_ths_{name}:{partition}"
                assert request.partition_key == partition
                job = defs.resolve_job_def(f"raw_ths_{name}_update_job")
                assert job.execute_in_process(
                    instance=instance, partition_key=partition
                ).success

            at = at.replace(hour=21, minute=20)
            assert (
                not tick(index_job).run_requests and not tick(member_job).run_requests
            )
            assert [r.api_name for r in calls[start:]] == [
                "ths_index",
                "ths_member",
                "ths_member",
                "ths_member",
            ]
            targets = tuple(
                t
                for t in targets_for_day(business_day, calendar)
                if t.asset_key in SNAPSHOT_KEYS
            )
            midnight = at.replace(hour=0, minute=0) + timedelta(days=1)
            assert {
                t.asset_key for t in targets if t.deadline_at == midnight
            } == SNAPSHOT_KEYS
            observed = max(datetime.now(listing.SHANGHAI), midnight)
            evidence = load_evidence(instance, targets, business_day, observed)
            report = make_summary(business_day, observed, targets, evidence)
            assert {r["scope"]["asset_key"] for r in report["rows"]} == SNAPSHOT_KEYS
            for row in report["rows"]:
                assert row["scope"]["as_of_date"] == partition
                assert row["update"]["status"] == "updated"
                assert row["completeness"]["status"] == "complete"
            assert not select_daily_audit_alerts(report, calendar)


def test_first_morning_missing_deliveries_are_due_at_midnight(tmp_path):
    first = date(2026, 12, 14)
    assert listing.FIRST_DAY == contract.FIRST_DAY == first
    midnight = datetime(2026, 12, 15, tzinfo=listing.SHANGHAI)
    calendar = {first: True}
    targets = tuple(
        t for t in targets_for_day(first, calendar) if t.asset_key in SNAPSHOT_KEYS
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        evidence = load_evidence(instance, targets, first, midnight)
        before = make_summary(first, midnight - timedelta(seconds=1), targets, evidence)
        assert not select_daily_audit_alerts(before, calendar)
        due = make_summary(first, midnight, targets, evidence)
        assert select_daily_audit_alerts(due, calendar) == {
            key: "overdue" for key in SNAPSHOT_KEYS
        }


def test_same_day_dependency_delivery_and_daily_audit(
    member_lake, monkeypatch, tmp_path, remount_lake
):
    calls, _ = client(monkeypatch, reply)
    defs = definitions(member_lake)
    dg.Definitions.validate_loadable(defs)
    assert all(s.default_status == dg.DefaultSensorStatus.STOPPED for s in defs.sensors)
    keys = {"raw_tushare_ths_member", "silver_ths_member"}

    def targets():
        return tuple(
            t for t in targets_for_day(DATE, {DATE: True}) if t.asset_key in keys
        )

    assert len(targets()) == 2 and all(not t.requires_update for t in targets())
    monkeypatch.setattr(listing, "FIRST_DAY", DATE)
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    assert all(t.requires_update and t.exact_as_of for t in targets())
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance, resources=SimpleNamespace(**defs.resources)
        )
        assert evaluate_ths_member(
            ctx, AT + timedelta(days=1), register=True
        ).skip_reason
        req = evaluate_ths_member(ctx, AT, register=True)
        assert req.dynamic_partitions_requests[0].partition_keys == [DAY]
        instance.add_dynamic_partitions(cn_a_ths_member_trade_days.name, [DAY])
        assert "等待同日" in str(evaluate_ths_member(ctx, AT).skip_reason)
        assert not calls
        instance.add_dynamic_partitions(cn_a_ths_index_trade_days.name, [DAY])
        assert (
            defs.resolve_job_def("raw_ths_index_update_job")
            .execute_in_process(instance=instance, partition_key=DAY)
            .success
        )
        remount_lake(member_lake)
        assert evaluate_ths_member(ctx, AT).run_requests[0].partition_key == DAY
        before = make_summary(
            DATE, datetime.now(contract.SHANGHAI) - timedelta(seconds=1), targets(), {}
        )
        job = defs.resolve_job_def("raw_ths_member_update_job")
        assert job.execute_in_process(instance=instance, partition_key=DAY).success
        assert [r.api_name for r in calls] == [
            "ths_index",
            "ths_member",
            "ths_member",
            "ths_member",
        ]
        assert [dict(r.params).get("ts_code") for r in calls] == [None, None, *EMPTY]
        assert "已交付" in str(evaluate_ths_member(ctx, AT).skip_reason)
        with DuckDBResource().connect() as db:
            raw = io.read(db, raw_ths_member_path(member_lake, DAY))
            silver = io.read(db, silver_ths_member_path(member_lake, DAY))
            assert tuple(raw.columns) == tuple(silver.columns) == FIELDS
            assert raw.order("ts_code").fetchall() == [FIRST, SECOND]
            assert silver.order("ts_code").fetchall() == [
                (*FIRST[:4], DATE),
                (*SECOND[:4], DATE),
            ]
        at = max(datetime.now(contract.SHANGHAI), AT) + timedelta(days=1)
        changes = find_audit_changes(
            instance,
            targets(),
            {r["scope"]["asset_key"]: r for r in before["rows"]},
            DATE,
            at,
        )
        assert set(changes) == keys
        evidence = load_evidence(instance, targets(), DATE, at)
        result = make_summary(
            DATE, at, targets(), evidence, previous=before, changed=changes
        )
        for row in result["rows"]:
            assert row["update"]["status"] == "updated"
            assert row["completeness"]["status"] == "complete"
            assert (
                row["completeness"]["actual_count"]
                == row["completeness"]["expected_count"]
                == 4
            )
        rawmeta = evidence[
            contract.RAW_ASSET
        ].materialization.asset_materialization.metadata
        assert [
            rawmeta[f"goldenshare/{k}"].value
            for k in (
                "market_rows",
                "other_market_rows",
                "unknown_market_rows",
                "unlisted_rows",
                "nonempty_boards",
                "empty_boards",
                "unfinished_boards",
            )
        ] == [5, 1, 1, 1, 2, 2, 0]
        evidence[contract.SILVER_ASSET].checks.clear()
        after = make_summary(DATE, at, targets(), evidence)
        assert (
            next(
                r
                for r in after["rows"]
                if r["scope"]["asset_key"] == contract.SILVER_ASSET
            )["completeness"]["status"]
            == "pending"
        )
        assert len(calls) == 4


def test_callbacks_take_time_but_cannot_shorten_next_request_interval(monkeypatch):
    sent = []

    def respond(req, number):
        sent.append(clock.seconds)
        return [FIRST] * 6000 if len(sent) < 3 else []

    _, clock = client(monkeypatch, respond)

    def log(message):
        if len(sent) == 1:
            clock.sleep(0.2)

    download.MemberDownload(DAY, lambda: False, log).market()
    assert all(round(b - a, 6) >= 0.3 for a, b in pairwise(sent))


def test_same_day_complete_raw_not_allowed_to_use_replaced_list(
    member_lake, monkeypatch
):
    client(monkeypatch, reply)
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake)

        def replace_list(message):
            if "待单查" in message:
                silver_ths_index_path(member_lake, DAY).touch()

        with pytest.raises(ValueError, match="列表版本"):
            io.publish(
                db,
                member_lake,
                "first",
                DAY,
                info,
                raw_info=None,
                cancelled=lambda: False,
                log=replace_list,
            )
        assert not raw_ths_member_path(member_lake, DAY).exists()


def test_market_restart_begins_at_zero_not_interrupted_offset(member_lake, monkeypatch):
    def fail_on_second(req, n):
        return (
            [FIRST] * 6000
            if dict(req.params)["offset"] == 0
            else AttemptFailure(DownloadErrorCode.SOURCE_PROTOCOL)
        )

    calls, _ = client(monkeypatch, fail_on_second)
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake, BOARDS[:2])
        with pytest.raises(DownloadError):
            publish(db, member_lake, info)
        assert [dict(c.params)["offset"] for c in calls] == [0, 6000]
        calls, _ = client(monkeypatch, reply)
        publish(db, member_lake, info)
        assert [dict(c.params)["offset"] for c in calls] == [0]


def test_independent_board_comparison_is_needed_for_unique_but_incomplete_input(
    member_lake, monkeypatch
):
    # Missing one member of a nonempty board leaves no evidence in daily checks.
    independent = [
        FIRST,
        SECOND,
        ("A.TI", "000001.SZ", "另一成员", None, TRADE),
    ]
    calls, _ = client(monkeypatch, lambda *_: [SECOND, FIRST])
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake, BOARDS[:2])
        raw, proof = publish(db, member_lake, info)
        assert proof["nonempty_boards"] == 2 and len(calls) == 1
        assert set(independent) - set(io.read(db, raw).fetchall()) == {independent[2]}


@pytest.mark.parametrize(
    "market",
    [
        SourcePage(FIELDS, (), next_offset=1),
        AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE),
    ],
)
def test_switch_persists_completed_boards_including_empty(
    member_lake, monkeypatch, market
):
    def interrupt(req, n):
        code = dict(req.params).get("ts_code")
        if not code:
            return market
        if code == "B.TI":
            return AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
        return individual(req)

    calls, _ = client(monkeypatch, interrupt)
    with DuckDBResource().connect() as db:
        upstream = board_version(db, member_lake)
        with pytest.raises(DownloadError) as error:
            publish(db, member_lake, upstream)
        assert download.retryable(error.value)
        assert [dict(r.params).get("ts_code") for r in calls][-6:] == [
            "700320.TI",
            "A.TI",
            *(["B.TI"] * 4),
        ]
        assert not raw_ths_member_path(member_lake, DAY).exists()
        calls, _ = client(monkeypatch, lambda req, n: individual(req))
        monkeypatch.setattr(download, "now", lambda: AT + timedelta(days=1))
        with pytest.raises(ValueError, match="列表版本"):
            publish(db, member_lake, {**upstream, "file_sha256": "new"})
        with pytest.raises(InterruptedError):
            publish(db, member_lake, upstream, cancelled=lambda: True)
        path, proof = publish(db, member_lake, upstream)
        assert [dict(c.params)["ts_code"] for c in calls] == ["B.TI", "Z.TI"]
        assert proof["empty_codes"] == EMPTY
        assert io.read(db, path).fetchall() == [FIRST, SECOND]
        publish(db, member_lake, upstream, proof)


@pytest.mark.parametrize(
    "bad,reason",
    [
        ([FIRST, FIRST], "组合键"),
        ([(*FIRST[:4], "20261212")], "交易日"),
        ([(*FIRST[:3], Decimal("0.0000001"), TRADE)], "无损"),
    ],
)
def test_per_board_invalid_response_is_fatal(member_lake, monkeypatch, bad, reason):
    calls, _ = client(
        monkeypatch,
        lambda req, n: bad if "ts_code" in dict(req.params) else [FIRST, FIRST],
    )
    with DuckDBResource().connect() as db, pytest.raises(ValueError, match=reason):
        publish(db, member_lake, board_version(db, member_lake, BOARDS[:2]))
    assert len(calls) == 2
    assert not raw_ths_member_path(member_lake, DAY).exists()


def test_automatic_retry_from_native_failure(member_lake, monkeypatch, tmp_path):
    from dagster._core.storage.tags import RUN_KEY_TAG, SENSOR_NAME_TAG

    from orchestrator.defs.asset_guards import ths_member_recovery as guard
    from orchestrator.defs.assets import ths_member as assets

    def answer(req, n):
        if req.api_name == "ths_index":
            return BOARDS
        code = dict(req.params).get("ts_code")
        if code in (None, "B.TI"):
            return AttemptFailure(DownloadErrorCode.TRANSIENT_SOURCE)
        return individual(req)

    calls, _ = client(monkeypatch, answer)
    monkeypatch.setattr(listing, "FIRST_DAY", DATE)
    monkeypatch.setattr(contract, "FIRST_DAY", DATE)
    defs = definitions(member_lake)
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as inst:
        ctx = SimpleNamespace(
            instance=inst, resources=SimpleNamespace(**defs.resources)
        )
        for partition in (cn_a_ths_index_trade_days, cn_a_ths_member_trade_days):
            inst.add_dynamic_partitions(partition.name, [DAY])
        defs.resolve_job_def("raw_ths_index_update_job").execute_in_process(
            instance=inst, partition_key=DAY
        )
        job = defs.resolve_job_def(guard.JOB)
        request = evaluate_ths_member(ctx, AT).run_requests[0]
        for attempt in (1, 2, 3):
            assert request.run_key == f"raw_ths_member:{DAY}" + (
                "" if attempt == 1 else f":{attempt}"
            )
            result = job.execute_in_process(
                instance=inst,
                partition_key=DAY,
                tags={
                    RUN_KEY_TAG: request.run_key,
                    SENSOR_NAME_TAG: guard.JOB + "_sensor",
                },
                run_config=request.run_config,
                raise_on_error=False,
            )
            assert not result.success
            last = inst.get_run_record_by_id(result.run_id)
            assert last.dagster_run.status == dg.DagsterRunStatus.FAILURE
            if attempt > 1:
                assert [dict(c.params).get("ts_code") for c in calls] == ["B.TI"] * 4
            calls.clear()
            delay = 600 if attempt == 1 else 1800
            before = last.end_time + delay - 1
            # Use the isolated calendar day even when the test runs on a later date.
            clock = AT + timedelta(days=1)
            monkeypatch.setattr(assets, "time", lambda before=before: before + 1)
            history = inst.get_run_records(
                filters=dg.RunsFilter(job_name=guard.JOB), limit=3
            )
            assert not guard.recoverable(inst, DAY, history, before)
            assert guard.recoverable(inst, DAY, history, before + 1) == (attempt < 3)

            class Tick(datetime):
                def timestamp(self, before=before):
                    return before + 1

            tick = evaluate_ths_member(
                ctx, Tick.fromtimestamp(clock.timestamp(), tz=clock.tzinfo)
            )
            if attempt == 3:
                assert not tick.run_requests
            else:
                assert tick.run_requests, tick.skip_reason
                request = tick.run_requests[0]
                assert request.partition_key == DAY
                assert (
                    request.run_config["ops"][contract.RAW_ASSET]["config"][
                        "resume_run_id"
                    ]
                    == result.run_id
                )


def test_window_and_permission_errors_never_start_a_new_mode(member_lake, monkeypatch):
    calls, _ = client(
        monkeypatch,
        lambda req, n: AttemptFailure(DownloadErrorCode.PERMISSION_OR_PARAMETER),
    )
    with DuckDBResource().connect() as db:
        info = board_version(db, member_lake)
        for at in (AT - timedelta(days=1), AT.replace(hour=9, minute=9)):
            monkeypatch.setattr(download, "now", lambda at=at: at)
            with pytest.raises(ValueError, match="未到采集时间"):
                publish(db, member_lake, info)
        assert not calls
        monkeypatch.setattr(download, "now", lambda: AT.replace(hour=9, minute=10))
        with pytest.raises(DownloadError) as error:
            publish(db, member_lake, info)
        assert len(calls) == 1 and not download.retryable(error.value)


def test_exclude_inflight_manual_and_cancelled_runs():
    from dagster._core.storage.tags import (
        PARTITION_NAME_TAG,
        RUN_KEY_TAG,
        SENSOR_NAME_TAG,
    )

    from orchestrator.defs.asset_guards import ths_member_recovery as guard

    tags = {
        PARTITION_NAME_TAG: DAY,
        RUN_KEY_TAG: f"raw_ths_member:{DAY}",
        SENSOR_NAME_TAG: guard.JOB + "_sensor",
    }
    run = SimpleNamespace(
        run_id="first",
        job_name=guard.JOB,
        tags=tags,
        run_config={},
        parent_run_id=None,
        root_run_id=None,
        status=dg.DagsterRunStatus.CANCELED,
    )
    history = [SimpleNamespace(dagster_run=run, end_time=100)]
    assert not guard.recoverable(None, DAY, history, 700)
    run.status = dg.DagsterRunStatus.FAILURE
    run.tags = {}
    assert not guard.recoverable(None, DAY, history, 700)
    run.tags = tags
    assert not guard.recoverable(None, "2026-12-14", history, 700)
    instance = SimpleNamespace(get_run_records=lambda **kw: history)
    assert not evaluate_ths_member(SimpleNamespace(instance=instance), AT).run_requests
