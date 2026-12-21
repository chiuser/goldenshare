"""M11.6. Use the discovered definitions, temporary storage and M11.5 physical fixtures."""

from datetime import date, datetime, timedelta
from functools import partial
from types import SimpleNamespace

import dagster as dg
import pytest
import sqlalchemy as sa
from dagster._core.storage.event_log.schema import AssetCheckExecutionsTable as Checks
from dagster._core.test_utils import freeze_time

from orchestrator.definitions import defs
from orchestrator.defs import paths
from orchestrator.defs.asset_guards import dc_board_strength as guard
from orchestrator.defs.assets import dc_board_strength as asset
from orchestrator.defs.checks import dc_board_strength_checks as check
from orchestrator.defs.checks.daily_audit_coverage import (
    BOARD_CLASSIFICATION_FILE_VERSION,
    stat_version,
)
from orchestrator.defs.daily_data_audit import registry
from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.dc_board_strength import input_paths
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts import dc_board_strength as c
from orchestrator.defs.run_contracts.cursors import load_sensor_cursor
from orchestrator.defs.sensors import dc_board_strength_sensor as sensor
from tests.test_daily_data_audit_board_dependents import board as board  # noqa: PLC0414
from tests.test_daily_data_audit_evidence import _materialize
from tests.test_dc_board_strength import DAY
from tests.test_dc_board_strength import lake as lake  # noqa: PLC0414

D = date.fromisoformat(DAY)
AT = datetime(2026, 12, 18, 21, 15, tzinfo=registry.SHANGHAI)


@pytest.fixture(scope="module")
def project():
    return defs()


