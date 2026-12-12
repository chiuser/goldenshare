"""Exact monthly Dagster partitions. Persist intent before every runless write."""

from datetime import date, datetime
from pathlib import Path
from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.bootstrap.stock_daily_history_files import verify_target
from orchestrator.defs.bootstrap.stock_daily_history_plan import (
    ASSET,
    digest,
    read_json,
    save,
)
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.daily_data_audit.evidence import (
    SHANGHAI,
    load_partition_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import AuditTarget
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_STOCK_DAILY_SCHEMA,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    build_check_metadata,
    build_materialization_metadata,
)
from orchestrator.defs.sensors.readiness import (
    RAW_STOCK_DAILY_CHECKS,
    SILVER_SUSPEND_D_CHECKS,
    silver_stock_daily_ready_for_trade_date,
)
from orchestrator.defs.sensors.readiness import (
    SILVER_STOCK_DAILY_BLOCKING_CHECKS as CHECKS,
)

UPSTREAM = {
    "raw_tushare_stock_daily": RAW_STOCK_DAILY_CHECKS,
    "silver_stock_suspend_daily": SILVER_SUSPEND_D_CHECKS,
}
SCOPES = dict(
    zip(
        CHECKS,
        (
            CheckScope.SCHEMA,
            CheckScope.KEY_UNIQUENESS,
            CheckScope.VALUE_SANITY,
            CheckScope.REFERENTIAL_INTEGRITY,
            CheckScope.VALUE_SANITY,
            CheckScope.PARTITION_ALIGNMENT,
        ),
        strict=True,
    )
)


def evidence(instance, days, assets, *, new_runless_checks=()):
    targets = tuple(
        AuditTarget(
            get_lake_asset_catalog_entry(asset),
            day,
            date.fromisoformat(day),
            True,
            checks,
            False,
            "日更",
        )
        for asset, checks in assets.items()
        for day in days
    )
    now = datetime.now(SHANGHAI)
    return load_partition_evidence(
        instance,
        targets,
        now.date(),
        now,
        require_unambiguous_checks=True,
        new_runless_checks=new_runless_checks,
    )


def materialization_id(bundle):
    return bundle.materialization.storage_id if bundle.materialization else None


def prior_events(instance, days):
    if not days:
        return {}
    batch = evidence(
        instance,
        days,
        {ASSET: CHECKS, **UPSTREAM},
        new_runless_checks=tuple(
            dg.AssetCheckKey(dg.AssetKey(ASSET), name) for name in CHECKS
        ),
    )
    result = {}
    for day in days:
        prior = {"id": materialization_id(batch[ASSET, day])}
        for asset, names in UPSTREAM.items():
            bundle = batch[asset, day]
            failed = [
                key
                for key, check in bundle.checks.items()
                if not check.evaluation.passed or not check.evaluation.blocking
            ]
            if failed:
                raise ValueError(f"{day} {asset} 已有失败或非阻断检查 {failed}")
            prior[asset] = {
                "id": materialization_id(bundle),
                "unknown": sorted(set(names) - bundle.checks.keys()),
            }
        result[day] = prior
    return result


def receipt_metadata(receipt):
    return {
        "history_plan": receipt["history"]["plan"],
        "trading_facts": receipt["history"]["facts"],
        "trade_date": receipt["history"]["day"],
        "audit_file_version": receipt["after"],
        "file_sha256": receipt["sha256"],
        "history_receipt": digest(receipt),
    }


def _event(receipt, name, mat):
    day = receipt["history"]["day"]
    key = dg.AssetKey(ASSET)
    extra = receipt_metadata(receipt)
    result = receipt["result"]
    if name == "materialization":
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=build_materialization_metadata(
                uri=Path(receipt["target"]),
                row_count=result["total"],
                observed_columns=[col.name for col in SILVER_STOCK_DAILY_SCHEMA],
                extra_metadata=extra,
            ),
        )
    if name == "silver_stock_daily_tradable_universe_check":
        extra.update(result["coverage"])
    failed = result["failures"][name]
    return AssetCheckEvaluation(
        asset_key=key,
        partition=day,
        check_name=name,
        passed=failed == 0,
        blocking=True,
        metadata=build_check_metadata(
            check_scope=SCOPES[name],
            checked_row_count=result["total"],
            failed_row_count=failed,
            file_path=receipt["target"],
            extra_metadata=extra,
        ),
        target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
    )


