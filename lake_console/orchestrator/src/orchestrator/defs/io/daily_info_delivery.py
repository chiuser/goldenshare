"""Batch queries for the latest daily_info publication and its two checks."""

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_ASSET,
    DAILY_INFO_CHECKS,
    DAILY_INFO_JOB,
)
from orchestrator.defs.io.daily_info_raw import daily_info_evidence, daily_info_sha256
from orchestrator.defs.paths import raw_daily_info_path
from orchestrator.defs.source_readiness.daily_info import daily_info_delivery_complete

DAILY_INFO_ASSET_KEY = dg.AssetKey(DAILY_INFO_ASSET)
_CHECK_KEYS = [
    dg.AssetCheckKey(DAILY_INFO_ASSET_KEY, check) for check in DAILY_INFO_CHECKS
]


def daily_info_latest_materializations(instance, dates):
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        DAILY_INFO_ASSET_KEY,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(dates),
    )
    if not ids:
        return {}
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=DAILY_INFO_ASSET_KEY, storage_ids=list(ids.values())
        ),
        limit=len(ids),
    ).records
    return {record.partition_key: record for record in records}


def _matches_published_file(path, day, evidence):
    if (
        evidence.get("target") != str(path)
        or evidence.get("trade_date") != day
        or not evidence.get("file_sha256")
        or not daily_info_delivery_complete(day, evidence)
    ):
        return False
    stat = path.stat()
    return (stat.st_size, stat.st_mtime_ns) == (
        evidence.get("file_size"),
        evidence.get("file_mtime_ns"),
    ) or daily_info_sha256(path) == evidence["file_sha256"]


def daily_info_delivery_states(instance, root, dates, registered):
    """Return ready, pending and conflicting dates with a single batched check read."""
    events = daily_info_latest_materializations(instance, dates)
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
        path = raw_daily_info_path(root, day)
        event = events.get(day)
        if event is None and not path.exists():
            pending.append(day)
        elif (
            day in registered
            and path.is_file()
            and event is not None
            and checks[day] == set(DAILY_INFO_CHECKS)
            and _matches_published_file(path, day, daily_info_evidence(event))
        ):
            ready.append(day)
        else:
            conflicts.append(day)
    return tuple(ready), tuple(pending), tuple(conflicts)


def latest_daily_info_run_status(instance, day):
    runs = instance.get_runs(
        filters=dg.RunsFilter(job_name=DAILY_INFO_JOB, tags={PARTITION_NAME_TAG: day}),
        limit=1,
    )
    return runs[0].status if runs else None