@pytest.fixture
def env(lake, tmp_path, monkeypatch):
    db, root = lake
    (root / "raw").mkdir()
    calendar = paths.silver_trade_calendar_path(root)
    calendar.parent.mkdir(parents=True)
    db.execute(
        copy_query_to_parquet(
            """SELECT 'SSE' exchange, d::DATE trade_date, isodow(d)<=5 AS is_open
           FROM generate_series(DATE '2026-12-01', DATE '2026-12-20', INTERVAL 1 DAY) t(d)""",
            calendar,
        )
    )
    connection = partial(
        connect_configured_duckdb,
        DuckDBConnectionSettings(temp_directory=tmp_path.resolve()),
    )
    for module in (sensor, asset, check):
        monkeypatch.setattr(module, "connect_configured_duckdb", connection)
    home = tmp_path / "home"
    home.mkdir()
    with dg.DagsterInstance.local_temp(
        str(home), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        ctx = SimpleNamespace(
            instance=instance,
            resources=SimpleNamespace(lake_root=LakeRootResource(root_path=str(root))),
            cursor=None,
        )
        yield SimpleNamespace(db=db, root=root, ctx=ctx, instance=instance)


def register(env, *days):
    for part in (cn_a_stock_trade_days, *guard.BOARD_PARTITIONS):
        env.instance.add_dynamic_partitions(part.name, list(days))


def publish_input(env, key, *, passed=True, legacy=False, change=None):
    # Upstream jobs only are substituted. Field origins: dc_board_silver_checks,
    # stock_limit_streak_checks and the corresponding materialization builders.
    files = input_paths(env.root, DAY)
    path = files[key]
    count = env.db.execute(f"SELECT count(*) FROM {read_parquet(path)}").fetchone()[0]
    published = {"dagster/uri": str(path), "dagster/row_count": count}
    proof = {"goldenshare/checked_row_count": count, "goldenshare/file_path": str(path)}
    if key == "silver_dc_index":
        published["goldenshare/board_classification_input"] = {
            "target_version": stat_version(path)
        }
    if key in ("silver_dc_index", "silver_dc_daily"):
        proof[f"goldenshare/{BOARD_CLASSIFICATION_FILE_VERSION}"] = stat_version(
            files["silver_dc_index"]
        )
    if key == "silver_dc_member":
        proof["goldenshare/audit_file_version"] = stat_version(path)
    if key == "gold_stock_limit_streak":
        published["goldenshare/audit_file_version"] = stat_version(path)
    proof.update(change or {})
    return _materialize(
        env.instance,
        key=key,
        partition=DAY,
        published=published,
        checks=[(name, passed) for name in guard.target(key, DAY).check_names],
        check_metadata=proof,
        legacy_checks=legacy,
    )


def populate(env):
    register(env, DAY)
    for key in c.INPUTS:
        publish_input(env, key, legacy=key == "silver_dc_member")


def test_discovery(project, env):
    register(env, DAY)
    job = project.resolve_job_def(c.JOB)
    asset_key = dg.AssetKey(c.ASSET)
    assert set(job.asset_layer.executable_asset_keys) == {asset_key}
    graph = project.resolve_asset_graph()
    node = graph.get(asset_key)
    assert node.partitions_def == cn_a_stock_trade_days
    assert node.parent_keys == {dg.AssetKey(k) for k in c.INPUTS}
    for key in node.parent_keys:
        parent = graph.get(key)
        mapping = graph.get_partition_mapping(asset_key, key)
        assert isinstance(mapping, dg.IdentityPartitionMapping)
        with dg.partition_loading_context(dynamic_partitions_store=env.instance):
            result = mapping.get_upstream_mapped_partitions_result_for_partitions(
                node.partitions_def.subset_with_partition_keys([DAY]),
                node.partitions_def,
                parent.partitions_def,
            )
        assert set(result.partitions_subset.get_partition_keys()) == {DAY}
    spec = next(iter(check.gold_dc_board_strength_partition_contract_check.check_specs))
    assert spec.blocking and spec.partitions_def == cn_a_stock_trade_days
    definition = project.resolve_sensor_def(c.JOB + "_sensor")
    assert definition.default_status == dg.DefaultSensorStatus.STOPPED
    assert definition.tags == {
        "goldenshare/sensor_domain": "derived_metric",
        "goldenshare/sensor_target_layer": "gold",
        "goldenshare/sensor_role": "asset_update",
    }
    assert definition.minimum_interval_seconds == 600
    assert c.FIRST_DAY is None


def execute(env, project):
    return project.resolve_job_def(c.JOB).execute_in_process(
        instance=env.instance,
        partition_key=DAY,
        resources={"lake_root": env.ctx.resources.lake_root},
    )


def test_native_job_and_bound_check(env, project, monkeypatch):
    monkeypatch.setattr(c, "FIRST_DAY", D)
    with freeze_time(AT - timedelta(minutes=5)):
        populate(env)
    with (
        freeze_time(AT),
        dg.partition_loading_context(dynamic_partitions_store=env.instance),
        dg.build_sensor_context(
            instance=env.instance,
            repository_def=project.get_repository_def(),
            resources={"lake_root": env.ctx.resources.lake_root},
        ) as ctx,
    ):
        tick = project.resolve_sensor_def(c.JOB + "_sensor").evaluate_tick(ctx)
    assert [(r.partition_key, r.run_key) for r in tick.run_requests] == [
        (DAY, f"{c.ASSET}:{DAY}")
    ], tick.skip_message
    assert tick.run_requests[0].tags["dagster/partition"] == DAY
    with freeze_time(AT):
        result = execute(env, project)
    assert result.success
    assert [r.asset_key for r in result.get_asset_materialization_events()] == [
        dg.AssetKey(c.ASSET)
    ]
    (evaluation,) = result.get_asset_check_evaluations()
    assert (evaluation.passed, evaluation.partition, evaluation.check_name) == (
        True,
        DAY,
        c.CHECK,
    )
    storage = env.instance.event_log_storage
    with storage.index_connection() as conn:
        partition, publication = conn.execute(
            sa.select(
                Checks.c.partition, Checks.c.materialization_event_storage_id
            ).where(Checks.c.run_id == result.run_id)
        ).one()
    assert (
        partition == DAY
        and publication == evaluation.target_materialization_data.storage_id
    )
    evidence, record = guard.production_inputs(
        env.instance, DAY, input_paths(env.root, DAY), include_output=True
    )
    fields = metadata(record.asset_materialization)
    assert publication == record.storage_id
    assert fields["input_publications"] == evidence["publications"]
    assert fields["input_checks"] == evidence["checks"]
    assert fields["groups"] == {"概念": [10, 6], "二级行业": [2, 2]}
    assert fields["audit_file_version"] == stat_version(
        paths.gold_dc_board_strength_path(env.root, DAY)
    )
    assert metadata(evaluation)["publication_id"] == publication
    assert "均已通过" in str(
        sensor.evaluate_dc_board_strength(
            env.ctx, AT + timedelta(minutes=1)
        ).skip_reason
    )

    # A new member publication, even for an identical file, invalidates the old
    # derivation. Rerun only its check, keeping the original result on disk.
    with freeze_time(AT + timedelta(minutes=2)):
        publish_input(env, "silver_dc_member")
    with freeze_time(AT + timedelta(minutes=3)):
        recheck = (
            project.resolve_job_def(c.JOB)
            .get_subset(
                asset_selection=set(),
                asset_check_selection={dg.AssetCheckKey(dg.AssetKey(c.ASSET), c.CHECK)},
            )
            .execute_in_process(
                instance=env.instance,
                partition_key=DAY,
                resources={"lake_root": env.ctx.resources.lake_root},
                raise_on_error=False,
            )
        )
    (failed,) = recheck.get_asset_check_evaluations()
    assert not recheck.success and not failed.passed
    assert failed.target_materialization_data.storage_id == publication
    assert "版本不符" in metadata(failed)["reason"]
    assert not recheck.get_asset_materialization_events()
    assert fields["audit_file_version"] == stat_version(
        paths.gold_dc_board_strength_path(env.root, DAY)
    )
    assert "未通过" in str(
        sensor.evaluate_dc_board_strength(
            env.ctx, AT + timedelta(minutes=4)
        ).skip_reason
    )


def test_inactive_and_first_day(env, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("首日前不应查询日历或事件")

    with monkeypatch.context() as m:
        m.setattr(sensor, "connect_configured_duckdb", forbidden)
        assert not sensor.evaluate_dc_board_strength(env.ctx, AT).run_requests
        m.setattr(c, "FIRST_DAY", D + timedelta(days=1))
        assert not sensor.evaluate_dc_board_strength(env.ctx, AT).run_requests

    def target(d, opened=True):
        return next(
            t
            for t in registry.targets_for_day(d, {d: opened})
            if t.asset_key == c.ASSET
        )

    assert not target(D).requires_update
    monkeypatch.setattr(c, "FIRST_DAY", D)
    assert not target(D - timedelta(days=1)).requires_update
    assert not target(D + timedelta(days=1), False).requires_update
    assert target(D).requires_update
    assert target(D).deadline_at == AT.replace(hour=0, minute=0) + timedelta(days=1)


def test_late_inputs_weekend_no_resubmit_and_stale_check(env, monkeypatch):
    from dagster._core.definitions.asset_checks.asset_check_evaluation import (
        AssetCheckEvaluation,
        AssetCheckEvaluationTargetMaterializationData,
    )

    monkeypatch.setattr(c, "FIRST_DAY", D)

    def tick(at=AT):
        return sensor.evaluate_dc_board_strength(env.ctx, at)

    assert "没有应交付" in str(tick(AT - timedelta(seconds=1)).skip_reason)
    assert "股票交易日分区" in str(tick().skip_reason)
    env.instance.add_dynamic_partitions(cn_a_stock_trade_days.name, [DAY])
    assert "cn_a_dc_index_trade_days" in str(tick().skip_reason)
    register(env, DAY)
    key = "silver_dc_daily"
    with freeze_time(AT - timedelta(minutes=3)):
        for k in c.INPUTS:
            if k != key:
                publish_input(env, k)
        assert "尚未物化" in str(tick().skip_reason)
        publish_input(env, key, passed=False)
        old = env.instance.fetch_materializations(dg.AssetKey(key), limit=1).records[0]
    assert "未通过" in str(tick().skip_reason)
    with freeze_time(AT - timedelta(minutes=2)):
        publish_input(env, key)
    assert tick(AT + timedelta(days=1)).run_requests[0].partition_key == DAY
    with freeze_time(AT - timedelta(minutes=1)):
        env.instance.report_runless_asset_event(
            AssetCheckEvaluation(
                asset_key=dg.AssetKey(key),
                partition=DAY,
                check_name="silver_dc_daily_core_check",
                passed=True,
                blocking=True,
                target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                    storage_id=old.storage_id,
                    run_id=old.run_id,
                    timestamp=old.timestamp,
                ),
            )
        )
    assert "未绑定最新物化" in str(tick().skip_reason)

    def existing(*, filters, limit):
        assert (
            limit == 1
            and filters.job_name == c.JOB
            and filters.tags == {"dagster/partition": DAY}
        )
        return [
            SimpleNamespace(
                run_id="previous-failure", status=dg.DagsterRunStatus.FAILURE
            )
        ]

    monkeypatch.setattr(env.instance, "get_runs", existing)
    assert "previous-failure" in str(tick().skip_reason)


@pytest.mark.parametrize("passed", [None, False])
def test_incomplete_output_blocks_next_day(env, monkeypatch, passed):
    prior = "2026-12-17"
    monkeypatch.setattr(c, "FIRST_DAY", date.fromisoformat(prior))
    register(env, prior, DAY)
    with freeze_time(AT - timedelta(minutes=1)):
        _materialize(
            env.instance,
            key=c.ASSET,
            partition=prior,
            checks=[] if passed is None else [(c.CHECK, passed)],
        )
    tick = sensor.evaluate_dc_board_strength(env.ctx, AT)
    assert not tick.run_requests and prior in str(tick.skip_reason)
    assert load_sensor_cursor(tick.cursor)["blocked_count"] == 1


def test_window_cost_and_expired_gap(env, monkeypatch):
    from contextlib import contextmanager

    from tests.test_stock_limit_streak_history import upstream

    monkeypatch.setattr(c, "FIRST_DAY", date(2026, 12, 1))
    days = [f"2026-12-{d:02d}" for d in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18)]
    with freeze_time(AT - timedelta(minutes=5)):
        populate(env)
        register(env, *days[:-1])
        for day in days[:-1]:
            upstream(env.instance, c.ASSET, day, env.root / "fake")
    calls = []
    queries = []
    batches = []
    storage = env.instance.event_log_storage
    index = storage.index_connection
    registered = storage.get_existing_dynamic_partitions
    read = guard.load_partition_evidence

    def capture(*args, **kwargs):
        calls.append(args)
        return registered(*args, **kwargs)

    @contextmanager
    def trace():
        with index() as db:

            def execute(query):
                queries.append(query)
                return db.execute(query)

            yield SimpleNamespace(execute=execute, dialect=db.dialect)

    def count(*args, **kwargs):
        with monkeypatch.context() as m:
            m.setattr(storage, "index_connection", trace)
            batch = read(*args, **kwargs)
        batches.append(
            (
                len(batch),
                sum(bool(v.materialization) for v in batch.values()),
                sum(len(v.checks) for v in batch.values()),
            )
        )
        return batch

    monkeypatch.setattr(storage, "get_existing_dynamic_partitions", capture)
    monkeypatch.setattr(guard, "load_partition_evidence", count)
    result = sensor.evaluate_dc_board_strength(env.ctx, AT)
    assert [r.partition_key for r in result.run_requests] == [DAY], result.skip_reason
    assert len(queries) == 4 and len(calls) == 4
    assert calls[0][1] == days
    assert batches == [(10, 9, 9), (4, 4, 4)]
    assert len(result.cursor.encode()) < 2048

    with freeze_time(AT - timedelta(minutes=1)):
        upstream(env.instance, c.ASSET, DAY, env.root / "fake")
    calls.clear()
    queries.clear()
    batches.clear()
    env.ctx.cursor = result.cursor
    assert "均已通过" in str(sensor.evaluate_dc_board_strength(env.ctx, AT).skip_reason)
    assert len(queries) == 2 and len(calls) == 1 and batches == [(10, 10, 10)]
    env.ctx.cursor = result.cursor.replace(DAY, "2026-12-04")
    assert "专项" in str(sensor.evaluate_dc_board_strength(env.ctx, AT).skip_reason)
    assert len(queries) == 2


