"""Trigger screening after a successful single-date ETF share-size publication."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.checks import etf_share_size_checks
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    EtfShareSizeError,
    etf_share_size_iso_day,
)
from orchestrator.defs.jobs.etf_share_size_update import (
    raw_tushare_etf_share_size_update_job,
)
from orchestrator.defs.jobs.major_etf_share_unit_screening import (
    MajorEtfShareUnitScreeningConfig,
    major_etf_share_unit_screening_job,
    screen_major_etf_share_units,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_upstream_triggered_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)

_RAW_ASSET = dg.AssetKey(ETF_SHARE_SIZE_ASSET)
_RAW_CHECKS = {dg.AssetCheckKey(_RAW_ASSET, name) for name in ETF_SHARE_SIZE_CHECKS}
_PUBLICATION_STEPS = {
    ETF_SHARE_SIZE_ASSET,
    etf_share_size_checks.etf_share_size_raw_checks.node_def.name,
}


@dg.run_status_sensor(
    run_status=dg.DagsterRunStatus.SUCCESS,
    monitored_jobs=[raw_tushare_etf_share_size_update_job],
    request_job=major_etf_share_unit_screening_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.QUOTE_DATA,
        target_layer=SensorTargetLayer.PLATFORM,
        role=SensorRole.RUN_STATUS_NOTIFICATION,
    ),
    description="ETF 份额规模 Raw 单日作业和两项检查成功后，提交同日筛查。",
)
def major_etf_share_unit_screening_sensor(
    context: dg.RunStatusSensorContext,
) -> dg.RunRequest | dg.SkipReason:
    source = context.dagster_run
    try:
        trade_date = etf_share_size_iso_day(source.tags.get(PARTITION_NAME_TAG))
    except EtfShareSizeError:
        return dg.SkipReason("上游 ETF 份额规模运行缺少有效的单日分区日期")

    steps = source.step_keys_to_execute
    if steps is None and source.op_selection:
        steps = source.resolved_op_selection or ()
    if (
        (steps is not None and not _PUBLICATION_STEPS.issubset(steps))
        or (
            steps is None
            and source.asset_selection is not None
            and _RAW_ASSET not in source.asset_selection
        )
        or (
            source.asset_check_selection is not None
            and not _RAW_CHECKS <= source.asset_check_selection
        )
    ):
        return dg.SkipReason("上游运行未选择 ETF 份额规模发布和两项检查的完整步骤")

    return build_run_request(
        run_key=build_upstream_triggered_run_key(
            consumer=major_etf_share_unit_screening_job.name,
            upstream_batch_id=source.run_id,
        ),
        run_config=dg.RunConfig(
            ops={
                screen_major_etf_share_units.name: MajorEtfShareUnitScreeningConfig(
                    trade_date=trade_date, source_run_id=source.run_id
                )
            }
        ).to_config_dict(),
    )
