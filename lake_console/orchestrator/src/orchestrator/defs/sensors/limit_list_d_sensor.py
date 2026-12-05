"""Select the earliest undelivered daily limit list after the evening window."""

import json
from datetime import datetime, time
from zoneinfo import ZoneInfo

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.asset_guards.bounded_continuity import (
    load_expected_trade_date_window,
)
from orchestrator.defs.io.limit_list_d import LimitListStore
from orchestrator.defs.jobs.limit_list_d import raw_limit_list_d_update_job
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.limit_list_d import FIRST_DAY, LAYERS
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day

BEIJING = ZoneInfo("Asia/Shanghai")


def _delivery_states(instance, store, days):
    storage = instance.event_log_storage
    layers = [
        (layer, dg.AssetCheckKey(dg.AssetKey(asset), check))
        for layer, asset, check in LAYERS
    ]
    checks = {
        (info.check_key, info.partition_key): info
        for info in storage.get_asset_check_partition_info(
            [key for _, key in layers], partition_keys=list(days)
        )
    }
    states = {day: [] for day in days}
    for layer, check_key in layers:
        key = check_key.asset_key
        ids = storage.get_latest_storage_id_by_partition(
            key,
            dg.DagsterEventType.ASSET_MATERIALIZATION,
            partitions=set(days),
        )
        events = (
            {
                record.partition_key: record
                for record in instance.fetch_materializations(
                    dg.AssetRecordsFilter(
                        asset_key=key, storage_ids=list(ids.values())
                    ),
                    limit=len(ids),
                ).records
            }
            if ids
            else {}
        )
        for day in days:
            file = store.target(day, layer)
            record, check = events.get(day), checks.get((check_key, day))
            if not record and not check and not file.exists():
                states[day].append("missing")
                continue
            if (
                not ids.get(day)
                or record is None
                or check is None
                or getattr(check.latest_execution_status, "value", None) != "SUCCEEDED"
                or check.latest_target_materialization_storage_id != ids[day]
            ):
                states[day].append("conflict")
                continue
            try:
                stat = file.stat()
            except FileNotFoundError:
                states[day].append("conflict")
                continue
            metadata = record.asset_materialization.metadata
            stamp = tuple(
                getattr(metadata.get(f"goldenshare/{field}"), "value", None)
                for field in ("file_size", "file_mtime_ns")
            )
            states[day].append(
                "ready" if stamp == (stat.st_size, stat.st_mtime_ns) else "conflict"
            )
    return states


def evaluate_limit_list_d(context, now):
    now = now.astimezone(BEIJING)
    if now.time() < time(19, 30):
        return dg.SkipReason("北京时间 19:30 后评估每日涨跌停名单。")
    lake_root = context.resources.lake_root
    lake_root.ensure_available_for_run()
    store = LimitListStore(lake_root.root())
    calendar = silver_trade_calendar_path(store.root)
    if not calendar.is_file():
        return dg.SkipReason("股票交易日历未就绪。")
    with context.resources.duckdb.connect() as db:
        if not is_sse_open_day(db, calendar, now.date().isoformat()):
            return dg.SkipReason("今天休市。")
        days = load_expected_trade_date_window(
            db, calendar, evaluated_at=now, min_trade_date=FIRST_DAY
        ).expected_trade_dates
    if not days:
        return dg.SkipReason("当前窗口没有预期交易日。")
    instance = context.instance
    registered = set(instance.get_dynamic_partitions(cn_a_stock_trade_days.name))
    states = _delivery_states(instance, store, days)
    for day in days:
        if day not in registered:
            return _skip(day, "股票交易日分区未注册")
        if states[day] == ["ready", "ready"]:
            continue
        if states[day] != ["missing", "missing"]:
            return _skip(day, "文件、物化或对应检查需要核对，等待有界恢复")
        break
    else:
        return dg.SkipReason("当前窗口的每日涨跌停名单已交付。")
    existing = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=raw_limit_list_d_update_job.name, tags={PARTITION_NAME_TAG: day}
        ),
        limit=1,
    )
    if existing:
        return _skip(
            day,
            f"已有作业 {existing[0].status.value}；待发布或失败请通过该日作业重执行",
        )
    key = build_asset_update_run_key(subject="raw_limit_list_d", unit_id=day)
    return dg.SensorResult(
        run_requests=[build_run_request(run_key=key, partition_key=day)],
        cursor=json.dumps({"day": day, "run_key": key}),
    )


def _skip(day, reason):
    return dg.SensorResult(
        skip_reason=f"{day} {reason}。",
        cursor=json.dumps({"day": day, "reason": reason}, ensure_ascii=False),
    )


@dg.sensor(
    job=raw_limit_list_d_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_limit_list_d_update_job_sensor(context):
    return evaluate_limit_list_d(context, datetime.now(BEIJING))
