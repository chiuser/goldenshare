"""Batched read-only preview and resumable runless events for verified THS stock limit lists."""

from bisect import bisect_right
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

import dagster as dg
import sqlalchemy as sa
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.events.log import EventLogEntry
from dagster._core.storage.event_log.schema import (
    AssetCheckExecutionsTable as Checks,
)
from dagster._core.storage.event_log.schema import (
    DynamicPartitionsTable as Partitions,
)
from dagster._core.storage.event_log.schema import (
    SqlEventLogStorageTable as Events,
)
from dagster._serdes import deserialize_value

from orchestrator.defs.assets.limit_list_ths import materialization_metadata
from orchestrator.defs.bootstrap.limit_list_ths_history import audit_month, check_stop
from orchestrator.defs.checks.limit_list_ths_checks import coverage_metadata
from orchestrator.defs.partitions import cn_a_limit_list_ths_trade_days
from orchestrator.defs.run_contracts import limit_list_ths as contract

LAYERS = {
    "raw": (contract.RAW_ASSET, contract.RAW_CHECK),
    "silver": (contract.SILVER_ASSET, contract.SILVER_CHECK),
}
KEYS = {dg.AssetKey(name).to_string(): layer for layer, (name, _) in LAYERS.items()}
PARTITION = cn_a_limit_list_ths_trade_days.name


def _metadata(pair, layer):
    raw, info = pair["raw"], pair[layer]
    path = Path(info["target"])
    inputs = {contract.RAW_ASSET: raw["file_sha256"]} if layer == "silver" else {}
    return (
        materialization_metadata(path, info),
        coverage_metadata(path, raw, info, raw["source_rows"], inputs),
    )


def _matches(metadata, expected):
    return all(
        name in metadata and metadata[name].value == value
        for name, value in expected.items()
    )


def _materializations(connection, bounds, expected):
    result = {}
    query = sa.select(
        Events.c.asset_key, Events.c.partition, Events.c.id, Events.c.event
    ).where(
        Events.c.asset_key.in_(list(KEYS)),
        Events.c.partition.between(*bounds),
        Events.c.dagster_event_type == "ASSET_MATERIALIZATION",
    )
    for key, day, storage_id, event in connection.execute(query):
        token = (day, KEYS[key])
        entry = deserialize_value(event, EventLogEntry)
        mat = entry.dagster_event.event_specific_data.materialization
        if (
            token not in expected
            or token in result
            or mat.partition != day
            or mat.asset_key.to_string() != key
            or not _matches(mat.metadata, expected[token][0])
        ):
            raise ValueError(f"{day} {key} 同花顺涨跌停榜单物化重复、越界或版本不符")
        result[token] = AssetCheckEvaluationTargetMaterializationData(
            storage_id=storage_id, run_id=entry.run_id, timestamp=entry.timestamp
        )
    return result


def _pending(storage, days, expected, bounds):
    with storage.index_connection() as connection:
        registered = set(
            connection.execute(
                sa.select(Partitions.c.partition).where(
                    Partitions.c.partitions_def_name == PARTITION,
                    Partitions.c.partition.between(*bounds),
                )
            ).scalars()
        )
        if registered - set(days):
            raise ValueError(f"榜单存在非开市日分区 {sorted(registered - set(days))}")
        mats = _materializations(connection, bounds, expected)
        checks = set()
        query = sa.select(Checks).where(
            Checks.c.asset_key.in_(list(KEYS)),
            Checks.c.partition.between(*bounds),
        )
        for row in connection.execute(query).mappings():
            day = row["partition"]
            layer = KEYS[row["asset_key"]]
            token = (day, layer)
            if (
                token in checks
                or token not in mats
                or row["check_name"] != LAYERS[layer][1]
                or row["execution_status"] != "SUCCEEDED"
                or row["materialization_event_storage_id"] != mats[token].storage_id
            ):
                raise ValueError(
                    f"{day} {layer} 已有榜单检查重复、失败或未绑定本次物化"
                )
            event = deserialize_value(row["evaluation_event"], EventLogEntry)
            evaluation = event.dagster_event.event_specific_data
            if (
                not evaluation.passed
                or evaluation.asset_key.to_string() != row["asset_key"]
                or evaluation.check_name != row["check_name"]
                or evaluation.partition != day
                or evaluation.target_materialization_data != mats[token]
                or not _matches(evaluation.metadata, expected[token][1])
            ):
                raise ValueError(f"{day} {layer} 榜单检查日期、物化或覆盖证据不符")
            checks.add(token)
    return {
        "partitions": sorted(set(days) - registered),
        "materializations": sorted(expected.keys() - mats.keys()),
        "checks": sorted(expected.keys() - checks),
    }, mats


def event_batch(
    db,
    root,
    plan,
    days,
    backend,
    cancelled,
    *,
    apply=False,
    verify=False,
    first_only=False,
    all_months=False,
):
    start = date.fromisoformat(days[0])
    last = start.replace(day=monthrange(start.year, start.month)[1]).isoformat()
    if all_months:
        # Check any intervening months without open days in the preceding batch.
        following = bisect_right(plan["days"], days[-1])
        if following == len(plan["days"]):
            last = plan["end"]
        else:
            next_month = date.fromisoformat(plan["days"][following]).replace(day=1)
            last = (next_month - timedelta(days=1)).isoformat()
    bounds = (
        max(plan["days"][0], start.replace(day=1).isoformat()),
        min(plan["end"], last),
    )
    if first_only:
        bounds = (days[0], days[0])
    storage = (
        backend.event_log_storage
        if apply or isinstance(backend, dg.DagsterInstance)
        else backend
    )
    records = audit_month(db, root, plan, days, cancelled)
    expected = {
        (day, layer): _metadata(pair, layer)
        for day, pair in records.items()
        for layer in LAYERS
    }
    actions, mats = _pending(storage, days, expected, bounds)
    if verify and any(actions.values()):
        raise ValueError(f"榜单登记不完整 {actions}")
    if not apply or not any(actions.values()):
        return records, actions
    if actions["partitions"]:
        check_stop(cancelled)
        backend.add_dynamic_partitions(PARTITION, actions["partitions"])
        if set(days) - set(storage.get_existing_dynamic_partitions(PARTITION, days)):
            raise ValueError("同花顺涨跌停榜单分区登记读回失败")
    for day, layer in actions["materializations"]:
        check_stop(cancelled)
        backend.report_runless_asset_event(
            dg.AssetMaterialization(
                asset_key=dg.AssetKey(LAYERS[layer][0]),
                partition=day,
                metadata=expected[day, layer][0],
            )
        )
    if actions["materializations"]:
        with storage.index_connection() as connection:
            mats = _materializations(connection, bounds, expected)
        if mats.keys() != expected.keys():
            raise ValueError("榜单物化读回不完整")
    for day, layer in actions["checks"]:
        check_stop(cancelled)
        name, check = LAYERS[layer]
        backend.report_runless_asset_event(
            AssetCheckEvaluation(
                asset_key=dg.AssetKey(name),
                check_name=check,
                partition=day,
                passed=True,
                blocking=True,
                metadata=expected[day, layer][1],
                target_materialization_data=mats[day, layer],
            )
        )
    remaining, _ = _pending(storage, days, expected, bounds)
    if any(remaining.values()):
        raise ValueError(f"榜单事件读回不完整 {remaining}")
    return records, actions
