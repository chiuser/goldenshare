"""Separate dry-run and idempotent event registration for published news days."""

from contextlib import ExitStack

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.event_api import EventRecordsFilter
from dagster._core.events import DagsterEventType

from orchestrator.defs.io.major_news import (
    FILE_FIELDS,
    MajorNewsError,
    fingerprint,
    save_record,
)
from orchestrator.defs.run_contracts.major_news import (
    MAJOR_NEWS_ASSET,
    MAJOR_NEWS_CHECK,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    build_check_metadata,
    build_materialization_metadata,
)

ASSET_KEY = dg.AssetKey(MAJOR_NEWS_ASSET)
_CHECK = dg.AssetCheckKey(ASSET_KEY, MAJOR_NEWS_CHECK)
_HASH = "goldenshare/major_news_file_sha256"


def _observed(instance, day, digest):
    materials = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=ASSET_KEY, asset_partitions=[day]),
        limit=1,
    ).records
    material = materials[0] if materials else None
    if (
        material
        and getattr(material.asset_materialization.metadata.get(_HASH), "value", None)
        != digest
    ):
        raise MajorNewsError(f"Existing major news materialization differs: {day}")
    storage = instance.event_log_storage
    infos = storage.get_asset_check_partition_info([_CHECK], partition_keys=[day])
    if not infos:
        return material, None
    records = storage.get_event_records(
        EventRecordsFilter(
            DagsterEventType.ASSET_CHECK_EVALUATION,
            storage_ids=[infos[0].latest_check_event_storage_id],
        ),
        limit=1,
    )
    if len(records) != 1:
        raise MajorNewsError(f"Existing major news check is missing: {day}")
    evaluation = records[0].event_log_entry.dagster_event.event_specific_data
    target = evaluation.target_materialization_data
    if (
        not evaluation.passed
        or not target
        or not material
        or target.storage_id != material.storage_id
    ):
        raise MajorNewsError(f"Existing major news file check differs: {day}")
    return material, evaluation


def reconcile_history_events(history, day, instance, *, apply=False):
    with ExitStack() as locks:
        if apply:
            locks.enter_context(history.lock(day))
            locks.enter_context(history.store.lock(day))
        record = history.verified_record(day)
        if record["state"] == "prepared":
            raise MajorNewsError(
                "Deliver the major news file before registering events"
            )
        if record["state"] == "missing":
            return {"day": day, "gap": True}
        target = history.store.target(day)
        digest = record["candidate"] or record["before"]
        if fingerprint(target) != digest:
            raise MajorNewsError(f"Major news event target changed: {day}")
        material, evaluation = _observed(instance, day, digest)
        result = {
            "day": day,
            "pending_materialization": material is None,
            "pending_check": evaluation is None,
        }
        if not apply:
            return result
        if material is None:
            instance.report_runless_asset_event(
                dg.AssetMaterialization(
                    asset_key=ASSET_KEY,
                    partition=day,
                    metadata=build_materialization_metadata(
                        uri=target,
                        row_count=record["rows"],
                        observed_columns=FILE_FIELDS,
                        extra_metadata={"major_news_file_sha256": digest},
                    ),
                )
            )
            material, evaluation = _observed(instance, day, digest)
            if material is None:
                raise MajorNewsError(
                    f"Major news historical materialization could not be read back: {day}"
                )
        if evaluation is None:
            instance.report_runless_asset_event(
                AssetCheckEvaluation(
                    asset_key=ASSET_KEY,
                    check_name=MAJOR_NEWS_CHECK,
                    partition=day,
                    passed=True,
                    blocking=True,
                    metadata=build_check_metadata(
                        check_scope=CheckScope.FILE_EXISTS, file_path=target
                    ),
                    target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                        storage_id=material.storage_id,
                        run_id=material.event_log_entry.run_id,
                        timestamp=material.event_log_entry.timestamp,
                    ),
                )
            )
            _, evaluation = _observed(instance, day, digest)
            if evaluation is None:
                raise MajorNewsError(
                    f"Major news historical file check could not be read back: {day}"
                )
        save_record(
            history.directory(day) / "events.json",
            {"sha256": digest, "materialization_id": material.storage_id},
        )
        return {**result, "reporting_complete": True}
