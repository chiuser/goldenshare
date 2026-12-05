"""Preview or register events for already verified historical files."""

from contextlib import ExitStack

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.assets.limit_list_d import materialization_metadata
from orchestrator.defs.bootstrap.limit_list_d_history import (
    verified_day,
    verified_month,
)
from orchestrator.defs.io.limit_list_d import LimitListError, check_cancelled
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.run_contracts.limit_list_d import LAYERS

MAX_EVENT_DAYS = 100  # DG performance governance: no partition deep audit beyond 100.


def _events(instance, key, check_key, days):
    storage = instance.event_log_storage
    ids = storage.get_latest_storage_id_by_partition(
        key,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(days),
    )
    records = (
        instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=key, storage_ids=list(ids.values())),
            limit=len(ids),
        ).records
        if ids
        else ()
    )
    checks = storage.get_asset_check_partition_info(
        [check_key], partition_keys=list(days)
    )
    return {record.partition_key: record for record in records}, {
        info.partition_key: info for info in checks
    }


def _missing(instance, key, check_key, days, evidence):
    mats, checks = _events(instance, key, check_key, days)
    missing_mats, missing_checks = [], []
    for day in days:
        mat, check = mats.get(day), checks.get(day)
        if mat is None:
            missing_mats.append(day)
        elif (
            getattr(
                mat.asset_materialization.metadata.get("goldenshare/file_sha256"),
                "value",
                None,
            )
            != evidence[day]["sha"]
        ):
            raise LimitListError(
                f"{day} {key.to_user_string()} 已有历史物化指向其他文件"
            )
        if check is None:
            missing_checks.append(day)
        elif (
            mat is None
            or getattr(check.latest_execution_status, "value", None) != "SUCCEEDED"
            or check.latest_target_materialization_storage_id != mat.storage_id
        ):
            raise LimitListError(
                f"{day} {key.to_user_string()} 已有检查未通过或未绑定当前物化"
            )
    return {"materializations": missing_mats, "checks": missing_checks}


def reconcile_events(
    db,
    instance,
    store,
    operation,
    plan,
    days,
    *,
    apply=False,
    approved=None,
    cancelled=lambda: False,
):
    days = sorted(set(days))
    if not 0 < len(days) <= MAX_EVENT_DAYS or not set(days) <= set(plan["days"]):
        raise LimitListError("每日涨跌停名单历史事件须指定冻结范围内的有界日期")
    if set(days) - set(instance.get_dynamic_partitions(cn_a_stock_trade_days.name)):
        raise LimitListError("每日涨跌停名单历史事件所需交易日尚未注册")
    with ExitStack() as locks:
        if apply:
            for day in days:
                locks.enter_context(store.lock(day))
        for month in sorted({day[:7] for day in days}):
            verified_month(store, operation, plan, month)
        evidence = {}
        for day in days:
            check_cancelled(cancelled)
            evidence[day] = verified_day(db, store, operation, plan, day)
        pending = {}
        for layer, name, check in LAYERS:
            key = dg.AssetKey(name)
            pending[layer] = _missing(
                instance,
                key,
                dg.AssetCheckKey(key, check),
                days,
                {day: evidence[day][layer] for day in days},
            )
        if not apply:
            return pending
        if approved is None or any(
            not set(selected) <= set(approved[layer][kind])
            for layer, actions in pending.items()
            for kind, selected in actions.items()
        ):
            raise LimitListError("待登记事件已超出冻结的 dry-run 清单")
        for layer, name, check in LAYERS:
            key, check_key = (
                dg.AssetKey(name),
                dg.AssetCheckKey(dg.AssetKey(name), check),
            )
            for day in pending[layer]["materializations"]:
                check_cancelled(cancelled)
                record = evidence[day][layer]
                instance.report_runless_asset_event(
                    dg.AssetMaterialization(
                        asset_key=key,
                        partition=day,
                        metadata=materialization_metadata(
                            store.target(day, layer), record
                        ),
                    )
                )
            event_days = pending[layer]["checks"]
            if event_days:
                mats, _ = _events(instance, key, check_key, event_days)
                for day in event_days:
                    check_cancelled(cancelled)
                    mat = mats[day]
                    instance.report_runless_asset_event(
                        AssetCheckEvaluation(
                            asset_key=key,
                            check_name=check,
                            partition=day,
                            passed=True,
                            blocking=True,
                            metadata={"row_count": evidence[day][layer]["rows"]},
                            target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                                storage_id=mat.storage_id,
                                run_id=mat.event_log_entry.run_id,
                                timestamp=mat.event_log_entry.timestamp,
                            ),
                        )
                    )
            outstanding = _missing(
                instance,
                key,
                check_key,
                days,
                {day: evidence[day][layer] for day in days},
            )
            if any(outstanding.values()):
                raise LimitListError(f"{name} 历史事件登记后的读回不完整")
        return pending
