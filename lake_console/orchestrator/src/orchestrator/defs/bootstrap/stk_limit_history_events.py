"""Register only verified historical materializations and their bound checks."""

from contextlib import ExitStack

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.assets.stk_limit import limit_metadata
from orchestrator.defs.bootstrap.stk_limit_history import verified_delivery
from orchestrator.defs.io.stk_limit import StkLimitInvalid
from orchestrator.defs.run_contracts.stk_limit import (
    RAW_ASSET,
    RAW_CHECK,
    SILVER_ASSET,
    SILVER_CHECK,
)

LAYERS = (("raw", RAW_ASSET, RAW_CHECK), ("silver", SILVER_ASSET, SILVER_CHECK))


def inspect_events(instance, key, check, days):
    storage = instance.event_log_storage
    ids = storage.get_latest_storage_id_by_partition(
        key, dg.DagsterEventType.ASSET_MATERIALIZATION, partitions=set(days)
    )
    materializations = {}
    if ids:
        records = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=key, storage_ids=list(ids.values())),
            limit=len(ids),
        ).records
        materializations = {record.partition_key: record for record in records}
    checks = {
        info.partition_key: info
        for info in storage.get_asset_check_partition_info(
            [dg.AssetCheckKey(key, check)], partition_keys=list(days)
        )
        if info.latest_execution_status is not None
    }
    return materializations, checks


def reconcile_events(
    instance, store, operation, plan, days, *, apply=False, cancelled=lambda: False
):
    days = tuple(sorted(set(days)))
    if not days or not set(days) <= set(plan["days"]):
        raise StkLimitInvalid("历史事件分区超出冻结范围或为空")
    registered = set(instance.get_dynamic_partitions("cn_a_stock_current_trade_days"))
    if set(days) - registered:
        raise StkLimitInvalid("历史事件要求早盘分区已核对并登记")
    with ExitStack() as locks:
        if apply:
            for day in days:
                locks.enter_context(store.lock(day))
        evidence = {
            (day, layer): verified_delivery(store, operation, day, layer)
            for day in days
            for layer, _, _ in LAYERS
        }
        pending = {}
        for layer, asset_name, check_name in LAYERS:
            key = dg.AssetKey(asset_name)
            mats, infos = inspect_events(instance, key, check_name, days)
            need_mat, need_check = [], []
            for day in days:
                material, status = mats.get(day), infos.get(day)
                if material:
                    meta = material.asset_materialization.metadata
                    if (
                        getattr(meta.get("goldenshare/file_sha256"), "value", None)
                        != evidence[day, layer]["sha"]
                    ):
                        raise StkLimitInvalid(f"{day} {layer} 已有历史物化指向其他文件")
                else:
                    need_mat.append(day)
                if status is not None:
                    if (
                        not material
                        or status.latest_execution_status.value != "SUCCEEDED"
                        or status.latest_target_materialization_storage_id
                        != material.storage_id
                    ):
                        raise StkLimitInvalid(f"{day} {layer} 已有检查与当前物化不一致")
                else:
                    need_check.append(day)
            pending[layer] = {"materializations": need_mat, "checks": need_check}

        if apply:
            for layer, asset_name, check_name in LAYERS:
                key = dg.AssetKey(asset_name)
                for day in pending[layer]["materializations"]:
                    if cancelled():
                        raise InterruptedError("涨跌停价格历史事件补录已取消")
                    path = store.target(day, layer)
                    instance.report_runless_asset_event(
                        dg.AssetMaterialization(
                            asset_key=key,
                            partition=day,
                            metadata=limit_metadata(path, evidence[day, layer]),
                        )
                    )
                mats, _ = inspect_events(instance, key, check_name, days)
                for day in pending[layer]["checks"]:
                    if cancelled():
                        raise InterruptedError("涨跌停价格历史事件补录已取消")
                    record = mats[day]
                    instance.report_runless_asset_event(
                        AssetCheckEvaluation(
                            asset_key=key,
                            check_name=check_name,
                            partition=day,
                            passed=True,
                            blocking=True,
                            metadata={"row_count": evidence[day, layer]["rows"]},
                            target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                                storage_id=record.storage_id,
                                run_id=record.event_log_entry.run_id,
                                timestamp=record.event_log_entry.timestamp,
                            ),
                        )
                    )
                final_mats, final_checks = inspect_events(
                    instance, key, check_name, days
                )
                for day in days:
                    if (
                        final_checks[day].latest_execution_status.value != "SUCCEEDED"
                        or final_checks[day].latest_target_materialization_storage_id
                        != final_mats[day].storage_id
                    ):
                        raise StkLimitInvalid(f"{day} {layer} 历史事件读回不一致")
        return pending
