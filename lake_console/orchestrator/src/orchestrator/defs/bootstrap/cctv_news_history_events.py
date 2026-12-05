"""CCTV historical event dry-run and resumable publication, separate from files."""

from contextlib import ExitStack

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.event_api import EventRecordsFilter
from dagster._core.events import DagsterEventType

from orchestrator.defs.io.cctv_news import (
    FILE_FIELDS,
    CctvNewsError,
    fingerprint,
    read_record,
    save_record,
)
from orchestrator.defs.run_contracts.cctv_news import CCTV_NEWS_ASSET, CCTV_NEWS_CHECK
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    build_check_metadata,
    build_materialization_metadata,
)

_ASSET = dg.AssetKey(CCTV_NEWS_ASSET)
_CHECK = dg.AssetCheckKey(_ASSET, CCTV_NEWS_CHECK)
_FILE_HASH = "goldenshare/cctv_file_sha256"


def _materializations(instance, days):
    missing = set(days)
    found = {}
    while missing:
        result = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=_ASSET, asset_partitions=sorted(missing)),
            limit=len(missing),
        )
        for record in result.records:
            day = record.asset_materialization.partition
            if day not in missing:
                raise CctvNewsError(
                    "CCTV historical event query returned an unexpected partition"
                )
            found.setdefault(day, record)
        missing.difference_update(found)
        if not result.has_more or not result.records:
            break
    return found


def _checks(instance, days):
    storage = instance.event_log_storage
    infos = storage.get_asset_check_partition_info([_CHECK], partition_keys=list(days))
    if not infos:
        return {}
    ids = [info.latest_check_event_storage_id for info in infos]
    records = storage.get_event_records(
        EventRecordsFilter(DagsterEventType.ASSET_CHECK_EVALUATION, storage_ids=ids),
        limit=len(ids),
    )
    by_id = {record.storage_id: record for record in records}
    if set(by_id) != set(ids):
        raise CctvNewsError("CCTV historical check evidence is missing")
    return {
        info.partition_key: by_id[
            info.latest_check_event_storage_id
        ].event_log_entry.dagster_event.event_specific_data
        for info in infos
    }


def _verify_events(entries, mats, checks):
    for day, entry in entries.items():
        mat = mats.get(day)
        if mat is not None and (
            getattr(mat.asset_materialization.metadata.get(_FILE_HASH), "value", None)
            != entry["candidate"]
        ):
            raise CctvNewsError(f"Existing CCTV materialization conflicts: {day}")
        check = checks.get(day)
        if check is not None and (
            not check.passed
            or mat is None
            or check.target_materialization_data is None
            or check.target_materialization_data.storage_id != mat.storage_id
        ):
            raise CctvNewsError(f"Existing CCTV file check conflicts: {day}")


def reconcile_history_events(history, batch_id, instance, *, apply=False):
    directory = history.directory(batch_id)
    store = history.store
    with ExitStack() as stack:
        if apply:
            stack.enter_context(history._lock(batch_id))
        records = history._records(directory, batch_id)
        audit = read_record(directory / "audit.json")
        if audit is None or audit["identity"] != history._audit_identity(records):
            raise CctvNewsError("CCTV historical events require audited files")
        if any(entry["state"] == "prepared" for entry in records):
            raise CctvNewsError("Finish CCTV file delivery before reporting history")
        entries = {
            entry["day"]: entry for entry in records if entry["state"] == "committed"
        }
        for day, entry in entries.items():
            if apply:
                stack.enter_context(store.lock(day))
            if fingerprint(store.target(day)) != entry["candidate"]:
                raise CctvNewsError(
                    f"CCTV cannot report history for a changed file: {day}"
                )

        mats = _materializations(instance, entries)
        checks = _checks(instance, entries) if entries else {}
        _verify_events(entries, mats, checks)
        summary = {
            "committed_dates": len(entries),
            "pending_materializations": len(entries) - len(mats),
            "pending_checks": len(entries) - len(checks),
        }
        if not apply:
            return summary

        for day in entries.keys() - mats.keys():
            entry = entries[day]
            instance.report_runless_asset_event(
                dg.AssetMaterialization(
                    asset_key=_ASSET,
                    partition=day,
                    metadata=build_materialization_metadata(
                        uri=store.target(day),
                        row_count=entry["row_count"],
                        observed_columns=FILE_FIELDS,
                        extra_metadata={"cctv_file_sha256": entry["candidate"]},
                    ),
                )
            )
        mats = _materializations(instance, entries)
        if len(mats) != len(entries):
            raise CctvNewsError(
                "CCTV historical materializations could not be read back"
            )
        _verify_events(entries, mats, checks)

        for day, mat in sorted(mats.items()):
            if day not in checks:
                instance.report_runless_asset_event(
                    AssetCheckEvaluation(
                        asset_key=_ASSET,
                        check_name=CCTV_NEWS_CHECK,
                        partition=day,
                        passed=True,
                        blocking=True,
                        metadata=build_check_metadata(
                            check_scope=CheckScope.FILE_EXISTS,
                            file_path=store.target(day),
                        ),
                        target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                            storage_id=mat.storage_id,
                            run_id=mat.event_log_entry.run_id,
                            timestamp=mat.event_log_entry.timestamp,
                        ),
                    )
                )
            save_record(
                directory / "events" / f"{day}.json",
                {
                    "file_sha256": entries[day]["candidate"],
                    "materialization_storage_id": mat.storage_id,
                },
            )
        current = _checks(instance, entries) if entries else {}
        _verify_events(entries, mats, current)
        if len(current) != len(entries):
            raise CctvNewsError("CCTV history checks could not be read back")
        return {**summary, "reporting_complete": True}
