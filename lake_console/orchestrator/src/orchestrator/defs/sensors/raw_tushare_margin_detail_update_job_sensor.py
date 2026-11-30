"""Probe one margin_detail date and submit only its own Raw job."""

from datetime import datetime
from time import monotonic

import dagster as dg
from dagster._core.event_api import PartitionKeyFilter
from dagster._core.storage.tags import PARTITION_NAME_TAG
from dagster._grpc.utils import default_sensor_grpc_timeout

from orchestrator.defs.io.margin_detail_raw import (
    margin_detail_materialization,
    margin_detail_sha256,
)
from orchestrator.defs.jobs.margin_detail_update import (
    raw_tushare_margin_detail_update_job,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_ASSET,
    MARGIN_DETAIL_CHECKS,
    MARGIN_DETAIL_INTERVAL_SECONDS,
    MARGIN_DETAIL_JOB,
    MARGIN_DETAIL_PARTITIONS,
    MARGIN_DETAIL_PROBE_END,
    MARGIN_DETAIL_PROBE_START,
)
from orchestrator.defs.paths import raw_margin_detail_path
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
from orchestrator.defs.sensors.margin_detail_trade_day_sensor import (
    load_margin_detail_window,
)
from orchestrator.defs.sensors.readiness import CN_A_SENSOR_TIMEZONE
from orchestrator.defs.source_readiness.margin_detail import probe_margin_detail
from orchestrator.tushare_download.configuration import ConfigurationLoader
from orchestrator.tushare_download.download_errors import DownloadError
from orchestrator.tushare_download.download_models import DownloadControl


def _delivery_is_ready(instance, day, materialization, path):
    check_keys = [
        dg.AssetCheckKey(dg.AssetKey(MARGIN_DETAIL_ASSET), name)
        for name in MARGIN_DETAIL_CHECKS
    ]
    checks = instance.event_log_storage.get_latest_asset_check_execution_by_key(
        check_keys,
        partition_filter=PartitionKeyFilter(key=day),
    )
    for key in check_keys:
        record = checks.get(key)
        event = record.event.dagster_event if record and record.event else None
        evaluation = (
            event.asset_check_evaluation_data
            if event and event.event_type == dg.DagsterEventType.ASSET_CHECK_EVALUATION
            else None
        )
        target = evaluation.target_materialization_data if evaluation else None
        if not (
            evaluation
            and evaluation.passed
            and target
            and target.storage_id == materialization.storage_id
        ):
            return False
    fingerprint = materialization.asset_materialization.metadata.get(
        "goldenshare/file_sha256"
    )
    return bool(
        fingerprint
        and path.is_file()
        and fingerprint.value == margin_detail_sha256(path)
    )


def evaluate_margin_detail_update(context, now):
    started = monotonic()

    def result(reason, summary, action, *, day=None, request=None, evidence=None):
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
                    sensor_name="raw_tushare_margin_detail_update_job_sensor",
                    job_name=MARGIN_DETAIL_JOB,
                    asset_family="margin_detail",
                    partition_set=MARGIN_DETAIL_PARTITIONS,
                    reason_code=reason,
                    blocked_component=MARGIN_DETAIL_ASSET if blocked else None,
                    summary=summary,
                    next_action=action,
                    evidence=evidence,
                ),
            ),
        )

    if not MARGIN_DETAIL_PROBE_START <= now.time() <= MARGIN_DETAIL_PROBE_END:
        return result(
            "outside_window", "当前不在明细探测时段。", "等待下一轮开市日探测。"
        )
    dates, registered = load_margin_detail_window(context, now)
    if not dates:
        return result("no_open_day", "今天没有可用的开市日历记录。", "等待开市日历。")

    instance = context.instance
    root = context.resources.lake_root.root()
    for day in dates:
        if day not in registered:
            return result(
                "missing_partition", f"{day} 尚未登记。", "等待分区登记。", day=day
            )
        path = raw_margin_detail_path(root, day)
        materialization = margin_detail_materialization(instance, day)
        if materialization and _delivery_is_ready(instance, day, materialization, path):
            continue

        latest = instance.get_runs(
            filters=dg.RunsFilter(
                job_name=MARGIN_DETAIL_JOB, tags={PARTITION_NAME_TAG: day}
            ),
            limit=1,
        )
        if latest or materialization or path.exists():
            status = latest[0].status if latest else None
            in_progress = status is not None and status not in {
                dg.DagsterRunStatus.SUCCESS,
                dg.DagsterRunStatus.FAILURE,
                dg.DagsterRunStatus.CANCELED,
            }
            return result(
                "run_in_progress" if in_progress else "delivery_requires_review",
                f"{day} 的明细正在运行。"
                if in_progress
                else f"{day} 有未通过检查的明细交付或已有运行。",
                "等待作业完成。"
                if in_progress
                else "查看该日交付和运行记录，按需重试原运行。",
                day=day,
            )

        try:
            timeout = ConfigurationLoader.load_configuration().request_timeout_seconds
            deadline = started + default_sensor_grpc_timeout() - timeout
            probe = probe_margin_detail(
                day,
                control=DownloadControl(
                    is_cancelled=lambda deadline=deadline: monotonic() >= deadline,
                ),
            )
        except DownloadError as error:
            return result(
                "source_not_ready",
                f"{day} 明细下载器未就绪。{error}",
                "窗口内下一轮重查。",
                day=day,
            )
        evidence = {
            "last_probed_at": now.isoformat(),
            "ready_codes": list(probe.ready_codes),
        }
        if probe.blocked_code is not None:
            return result(
                "source_not_ready",
                f"{day} 样本 {probe.blocked_code} 尚未就绪。{probe.reason}",
                "窗口内下一轮重查。",
                day=day,
                evidence={**evidence, "blocked_code": probe.blocked_code},
            )

        request = build_run_request(
            run_key=build_asset_update_run_key(
                subject=MARGIN_DETAIL_ASSET, unit_id=day
            ),
            partition_key=day,
        )
        return result(
            "request_run",
            f"{day} 沪深北三个样本均已返回。",
            "执行单日融资融券交易明细。",
            day=day,
            request=request,
            evidence=evidence,
        )

    return result(
        "ready", "窗口内融资融券交易明细已齐备。", "等待下个交易日。", day=dates[-1]
    )


@dg.sensor(
    job=raw_tushare_margin_detail_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=MARGIN_DETAIL_INTERVAL_SECONDS,
    required_resource_keys={"lake_root", "duckdb"},
    description="开市日 08:30 起探测沪深北各一个证券，样本齐备后提交独立 Raw 作业。",
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
)
def raw_tushare_margin_detail_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    return evaluate_margin_detail_update(context, datetime.now(CN_A_SENSOR_TIMEZONE))
