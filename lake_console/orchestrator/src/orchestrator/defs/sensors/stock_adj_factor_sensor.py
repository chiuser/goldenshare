from __future__ import annotations

from datetime import datetime, time

import dagster as dg

from orchestrator.defs.asset_guards.adj_factor_lake_readiness import (
    SilverAdjFactorLifecycleRebuildAssessment,
    assess_silver_adj_factor_lifecycle_rebuildability,
    batch_raw_adj_factor_lake_readiness,
    batch_silver_adj_factor_lake_readiness,
)
from orchestrator.defs.asset_guards.bounded_continuity import (
    DEFAULT_CONTINUITY_WINDOW_LIMIT,
    ContinuityBatchReadiness,
    ContinuityDateReadiness,
    ContinuityExpectedDateWindow,
    ContinuityRegisteredGapStatus,
    ContinuitySelection,
    build_registered_gap_status,
    load_expected_trade_date_window,
    select_first_not_ready_trade_date,
)
from orchestrator.defs.io.adj_factor_completion import missing_factor_codes
from orchestrator.defs.io.adj_factor_silver_publication import _sha256
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.paths import (
    raw_adj_factor_path,
    silver_adj_factor_path,
    silver_stock_lifecycle_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts.adj_factor import (
    ADJ_FACTOR_RETIRED_RETENTION_START_DATE,
    build_adj_factor_completion_config,
    completion_for_run,
    latest_factor_run,
)
from orchestrator.defs.run_contracts.cursor_payloads import (
    build_cursor_details,
    compact_continuity_frontier,
    compact_gate_statuses,
)
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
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
from orchestrator.defs.sensors.readiness import (
    CN_A_SENSOR_TIMEZONE,
    AssetReadinessStatus,
    DatasetReadinessStatus,
    silver_stock_lifecycle_ready_for_trade_date,
    stock_basic_ready_without_freshness,
)

STOCK_ADJ_FACTOR_RUN_START = time(9, 30)


def _load_expected_current_trade_day_window(
    context: dg.SensorEvaluationContext,
    evaluated_at: datetime,
) -> ContinuityExpectedDateWindow:
    lake_root = context.resources.lake_root
    duckdb_resource = context.resources.duckdb
    lake_root.ensure_available_for_run()
    calendar_path = silver_trade_calendar_path(lake_root.root())
    if not calendar_path.exists():
        raise FileNotFoundError(f"silver_trade_calendar file is missing: {calendar_path}")

    with duckdb_resource.connect() as connection:
        return load_expected_trade_date_window(
            connection,
            calendar_path,
            evaluated_at=evaluated_at,
            same_day_register_start=STOCK_ADJ_FACTOR_RUN_START,
            window_limit=DEFAULT_CONTINUITY_WINDOW_LIMIT,
        )


def _target_date_from_selection(
    *,
    expected_window: ContinuityExpectedDateWindow,
    gap_status: ContinuityRegisteredGapStatus,
    selection: ContinuitySelection | None,
) -> str | None:
    if gap_status.first_missing_registered_date is not None:
        return gap_status.first_missing_registered_date
    if selection is not None:
        return (
            selection.first_not_ready_trade_date
            or selection.ready_through_trade_date
            or expected_window.max_trade_date
        )
    return expected_window.max_trade_date


def _continuity_details(
    *,
    expected_window: ContinuityExpectedDateWindow,
    gap_status: ContinuityRegisteredGapStatus,
    batch_readiness: ContinuityBatchReadiness | None,
    selection: ContinuitySelection | None,
) -> dict[str, object]:
    first_not_ready_reason = None
    if selection is not None and selection.first_not_ready_trade_date is not None:
        selected_status = selection.selected_status
        if selected_status is None and batch_readiness is not None:
            selected_status = batch_readiness.status_for_trade_date(
                selection.first_not_ready_trade_date
            )
        if selected_status is not None:
            first_not_ready_reason = selected_status.reason
    return {
        "expected_start_date": expected_window.min_trade_date,
        "expected_end_date": expected_window.max_trade_date,
        "expected_count": len(expected_window.expected_trade_dates),
        "registered_count": len(gap_status.registered_trade_dates),
        "missing_registered_count": len(gap_status.missing_registered_dates),
        "first_missing_registered_date": gap_status.first_missing_registered_date,
        "ready_through_trade_date": (
            selection.ready_through_trade_date if selection is not None else None
        ),
        "first_not_ready_trade_date": (
            selection.first_not_ready_trade_date if selection is not None else None
        ),
        "first_not_ready_reason": first_not_ready_reason,
        "selected_trade_date": (
            selection.selected_trade_date if selection is not None else None
        ),
        "blocked_reason": selection.blocked_reason if selection is not None else None,
        "batch_elapsed_ms": (
            batch_readiness.elapsed_ms if batch_readiness is not None else None
        ),
        "scanned_file_count": (
            batch_readiness.scanned_file_count if batch_readiness is not None else None
        ),
    }


def _raw_cursor_summary_and_next_action(
    *,
    reason_code: str,
    selected_trade_date: str | None,
    target_trade_date: str | None,
) -> tuple[str, str]:
    target = selected_trade_date or target_trade_date
    if selected_trade_date:
        return (
            f"已触发：提交 {selected_trade_date} 的复权因子 raw 更新。",
            "等待本次 raw run 完成；完成后看 raw adj_factor blocking checks 是否通过。",
        )
    if reason_code == "run_window_not_started":
        return (
            "未触发：复权因子 raw 日常更新窗口尚未到 09:30。",
            "等待 09:30 后下一次 sensor tick；不要手动绕过源站更新窗口。",
        )
    if reason_code == "missing_registered_partition":
        return (
            f"未触发：股票当前交易日分区存在缺口，首个缺失日期为 {target}。",
            "先补齐 cn_a_stock_current_trade_days dynamic partition，再等待下一次 tick。",
        )
    if reason_code == "materialized_check_failed":
        return (
            f"未触发：{target} 的复权因子 raw 已生成但 blocking checks 未全绿。",
            "先查看 raw_adj_factor checks metadata，修复文件或源数据后再人工处理。",
        )
    if reason_code == "all_ready":
        return (
            "未触发：最近窗口内复权因子 raw 分区都已 ready。",
            "无需处理；等待新增股票当前交易日分区或下一次日常更新。",
        )
    return (
        f"未触发：{target} 的复权因子 raw 还没有 ready。",
        "按 blocked_component 和 frontier 修复 raw 文件或 blocking checks 后等待下一次 tick。",
    )


def _raw_sensor_cursor(
    *,
    evaluated_at: datetime,
    registered_trade_day_count: int,
    target_trade_date: str | None,
    selected_trade_date: str | None,
    reason: str,
    source_window_started: bool,
    continuity_details: dict[str, object] | None,
    reason_code: str | None = None,
    blocked_component: str | None = None,
) -> str:
    if selected_trade_date and not reason_code:
        reason_code = "request_run"
        blocked_component = "none"
    if reason_code is None and continuity_details is not None:
        blocked_reason = continuity_details.get("blocked_reason")
        first_not_ready_reason = continuity_details.get("first_not_ready_reason")
        first_missing_registered_date = continuity_details.get(
            "first_missing_registered_date"
        )
        if first_missing_registered_date is not None:
            reason_code = "missing_registered_partition"
            blocked_component = "cn_a_stock_current_trade_days"
        elif first_not_ready_reason:
            reason_code = str(first_not_ready_reason)
            blocked_component = "raw_adj_factor"
        elif blocked_reason:
            reason_code = str(blocked_reason)
            blocked_component = "raw_adj_factor"
    if reason_code is None:
        reason_code = (
            "run_window_not_started" if not source_window_started else "all_ready"
        )
    if blocked_component is None:
        blocked_component = (
            "run_window" if reason_code == "run_window_not_started" else "none"
        )
    summary, next_action = _raw_cursor_summary_and_next_action(
        reason_code=reason_code,
        selected_trade_date=selected_trade_date,
        target_trade_date=target_trade_date,
    )
    if reason_code in {"request_completion", "completion_wait"}:
        summary = reason
        next_action = "等待原始文件补齐并通过检查。失败或取消时核对原运行及发布回执。"
    return build_sensor_cursor(
        evaluated_at=evaluated_at,
        decision=(
            SensorCursorDecision.REQUEST_RUNS
            if selected_trade_date
            else SensorCursorDecision.SKIP
        ),
        target_date=target_trade_date,
        selected_count=1 if selected_trade_date else 0,
        blocked_count=0 if selected_trade_date or reason_code == "all_ready" else 1,
        sample_keys=(selected_trade_date or target_trade_date,)
        if selected_trade_date or target_trade_date
        else (),
        details=build_cursor_details(
            sensor_name="raw_adj_factor_update_job_sensor",
            job_name="raw_adj_factor_update_job",
            asset_family="adj_factor",
            partition_set=cn_a_stock_current_trade_days.name,
            reason_code=reason_code,
            blocked_component=blocked_component,
            summary=summary,
            next_action=next_action,
            frontier=compact_continuity_frontier(
                continuity_details,
                selected_trade_date=selected_trade_date,
            ),
            evidence={
                "registered_trade_day_count": registered_trade_day_count,
                "source_window_started": source_window_started,
            },
        ),
    )


def _silver_cursor_summary_and_next_action(
    *,
    reason_code: str,
    blocked_component: str,
    selected_trade_date: str | None,
    target_trade_date: str | None,
) -> tuple[str, str]:
    target = selected_trade_date or target_trade_date
    if reason_code == "request_lifecycle_rebuild":
        return (
            f"已触发：按当前生命周期事实重建 {target} 的复权因子 silver 分区。",
            "等待本次 lifecycle rebuild 完成；完成后确认 silver adj_factor blocking checks 全绿。",
        )
    if selected_trade_date:
        return (
            f"已触发：提交 {selected_trade_date} 的复权因子 silver 更新。",
            "等待本次 silver run 完成；完成后看 silver adj_factor blocking checks 是否通过。",
        )
    if reason_code == "run_window_not_started":
        return (
            "未触发：复权因子 silver 日常更新窗口尚未到 09:30。",
            "等待 09:30 后下一次 sensor tick；silver 不会提前越过 raw 日更窗口。",
        )
    if reason_code == "missing_registered_partition":
        return (
            f"未触发：股票当前交易日分区存在缺口，首个缺失日期为 {target}。",
            "先补齐 cn_a_stock_current_trade_days dynamic partition，再等待下一次 tick。",
        )
    if blocked_component == "raw_adj_factor":
        return (
            f"未触发：{target} 的复权因子 raw 还没有 ready，silver 不能继续。",
            "先修复 raw_adj_factor 的文件或 blocking checks，再等待下一次 sensor tick。",
        )
    if blocked_component == "stock_basic":
        return (
            "未触发：股票基础信息还没有 ready，复权因子 silver 暂不能生产。",
            "先修复 stock_basic 的 materialization 或 blocking checks，再等待下一次 tick。",
        )
    if blocked_component == "stock_lifecycle":
        if reason_code == "stock_lifecycle_not_fresh":
            return (
                f"未触发：{target} 的股票生命周期事实尚未按当日刷新。",
                "等待 silver_stock_lifecycle 完成当日 materialization 和 blocking checks 后再触发。",
            )
        return (
            "未触发：股票生命周期事实还没有 ready，复权因子 silver 暂不能生产。",
            "先修复 silver_stock_lifecycle 的 materialization 或 blocking checks，再等待下一次 tick。",
        )
    if reason_code == "raw_missing_lifecycle_coverage":
        return (
            f"未触发：{target} 的 raw 因子未覆盖当前生命周期应有股票，不能安全重建。",
            "先修复 raw_adj_factor 的当日代码覆盖，再等待下一次 sensor tick。",
        )
    if reason_code == "silver_materialized_check_failed":
        return (
            f"未触发：{target} 的复权因子 silver 已生成但 blocking checks 未全绿。",
            "先查看 silver_adj_factor checks metadata，修复文件后再人工处理。",
        )
    if reason_code == "all_ready":
        return (
            "未触发：最近窗口内复权因子 silver 分区都已 ready。",
            "无需处理；下游 qfq 分钟线可继续按 readiness 消费复权因子。",
        )
    return (
        f"未触发：{target} 的复权因子 silver 还没有 ready。",
        "按 blocked_component 和 gate_statuses 修复上游或 silver checks 后等待下一次 tick。",
    )


def _silver_sensor_cursor(
    *,
    evaluated_at: datetime,
    registered_trade_day_count: int,
    target_trade_date: str | None,
    selected_trade_date: str | None,
    reason: str,
    source_window_started: bool,
    raw_status: ContinuityDateReadiness | None = None,
    silver_status: ContinuityDateReadiness | None = None,
    stock_basic_status: DatasetReadinessStatus | None = None,
    stock_lifecycle_status: AssetReadinessStatus | None = None,
    continuity_details: dict[str, object] | None = None,
    raw_continuity_details: dict[str, object] | None = None,
    lifecycle_rebuild_assessment: SilverAdjFactorLifecycleRebuildAssessment | None = None,
    reason_code: str | None = None,
    blocked_component: str | None = None,
) -> str:
    if selected_trade_date and reason_code is None:
        reason_code = "request_run"
        blocked_component = "none"
    if reason_code is None and continuity_details is not None:
        blocked_reason = continuity_details.get("blocked_reason")
        first_not_ready_reason = continuity_details.get("first_not_ready_reason")
        first_missing_registered_date = continuity_details.get(
            "first_missing_registered_date"
        )
        if first_missing_registered_date is not None:
            reason_code = "missing_registered_partition"
            blocked_component = "cn_a_stock_current_trade_days"
        elif first_not_ready_reason:
            reason_code = str(first_not_ready_reason)
            blocked_component = "silver_adj_factor"
        elif blocked_reason:
            reason_code = str(blocked_reason)
            blocked_component = "silver_adj_factor"
    if reason_code is None and raw_continuity_details is not None:
        blocked_reason = raw_continuity_details.get("blocked_reason")
        first_not_ready_reason = raw_continuity_details.get("first_not_ready_reason")
        if first_not_ready_reason:
            reason_code = str(first_not_ready_reason)
            blocked_component = "raw_adj_factor"
        elif blocked_reason:
            reason_code = f"raw_{blocked_reason}"
            blocked_component = "raw_adj_factor"
    if reason_code is None:
        reason_code = (
            "run_window_not_started" if not source_window_started else "all_ready"
        )
    if blocked_component is None:
        blocked_component = (
            "run_window" if reason_code == "run_window_not_started" else "none"
        )
    summary, next_action = _silver_cursor_summary_and_next_action(
        reason_code=reason_code,
        blocked_component=blocked_component,
        selected_trade_date=selected_trade_date,
        target_trade_date=target_trade_date,
    )
    if reason_code == "completion_wait":
        summary = reason
        next_action = "等待原始文件补齐，检查失败时核对补数运行。"
    return build_sensor_cursor(
        evaluated_at=evaluated_at,
        decision=(
            SensorCursorDecision.REQUEST_RUNS
            if selected_trade_date
            else SensorCursorDecision.SKIP
        ),
        target_date=target_trade_date,
        selected_count=1 if selected_trade_date else 0,
        blocked_count=0 if selected_trade_date or reason_code == "all_ready" else 1,
        sample_keys=(selected_trade_date or target_trade_date,)
        if selected_trade_date or target_trade_date
        else (),
        details=build_cursor_details(
            sensor_name="silver_adj_factor_update_job_sensor",
            job_name="silver_adj_factor_update_job",
            asset_family="adj_factor",
            partition_set=cn_a_stock_current_trade_days.name,
            reason_code=reason_code,
            blocked_component=blocked_component,
            summary=summary,
            next_action=next_action,
            frontier={
                "silver": compact_continuity_frontier(
                    continuity_details,
                    selected_trade_date=selected_trade_date,
                ),
                "raw": compact_continuity_frontier(
                    raw_continuity_details,
                    selected_trade_date=selected_trade_date,
                ),
            },
            gate_statuses=compact_gate_statuses(
                {
                    "raw_tushare_adj_factor": raw_status,
                    "silver_adj_factor": silver_status,
                    "stock_basic": stock_basic_status,
                    "stock_lifecycle": stock_lifecycle_status,
                }
            ),
            evidence={
                "registered_trade_day_count": registered_trade_day_count,
                "source_window_started": source_window_started,
                "stock_basic_freshness_required": False,
                **(
                    {
                        "lifecycle_rebuild": {
                            "reason_code": lifecycle_rebuild_assessment.reason_code,
                            "lifecycle_materialization_storage_id": (
                                stock_lifecycle_status.materialization_storage_id
                                if stock_lifecycle_status is not None
                                else None
                            ),
                            "failed_check_names": list(
                                lifecycle_rebuild_assessment.failed_check_names
                            ),
                            "expected_code_count": (
                                lifecycle_rebuild_assessment.expected_code_count
                            ),
                            "raw_missing_code_count": (
                                lifecycle_rebuild_assessment.raw_missing_code_count
                            ),
                            "raw_missing_code_samples": list(
                                lifecycle_rebuild_assessment.raw_missing_code_samples
                            ),
                        }
                    }
                    if lifecycle_rebuild_assessment is not None
                    else {}
                ),
            },
        ),
    )


def _raw_run_request_for_trade_date(trade_date: str):
    return build_run_request(
        run_key=build_asset_update_run_key(
            subject="raw_adj_factor_update",
            unit_id=trade_date,
        ),
        partition_key=trade_date,
    )


def _silver_run_request_for_trade_date(trade_date: str, *, raw_digest: str | None = None):
    return build_run_request(
        run_key=build_asset_update_run_key(
            subject="silver_adj_factor_update",
            unit_id=f"{trade_date}:{raw_digest}" if raw_digest else trade_date,
        ),
        partition_key=trade_date,
    )


def _silver_lifecycle_rebuild_run_request_for_trade_date(
    *,
    trade_date: str,
    lifecycle_materialization_storage_id: int,
):
    return build_run_request(
        run_key=build_asset_update_run_key(
            subject="silver_adj_factor_lifecycle_rebuild",
            unit_id=f"{trade_date}:lifecycle:{lifecycle_materialization_storage_id}",
        ),
        partition_key=trade_date,
    )


def _missing_factors(context, day: str) -> tuple[str, ...]:
    root = context.resources.lake_root.root()
    with context.resources.duckdb.connect() as connection:
        return missing_factor_codes(
            connection, raw_adj_factor_path(root, day), silver_stock_lifecycle_path(root), day,
        )


def _completion_status(context, day: str):
    raw = latest_factor_run(context.instance, day, layer="raw")
    completion = completion_for_run(raw)
    if raw and not raw.is_finished:
        return completion, f"{day} 原始股票复权因子作业尚在排队或执行。"
    if completion and raw.status != dg.DagsterRunStatus.SUCCESS:
        return completion, f"{day} 股票复权因子补数未成功，请核对运行 {raw.run_id}。"
    silver = latest_factor_run(context.instance, day, layer="silver")
    if silver and not silver.is_finished:
        return completion, f"{day} 标准股票复权因子作业尚在排队或执行。"
    return completion, None


def _request_missing_factors(context, dates, evaluated_at, registered_count, details):
    root = context.resources.lake_root.root()
    day = next((d for d in dates if not silver_adj_factor_path(root, d).exists()), None)
    if not day or day < ADJ_FACTOR_RETIRED_RETENTION_START_DATE:
        return None
    if not silver_stock_lifecycle_path(root).is_file():
        return None
    codes = _missing_factors(context, day)
    if not codes:
        return None
    if not stock_basic_ready_without_freshness(context.instance).ready:
        return None
    if not silver_stock_lifecycle_ready_for_trade_date(context.instance, day).ready:
        return None
    previous, blocked = _completion_status(context, day)
    attempt = previous.attempt + 1 if previous else 1
    reason = blocked or f"{day} 股票复权因子缺 {len(codes)} 只，提交第 {attempt} 次补数，样本 {', '.join(codes[:5])}。"
    cursor = _raw_sensor_cursor(
        evaluated_at=evaluated_at, registered_trade_day_count=registered_count,
        target_trade_date=day, selected_trade_date=None if blocked else day,
        reason=reason, source_window_started=True, continuity_details=details,
        reason_code="completion_wait" if blocked else "request_completion",
        blocked_component="raw_adj_factor" if blocked else "none",
    )
    if blocked:
        return dg.SensorResult(skip_reason=reason, cursor=cursor)
    request = build_run_request(
        run_key=build_repair_attempt_run_key(
            subject="raw_adj_factor_completion", repair_scope_id=day, attempt=attempt,
        ),
        partition_key=day, run_config=build_adj_factor_completion_config(attempt, codes),
    )
    return dg.SensorResult(run_requests=[request], cursor=cursor)


def _registered_gap_skip_reason(
    *,
    layer_label: str,
    gap_status: ContinuityRegisteredGapStatus,
) -> str:
    return (
        f"股票当前交易日分区存在缺口，最早缺失日期为 "
        f"{gap_status.first_missing_registered_date}，暂不触发复权因子 "
        f"{layer_label} 更新。"
    )


@dg.sensor(
    job_name="raw_adj_factor_update_job",
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=600,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
    required_resource_keys={"lake_root", "duckdb"},
    description="下载缺失交易日的股票复权因子，在标准文件生成前单独补齐缺失股票。",
)
def raw_adj_factor_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    evaluated_at = datetime.now(CN_A_SENSOR_TIMEZONE)
    source_window_started = evaluated_at.time() >= STOCK_ADJ_FACTOR_RUN_START
    expected_window = _load_expected_current_trade_day_window(context, evaluated_at)
    registered_trade_days = tuple(
        sorted(
            context.instance.get_dynamic_partitions(
                cn_a_stock_current_trade_days.name
            )
        )
    )
    gap_status = build_registered_gap_status(
        expected_trade_dates=expected_window.expected_trade_dates,
        registered_trade_dates=registered_trade_days,
    )

    if gap_status.first_missing_registered_date is not None:
        reason = _registered_gap_skip_reason(layer_label="raw", gap_status=gap_status)
        cursor = _raw_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=gap_status.first_missing_registered_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=source_window_started,
            continuity_details=_continuity_details(
                expected_window=expected_window,
                gap_status=gap_status,
                batch_readiness=None,
                selection=None,
            ),
            reason_code="missing_registered_partition",
            blocked_component="cn_a_stock_current_trade_days",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    if not source_window_started:
        reason = "复权因子日常更新窗口尚未到 09:30，暂不触发 raw 更新。"
        cursor = _raw_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=expected_window.max_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=False,
            continuity_details=_continuity_details(
                expected_window=expected_window,
                gap_status=gap_status,
                batch_readiness=None,
                selection=None,
            ),
            reason_code="run_window_not_started",
            blocked_component="run_window",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    lake_root = context.resources.lake_root
    duckdb_resource = context.resources.duckdb
    with duckdb_resource.connect() as connection:
        raw_batch_status = batch_raw_adj_factor_lake_readiness(
            connection=connection,
            lake_root=lake_root.root(),
            expected_trade_dates=expected_window.expected_trade_dates,
            registered_trade_days=registered_trade_days,
            full_semantics=True,
        )
    selection = select_first_not_ready_trade_date(
        expected_trade_dates=expected_window.expected_trade_dates,
        readiness=raw_batch_status,
    )
    target_trade_date = _target_date_from_selection(
        expected_window=expected_window,
        gap_status=gap_status,
        selection=selection,
    )
    continuity_details = _continuity_details(
        expected_window=expected_window,
        gap_status=gap_status,
        batch_readiness=raw_batch_status,
        selection=selection,
    )

    if selection.selected_trade_date is None:
        if selection.blocked_reason == "materialized_check_failed":
            reason = (
                "最早未就绪复权因子 raw 分区已生成过，但 blocking checks 未全绿，"
                "暂不自动重跑，请人工检查后修复。"
            )
        else:
            completion = _request_missing_factors(
                context, expected_window.expected_trade_dates, evaluated_at,
                len(registered_trade_days), continuity_details,
            )
            if completion is not None:
                return completion
            reason = "最近 10 个股票当前交易日的复权因子 raw 分区已经 ready。"
        cursor = _raw_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=target_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=True,
            continuity_details=continuity_details,
            reason_code=(
                "materialized_check_failed"
                if selection.blocked_reason == "materialized_check_failed"
                else "all_ready"
            ),
            blocked_component=(
                "raw_adj_factor"
                if selection.blocked_reason == "materialized_check_failed"
                else "none"
            ),
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    reason = "复权因子 raw 分区缺失，提交最早未就绪股票当前交易日 raw 更新。"
    cursor = _raw_sensor_cursor(
        evaluated_at=evaluated_at,
        registered_trade_day_count=len(registered_trade_days),
        target_trade_date=selection.selected_trade_date,
        selected_trade_date=selection.selected_trade_date,
        reason=reason,
        source_window_started=True,
        continuity_details=continuity_details,
    )
    return dg.SensorResult(
        run_requests=[_raw_run_request_for_trade_date(selection.selected_trade_date)],
        cursor=cursor,
    )


@dg.sensor(
    job_name="silver_adj_factor_update_job",
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=600,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    required_resource_keys={"lake_root", "duckdb"},
    description="复权因子 raw、股票基础信息和当日生命周期事实 ready 后，触发复权因子 silver-only 更新。",
)
def silver_adj_factor_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    evaluated_at = datetime.now(CN_A_SENSOR_TIMEZONE)
    source_window_started = evaluated_at.time() >= STOCK_ADJ_FACTOR_RUN_START
    expected_window = _load_expected_current_trade_day_window(context, evaluated_at)
    registered_trade_days = tuple(
        sorted(
            context.instance.get_dynamic_partitions(
                cn_a_stock_current_trade_days.name
            )
        )
    )
    gap_status = build_registered_gap_status(
        expected_trade_dates=expected_window.expected_trade_dates,
        registered_trade_dates=registered_trade_days,
    )

    if gap_status.first_missing_registered_date is not None:
        reason = _registered_gap_skip_reason(layer_label="silver", gap_status=gap_status)
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=gap_status.first_missing_registered_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=source_window_started,
            continuity_details=_continuity_details(
                expected_window=expected_window,
                gap_status=gap_status,
                batch_readiness=None,
                selection=None,
            ),
            reason_code="missing_registered_partition",
            blocked_component="cn_a_stock_current_trade_days",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    if not source_window_started:
        reason = "复权因子日常更新窗口尚未到 09:30，暂不触发 silver 更新。"
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=expected_window.max_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=False,
            continuity_details=_continuity_details(
                expected_window=expected_window,
                gap_status=gap_status,
                batch_readiness=None,
                selection=None,
            ),
            reason_code="run_window_not_started",
            blocked_component="run_window",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    lake_root = context.resources.lake_root
    duckdb_resource = context.resources.duckdb
    with duckdb_resource.connect() as connection:
        raw_batch_status = batch_raw_adj_factor_lake_readiness(
            connection=connection,
            lake_root=lake_root.root(),
            expected_trade_dates=expected_window.expected_trade_dates,
            registered_trade_days=registered_trade_days,
            full_semantics=True,
        )
        silver_batch_status = batch_silver_adj_factor_lake_readiness(
            connection=connection,
            lake_root=lake_root.root(),
            expected_trade_dates=expected_window.expected_trade_dates,
            registered_trade_days=registered_trade_days,
            full_semantics=True,
        )

    raw_selection = select_first_not_ready_trade_date(
        expected_trade_dates=expected_window.expected_trade_dates,
        readiness=raw_batch_status,
    )
    silver_selection = select_first_not_ready_trade_date(
        expected_trade_dates=expected_window.expected_trade_dates,
        readiness=silver_batch_status,
    )
    raw_target_date = _target_date_from_selection(
        expected_window=expected_window,
        gap_status=gap_status,
        selection=raw_selection,
    )
    target_trade_date = _target_date_from_selection(
        expected_window=expected_window,
        gap_status=gap_status,
        selection=silver_selection,
    )
    raw_continuity_details = _continuity_details(
        expected_window=expected_window,
        gap_status=gap_status,
        batch_readiness=raw_batch_status,
        selection=raw_selection,
    )
    continuity_details = _continuity_details(
        expected_window=expected_window,
        gap_status=gap_status,
        batch_readiness=silver_batch_status,
        selection=silver_selection,
    )

    raw_first_not_ready = raw_selection.first_not_ready_trade_date
    silver_first_not_ready = silver_selection.first_not_ready_trade_date
    if raw_first_not_ready is not None and (
        silver_first_not_ready is None or raw_first_not_ready <= silver_first_not_ready
    ):
        raw_status = raw_selection.selected_status or raw_batch_status.status_for_trade_date(
            raw_first_not_ready
        )
        if raw_selection.blocked_reason == "materialized_check_failed":
            reason = (
                "最早未就绪复权因子 raw 分区已生成过，但 blocking checks 未全绿，"
                "暂不自动推进 silver，请人工检查后修复。"
            )
        else:
            reason = "复权因子 silver 前置 raw readiness 门禁未满足。"
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=raw_target_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=True,
            raw_status=raw_status,
            continuity_details=continuity_details,
            raw_continuity_details=raw_continuity_details,
            reason_code=(
                "raw_materialized_check_failed"
                if raw_selection.blocked_reason == "materialized_check_failed"
                else raw_status.reason
            ),
            blocked_component="raw_adj_factor",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    if (
        silver_selection.selected_trade_date is None
        and silver_selection.blocked_reason != "materialized_check_failed"
    ):
        reason = "最近 10 个股票当前交易日的复权因子 silver 分区已经 ready。"
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=target_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=True,
            silver_status=silver_selection.selected_status,
            continuity_details=continuity_details,
            raw_continuity_details=raw_continuity_details,
            reason_code="all_ready",
            blocked_component="none",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    selected_trade_date = (
        silver_selection.selected_trade_date
        or silver_selection.first_not_ready_trade_date
    )
    if selected_trade_date is None:
        raise RuntimeError("silver adj factor selection has no target trade date")
    raw_status = raw_batch_status.status_for_trade_date(selected_trade_date)
    silver_status = silver_batch_status.status_for_trade_date(selected_trade_date)

    if selected_trade_date < ADJ_FACTOR_RETIRED_RETENTION_START_DATE:
        reason = "旧日期因子仅允许明确键补缺，自动任务不重建旧分区。"
        return dg.SensorResult(
            skip_reason=reason,
            cursor=_silver_sensor_cursor(
                evaluated_at=evaluated_at,
                registered_trade_day_count=len(registered_trade_days),
                target_trade_date=selected_trade_date,
                selected_trade_date=None,
                reason=reason,
                source_window_started=True,
                raw_status=raw_status,
                silver_status=silver_status,
                continuity_details=continuity_details,
                raw_continuity_details=raw_continuity_details,
                reason_code="historical_partition_requires_explicit_restore",
                blocked_component="silver_adj_factor",
            ),
        )

    stock_basic_status = stock_basic_ready_without_freshness(context.instance)
    if not stock_basic_status.ready:
        reason = "股票基础信息尚未通过 materialization 和 blocking checks 门禁。"
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=selected_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=True,
            raw_status=raw_status,
            silver_status=silver_status,
            stock_basic_status=stock_basic_status,
            continuity_details=continuity_details,
            raw_continuity_details=raw_continuity_details,
            reason_code="stock_basic_not_ready",
            blocked_component="stock_basic",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    stock_lifecycle_status = silver_stock_lifecycle_ready_for_trade_date(
        context.instance,
        selected_trade_date,
    )
    if not stock_lifecycle_status.ready:
        reason = (
            "股票生命周期事实尚未按目标交易日通过 materialization 和 blocking checks 门禁。"
        )
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=selected_trade_date,
            selected_trade_date=None,
            reason=reason,
            source_window_started=True,
            raw_status=raw_status,
            silver_status=silver_status,
            stock_basic_status=stock_basic_status,
            stock_lifecycle_status=stock_lifecycle_status,
            continuity_details=continuity_details,
            raw_continuity_details=raw_continuity_details,
            reason_code=(
                "stock_lifecycle_not_fresh"
                if (
                    stock_lifecycle_status.materialized
                    and stock_lifecycle_status.checks_passed
                    and not stock_lifecycle_status.freshness_passed
                )
                else "stock_lifecycle_not_ready"
            ),
            blocked_component="stock_lifecycle",
        )
        return dg.SensorResult(skip_reason=reason, cursor=cursor)

    if silver_selection.selected_trade_date is None:
        with duckdb_resource.connect() as connection:
            lifecycle_rebuild_assessment = (
                assess_silver_adj_factor_lifecycle_rebuildability(
                    connection=connection,
                    lake_root=lake_root.root(),
                    trade_date=selected_trade_date,
                    raw_status=raw_status,
                    silver_status=silver_status,
                )
            )
        if not lifecycle_rebuild_assessment.eligible:
            reason = (
                "最早未就绪复权因子 silver 分区已生成，但不满足生命周期安全重建条件，"
                "暂不自动重跑。"
            )
            blocked_component = (
                "raw_adj_factor"
                if lifecycle_rebuild_assessment.reason_code
                == "raw_missing_lifecycle_coverage"
                else "silver_adj_factor"
            )
            cursor = _silver_sensor_cursor(
                evaluated_at=evaluated_at,
                registered_trade_day_count=len(registered_trade_days),
                target_trade_date=selected_trade_date,
                selected_trade_date=None,
                reason=reason,
                source_window_started=True,
                raw_status=raw_status,
                silver_status=silver_status,
                stock_basic_status=stock_basic_status,
                stock_lifecycle_status=stock_lifecycle_status,
                continuity_details=continuity_details,
                raw_continuity_details=raw_continuity_details,
                lifecycle_rebuild_assessment=lifecycle_rebuild_assessment,
                reason_code=(
                    lifecycle_rebuild_assessment.reason_code
                    if lifecycle_rebuild_assessment.reason_code
                    == "raw_missing_lifecycle_coverage"
                    else "silver_materialized_check_failed"
                ),
                blocked_component=blocked_component,
            )
            return dg.SensorResult(skip_reason=reason, cursor=cursor)

        lifecycle_materialization_storage_id = (
            stock_lifecycle_status.materialization_storage_id
        )
        if lifecycle_materialization_storage_id is None:
            raise RuntimeError(
                "ready silver stock lifecycle has no materialization storage id"
            )
        reason = "当前生命周期已刷新，安全重建最早未就绪复权因子 silver 分区。"
        cursor = _silver_sensor_cursor(
            evaluated_at=evaluated_at,
            registered_trade_day_count=len(registered_trade_days),
            target_trade_date=selected_trade_date,
            selected_trade_date=selected_trade_date,
            reason=reason,
            source_window_started=True,
            raw_status=raw_status,
            silver_status=silver_status,
            stock_basic_status=stock_basic_status,
            stock_lifecycle_status=stock_lifecycle_status,
            continuity_details=continuity_details,
            raw_continuity_details=raw_continuity_details,
            lifecycle_rebuild_assessment=lifecycle_rebuild_assessment,
            reason_code="request_lifecycle_rebuild",
            blocked_component="none",
        )
        return dg.SensorResult(
            run_requests=[
                _silver_lifecycle_rebuild_run_request_for_trade_date(
                    trade_date=selected_trade_date,
                    lifecycle_materialization_storage_id=(
                        lifecycle_materialization_storage_id
                    ),
                )
            ],
            cursor=cursor,
        )

    codes = _missing_factors(context, selected_trade_date)
    completion, blocked = _completion_status(context, selected_trade_date)
    if blocked or codes:
        reason = blocked or (
            f"{selected_trade_date} 原始股票复权因子缺 {len(codes)} 只，等待补齐，样本 {', '.join(codes[:5])}。"
        )
        return dg.SensorResult(
            skip_reason=reason,
            cursor=_silver_sensor_cursor(
                evaluated_at=evaluated_at, registered_trade_day_count=len(registered_trade_days),
                target_trade_date=selected_trade_date, selected_trade_date=None, reason=reason,
                source_window_started=True, raw_status=raw_status, silver_status=silver_status,
                stock_basic_status=stock_basic_status, stock_lifecycle_status=stock_lifecycle_status,
                continuity_details=continuity_details, raw_continuity_details=raw_continuity_details,
                reason_code="completion_wait", blocked_component="raw_adj_factor",
            ),
        )
    digest = _sha256(raw_adj_factor_path(lake_root.root(), selected_trade_date)) if completion else None
    reason = "复权因子 silver 门禁已满足，提交最早未就绪股票当前交易日 silver 更新。"
    cursor = _silver_sensor_cursor(
        evaluated_at=evaluated_at,
        registered_trade_day_count=len(registered_trade_days),
        target_trade_date=selected_trade_date,
        selected_trade_date=selected_trade_date,
        reason=reason,
        source_window_started=True,
        raw_status=raw_status,
        silver_status=silver_status,
        stock_basic_status=stock_basic_status,
        stock_lifecycle_status=stock_lifecycle_status,
        continuity_details=continuity_details,
        raw_continuity_details=raw_continuity_details,
    )
    return dg.SensorResult(
        run_requests=[_silver_run_request_for_trade_date(selected_trade_date, raw_digest=digest)],
        cursor=cursor,
    )