def _matches(mat, receipt):
    actual = metadata(mat.asset_materialization)
    return all(actual.get(k) == v for k, v in receipt_metadata(receipt).items())


def inspect_events(instance, directory, receipts):
    batch = evidence(instance, receipts, {ASSET: CHECKS})
    pending = {}
    for day, receipt in receipts.items():
        result = receipt["result"]
        if (
            receipt["status"] != "promoted"
            or day != receipt["history"]["day"]
            or result["failures"].keys() != set(CHECKS)
            or any(result["failures"].values())
            or verify_target(receipt) != receipt["after"]
        ):
            raise ValueError(f"{day} 文件或检查未确认")
        path = directory / f"events-{day}.json"
        state = read_json(path) if path.exists() else {}
        if state and state["receipt"] != digest(receipt):
            raise ValueError(f"{day} 事件回执归属冲突")
        bundle = batch[ASSET, day]
        current = materialization_id(bundle)
        if state.get("current") is not None and current != state["current"]:
            raise ValueError(f"{day} 最新物化 ID 与已验收记录不符")
        if current == receipt["history"]["previous"]["id"]:
            missing = ["materialization", *CHECKS]
        elif not current or not _matches(bundle.materialization, receipt):
            raise ValueError(f"{day} 最新物化与发布回执不一致")
        else:
            missing = []
            for name in CHECKS:
                record = bundle.checks.get(name)
                if not record:
                    missing.append(name)
                    continue
                check = record.evaluation
                if (
                    not check.passed
                    or not check.blocking
                    or check.partition != day
                    or check.target_materialization_data.storage_id != current
                    or metadata(check).get("history_receipt") != digest(receipt)
                ):
                    raise ValueError(f"{day} {name} 检查失败或归属冲突")
        if set(missing) & set(state.get("sent", [])) or (
            state.get("verified") and missing
        ):
            raise ValueError(f"{day} 已登记记录消失，需核实保留期")
        if state.get("intent") in missing:
            raise ValueError(f"{day} 事件写入结果不确定，先核实实际事件")
        pending[day] = {
            "missing": missing,
            "current": current,
            "receipt": digest(receipt),
        }
    return pending, batch


def register(instance, directory, receipts, confirmation, cancel, samples=()):
    started = monotonic()
    pending, batch = inspect_events(instance, directory, receipts)
    if digest(pending) != confirmation:
        raise ValueError("事件预览已变化")
    new = []
    states = {
        day: {
            "receipt": item["receipt"],
            "sent": [
                name
                for name in ("materialization", *CHECKS)
                if name not in item["missing"]
            ],
            "verified": False,
        }
        for day, item in pending.items()
    }

    def write(day, name, mat=None):
        cancel()
        receipt = receipts[day]
        if verify_target(receipt) != receipt["after"]:
            raise ValueError(f"{day} 文件版本已变化")
        path = directory / f"events-{day}.json"
        state = states[day]
        event = _event(receipt, name, mat)
        state.update(intent=name, updated=datetime.now(SHANGHAI).isoformat())
        save(path, state)
        instance.report_runless_asset_event(event)
        state["sent"].append(name)
        state.update(
            intent=None,
            updated=datetime.now(SHANGHAI).isoformat(),
            remaining=1 + len(CHECKS) - len(state["sent"]),
        )
        save(path, state)

    for day, item in pending.items():
        if "materialization" in item["missing"]:
            write(day, "materialization")
            new.append(day)
    if new:
        batch.update(evidence(instance, new, {ASSET: ()}))
    for day, item in pending.items():
        mat = batch[ASSET, day].materialization
        if not mat or not _matches(mat, receipts[day]):
            raise ValueError(f"{day} 未取到本次文件的物化 ID")
        for name in item["missing"]:
            if name != "materialization":
                write(day, name, mat)
    cancel()
    verified, _ = inspect_events(instance, directory, receipts)
    for day, item in verified.items():
        if item["missing"]:
            raise ValueError(f"{day} 事件验收缺项 {item}")
        if (
            day in samples
            and not silver_stock_daily_ready_for_trade_date(instance, day).ready
        ):
            raise ValueError(f"{day} Silver 日线尚未就绪")
        path = directory / f"events-{day}.json"
        if path.exists() and read_json(path).get("verified"):
            continue
        save(
            path,
            dict(
                **item,
                verified=True,
                checks=list(CHECKS),
                updated=datetime.now(SHANGHAI).isoformat(),
                submitted=pending[day]["missing"],
                batch_seconds=monotonic() - started,
            ),
        )
    return verified