def test_file_binding_and_changed_input(env):
    populate(env)
    files = input_paths(env.root, DAY)
    guard.production_inputs(env.instance, DAY, files)
    files["silver_dc_index"].touch()
    with pytest.raises(ValueError, match="silver_dc_index 文件版本"):
        guard.production_inputs(env.instance, DAY, files)
    publish_input(env, "silver_dc_index")
    publish_input(env, "silver_dc_daily")
    guard.production_inputs(env.instance, DAY, files)
    files["silver_dc_member"].touch()
    with pytest.raises(ValueError, match="silver_dc_member"):
        guard.production_inputs(env.instance, DAY, files)
    publish_input(env, "silver_dc_member")
    publish_input(
        env,
        "silver_dc_daily",
        change={
            "goldenshare/" + BOARD_CLASSIFICATION_FILE_VERSION: stat_version(
                files["silver_dc_daily"]
            )
        },
    )
    with pytest.raises(ValueError, match="板块列表"):
        guard.production_inputs(env.instance, DAY, files)
    publish_input(env, "silver_dc_daily", change={"goldenshare/checked_row_count": 0})
    with pytest.raises(ValueError, match="行数"):
        guard.production_inputs(env.instance, DAY, files)


def test_summary_initial_incremental_and_confirmation(board, monkeypatch):
    # The existing isolated board fixture creates real board review/confirmation events.
    # Bring the two Gold assets into its November sample only for this test.
    from orchestrator.defs.daily_data_audit import jobs
    from orchestrator.defs.io.dc_board_strength import classification_metadata
    from orchestrator.defs.run_contracts import stock_limit_streak as streak
    from tests import test_daily_data_audit_board_dependents as b
    from tests.test_stock_limit_streak import publish_events

    instance = board.instance
    day = b.PARTITION
    prior = b.DAY - timedelta(days=1)
    for contract in (streak, c, registry.limit_list_ths):
        monkeypatch.setattr(contract, "FIRST_DAY", b.DAY)
    calendar = {prior: True, b.DAY: True}
    selected = b.ALL | {b.OTHER, c.ASSET, *c.INPUTS, *streak.INPUTS}
    targets = tuple(
        t for t in registry.targets_for_day(b.DAY, calendar) if t.asset_key in selected
    )
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: targets)
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: calendar)

    def latest(key):
        return (
            instance.fetch_materializations(dg.AssetKey(key), limit=1)
            .records[0]
            .storage_id
        )

    publish_events(instance, streak.ASSET, prior.isoformat())
    prior_id = latest(streak.ASSET)
    for key in streak.INPUTS:
        publish_events(instance, key, day)
    _materialize(
        instance,
        key=streak.ASSET,
        partition=day,
        checks=[(streak.CHECK, True)],
        published={
            "goldenshare/input_publications": {
                streak.ASSET: prior_id,
                **{key: latest(key) for key in streak.INPUTS},
            },
            "goldenshare/previous_trade_date": prior.isoformat(),
        },
    )
    board.publish("silver_dc_member")
    ids = {key: latest(key) for key in c.INPUTS}

    def output(rule=c.RULE_VERSION):
        _materialize(
            instance,
            key=c.ASSET,
            partition=day,
            checks=[(c.CHECK, True)],
            published={
                "goldenshare/input_publications": ids,
                "goldenshare/rule_version": rule,
                "goldenshare/classification": classification_metadata(),
                "goldenshare/sha256": "d" * 64,
                "goldenshare/issues": {"未报行情": 1},
                "goldenshare/samples": [{"ts_code": "BK0301.DC", "reason": "未报行情"}],
            },
        )

    refs = []
    prior_load = jobs.load_partition_evidence

    def capture(*args):
        refs.append(args[2])
        return prior_load(*args)

    monkeypatch.setattr(jobs, "load_partition_evidence", capture)
    output()
    initial = b._rows(board.audit())
    assert refs == [prior]
    assert initial[streak.ASSET]["completeness"]["status"] == "complete"
    assert initial[c.ASSET]["completeness"]["status"] == "complete", initial[c.ASSET][
        "completeness"
    ]["reason"]
    confirmed = b._rows(board.audit(*b.DIRECT, confirmation=board.version))
    assert c.ASSET in board.reads[0]
    assert not set(streak.INPUTS).intersection(board.reads[0])
    row = confirmed[c.ASSET]
    assert row["completeness"]["status"] == "complete", row["completeness"]["reason"]
    assert row["completeness"]["samples"][0]["ts_code"] == "BK0301.DC"
    assert row["completeness"]["missing_count"] != 1
    assert {i["asset_key"]: i["target_version"] for i in row["version"]["inputs"]} == {
        k: f"dg-materialization:{i}" for k, i in ids.items()
    }
    assert confirmed[b.OTHER] == initial[b.OTHER]
    # A separate membership review may update its own section, never the ranking.
    with monkeypatch.context() as review:
        review.setattr(jobs.dc_member_refresh, "FIRST_DAY", b.DAY)
        board.reads.clear()
        config = jobs.SummaryConfig(business_date=day, dc_member_review_refresh=True)
        assert jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config=dg.RunConfig(ops={"generate_data_audit_summary": config}),
        ).success
        refreshed = b.read_summary(instance, b.DAY)
        assert refreshed["dc_member_review"]["status"] == "waiting"
        assert b._rows(refreshed)[c.ASSET] == row and not board.reads
    board.late_index(False)
    waiting = b._rows(board.audit(*b.DIRECT, confirmation=board.version))
    assert waiting[c.ASSET]["completeness"]["status"] == "pending"
    board.late_index(True)
    assert (
        b._rows(board.audit(*b.DIRECT, confirmation=board.version))[c.ASSET][
            "completeness"
        ]["status"]
        == "complete"
    )
    output("obsolete")
    invalid = b._rows(board.audit(c.ASSET))[c.ASSET]
    assert board.reads == [{c.ASSET, *c.INPUTS}]
    assert invalid["completeness"]["reason"]["code"] == "version_mismatch"
    output()
    assert (
        b._rows(board.audit(c.ASSET))[c.ASSET]["completeness"]["status"] == "complete"
    )
    board.publish("silver_dc_member")
    stale = b._rows(board.audit("silver_dc_member"))[c.ASSET]
    assert stale["update"]["status"] == "updated"
    assert stale["completeness"]["status"] == "pending"
    message = stale["completeness"]["reason"]["message"]
    assert (
        str(ids["silver_dc_member"]) in message
        and str(latest("silver_dc_member")) in message
    )
    assert refs == [prior]


