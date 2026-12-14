"""Probe and submit at most one morning stock limit date per evaluation."""

from datetime import datetime, time, timedelta
from time import monotonic

import dagster as dg
from dagster._grpc.utils import default_sensor_grpc_timeout

from orchestrator.defs.asset_guards.bounded_continuity import (
    load_expected_trade_date_window,
)
from orchestrator.defs.asset_guards.stk_limit_recovery import (
    price_attempt,
    ready_for_price,
)
from orchestrator.defs.io.stk_limit import BEIJING, StkLimitStore
from orchestrator.defs.jobs.stk_limit import raw_stk_limit_update_job
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.cursor_payloads import (
    build_cursor_details,
    cursor_runtime_state,
)
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
    load_sensor_cursor,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import (
    build_asset_update_run_key,
    build_repair_attempt_run_key,
)
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.run_contracts.stk_limit import (
    FIRST_DAY,
    RAW_ASSET,
    RAW_CHECK,
    SILVER_ASSET,
    SILVER_CHECK,
    UPDATE_INTERVAL,
    build_stk_limit_run_config,
)
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day
from orchestrator.defs.source_readiness.stk_limit import probe_stk_limit
from orchestrator.tushare_download.download_errors import DownloadError

LAYERS = (
    ("raw", dg.AssetKey(RAW_ASSET), RAW_CHECK),
    ("silver", dg.AssetKey(SILVER_ASSET), SILVER_CHECK),
)


def delivery_states(instance, store, dates):
    storage = instance.event_log_storage
    check_keys = [dg.AssetCheckKey(asset_key, check) for _, asset_key, check in LAYERS]
    checks = {
        (info.check_key, info.partition_key): info
        for info in storage.get_asset_check_partition_info(
            check_keys, partition_keys=list(dates)
        )
    }
    result = {day: [] for day in dates}
    for layer, key, check in LAYERS:
        ids = storage.get_latest_storage_id_by_partition(
            key,
            dg.DagsterEventType.ASSET_MATERIALIZATION,
            partitions=set(dates),
        )
        events = {}
        if ids:
            records = instance.fetch_materializations(
                dg.AssetRecordsFilter(asset_key=key, storage_ids=list(ids.values())),
                limit=len(ids),
            ).records
            events = {record.partition_key: record for record in records}
        for day in dates:
            path = store.target(day, layer)
            event = events.get(day)
            if event is None and not path.exists():
                result[day].append("missing")
                continue
            info = checks.get((dg.AssetCheckKey(key, check), day))
            if (
                event is None
                or info is None
                or info.latest_execution_status is None
                or (
                    info.latest_execution_status.value != "SUCCEEDED"
                    or info.latest_target_materialization_storage_id != event.storage_id
                )
            ):
                result[day].append("conflict")
                continue
            metadata = event.asset_materialization.metadata
            try:
                stat = path.stat()
            except FileNotFoundError:
                result[day].append("conflict")
                continue
            stamp = tuple(
                getattr(metadata.get(f"goldenshare/{name}"), "value", None)
                for name in ("file_size", "file_mtime_ns")
            )
            result[day].append(
                "ready" if stamp == (stat.st_size, stat.st_mtime_ns) else "conflict"
            )
    return result


def evaluate_stk_limit(context, now, *, probe=probe_stk_limit):
    started = monotonic()
    now = now.astimezone(BEIJING)
    if now.time() < time(9):
        return dg.SkipReason("北京时间 09:00 后开始探测每日涨跌停价格。")
    lake_root = context.resources.lake_root
    lake_root.ensure_available_for_run()
    root = lake_root.root()
    calendar = silver_trade_calendar_path(root)
    with context.resources.duckdb.connect() as db:
        if not is_sse_open_day(db, calendar, now.date().isoformat()):
            return dg.SkipReason("今天休市。")
        window = load_expected_trade_date_window(
            db, calendar, evaluated_at=now, min_trade_date=FIRST_DAY
        )
    dates = window.expected_trade_dates
    if not dates:
        return dg.SkipReason("当前窗口没有预期交易日。")
    instance = context.instance
    registered = set(
        instance.get_dynamic_partitions(cn_a_stock_current_trade_days.name)
    )
    states = delivery_states(instance, StkLimitStore(root), dates)
    for day in dates:
        if day not in registered:
            return dg.SkipReason(f"{day} 尚未登记早盘股票交易日分区。")
        if states[day] == ["ready", "ready"]:
            continue
        if states[day] != ["missing", "missing"]:
            return dg.SkipReason(f"{day} 的文件、物化或检查需要核对，等待有界恢复。")
        break
    else:
        return dg.SkipReason("当前窗口的每日涨跌停价格已经交付。")

    attempt = price_attempt(instance, day, now)
    if isinstance(attempt, dg.SkipReason):
        return attempt
    retry, recheck = attempt
    if day == now.date().isoformat() and not ready_for_price(
        instance, day, now, recheck
    ):
        reason = "缺项复查" if recheck else "股票基础信息和股票生命周期"
        return dg.SkipReason(f"{day} 等待{reason}完成并通过检查。")

    cursor = cursor_runtime_state(load_sensor_cursor(context.cursor).get("details", {}))
    retry_after = cursor.get("retry_after")
    if (
        cursor.get("day") == day
        and retry_after
        and now < datetime.fromisoformat(retry_after)
    ):
        return dg.SkipReason(f"{day} 仍在源端限流等待窗口。")
    try:
        status = probe(day, deadline=started + default_sensor_grpc_timeout())
    except DownloadError as error:
        return dg.SkipReason(f"{day} 源端探测失败：{error.code.name.lower()}。")
    state = {"day": day, "attempt": retry}
    if status.retry_after_seconds:
        state["retry_after"] = (
            now + timedelta(seconds=status.retry_after_seconds)
        ).isoformat()
    summary = f"{day} 涨跌停价格探测：{status.reason}。"
    payload = build_sensor_cursor(
        evaluated_at=now,
        decision=SensorCursorDecision.REQUEST_RUNS
        if status.ready
        else SensorCursorDecision.SKIP,
        target_date=day,
        selected_count=int(status.ready),
        blocked_count=int(not status.ready),
        details=build_cursor_details(
            sensor_name="raw_stk_limit_update_job_sensor",
            job_name=raw_stk_limit_update_job.name,
            asset_family="stk_limit",
            partition_set=cn_a_stock_current_trade_days.name,
            reason_code=status.reason,
            blocked_component="none" if status.ready else "source",
            summary=summary,
            next_action="核对价格交付。" if status.ready else "等待下一轮探测。",
            evidence={
                "rows": status.rows,
                "missed_morning_target": now.time() >= time(10),
            },
            runtime_state=state,
        ),
    )
    if not status.ready:
        return dg.SensorResult(skip_reason=summary, cursor=payload)
    if retry:
        request = build_run_request(
            run_key=build_repair_attempt_run_key(
                subject="raw_stk_limit", repair_scope_id=day, attempt=retry
            ),
            partition_key=day,
            run_config=build_stk_limit_run_config(retry=True, recheck=recheck),
        )
    else:
        request = build_run_request(
            run_key=build_asset_update_run_key(subject="raw_stk_limit", unit_id=day),
            partition_key=day,
        )
    return dg.SensorResult(run_requests=[request], cursor=payload)


@dg.sensor(
    job=raw_stk_limit_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=UPDATE_INTERVAL,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_stk_limit_update_job_sensor(context):
    return evaluate_stk_limit(context, datetime.now(BEIJING))
