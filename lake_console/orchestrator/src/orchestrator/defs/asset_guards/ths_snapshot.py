"""Same-day materializations, file versions and native checks for THS snapshots."""

import dagster as dg

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.io.lake_file_version import matches_file
from orchestrator.defs.paths import silver_ths_index_path
from orchestrator.defs.run_contracts import ths_index


def checked_delivery(instance, day, checks):
    """None means absent, False means partial or stale, True means all checks passed."""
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
            or getattr(metadata.get("goldenshare/as_of_trade_date"), "value", None) != day
            or not matches_file(
                path, getattr(metadata.get("goldenshare/audit_file_version"), "value", None),
                version, getattr(metadata.get("goldenshare/file_sha256"), "value", None),
            )
        ):
            return False
        observed = True
    return len(results) == len(checks) if observed else None


def index_ready(instance, root, day):
    key = dg.AssetCheckKey(dg.AssetKey(ths_index.SILVER_ASSET), ths_index.SILVER_CHECK)
    return (
        checked_delivery(instance, day, {key: silver_ths_index_path(root, day)}) is True
    )
