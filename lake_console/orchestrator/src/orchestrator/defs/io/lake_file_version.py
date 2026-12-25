"""File identities written to Lake publication receipts and Dagster evidence."""

import ctypes
import hashlib
import os
import stat
import struct
from functools import cache
from pathlib import Path
from uuid import UUID

from orchestrator.defs.paths import DEFAULT_LAKE_ROOT

VOLUME = Path(DEFAULT_LAKE_ROOT).parent
_UUID_TAG = 1 << 128


@cache
def _getattrlist():
    # Cache the libc function, never the identity of a mounted disk.
    fn = ctypes.CDLL(None, use_errno=True).getattrlist
    fn.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_ulong,
    ]
    fn.restype = ctypes.c_int
    return fn


def _volume_uuid(mount: Path) -> UUID:
    # Darwin sys/attr.h: ATTR_BIT_MAP_COUNT, ATTR_VOL_INFO | ATTR_VOL_UUID.
    if not mount.is_mount():
        raise OSError(f"数据卷未挂载 {mount}")
    attrs = struct.pack("=HH5I", 5, 0, 0, 0x80000000 | 0x00040000, 0, 0, 0)
    result = ctypes.create_string_buffer(20)
    if _getattrlist()(os.fsencode(mount), attrs, result, len(result), 0):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(mount))
    length, raw = struct.unpack("=I16s", result.raw)
    if length != len(result) or not any(raw):
        raise OSError(f"无法确认数据卷 UUID {mount}")
    return UUID(bytes=raw)


def _volume_device(path, device):
    if not Path(path).is_relative_to(VOLUME):
        return device
    if VOLUME.stat().st_dev != device or VOLUME.is_symlink():
        raise OSError(f"文件不在指定数据卷上 {path}")
    return _UUID_TAG | _volume_uuid(VOLUME).int


def volume_identity(path, info):
    return _volume_device(path, info.st_dev)


def persistent_version(path, observed):
    """Convert an in-process stat tuple only when recording a durable reference."""
    return (_volume_device(path, observed[0]), *observed[1:])


def version_from_stat(path, info):
    return [
        volume_identity(path, info),
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    ]


def stat_version(path):
    try:
        info = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return version_from_stat(path, info) if stat.S_ISREG(info.st_mode) else None


def legacy_candidate(published, current):
    """Only a legacy device number can be superseded by independent evidence."""
    return (
        isinstance(published, list)
        and isinstance(current, list)
        and len(published) == len(current) == 5
        and all(type(n) is int for n in (*published, *current))
        and 0 <= published[0] < 1 << 32
        and published[0] != current[0]
        and published[1:] == current[1:]
    )


def matches_file(path, published, current, digest, *, cache=None, require_digest=False):
    """Verify an old device number against the exact published file's SHA-256."""
    if current is None:
        return False
    if published == current:
        if not require_digest:
            return True
    elif not legacy_candidate(published, current):
        return False
    if not isinstance(digest, str) or len(digest) != 64:
        return False
    path = Path(path)
    key = path, tuple(current), digest
    try:
        before = path.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or version_from_stat(path, before) != current
        ):
            return False
        if cache is not None and cache.get(key) == before.st_dev:
            return True
        if any(parent.is_symlink() for parent in path.parents):
            return False
        with path.open("rb") as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                return False
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        after = path.lstat()
        if (
            actual != digest
            or before.st_dev != after.st_dev
            or version_from_stat(path, after) != current
        ):
            return False
    except OSError:
        return False
    if cache is not None:
        cache[key] = after.st_dev
    return True
