"""Publication versions, independent evidence, and live device checks."""

import ast
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import dagster as dg
import pytest
from dagster._serdes import deserialize_value, serialize_value

from orchestrator.defs.checks.daily_audit_coverage import minute_file_batch_version
from orchestrator.defs.daily_data_audit import summary
from orchestrator.defs.io import (
    adj_factor_silver_publication,
    index_daily_writer,
    index_global_writer,
    minute_partition_writer,
    stk_mins_qfq_publication,
    stock_period_raw,
)
from orchestrator.defs.io import (
    lake_file_version as files,
)


def test_native_volume_attribute():
    if sys.platform == "darwin":
        assert files._volume_uuid(Path("/")).int > 0


def change_device(monkeypatch, root, device):
    original = Path.stat

    def observed(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if not path.is_relative_to(root):
            return info
        attrs = {
            name: getattr(info, name) for name in dir(info) if name.startswith("st_")
        }
        attrs["st_dev"] = device
        return SimpleNamespace(**attrs)

    monkeypatch.setattr(Path, "stat", observed)


def test_same_volume_new_device_receipts_batch_and_dagster(
    tmp_path, monkeypatch, remount_lake
):
    path = tmp_path / "quote.parquet"
    path.write_bytes(b"quote")
    info = path.stat()
    remount_lake(tmp_path, 123)
    expected = [(1 << 128) + 123, info.st_ino, 5, info.st_mtime_ns, info.st_ctime_ns]
    batch = minute_file_batch_version([(path, expected)])
    with monkeypatch.context() as changed:
        change_device(changed, tmp_path, info.st_dev + 1)
        for reader in (
            files.stat_version,
            stock_period_raw.file_version,
            index_daily_writer._identity,
            index_global_writer._identity,
            minute_partition_writer._stat,
            stk_mins_qfq_publication._identity,
        ):
            assert reader(path) == expected
        assert (
            adj_factor_silver_publication.file_identity(path)["device"] == expected[0]
        )
        assert minute_file_batch_version([(path, files.stat_version(path))]) == batch
        event = dg.AssetMaterialization(
            "silver_stock_daily", metadata={"version": files.stat_version(path)}
        )
        assert (
            deserialize_value(serialize_value(event)).metadata["version"].value
            == expected
        )
    remount_lake(tmp_path, 124)
    current = files.stat_version(path)
    assert current[0] == (1 << 128) + 124
    assert minute_file_batch_version([(path, current)]) != batch
    assert not files.matches_file(
        path, expected, current, hashlib.sha256(b"quote").hexdigest()
    )


def test_only_old_device_can_be_proved(tmp_path, remount_lake, monkeypatch):
    path = tmp_path / "quote"
    path.write_bytes(b"original")
    published = files.stat_version(path)
    digest = hashlib.sha256(b"original").hexdigest()
    remount_lake(tmp_path)
    current = files.stat_version(path)
    reads = []
    original = hashlib.file_digest

    def count(stream, name):
        reads.append(stream.name)
        return original(stream, name)

    monkeypatch.setattr(hashlib, "file_digest", count)
    assert files.matches_file(path, current, current, None)
    for bad in (
        None,
        [],
        published[:-1],
        ["1", *published[1:]],
        [1 << 48, *published[1:]],
    ):
        assert not files.matches_file(path, bad, current, digest)
    for i in range(1, 5):
        changed = list(published)
        changed[i] += 1
        assert not files.matches_file(path, changed, current, digest)
    assert not files.matches_file(path, published, current, None)
    assert not reads
    cache = {}
    assert files.matches_file(path, published, current, digest, cache=cache)
    assert files.matches_file(path, published, current, digest, cache=cache)
    assert reads == [str(path)]
    assert not files.matches_file(path, published, current, "0" * 64, cache=cache)
    link = tmp_path / "link"
    link.symlink_to(path)
    assert not files.matches_file(link, published, current, digest)
    replacement = tmp_path / "next"
    replacement.write_bytes(b"original")
    replacement.replace(path)
    assert not files.matches_file(path, published, current, digest, cache=cache)
    assert not files.matches_file(path, published, files.stat_version(path), digest)


def test_change_during_digest_never_cached(tmp_path, remount_lake, monkeypatch):
    path = tmp_path / "quote"
    path.write_bytes(b"original")
    published = files.stat_version(path)
    remount_lake(tmp_path)
    current = files.stat_version(path)
    original = hashlib.file_digest

    def change(stream, name):
        result = original(stream, name)
        path.write_bytes(b"new")
        return result

    monkeypatch.setattr(hashlib, "file_digest", change)
    cache = {}
    assert not files.matches_file(
        path, published, current, hashlib.sha256(b"original").hexdigest(), cache=cache
    )
    assert not cache


def test_bad_mount_is_not_a_valid_device(tmp_path, monkeypatch, remount_lake):
    remount_lake(tmp_path)
    with pytest.raises(OSError):
        files.volume_identity(
            tmp_path, SimpleNamespace(st_dev=tmp_path.stat().st_dev + 1)
        )
    monkeypatch.setattr(
        files, "_volume_uuid", lambda _: (_ for _ in ()).throw(OSError("unmounted"))
    )
    with pytest.raises(OSError, match="unmounted"):
        files.volume_identity(tmp_path, tmp_path.stat())


@pytest.mark.parametrize("key", ["silver_stock_lifecycle", "silver_namechange"])
def test_snapshot_references_the_checked_event_and_projection(key):
    # Dagster input-event pointers identify the upstream publication, not a later snapshot.
    record = SimpleNamespace(tags={f"dagster/input_event_pointer/{key}": "701"})
    evidence = SimpleNamespace(
        materialization=SimpleNamespace(asset_materialization=record)
    )
    source = {
        "version": {
            "target_version": "[12,9,10,11,12]",
            "rule_version": "stock_snapshot_projection_v1",
        },
        "completeness": {
            "status": "complete",
            "evidence": [{"type": "materialization", "record_id": 701}],
        },
    }
    coverage = {"missing_count": 0, "extra_count": 0}

    def matches(value="[13,9,10,11,12]"):
        return summary._stock_snapshot_input_matches(
            key, value, {key: source}, evidence, coverage
        )

    assert matches()
    assert not matches("[13,9,10,11,13]")
    assert not matches("invalid")
    coverage["extra_count"] = 1
    assert not matches()
    coverage["extra_count"] = 0
    source["completeness"]["status"] = "pending"
    assert not matches()
    source["completeness"]["status"] = "complete"
    record.tags[f"dagster/input_event_pointer/{key}"] = "702"
    assert not matches()
    record.tags.clear()
    assert not matches()


def test_receipt_producers_use_volume_identity_and_live_promotion_guards():
    # Keep the known cross-process constructors separate from live os.replace checks.
    root = Path(files.__file__).resolve().parents[1]
    for relative, name in (
        ("io/index_daily_writer", "_identity"),
        ("io/index_global_writer", "_identity"),
        ("io/minute_partition_writer", "_stat"),
        ("io/stk_mins_qfq_publication", "_identity"),
        ("io/stock_period_raw", "file_version"),
        ("io/adj_factor_silver_publication", "file_identity"),
        ("bootstrap/stk_mins_gap_recovery_raw", "fingerprint"),
        ("stock_suspend_confirmed_contract", "suspend_file_identity"),
        ("io/dc_concept_classification_publication", "_file_identity"),
    ):
        module = ast.parse((root / (relative + ".py")).read_text())
        fn = next(
            n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == name
        )
        assert any(
            isinstance(n, ast.Name) and n.id in {"version_from_stat", "volume_identity"}
            for n in ast.walk(fn)
        ), relative
        assert not any(
            isinstance(n, ast.Attribute) and n.attr == "st_dev" for n in ast.walk(fn)
        ), relative
    for relative in (
        "index_basic_publication",
        "index_daily_writer",
        "minute_partition_writer",
    ):
        module = ast.parse((root / "io" / (relative + ".py")).read_text())
        assert any(
            isinstance(n, ast.Compare)
            and isinstance(n.ops[0], ast.NotEq)
            and all(
                isinstance(v, ast.Attribute) and v.attr == "st_dev"
                for v in [n.left, *n.comparators]
            )
            for n in ast.walk(module)
        ), relative


def test_requested_moneyflow_uses_only_pinned_raw(tmp_path, remount_lake):
    from orchestrator.defs.checks.daily_audit_coverage import (
        TARGET_VERSION_TAG,
        version_string,
    )
    from orchestrator.defs.checks.moneyflow_daily import _requested_dc_publication

    path = tmp_path / "moneyflow_dc"
    path.write_bytes(b"raw")
    published = files.stat_version(path)
    remount_lake(tmp_path)
    current = files.stat_version(path)
    key = dg.AssetKey("raw_tushare_moneyflow_dc")
    day = "2026-12-24"
    fields = {
        "goldenshare/file_sha256": hashlib.sha256(b"raw").hexdigest(),
        "goldenshare/audit_file_version": published,
    }

    def fetch(filt, limit):
        assert filt.asset_key == key and filt.asset_partitions == [day] and limit == 1
        event = dg.AssetMaterialization(key, partition=day, metadata=fields)
        return SimpleNamespace(records=[SimpleNamespace(asset_materialization=event)])

    context = SimpleNamespace(
        instance=SimpleNamespace(fetch_materializations=fetch),
        run=SimpleNamespace(tags={TARGET_VERSION_TAG: version_string(published)}),
    )
    assert _requested_dc_publication(context, path, day, current) == published
    fields["goldenshare/file_sha256"] = "0" * 64
    assert _requested_dc_publication(context, path, day, current) is None
    fields["goldenshare/file_sha256"] = hashlib.sha256(b"raw").hexdigest()
    context.run.tags[TARGET_VERSION_TAG] = "[1,2,3,4,5]"
    assert _requested_dc_publication(context, path, day, current) is None
