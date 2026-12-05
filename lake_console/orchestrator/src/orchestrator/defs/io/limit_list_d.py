"""Validate daily Tushare limit events and publish their lake partitions."""

import fcntl
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile

from orchestrator.defs.duckdb_connection import (
    DEFAULT_DUCKDB_CONNECTION_SETTINGS,
    connect_configured_duckdb,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_limit_list_d_path,
    silver_limit_list_d_path,
)
from orchestrator.defs.run_contracts.limit_list_d import (
    EVENT_TYPES,
    FIELDS,
    FIRST_DAY,
    RAW_TYPES,
    SILVER_TYPES,
)
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
)


class LimitListError(ValueError):
    pass


class LimitListPending(LimitListError):
    """A valid, structurally complete response returned no events for the day."""


def trade_day(day: str) -> date:
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day or day < FIRST_DAY:
        raise LimitListError(f"每日涨跌停名单日期超出约定范围：{day}")
    return parsed


def check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError("每日涨跌停名单任务已取消")


def _fits(value, kind):
    if value is None:
        return True
    if kind == "VARCHAR":
        return type(value) is str
    if kind == "INTEGER":
        return type(value) is int and -(2**31) <= value < 2**31
    precision, scale = map(
        int, kind.removeprefix("DECIMAL(").removesuffix(")").split(",")
    )
    return (
        type(value) in (int, Decimal)
        and Decimal(value).is_finite()
        and abs(value) < 10 ** (precision - scale)
        and Decimal(value) == Decimal(value).quantize(Decimal(1).scaleb(-scale))
    )


def validated_rows(day, result):
    if not result.termination.all_scopes_complete or not result.observed_field_sets:
        raise LimitListError(f"{day} 每日涨跌停名单分页未完整结束")
    expected_fields = set(FIELDS)
    if any(
        len(fields) != len(FIELDS) or set(fields) != expected_fields
        for fields in result.observed_field_sets
    ):
        raise LimitListError(f"{day} 每日涨跌停名单响应缺少合同字段")

    compact = trade_day(day).strftime("%Y%m%d")
    keys = set()
    rows = []
    for record in result.records:
        row = record.as_mapping()
        code, event = row["ts_code"], row["limit"]
        if (
            row["trade_date"] != compact
            or not isinstance(code, str)
            or not code.strip()
            or event not in EVENT_TYPES
        ):
            raise LimitListError(
                f"{day} 每日涨跌停名单日期、证券或事件类型无效：{code} {event}"
            )
        key = (code, event)
        if key in keys:
            raise LimitListError(f"{day} 每日涨跌停名单重复事件键：{code} {event}")
        for field, kind in zip(FIELDS, RAW_TYPES, strict=True):
            if not _fits(row[field], kind):
                raise LimitListError(f"{day} {code} {event} 字段无法无损写入：{field}")
        keys.add(key)
        rows.append({field: row[field] for field in FIELDS})
    if not rows:
        raise LimitListPending(f"{day} 每日涨跌停名单待发布：U/D/Z 合计零行")
    return rows


def download_day(
    day,
    *,
    cancelled=lambda: False,
    progress=None,
    downloader_factory=TushareDownloader.load,
):
    trade_day(day)
    check_cancelled(cancelled)
    task = DownloadTask("limit_list_d", DownloadMode.BY_POINT, points=(day,))
    with downloader_factory().download(
        task, control=DownloadControl(is_cancelled=cancelled), on_progress=progress
    ) as stream:
        result = next(iter(stream))
        return validated_rows(day, result), result.statistics


KEY_ORDER = 'ts_code, "limit"'
RAW_SCHEMA = ", ".join(
    f'"{field}" {kind}' for field, kind in zip(FIELDS, RAW_TYPES, strict=True)
)
SILVER_PROJECTION = "strptime(trade_date, '%Y%m%d')::DATE AS trade_date, " + ", ".join(
    f'"{field}"' for field in FIELDS[1:]
)


def safe_path(path):
    if path.resolve() != path:
        raise LimitListError(f"每日涨跌停名单路径含符号链接：{path}")
    return path


def fingerprint(path):
    if not safe_path(path).exists():
        return None
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_file(candidate, target):
    safe_path(candidate)
    safe_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if candidate.stat().st_dev != target.parent.stat().st_dev:
        raise LimitListError("每日涨跌停名单候选和目标不在同一设备")
    _sync(candidate)
    os.replace(candidate, target)
    _sync(target.parent)


