"""Submit one ready market-statistics partition after bounded readiness checks."""

from datetime import datetime
from time import monotonic

import dagster as dg
from dagster._grpc.utils import default_sensor_grpc_timeout

from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_ASSET,
    DAILY_INFO_INTERVAL_SECONDS,
    DAILY_INFO_JOB,
    DAILY_INFO_PARTITIONS,
)
from orchestrator.defs.io.daily_info_delivery import (
    daily_info_delivery_states,
    latest_daily_info_run_status,
)
from orchestrator.defs.jobs.daily_info_update import raw_tushare_daily_info_update_job
from orchestrator.defs.run_contracts.cursor_payloads import build_cursor_details
from orchestrator.defs.run_contracts.cursors import build_sensor_cursor
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.daily_info_trade_day_sensor import (
    load_daily_info_sensor_window,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.defs.source_readiness.daily_info import (
    DailyInfoValidationError,
    probe_daily_info,
)
from orchestrator.tushare_download.configuration import ConfigurationLoader
from orchestrator.tushare_download.download_errors import DownloadError
from orchestrator.tushare_download.download_models import DownloadControl


def evaluate_daily_info_update(context, now):
    started = monotonic()

    def result(reason, summary, action, *, day=None, request=None, observation=None):
        blocked = day is not None and request is None and reason != "ready"
        return dg.SensorResult(
            run_requests=[request] if request else [],
            skip_reason=None if request else dg.SkipReason(summary),
            cursor=build_sensor_cursor(
                evaluated_at=now,
                decision="request_runs" if request else "skip",
                target_date=day,
                selected_count=int(request is not None),
                blocked_count=int(blocked),
                details=build_cursor_details(
                    sensor_name="raw_tushare_daily_info_update_job_sensor",
                    job_name=DAILY_INFO_JOB,
                    asset_family="daily_info",
                    partition_set=DAILY_INFO_PARTITIONS,
                    reason_code=reason,
                    blocked_component=DAILY_INFO_ASSET if blocked else None,
                    summary=summary,
                    next_action=action,
                    evidence=observation,
                ),
            ),
        )

    dates, reason, summary = load_daily_info_sensor_window(context, now)
    if not dates:
        return result(reason, summary, "等待可用的日更范围。")

    instance = context.instance
    registered = set(instance.get_dynamic_partitions(DAILY_INFO_PARTITIONS))
    _, pending, conflicts = daily_info_delivery_states(
        instance,
        context.resources.lake_root.root(),
        dates,
        registered,
    )
    remaining = sorted((*pending, *conflicts))
    if not remaining:
        return result(
            "ready",
            "窗口内沪深市场每日交易统计已齐备。",
            "等待下个交易日。",
            day=dates[-1],
        )
    day = remaining[0]
    if day not in registered:
        return result(
            "missing_partition", f"{day} 尚未登记。", "等待分区登记。", day=day
        )

    status = latest_daily_info_run_status(instance, day)
    if status is not None and status not in {
        dg.DagsterRunStatus.SUCCESS,
        dg.DagsterRunStatus.FAILURE,
        dg.DagsterRunStatus.CANCELED,
    }:
        return result(
            "run_in_progress", f"{day} 的作业正在运行。", "等待本次作业完成。", day=day
        )
    if status is not None or day in conflicts:
        return result(
            "delivery_requires_review",
            f"{day} 已有运行或需复核的正式交付。",
            "核对该日文件、物化和两项检查。",
            day=day,
        )

    observation = {"last_probed_at": now.isoformat()}
    try:
        timeout = ConfigurationLoader.load_configuration().request_timeout_seconds
        deadline = started + default_sensor_grpc_timeout() - timeout
        ready_codes, blocked_code = probe_daily_info(
            day,
            control=DownloadControl(is_cancelled=lambda: monotonic() >= deadline),
        )
    except (DownloadError, DailyInfoValidationError) as error:
        return result(
            "source_not_ready",
            f"{day} 的市场样本未就绪。{error}",
            "下一轮重查。",
            day=day,
            observation=observation,
        )
    observation["ready_codes"] = ready_codes
    if blocked_code is not None:
        observation["blocked_code"] = blocked_code
        return result(
            "source_not_ready",
            f"{day} 的 {blocked_code} 样本尚未发布。",
            "等待下轮源端检查。",
            day=day,
            observation=observation,
        )

    request = build_run_request(
        run_key=build_asset_update_run_key(subject=DAILY_INFO_ASSET, unit_id=day),
        partition_key=day,
    )
    return result(
        "request_run",
        f"{day} 沪深市场样本均已返回。",
        "执行单日沪深市场每日交易统计。",
        day=day,
        request=request,
        observation=observation,
    )


@dg.sensor(
    job=raw_tushare_daily_info_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=DAILY_INFO_INTERVAL_SECONDS,
    required_resource_keys={"lake_root", "duckdb"},
    description="开市日 08:30 起探测沪深市场样本，齐备后提交本数据集 Raw 作业。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_daily_info_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_daily_info_update(context, datetime.now(CN_A_SENSOR_TIMEZONE))
