"""Natural-day trigger, disabled until approved budgets and start time are supplied."""

import os
from datetime import time

import dagster as dg
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.jobs.top10_floatholders import raw_top10_floatholders_update_job
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.run_contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_ASSET,
    Top10FloatHoldersBudget,
    Top10FloatHoldersConfig,
    disclosure_periods,
)
from orchestrator.defs.sensors.readiness import SILVER_STOCK_BASIC_READINESS_SPEC
from orchestrator.defs.top10_floatholders_execution import (
    now_china,
    passed_snapshot_version,
)


@dg.sensor(
    job=raw_top10_floatholders_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=600,
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.BASIC_DATA,
        target_layer=SensorTargetLayer.RAW,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="按北京时间自然日匹配披露窗口，读取现有股票清单检查后提交一次 Raw 更新。",
)
def raw_top10_floatholders_update_job_sensor(context: dg.SensorEvaluationContext):
    now = now_china()
    periods = disclosure_periods(now.date())
    if not periods:
        return dg.SkipReason("当前自然日没有前十大流通股东自动披露窗口")
    start = os.environ.get("DG_TOP10_FLOAT_HOLDERS_DAILY_START_AT")
    budget_json = os.environ.get("DG_TOP10_FLOAT_HOLDERS_DAILY_BUDGET")
    if not start or not budget_json:
        return dg.SkipReason("前十大流通股东自动同步尚未配置获准的启动时间和预算")
    try:
        start_at = time.fromisoformat(start)
        if start_at.tzinfo is not None:
            raise ValueError("启动时间应为北京时间时分")
        budget = Top10FloatHoldersBudget.model_validate_json(budget_json)
    except ValueError:
        return dg.SkipReason("前十大流通股东启动时间或预算配置无效")
    if now.time() < start_at:
        return dg.SkipReason("未到前十大流通股东启动时间")
    try:
        version = passed_snapshot_version(
            context.instance, SILVER_STOCK_BASIC_READINESS_SPEC
        )
    except SQLAlchemyError:
        return dg.SkipReason("暂无法读取股票基础信息检查记录")
    if version is None:
        return dg.SkipReason("股票基础信息的最新发布尚未通过检查")
    day = now.date().isoformat()
    config = Top10FloatHoldersConfig(
        mode="daily",
        business_date=day,
        periods=list(periods),
        stock_basic_version=version,
        budget=budget,
    )
    return build_run_request(
        run_key=build_asset_update_run_key(
            subject=TOP10_FLOAT_HOLDERS_ASSET, unit_id=day
        ),
        run_config=dg.RunConfig(
            ops={TOP10_FLOAT_HOLDERS_ASSET: config}
        ).to_config_dict(),
    )
