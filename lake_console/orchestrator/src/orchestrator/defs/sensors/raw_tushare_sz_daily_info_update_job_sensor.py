"""Submit one ready market-statistics partition after bounded readiness checks."""

from datetime import datetime
from time import monotonic

import dagster as dg
from dagster._grpc.utils import default_sensor_grpc_timeout

from orchestrator.defs.io.sz_daily_info_delivery import (
    latest_sz_daily_info_run_status,
    sz_daily_info_delivery_states,
)
from orchestrator.defs.jobs.sz_daily_info_update import (
    raw_tushare_sz_daily_info_update_job,
)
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
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.defs.sensors.sz_daily_info_trade_day_sensor import (
    load_sz_daily_info_sensor_window,
)
from orchestrator.defs.source_readiness.sz_daily_info import (
    SzDailyInfoValidationError,
    download_sz_daily_info_day,
)
from orchestrator.defs.sz_daily_info_contract import (
    SZ_DAILY_INFO_ASSET,
    SZ_DAILY_INFO_INTERVAL_SECONDS,
    SZ_DAILY_INFO_JOB,
    SZ_DAILY_INFO_PARTITIONS,
)
from orchestrator.tushare_download.configuration import ConfigurationLoader
from orchestrator.tushare_download.download_errors import DownloadError
from orchestrator.tushare_download.download_models import DownloadControl


def evaluate_sz_daily_info_update(context, now):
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
                    sensor_name="raw_tushare_sz_daily_info_update_job_sensor",
                    job_name=SZ_DAILY_INFO_JOB,
                    asset_family="sz_daily_info",
                    partition_set=SZ_DAILY_INFO_PARTITIONS,
                    reason_code=reason,
                    blocked_component=SZ_DAILY_INFO_ASSET if blocked else None,
                    summary=summary,
                    next_action=action,
                    evidence=observation,
                ),
            ),
        )

    dates, reason, summary = load_sz_daily_info_sensor_window(context, now)
    if not dates:
        return result(reason, summary, "等待可用的日更范围。")

    instance = context.instance
    registered = set(instance.get_dynamic_partitions(SZ_DAILY_INFO_PARTITIONS))
    _, pending, conflicts = sz_daily_info_delivery_states(
        instance,
        context.resources.lake_root.root(),
        dates,
        registered,
    )
    remaining = sorted((*pending, *conflicts))
    if not remaining:
        return result(
            "ready",
            "窗口内深圳市场每日交易概况已齐备。",
            "等待下个交易日。",
            day=dates[-1],
        )
    day = remaining[0]
    if day not in registered:
        return result(
            "missing_partition", f"{day} 尚未登记。", "等待分区登记。", day=day
        )

    status = latest_sz_daily_info_run_status(instance, day)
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
        download_sz_daily_info_day(
            day,
            control=DownloadControl(is_cancelled=lambda: monotonic() >= deadline),
        )
    except (DownloadError, SzDailyInfoValidationError) as error:
        return result(
            "source_not_ready",
            f"{day} 的深圳市场概况未就绪。{error}",
            "下一轮重查。",
            day=day,
            observation=observation,
        )

    request = build_run_request(
        run_key=build_asset_update_run_key(subject=SZ_DAILY_INFO_ASSET, unit_id=day),
        partition_key=day,
    )
    return result(
        "request_run",
        f"{day} 深圳市场及适用统计分类已齐备。",
        "执行单日深圳市场每日交易概况。",
        day=day,
        request=request,
        observation=observation,
    )


@dg.sensor(
    job=raw_tushare_sz_daily_info_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=SZ_DAILY_INFO_INTERVAL_SECONDS,
    required_resource_keys={"lake_root", "duckdb"},
    description="开市日 19:00 起探测深圳市场概况，齐备后提交本数据集 Raw 作业。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_sz_daily_info_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_sz_daily_info_update(context, datetime.now(CN_A_SENSOR_TIMEZONE))
