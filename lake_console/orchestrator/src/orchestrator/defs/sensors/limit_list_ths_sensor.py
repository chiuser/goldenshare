"""Select one outstanding THS list date from the handed-over trading days."""

from datetime import datetime

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.asset_guards.bounded_continuity import (
    load_expected_trade_date_window,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.lake_file_version import matches_file
from orchestrator.defs.jobs.limit_list_ths import raw_limit_list_ths_update_job
from orchestrator.defs.partitions import cn_a_limit_list_ths_trade_days
from orchestrator.defs.paths import (
    raw_limit_list_ths_path,
    silver_limit_list_ths_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import limit_list_ths as contract
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import (
    build_trade_day_partition_decision,
    is_sse_open_day,
)

LAYERS = (
    (
        dg.AssetCheckKey(dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK),
        raw_limit_list_ths_path,
    ),
    (
        dg.AssetCheckKey(dg.AssetKey(contract.SILVER_ASSET), contract.SILVER_CHECK),
        silver_limit_list_ths_path,
    ),
)


def _deliveries(instance, root, days):
    """Read checks once, then only the latest materializations per layer."""
    storage = instance.event_log_storage
    checks = {
        (row.check_key, row.partition_key): row
        for row in storage.get_asset_check_partition_info(
            [key for key, _ in LAYERS], partition_keys=list(days)
        )
    }
    states = {day: [] for day in days}
    raw_versions = {}
    for key, path in LAYERS:
        ids = storage.get_latest_storage_id_by_partition(
            key.asset_key,
            dg.DagsterEventType.ASSET_MATERIALIZATION,
            partitions=set(days),
        )
        events = {}
        if ids:
            batch = instance.fetch_materializations(
                dg.AssetRecordsFilter(
                    asset_key=key.asset_key, storage_ids=list(ids.values())
                ),
                limit=len(ids),
            )
            events = {rec.partition_key: rec for rec in batch.records}
        for day in days:
            check = checks.get((key, day))
            record = events.get(day)
            version = stat_version(path(root, day))
            if not record and not check and not version:
                states[day].append("missing")
                continue
            metadata = record.asset_materialization.metadata if record else {}
            passed = (
                record
                and version
                and check
                and getattr(check.latest_execution_status, "value", None) == "SUCCEEDED"
                and check.latest_target_materialization_storage_id == record.storage_id
                and getattr(metadata.get("goldenshare/as_of_trade_date"), "value", None)
                == day
                and matches_file(
                    path(root, day),
                    getattr(metadata.get("goldenshare/audit_file_version"), "value", None),
                    version,
                    getattr(metadata.get("goldenshare/file_sha256"), "value", None),
                )
            )
            if passed:
                if key.name == contract.RAW_CHECK:
                    digest = getattr(
                        metadata.get("goldenshare/file_sha256"), "value", None
                    )
                    raw_versions[day] = digest
                    passed = bool(digest)
                else:
                    digest = getattr(
                        metadata.get("goldenshare/raw_sha256"), "value", None
                    )
                    passed = bool(digest) and digest == raw_versions.get(day)
            states[day].append("ready" if passed else "conflict")
    return states


def evaluate_limit_list_ths(context, at, *, register=False):
    today = at.date().isoformat()

    def cursor(decision, day, summary, action, count=0):
        return build_sensor_cursor(
            evaluated_at=at,
            decision=decision,
            target_date=day,
            selected_count=count,
            details={"summary": summary, "next_action": action},
        )

    def skip(message, day=today, action="等待下次检查"):
        return dg.SensorResult(
            skip_reason=f"{day} 同花顺涨跌停榜单{message}",
            cursor=cursor(SensorCursorDecision.SKIP, day, message, action),
        )

    first = contract.FIRST_DAY
    if first is None or at.date() < first:
        return skip("尚未交接日更")
    if not register and at.time() < contract.RELEASE_TIME:
        return skip("未到晚间采集时间")
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    root = lake.root()
    calendar = silver_trade_calendar_path(root)
    with context.resources.duckdb.connect() as db:
        if not is_sse_open_day(db, calendar, today):
            return skip("非开市日或日历未就绪")
        days = load_expected_trade_date_window(
            db,
            calendar,
            evaluated_at=at,
            min_trade_date=max(contract.HISTORY_START, first).isoformat(),
        ).expected_trade_dates
    if not days:
        return skip("无应交付交易日")
    instance = context.instance
    partitions = cn_a_limit_list_ths_trade_days
    registered = instance.event_log_storage.get_existing_dynamic_partitions(
        partitions.name, days
    )
    if register:
        missing = build_trade_day_partition_decision(
            eligible_open_day_keys=days,
            existing_dynamic_partition_keys=registered,
            today=today,
            today_is_open=True,
            same_day_register_window_started=True,
        ).selected_keys
        if not missing:
            return skip("交易日分区已登记")
        return dg.SensorResult(
            dynamic_partitions_requests=[partitions.build_add_request(list(missing))],
            cursor=cursor(
                SensorCursorDecision.REGISTER_PARTITIONS,
                missing[0],
                "登记榜单分区",
                "等待日更采集",
                len(missing),
            ),
        )

    states = _deliveries(instance, root, days)
    for day in days:
        if day not in registered:
            return skip("等待交易日分区", day)
        if states[day] == ["ready", "ready"]:
            continue
        missing_layers = "、".join(
            layer
            for layer, state in zip(("Raw", "Silver"), states[day], strict=True)
            if state != "ready"
        )
        runs = instance.get_runs(
            filters=dg.RunsFilter(
                job_name=raw_limit_list_ths_update_job.name,
                tags={PARTITION_NAME_TAG: day},
            ),
            limit=1,
        )
        if runs:
            return skip(
                f"已有运行 {runs[0].run_id}（{runs[0].status.value}），{missing_layers} 交付未齐备",
                day,
                f"请核对原运行 {runs[0].run_id}，待发布或失败时从原运行恢复",
            )
        if states[day] != ["missing", "missing"]:
            return skip(
                f"{missing_layers} 文件、物化或检查未齐备",
                day,
                "核对该日文件和检查记录",
            )
        return dg.SensorResult(
            run_requests=[
                build_run_request(
                    partition_key=day,
                    run_key=build_asset_update_run_key(
                        subject="raw_limit_list_ths", unit_id=day
                    ),
                )
            ],
            cursor=cursor(
                SensorCursorDecision.REQUEST_RUNS,
                day,
                "申请单日榜单",
                "等待两层交付",
                1,
            ),
        )
    return skip("两层已交付")


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
    description="登记同花顺涨跌停榜单交接后的开市日分区。",
)
def limit_list_ths_trade_day_partition_sensor(context: dg.SensorEvaluationContext):
    return evaluate_limit_list_ths(
        context, datetime.now(contract.SHANGHAI), register=True
    )


@dg.sensor(
    job=raw_limit_list_ths_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="晚间只申请近期最早未交付的同花顺涨跌停榜单。",
)
def raw_limit_list_ths_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_limit_list_ths(context, datetime.now(contract.SHANGHAI))