@pytest.mark.parametrize(
    "defect",
    [
        "excess_rank + 1 AS excess_rank",
        "coalesce(sealed_rank,1) AS sealed_rank",
        "member_count + 1 AS member_count",
    ],
)
def test_job_blocks_bad_result_after_file_transfer(env, project, monkeypatch, defect):
    from orchestrator.defs.io import dc_board_strength as io

    monkeypatch.setattr(c, "FIRST_DAY", D)
    with freeze_time(AT - timedelta(minutes=1)):
        populate(env)

    # Corrupt the result before the write, so schema, keys and recorded version
    # all match. Only the real business check should reject this file.
    def broken(query, path):
        return copy_query_to_parquet(
            f"SELECT * REPLACE ({defect}) FROM ({query})", path
        )

    monkeypatch.setattr(io, "copy_query_to_parquet", broken)
    with freeze_time(AT):
        result = project.resolve_job_def(c.JOB).execute_in_process(
            instance=env.instance,
            partition_key=DAY,
            resources={"lake_root": env.ctx.resources.lake_root},
            raise_on_error=False,
        )
    assert not result.success
    (evaluation,) = result.get_asset_check_evaluations()
    assert not evaluation.passed and evaluation.partition == DAY
    assert evaluation.target_materialization_data.storage_id
    assert any(word in metadata(evaluation)["reason"] for word in ("名次", "计数"))
    assert paths.gold_dc_board_strength_path(env.root, DAY).is_file()
    tick = sensor.evaluate_dc_board_strength(env.ctx, AT + timedelta(minutes=5))
    assert not tick.run_requests and "未通过" in str(tick.skip_reason)


