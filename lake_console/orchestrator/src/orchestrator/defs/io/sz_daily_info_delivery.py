"""Batch queries for the latest sz_daily_info publication and its two checks."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.io.sz_daily_info_raw import (
    sz_daily_info_evidence,
    sz_daily_info_sha256,
)
from orchestrator.defs.paths import raw_sz_daily_info_path
from orchestrator.defs.source_readiness.sz_daily_info import (
    sz_daily_info_delivery_complete,
)
from orchestrator.defs.sz_daily_info_contract import (
    SZ_DAILY_INFO_ASSET,
    SZ_DAILY_INFO_CHECKS,
    SZ_DAILY_INFO_JOB,
)

SZ_DAILY_INFO_ASSET_KEY = dg.AssetKey(SZ_DAILY_INFO_ASSET)
_CHECK_KEYS = [
    dg.AssetCheckKey(SZ_DAILY_INFO_ASSET_KEY, check) for check in SZ_DAILY_INFO_CHECKS
]


def sz_daily_info_latest_materializations(instance, dates):
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        SZ_DAILY_INFO_ASSET_KEY,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(dates),
    )
    if not ids:
        return {}
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=SZ_DAILY_INFO_ASSET_KEY, storage_ids=list(ids.values())
        ),
        limit=len(ids),
    ).records
    return {record.partition_key: record for record in records}


def _matches_published_file(path, day, evidence):
    if (
        evidence.get("target") != str(path)
        or evidence.get("trade_date") != day
        or not evidence.get("file_sha256")
        or not sz_daily_info_delivery_complete(day, evidence)
    ):
        return False
    stat = path.stat()
    return (stat.st_size, stat.st_mtime_ns) == (
        evidence.get("file_size"),
        evidence.get("file_mtime_ns"),
    ) or sz_daily_info_sha256(path) == evidence["file_sha256"]


def sz_daily_info_delivery_states(instance, root, dates, registered):
    """Return ready, pending and conflicting dates with a single batched check read."""
    events = sz_daily_info_latest_materializations(instance, dates)
    checks = {day: set() for day in events}
    if events:
        for info in instance.event_log_storage.get_asset_check_partition_info(
            _CHECK_KEYS,
            partition_keys=list(events),
        ):
            if (
                info.latest_execution_status is not None
                and info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id
                == events[info.partition_key].storage_id
            ):
                checks[info.partition_key].add(info.check_key.name)

    ready, pending, conflicts = [], [], []
    for day in dates:
        path = raw_sz_daily_info_path(root, day)
        event = events.get(day)
        if event is None and not path.exists():
            pending.append(day)
        elif (
            day in registered
            and path.is_file()
            and event is not None
            and checks[day] == set(SZ_DAILY_INFO_CHECKS)
            and _matches_published_file(path, day, sz_daily_info_evidence(event))
        ):
            ready.append(day)
        else:
            conflicts.append(day)
    return tuple(ready), tuple(pending), tuple(conflicts)


def latest_sz_daily_info_run_status(instance, day):
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=SZ_DAILY_INFO_JOB, tags={PARTITION_NAME_TAG: day}
        ),
        limit=1,
    )
    return runs[0].status if runs else None
