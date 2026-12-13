"""Read only the exact publications and the checks bound to those publications."""

from datetime import date, datetime

from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.daily_data_audit.evidence import (
    load_partition_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import SHANGHAI, AuditTarget
from orchestrator.defs.run_contracts import stock_limit_streak as contract


def target(key, day):
    entry = get_lake_asset_catalog_entry(key)
    snapshot = key == contract.IDENTITY
    return AuditTarget(
        entry,
        None if snapshot else day,
        date.fromisoformat(day),
        True,
        entry.blocking_check_names,
        snapshot,
        "日更",
    )


def load_batch(instance, targets, observed_at):
    return load_partition_evidence(
        instance, targets, targets[0].expected_date, observed_at
    )


def checked_id(item, bundle):
    label = f"{item.asset_key} {item.expected_date}"
    if not bundle or not bundle.materialization:
        raise ValueError(f"{label} 尚未物化")
    for name in item.check_names:
        check = bundle.checks.get(name)
        if not check or not check.evaluation.passed:
            raise ValueError(f"{label} 未通过 {name}")
    return bundle.materialization.storage_id


def production_inputs(instance, day, previous, *, include_output=False):
    items = tuple(target(key, day) for key in contract.INPUTS) + (
        target(contract.ASSET, previous),
    )
    requested = items + (target(contract.ASSET, day),) if include_output else items
    batch = load_batch(instance, requested, datetime.now(SHANGHAI))
    publications = {}
    versions = {}
    for item in items:
        bundle = batch[item.asset_key, item.partition]
        publications[item.asset_key] = checked_id(item, bundle)
        fields = metadata(bundle.materialization.asset_materialization)
        if fields.get("audit_file_version"):
            versions[item.asset_key] = fields["audit_file_version"]
    output = None
    if include_output:
        event = batch[contract.ASSET, day].materialization
        if event is None:
            raise ValueError(f"{day} 缺少连板天梯物化")
        output = metadata(event.asset_materialization)
    return publications, versions, output
