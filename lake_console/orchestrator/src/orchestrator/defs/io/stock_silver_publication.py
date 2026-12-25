"""Publish stock files from validated staging."""

import fcntl
import hashlib
import json
import os
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_stock_basic_path,
    silver_stock_basic_path,
    silver_stock_daily_path,
    silver_stock_identity_map_path,
    silver_stock_lifecycle_path,
)


def _check_path(path: Path) -> None:
    if ".." in path.parts:
        raise ValueError(f"Stock Silver publication rejects parent traversal: {path}")
    for component in (path, *path.parents):
        if not component.is_symlink():
            continue
        if component in (Path("/tmp"), Path("/var")) and component.resolve() == (
            Path("/private") / component.name
        ):
            continue
        raise ValueError(
            f"Stock Silver publication rejects symbolic links: {component}"
        )


def _identity(path: Path):
    _check_path(path)
    return stat_version(path)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _save_receipt(path: Path, value: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    _sync_directory(path.parent)


@contextmanager
def _writer_lock(namespace: Path):
    _check_path(namespace)
    namespace.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(
        namespace / "writer.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(descriptor)


def publish_stock_silver_file(
    *, lake_root, asset, partition, operation_id, source_paths, build, validate, history=None
) -> dict:
    """Build, validate and atomically promote one file, resuming the same Dagster run."""
    root = Path(lake_root).absolute()
    _check_path(root)
    root = root.resolve()
    if asset == "silver_stock_daily" and partition is not None:
        if date.fromisoformat(partition).isoformat() != partition:
            raise ValueError("Stock daily partition must use YYYY-MM-DD")
        target = silver_stock_daily_path(root, partition)
    elif asset == "silver_stock_identity_map" and partition is None:
        target = silver_stock_identity_map_path(root)
    elif asset == "raw_tushare_stock_basic" and partition is None:
        target = raw_stock_basic_path(root)
    elif asset == "silver_stock_basic" and partition is None:
        target = silver_stock_basic_path(root)
    elif asset == "silver_stock_lifecycle" and partition is None:
        target = silver_stock_lifecycle_path(root)
    else:
        raise ValueError("Invalid stock Silver asset or partition")
    if root == Path(DEFAULT_LAKE_ROOT):
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if not root.is_dir() or not staging.is_dir():
            raise FileNotFoundError("Formal Lake and staging must already exist")
    elif root.is_relative_to(Path(gettempdir()).resolve()):
        staging = Path(gettempdir()).resolve() / "goldenshare_stock_silver_staging"
    else:
        raise ValueError(
            "Stock Silver publication requires formal Lake or an isolated temporary root"
        )
    _check_path(staging)
    _check_path(target)
    if staging.is_relative_to(root) or root.is_relative_to(staging):
        raise ValueError("Stock Silver staging overlaps the Lake root")
    if not operation_id:
        raise ValueError(
            "Stock Silver publication requires a Dagster operation identity"
        )

    if history is not None and asset != "silver_stock_daily":
        raise ValueError("Historical repairs only support stock daily files")
    directory = stock_silver_directory(staging, asset, target, operation_id)
    source_paths = tuple(source_paths)
    if not source_paths and asset != "raw_tushare_stock_basic":
        raise FileNotFoundError("Stock Silver publication source missing")
    return _publish(
        target, directory.parent, directory, source_paths, build, validate, history
    )


def stock_silver_directory(staging, asset, target, operation_id):
    target_key = hashlib.sha256(str(target).encode()).hexdigest()
    operation_key = hashlib.sha256(operation_id.encode()).hexdigest()
    namespace = staging / "stock_silver" / asset / f"target={target_key}"
    return namespace / f"run_id={operation_key}"


def stock_receipt_matches(root, asset, target, operation_id, published) -> bool:
    """Verify the published bytes against this run's receipt after a remount."""
    if Path(root) != Path(DEFAULT_LAKE_ROOT):
        return False
    directory = stock_silver_directory(
        Path(DEFAULT_LAKE_STAGING_ROOT), asset, target, operation_id
    )
    receipt_path = directory / "receipt.json"
    try:
        _check_path(target)
        _check_path(receipt_path)
        receipt = json.loads(receipt_path.read_bytes())
        if not isinstance(receipt, dict):
            return False
        candidate = receipt.get("candidate_identity")
        device = target.stat().st_dev
        # Atomic promotion can change ctime. The published version, not the
        # staged candidate, supplies the ctime checked by the caller.
        return (
            receipt.get("status") == "promoted"
            and receipt.get("target") == str(target)
            and isinstance(candidate, list)
            and candidate[:4] == published[:4]
            and receipt.get("sha256") == _digest(target)
            and target.stat().st_dev == device
        )
    except (OSError, ValueError):
        return False


def _publish(target, namespace, directory, source_paths, build, validate, history=None):
    with _writer_lock(namespace):
        _check_path(directory)
        directory.mkdir(exist_ok=True)
        receipt_path = directory / "receipt.json"
        _check_path(receipt_path)
        before = _identity(target)
        receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else None
        if history is not None:
            if before is None:
                raise FileNotFoundError(target)
            if receipt:
                completed = history.completed(receipt, target, before)
                if completed:
                    if receipt["status"] == "promoting":
                        _sync_directory(target.parent)
                        receipt.update(status="promoted", after=before)
                        _save_receipt(receipt_path, receipt)
                    return receipt["result"]
                if receipt["before"] != before:
                    raise ValueError("Stock Silver publication target changed")
                source_paths = history.resume_paths(source_paths, receipt)
        sources = {str(path): _identity(path) for path in source_paths}
        if any(value is None for value in sources.values()):
            raise FileNotFoundError("Stock Silver publication source missing")
        if history is not None and history.preview_versions:
            actual = {str(target): before, **sources}
            if any(actual.get(p) != v for p, v in history.preview_versions.items()):
                raise ValueError("Stock Silver inputs changed since preview")
        if history is not None and receipt and receipt["sources"] != sources:
            history.compare_projection(receipt, sources)
            _save_receipt(directory / f"superseded-{uuid4().hex}.json", receipt)
            receipt = None
        if receipt is not None:
            if receipt["sources"] != sources or receipt["target"] != str(target):
                raise ValueError("Stock Silver publication inputs changed")
            if (
                receipt["status"] in {"promoting", "promoted"}
                and before is not None
                and before[:4] == receipt["candidate_identity"][:4]
                and _digest(target) == receipt["sha256"]
            ):
                _sync_directory(target.parent)
                receipt["status"] = "promoted"
                _save_receipt(receipt_path, receipt)
                return receipt["result"]
            if receipt["status"] == "promoted" or receipt["before"] != before:
                raise ValueError("Stock Silver publication target changed")

        fresh = receipt is None or receipt["status"] == "building"
        if fresh:
            if shutil.disk_usage(directory).free < sum(
                item[2] for item in sources.values()
            ):
                raise OSError("Insufficient free space for stock Silver staging")
            candidate = directory / f"attempt={uuid4().hex}" / "part-000.parquet"
            candidate.parent.mkdir()
            target.parent.mkdir(parents=True, exist_ok=True)
            if candidate.parent.stat().st_dev != target.parent.stat().st_dev:
                raise OSError(
                    "Stock Silver candidate and target must share a filesystem"
                )
            receipt = {
                "target": str(target),
                "sources": sources,
                "before": before,
                "candidate": str(candidate),
                "status": "building",
            }
            if history is not None:
                receipt["history"] = history.prepare(sources)
            _save_receipt(receipt_path, receipt)
            result = build(candidate)
            if history is None or not result["equivalent"]:
                validate(candidate)
            if history is not None:
                history.freeze_sources(receipt)
                if result["equivalent"]:
                    if (_identity(target) != before or
                            any(_identity(Path(p)) != v for p, v in sources.items())):
                        raise ValueError("Equivalent file or input changed")
                    receipt.update(status="equivalent", result=result, after=before)
                    _save_receipt(receipt_path, receipt)
                    return result
            if history is not None and _identity(candidate) != history.candidate_version:
                raise ValueError("Stock Silver candidate changed after validation")
            with candidate.open("rb") as stream:
                os.fsync(stream.fileno())
            receipt.update(
                status="validated",
                candidate_identity=history.candidate_version if history is not None else _identity(candidate),
                sha256=_digest(candidate),
                result=result,
            )
            _save_receipt(receipt_path, receipt)
        elif receipt["status"] not in {"validated", "promoting"}:
            raise ValueError("Unknown stock Silver publication status")

        candidate = Path(receipt["candidate"])
        if not candidate.is_relative_to(directory):
            raise ValueError("Stock Silver candidate escaped its operation directory")
        _check_path(candidate)
        if (
            _identity(candidate) != receipt["candidate_identity"]
            or ((history is None or not fresh) and _digest(candidate) != receipt["sha256"])
        ):
            raise ValueError("Stock Silver candidate changed or disappeared")
        if history is None and any(_identity(Path(p)) != v for p, v in sources.items()):
            raise ValueError("Stock Silver publication inputs changed")
        if _identity(target) != receipt["before"]:
            raise ValueError("Stock Silver publication target changed")
        if candidate.stat().st_dev != target.parent.stat().st_dev:
            raise OSError("Stock Silver candidate and target must share a filesystem")
        receipt["status"] = "promoting"
        _save_receipt(receipt_path, receipt)
        if history is not None:
            history.before_replace(receipt)
            if _identity(candidate) != receipt["candidate_identity"] or _identity(target) != before:
                raise ValueError("Stock Silver publication candidate or target changed")
        os.replace(candidate, target)
        _sync_directory(target.parent)
        if _digest(target) != receipt["sha256"]:
            raise ValueError("Stock Silver publication readback mismatch")
        if history is not None:
            receipt["after"] = _identity(target)
            if receipt["after"] is None or receipt["after"][:4] != receipt["candidate_identity"][:4]:
                raise ValueError("Stock Silver publication identity mismatch")
        receipt["status"] = "promoted"
        _save_receipt(receipt_path, receipt)
        return receipt["result"]