def test_resume_after_rename_uses_original_run(env, project, monkeypatch):
    from dagster._core.storage.tags import ROOT_RUN_ID_TAG

    from orchestrator.defs.io import dc_board_strength as io

    monkeypatch.setattr(c, "FIRST_DAY", D)
    with freeze_time(AT - timedelta(minutes=2)):
        populate(env)
    save = io.save_record

    def interrupted(path, record):
        if record["stage"] == "published":
            raise InterruptedError("已提升，检查点未推进")
        save(path, record)

    job = project.resolve_job_def(c.JOB)
    run = partial(
        job.execute_in_process,
        instance=env.instance,
        partition_key=DAY,
        resources={"lake_root": env.ctx.resources.lake_root},
    )
    with monkeypatch.context() as stopped, freeze_time(AT):
        stopped.setattr(io, "save_record", interrupted)
        failed = run(raise_on_error=False)
    assert not failed.success and not failed.get_asset_materialization_events()
    path = paths.gold_dc_board_strength_path(env.root, DAY)
    original = stat_version(path)
    assert original
    tick = sensor.evaluate_dc_board_strength(env.ctx, AT + timedelta(minutes=1))
    assert not tick.run_requests and failed.run_id in str(tick.skip_reason)

    def forbidden(*args):
        pytest.fail("已提升的同版文件不应重新计算")

    monkeypatch.setattr(io, "_prepare", forbidden)
    with freeze_time(AT + timedelta(minutes=2)):
        result = run(tags={ROOT_RUN_ID_TAG: failed.run_id})
    assert result.success and stat_version(path) == original
    (event,) = result.get_asset_materialization_events()
    assert metadata(event.materialization)["operation"] == failed.run_id
    assert result.get_asset_check_evaluations()[0].passed


def test_manual_job_before_first_day(env, project):
    register(env, DAY)
    result = project.resolve_job_def(c.JOB).execute_in_process(
        instance=env.instance,
        partition_key=DAY,
        resources={"lake_root": env.ctx.resources.lake_root},
        raise_on_error=False,
    )
    assert not result.success
    assert "尚未启用" in str(
        result.get_step_failure_events()[0].event_specific_data.error
    )
    assert not paths.gold_dc_board_strength_path(env.root, DAY).exists()
