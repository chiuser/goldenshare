"""Bind a reused major-index Raw file to the source revision actually published."""

import hashlib
import json
from pathlib import Path
from tempfile import gettempdir

import dagster as dg
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_major_index_mins_path,
)
from orchestrator.defs.run_contracts.major_index_mins import (
    MAJOR_INDEX_MINS_RAW_ASSET_KEYS,
    MAJOR_INDEX_MINS_SOURCE_FREQS,
    raw_scope_hash_for_partition,
)

_FREQUENCIES = dict(zip(MAJOR_INDEX_MINS_RAW_ASSET_KEYS, MAJOR_INDEX_MINS_SOURCE_FREQS, strict=True))


def _origin(instance, key, day, fields, run_id, before_id):
    if not fields.get("source_revision"):
        # A different run reused the file. Do not skip a conflicting publication
        # or require other frequencies in the original run to have succeeded.
        records = instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=dg.AssetKey(key), asset_partitions=[day], before_storage_id=before_id,
            ),
            limit=1,
        ).records
        if not records:
            return None
        record = records[0]
        fields = {
            k.removeprefix("goldenshare/"): v.value
            for k, v in record.asset_materialization.metadata.items()
        }
        if fields.get("write_mode") not in ("staged_atomic_replace", "reuse_existing"):
            return None
        run_id = record.run_id
    if not fields.get("source_revision"):
        return None
    publication_id = fields.get("source_publication_id")
    if not publication_id:
        run = instance.get_run_by_id(run_id)
        if not run:
            return None
        publication_id = run.root_run_id or run.run_id
    return publication_id, fields


def verified_major_index_reuse(instance, root, key, day, fields, run_id, *, before_id=None):
    """Read one promoted receipt and the formal file. Never publish from staging."""
    freq = _FREQUENCIES[key]
    scope = raw_scope_hash_for_partition(day, freq)
    try:
        path = raw_major_index_mins_path(root, freq, day).resolve()
        if fields.get("scope_hash") != scope or fields.get("dagster/uri") != str(path):
            return {}
        origin = _origin(instance, key, day, fields, run_id, before_id)
        if not origin:
            return {}
        publication_id, original = origin
        # Same directory keys as MinutePartitionPublication. Reading evidence
        # must not take the writer lock, create an attempt or update a receipt.
        if path.is_relative_to(DEFAULT_LAKE_ROOT):
            base = Path(DEFAULT_LAKE_STAGING_ROOT)
        elif any(path.is_relative_to(p.resolve()) for p in (Path("/private/tmp"), Path(gettempdir()))):
            base = Path(gettempdir()).resolve() / "goldenshare_minute_staging"
        else:
            return {}
        receipt_path = (
            base / "minute_partitions" / "raw_major_index_mins"
            / f"target={hashlib.sha256(str(path).encode()).hexdigest()}"
            / f"run_id={hashlib.sha256(publication_id.encode()).hexdigest()}"
            / "receipt.json"
        )
        receipt = json.loads(receipt_path.read_text())
        inputs, result = receipt["inputs"], receipt["result"]
        revision = original["source_revision"]
        if not (
            receipt["status"] == "promoted"
            and receipt["target"] == result["target_path"] == str(path) == original["dagster/uri"]
            and inputs["dataset"] == "raw_major_index_mins"
            and inputs["date"] == result["partition_key"] == original["partition_key"] == fields["partition_key"] == day
            and inputs["freq"] == int(freq[:-3])
            and inputs["source_identity"]["request"]["freq"] == result["source_freq"] == freq
            and original["source_freq"] == fields["source_freq"] == freq
            and inputs["source_identity"]["scope_hash"] == result["scope_hash"] == original["scope_hash"] == scope
            and result["source_revision"] == revision
            and result["output_row_count"] == fields["output_row_count"] == original["output_row_count"]
            and result["source_row_count"] == result["output_row_count"]
            and original.get("file_sha256", receipt["sha256"]) == receipt["sha256"]
        ):
            return {}
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != receipt["sha256"]:
                return {}
    except (OSError, KeyError, TypeError, ValueError, SQLAlchemyError):
        return {}
    return {
        "source_revision": revision,
        "source_publication_id": publication_id,
        "file_sha256": receipt["sha256"],
    }