def save_record(path, data):
    safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, sort_keys=True)
        replace_file(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def read_partition(db, path):
    return db.read_parquet(str(safe_path(path)), hive_partitioning=False)


def audit_file(db, path, day, layer, *, raw_path=None):
    parsed = trade_day(day)
    rel = read_partition(db, path)
    types = RAW_TYPES if layer == "raw" else SILVER_TYPES
    if tuple(rel.columns) != FIELDS or tuple(map(str, rel.types)) != types:
        raise LimitListError(f"{day} 每日涨跌停名单 {layer} 字段或物理类型错误")
    literal = f"'{parsed:%Y%m%d}'" if layer == "raw" else f"DATE '{parsed.isoformat()}'"
    rows, distinct, invalid, up, down, broken = rel.aggregate(
        'count(*), count(DISTINCT (ts_code, "limit")), '
        f"count(*) FILTER (WHERE trade_date IS DISTINCT FROM {literal} "
        """OR ts_code IS NULL OR trim(ts_code) = '' OR "limit" IS NULL OR "limit" NOT IN ('U','D','Z')), """
        """count(*) FILTER (WHERE "limit"='U'), count(*) FILTER (WHERE "limit"='D'), """
        """count(*) FILTER (WHERE "limit"='Z')"""
    ).fetchone()
    if not rows or rows != distinct or invalid:
        raise LimitListError(
            f"{day} 每日涨跌停名单 {layer} 日期、事件键、分类或行数错误"
        )
    if layer == "silver":
        audit_file(db, raw_path, day, "raw")
        raw = read_partition(db, raw_path).project(SILVER_PROJECTION)
        if rel.except_(raw).limit(1).fetchone() or raw.except_(rel).limit(1).fetchone():
            raise LimitListError(f"{day} 每日涨跌停名单 Silver 与 Raw 的字段值不一致")
    return {"rows": rows, "up": up, "down": down, "broken": broken}


def write_source(db, rows, path):
    rel = db.sql(
        f"SELECT r.* FROM (SELECT unnest(?::STRUCT({RAW_SCHEMA})[]) AS r)",
        params=[rows],
    )
    rel.order(KEY_ORDER).write_parquet(str(safe_path(path)))


class LimitListStore:
    def __init__(self, root):
        self.root = Path(root)
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        self.namespace = (
            staging
            if self.root == Path(DEFAULT_LAKE_ROOT)
            else self.root.parent / staging.name
        ) / "limit_list_d"

    def target(self, day, layer):
        trade_day(day)
        builder = {"raw": raw_limit_list_d_path, "silver": silver_limit_list_d_path}[
            layer
        ]
        return safe_path(builder(self.root, day))

    def operation(self, operation):
        if operation in ("", ".", "..", "locks") or Path(operation).name != operation:
            raise LimitListError("每日涨跌停名单操作标识无效")
        return safe_path(self.namespace / operation)

    @contextmanager
    def lock(self, key):
        path = safe_path(self.namespace / "locks" / f"{key}.lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def connect(self, operation, *, spill_bytes=None):
        defaults = DEFAULT_DUCKDB_CONNECTION_SETTINGS
        return connect_configured_duckdb(
            replace(
                defaults,
                temp_directory=self.operation(operation) / "duckdb-spill",
                max_temp_directory_size=defaults.max_temp_directory_size
                if spill_bytes is None
                else f"{spill_bytes}B",
            )
        )

    def checkpoint(self, operation, day, layer):
        return safe_path(self.operation(operation) / day / layer / "checkpoint.json")

    def audit(self, db, day, layer, *, path=None):
        return audit_file(
            db,
            path or self.target(day, layer),
            day,
            layer,
            raw_path=self.target(day, "raw"),
        )

    def publish(
        self,
        db,
        operation,
        day,
        layer,
        *,
        baseline,
        source=None,
        metadata=None,
        max_candidate_bytes=None,
        cancelled=lambda: False,
    ):
        target = self.target(day, layer)
        receipt = self.checkpoint(operation, day, layer)
        candidate = receipt.with_name("part-000.parquet")
        raw_path = self.target(day, "raw")
        check_cancelled(cancelled)
        if receipt.exists():
            evidence = json.loads(receipt.read_text())
        else:
            if fingerprint(target) != baseline:
                raise LimitListError(f"{day} {layer} 目标文件已变更")
            receipt.parent.mkdir(parents=True, exist_ok=True)
            raw_sha = None
            if layer == "raw":
                audit_file(db, source, day, "raw")
                read_partition(db, source).write_parquet(str(safe_path(candidate)))
            else:
                raw_sha = fingerprint(raw_path)
                self.audit(db, day, "raw")
                read_partition(db, raw_path).project(SILVER_PROJECTION).order(
                    KEY_ORDER
                ).write_parquet(str(safe_path(candidate)))
            counts = self.audit(db, day, layer, path=candidate)
            if (
                max_candidate_bytes is not None
                and candidate.stat().st_size > max_candidate_bytes
            ):
                raise LimitListError(f"{day} {layer} 候选超出批准的空间预算")
            evidence = {
                "state": "prepared",
                "day": day,
                "layer": layer,
                "baseline": baseline,
                "sha": fingerprint(candidate),
                "raw_sha": raw_sha,
                **counts,
                "metadata": metadata or {},
            }
            save_record(receipt, evidence)

        if (evidence["day"], evidence["layer"], evidence["baseline"]) != (
            day,
            layer,
            baseline,
        ):
            raise LimitListError(f"{day} {layer} 检查点身份不符")
        if layer == "silver" and fingerprint(raw_path) != evidence["raw_sha"]:
            raise LimitListError(f"{day} Silver 关联的 Raw 已变更")
        current = fingerprint(target)
        if current != evidence["sha"]:
            if (
                evidence["state"] != "prepared"
                or current != baseline
                or fingerprint(candidate) != evidence["sha"]
            ):
                raise LimitListError(f"{day} {layer} 目标或候选文件已变更")
            if (
                max_candidate_bytes is not None
                and candidate.stat().st_size > max_candidate_bytes
            ):
                raise LimitListError(f"{day} {layer} 续跑候选超出当前空间预算")
            check_cancelled(cancelled)
            replace_file(candidate, target)
        check_cancelled(cancelled)
        if (
            fingerprint(target) != evidence["sha"]
            or self.audit(db, day, layer)["rows"] != evidence["rows"]
        ):
            raise LimitListError(f"{day} {layer} 目标读回与检查点不一致")
        if evidence["state"] != "committed":
            evidence["state"] = "committed"
            save_record(receipt, evidence)
        return evidence
