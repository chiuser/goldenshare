"""Select only today's board members once the matching list is available."""

import dagster as dg

from orchestrator.defs.asset_guards.ths_snapshot import index_ready
from orchestrator.defs.io.ths_index import now
from orchestrator.defs.jobs.ths_member import raw_ths_member_update_job
from orchestrator.defs.partitions import cn_a_ths_member_trade_days
from orchestrator.defs.paths import raw_ths_member_path, silver_ths_member_path
from orchestrator.defs.run_contracts import ths_member as contract
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.ths_index_sensor import evaluate_snapshot


def evaluate_ths_member(context, at, *, register=False):
    return evaluate_snapshot(
        context,
        at,
        register=register,
        contract=contract,
        label="同花顺板块成分",
        partitions=cn_a_ths_member_trade_days,
        job=raw_ths_member_update_job,
        raw_path=raw_ths_member_path,
        silver_path=silver_ths_member_path,
        upstream_ready=index_ready,
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
    description="仅登记同花顺板块成分当天的上交所开市日分区。",
)
def ths_member_trade_day_partition_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_member(context, now(), register=True)


@dg.sensor(
    job=raw_ths_member_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="只在当日列表通过检查后采集 A 股板块成分。",
)
def raw_ths_member_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_member(context, now())
