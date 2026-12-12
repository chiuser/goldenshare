"""Register and request only today's list, without probing the source."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.ths_index import now
from orchestrator.defs.jobs.ths_index import raw_ths_index_update_job
from orchestrator.defs.partitions import cn_a_ths_index_trade_days
from orchestrator.defs.paths import (
    raw_ths_index_path,
    silver_ths_index_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts import ths_index as contract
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
from orchestrator.defs.sensors.cn_a_trade_day_sensor import is_sse_open_day


def _delivered(instance, root, day):
    checks = {
        dg.AssetCheckKey(
            dg.AssetKey(contract.RAW_ASSET), contract.RAW_CHECK
        ): raw_ths_index_path(root, day),
        dg.AssetCheckKey(
            dg.AssetKey(contract.SILVER_ASSET), contract.SILVER_CHECK
        ): silver_ths_index_path(root, day),
    }
    results = {
        item.check_key: item
        for item in instance.event_log_storage.get_asset_check_partition_info(
            list(checks), partition_keys=[day]
        )
    }
    observed = False
    for key, path in checks.items():
        records = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=key.asset_key, asset_partitions=[day]),
            limit=1,
        ).records
        check = results.get(key)
        if not records and not check and not path.exists():
            continue
        if (
            not records
            or not check
            or getattr(check.latest_execution_status, "value", None) != "SUCCEEDED"
            or check.latest_target_materialization_storage_id != records[0].storage_id
        ):
            return False
        metadata = records[0].asset_materialization.metadata
        version = stat_version(path)
        if (
            not version
            or getattr(metadata.get("goldenshare/audit_file_version"), "value", None)
            != version
            or getattr(metadata.get("goldenshare/as_of_trade_date"), "value", None)
            != day
        ):
            return False
        observed = True
    return len(results) == len(checks) if observed else None


def evaluate_ths_index(context, at, *, register=False):
    day = at.date().isoformat()

    def cursor(decision, summary, action, selected=0):
        return build_sensor_cursor(
            evaluated_at=at,
            decision=decision,
            target_date=day,
            selected_count=selected,
            details={"summary": summary, "next_action": action},
        )

    def skip(reason, action="等待下次检查"):
        return dg.SensorResult(
            skip_reason=f"{day} 同花顺板块列表{reason}",
            cursor=cursor(SensorCursorDecision.SKIP, reason, action),
        )

    if contract.FIRST_DAY is None or at.date() < contract.FIRST_DAY:
        return skip("未到首次应交付日")
    if not register and at.time() < contract.RELEASE_TIME:
        return skip("未到采集时间")
    partitions = cn_a_ths_index_trade_days
    registered = context.instance.has_dynamic_partition(partitions.name, day)
    if register and registered:
        return skip("已注册")
    if not register and not registered:
        return skip("等待当天分区")
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    root = lake.root()
    with context.resources.duckdb.connect() as db:
        if not is_sse_open_day(db, silver_trade_calendar_path(root), day):
            return skip("非开市日或日历未就绪")
    if register:
        return dg.SensorResult(
            dynamic_partitions_requests=[partitions.build_add_request([day])],
            cursor=cursor(
                SensorCursorDecision.REGISTER_PARTITIONS, "登记当天分区", "等待采集", 1
            ),
        )
    delivered = _delivered(context.instance, root, day)
    if delivered:
        return skip("两层已交付")
    if delivered is False or context.instance.get_runs(
        filters=dg.RunsFilter(
            job_name=raw_ths_index_update_job.name, tags={PARTITION_NAME_TAG: day}
        ),
        limit=1,
    ):
        return skip("存在运行或交付未完成", "核对当天运行和文件，从原运行恢复")
    return dg.SensorResult(
        run_requests=[
            build_run_request(
                run_key=build_asset_update_run_key(
                    subject="raw_ths_index", unit_id=day
                ),
                partition_key=day,
            )
        ],
        cursor=cursor(
            SensorCursorDecision.REQUEST_RUNS, "申请当天全市场列表", "等待两层交付", 1
        ),
    )


@dg.sensor(
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.PARTITION,
        role=SensorRole.PARTITION_REGISTRATION,
    ),
    description="仅登记同花顺板块列表当天的上交所开市日分区。",
)
def ths_index_trade_day_partition_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_index(context, now(), register=True)


@dg.sensor(
    job=raw_ths_index_update_job,
    default_status=dg.DefaultSensorStatus.STOPPED,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.INDEX_TOPIC,
        target_layer=SensorTargetLayer.RAW_SILVER,
        role=SensorRole.ASSET_UPDATE,
    ),
    description="只申请采集当天同花顺板块列表，不回填历史。",
)
def raw_ths_index_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_ths_index(context, now())
