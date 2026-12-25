"""Read ETF share-size file and Dagster delivery evidence in batches."""

from collections.abc import Sequence
from pathlib import Path

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    ETF_SHARE_SIZE_JOB,
)
from orchestrator.defs.io.lake_file_version import matches_file
from orchestrator.defs.paths import raw_etf_share_size_path

_ASSET = dg.AssetKey(ETF_SHARE_SIZE_ASSET)
_CHECKS = [dg.AssetCheckKey(_ASSET, name) for name in ETF_SHARE_SIZE_CHECKS]


def etf_share_size_delivery_states(
    instance: dg.DagsterInstance, lake_root: Path, days: Sequence[str]
) -> dict[str, str]:
    if not days:
        return {}
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        _ASSET,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(days),
    )
    materializations = {}
    checks = {}
    if ids:
        records = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=_ASSET, storage_ids=list(ids.values())),
            limit=len(ids),
        ).records
        materializations = {record.partition_key: record for record in records}
        for info in instance.event_log_storage.get_asset_check_partition_info(
            _CHECKS, partition_keys=list(ids)
        ):
            event = materializations.get(info.partition_key)
            if (
                event is not None
                and info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id == event.storage_id
                and info.latest_planned_run_id == event.run_id
            ):
                checks.setdefault(info.partition_key, set()).add(info.check_key)
    states = {}
    for day in days:
        path = raw_etf_share_size_path(lake_root, day)
        version = stat_version(path)
        event = materializations.get(day)
        if event is not None and checks.get(day) == set(_CHECKS):
            metadata = event.asset_materialization.metadata
            recorded = metadata.get("goldenshare/audit_file_version")
            uri = metadata.get("dagster/uri")
            if (
                version is not None
                and recorded
                and uri
                and uri.value == str(path)
                and matches_file(
                    path, recorded.value, version,
                    getattr(metadata.get("goldenshare/file_sha256"), "value", None),
                )
            ):
                states[day] = "ready"
                continue
        states[day] = "conflict" if path.exists() or day in ids else "missing"
    return states


def latest_etf_share_size_run(
    instance: dg.DagsterInstance,
    day: str,
    *,
    statuses: Sequence[dg.DagsterRunStatus] | None = None,
) -> dg.DagsterRun | None:
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=ETF_SHARE_SIZE_JOB,
            tags={PARTITION_NAME_TAG: day},
            statuses=list(statuses) if statuses is not None else None,
        ),
        limit=1,
    )
    return runs[0] if runs else None
