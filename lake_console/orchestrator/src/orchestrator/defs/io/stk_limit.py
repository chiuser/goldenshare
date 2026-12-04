"""Validate, stage and publish daily stock limit files for both producers."""

import fcntl
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from zoneinfo import ZoneInfo

from orchestrator.defs.duckdb_connection import (
    DEFAULT_DUCKDB_CONNECTION_SETTINGS,
    connect_configured_duckdb,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_stk_limit_path,
    silver_stk_limit_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.run_contracts.stk_limit import (
    FIELDS,
    RAW_TYPES,
    SILVER_TYPES,
    UPDATE_INTERVAL,
)
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
)

BEIJING = ZoneInfo("Asia/Shanghai")


class StkLimitInvalid(ValueError):
    pass


class StkLimitPending(StkLimitInvalid):
    """Structurally valid data that does not yet cover the expected stocks."""


def verify_not_cancelled(cancelled):
    if cancelled():
        raise InterruptedError("每日涨跌停价格任务已取消")


def validated_rows(day, result):
    if not result.termination.all_scopes_complete or not result.observed_field_sets:
        raise StkLimitInvalid("涨跌停价格分页未完成")
    if any(
        len(fields) != len(FIELDS) or set(fields) != set(FIELDS)
        for fields in result.observed_field_sets
    ):
        raise StkLimitInvalid("涨跌停价格响应字段不完整")
    compact = date.fromisoformat(day).strftime("%Y%m%d")
    codes, rows = set(), []
    excluded = 0
    for record in result.records:
        row = record.as_mapping()
        code = row["ts_code"]
        if (
            row["trade_date"] != compact
            or not isinstance(code, str)
            or not code.strip()
        ):
            raise StkLimitInvalid("涨跌停价格日期或证券业务键无效")
        if code in codes:
            raise StkLimitInvalid(f"涨跌停价格重复证券键 {day} {code}")
        codes.add(code)
        if row["asset_type"] == "ETF":
            excluded += 1
            continue
        if row["asset_type"] != "STK":
            raise StkLimitInvalid(f"无法确认证券类别 {day} {code}: {row['asset_type']}")
        if row["exchange"] is not None and not isinstance(row["exchange"], str):
            raise StkLimitInvalid(f"源交易所字段类型不符 {day} {code}")
        for field in FIELDS[2:5]:
            amount = row[field]
            if amount is not None and (
                type(amount) not in (int, Decimal)
                or not Decimal(amount).is_finite()
                or abs(amount) >= 10**14
                or Decimal(amount) != Decimal(amount).quantize(Decimal("0.0001"))
            ):
                raise StkLimitInvalid(f"价格不能无损写入 {day} {code} {field}")
        rows.append(row)
    if not rows:
        raise StkLimitPending(f"{day} 源端尚无股票记录")
    return rows, excluded


def download_day(
    day,
    *,
    cancelled=lambda: False,
    progress=None,
    downloader_factory=TushareDownloader.load,
):
    verify_not_cancelled(cancelled)
    task = DownloadTask("stk_limit", DownloadMode.BY_POINT, points=(day,))
    with downloader_factory().download(
        task, control=DownloadControl(is_cancelled=cancelled), on_progress=progress
    ) as stream:
        result = next(iter(stream))
        rows, excluded = validated_rows(day, result)
        return rows, excluded, result.statistics


def wait_until_complete(
    action, *, day, cancelled, now=lambda: datetime.now(BEIJING), wait=sleep
):
    retry_end = datetime.combine(date.fromisoformat(day), time(10), tzinfo=BEIJING)
    while True:
        verify_not_cancelled(cancelled)
        try:
            return action()
        except StkLimitPending:
            if (retry_end - now()).total_seconds() <= UPDATE_INTERVAL:
                raise
            verify_not_cancelled(cancelled)
            wait(UPDATE_INTERVAL)
            if now() >= retry_end:
                raise


def file_hash(path):
    if not path.exists():
        return None
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_receipt(path, value):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
            sync(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def audit_file(db, path, day, layer):
    iso_day(day)
    rel = db.read_parquet(str(path), hive_partitioning=False)
    types = SILVER_TYPES if layer == "silver" else RAW_TYPES
    if tuple(zip(rel.columns, map(str, rel.types), strict=True)) != tuple(
        zip(FIELDS, types, strict=True)
    ):
        raise StkLimitInvalid(f"{day} 涨跌停价格文件字段或物理类型不符")
    literal = f"DATE '{day}'" if layer == "silver" else f"'{day.replace('-', '')}'"
    rows, keys, invalid = rel.aggregate(
        "count(*), count(DISTINCT ts_code), "
        f"count(*) FILTER (WHERE trade_date IS DISTINCT FROM {literal} "
        "OR ts_code IS NULL OR trim(ts_code) = '' OR asset_type IS DISTINCT FROM 'STK')"
    ).fetchone()
    if not rows or rows != keys or invalid:
        raise StkLimitInvalid(f"{day} 涨跌停价格文件分区日期、证券键或股票范围不符")
    return rows


def iso_day(day):
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day:
        raise StkLimitInvalid("分区日期须为 YYYY-MM-DD")
    return parsed


class StkLimitStore:
    def __init__(self, root):
        self.root = Path(root)
        self.staging = (
            Path(DEFAULT_LAKE_STAGING_ROOT)
            if self.root == Path(DEFAULT_LAKE_ROOT)
            else self.root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
        )
        self.namespace = self.staging / "stk_limit"

    def target(self, day, layer):
        iso_day(day)
        path_builder = {"raw": raw_stk_limit_path, "silver": silver_stk_limit_path}[
            layer
        ]
        target = path_builder(self.root, day)
        if target.resolve() != target:
            raise StkLimitInvalid("涨跌停价格正式路径不能使用符号链接")
        return target

    def work(self, operation, day, layer):
        if Path(operation).name != operation or operation in ("", ".", "..", "locks"):
            raise StkLimitInvalid("涨跌停价格运行标识无效")
        self.target(day, layer)
        path = self.namespace / operation / day / layer
        if path.resolve() != path:
            raise StkLimitInvalid("涨跌停价格候选路径不能使用符号链接")
        return path

    def connect(self, operation, day, layer, *, spill_bytes=None):
        if spill_bytes is not None and spill_bytes <= 0:
            raise StkLimitInvalid("DuckDB spill 预算必须大于零")
        defaults = DEFAULT_DUCKDB_CONNECTION_SETTINGS
        settings = replace(
            defaults,
            temp_directory=self.work(operation, day, layer) / "duckdb-spill",
            max_temp_directory_size=(
                defaults.max_temp_directory_size
                if spill_bytes is None
                else f"{spill_bytes}B"
            ),
        )
        return connect_configured_duckdb(settings)

    @contextmanager
    def lock(self, day):
        iso_day(day)
        if self.root.stat().st_dev != self.staging.stat().st_dev:
            raise StkLimitInvalid("Lake 与候选目录不在同一文件系统")
        lock = self.namespace / "locks" / f"{day}.lock"
        if lock.resolve() != lock:
            raise StkLimitInvalid("涨跌停价格日期锁不能使用符号链接")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def build(self, db, operation, day, layer, *, rows=None):
        work = self.work(operation, day, layer)
        work.mkdir(parents=True, exist_ok=True)
        candidate = work / "part-000.parquet"
        if layer == "raw":
            fields = ", ".join(
                f"{name} {kind}" for name, kind in zip(FIELDS, RAW_TYPES, strict=True)
            )
            db.execute(
                f"CREATE OR REPLACE TEMP TABLE stk_limit_capture AS SELECT r.* FROM (SELECT unnest(?::STRUCT({fields})[]) AS r)",
                [rows],
            )
            lifecycle = silver_stock_lifecycle_path(self.root)
            if not lifecycle.is_file():
                raise StkLimitInvalid("缺少股票生命周期，无法核对当日覆盖")
            stock_version = file_hash(lifecycle)
            expected, missing, samples = db.execute(
                """
                WITH expected AS (
                    SELECT DISTINCT ts_code FROM read_parquet(?, hive_partitioning=false)
                    WHERE is_cny_stock AND list_date <= ?::DATE
                    AND (delist_date IS NULL OR ?::DATE < delist_date)
                ), absent AS (
                    SELECT ts_code FROM expected ANTI JOIN stk_limit_capture USING (ts_code)
                )
                SELECT (SELECT count(*) FROM expected), (SELECT count(*) FROM absent),
                       ARRAY(SELECT ts_code FROM absent ORDER BY ts_code LIMIT 5)
                """,
                [str(lifecycle), day, day],
            ).fetchone()
            if not expected:
                raise StkLimitInvalid("当日股票生命周期覆盖基线为空")
            if missing:
                raise StkLimitPending(
                    f"{day} 缺 {missing} 个预期人民币股票证券键，样本 {samples}"
                )
            if file_hash(lifecycle) != stock_version:
                raise StkLimitInvalid("股票生命周期在覆盖核对期间发生变化")
            extra = {
                "lifecycle_sha256": stock_version,
                "expected_codes": expected,
                "outside_lifecycle": len(rows) - expected,
            }
            relation = db.table("stk_limit_capture")
        else:
            raw = self.target(day, "raw")
            audit_file(db, raw, day, "raw")
            extra = {"raw_sha256": file_hash(raw)}
            relation = db.read_parquet(str(raw), hive_partitioning=False).project(
                "strptime(trade_date,'%Y%m%d')::DATE AS trade_date, "
                + ", ".join(FIELDS[1:])
            )
        relation.order("ts_code").write_parquet(str(candidate))
        return candidate, extra

    def commit(
        self, db, operation, day, layer, *, base, metadata, cancelled=lambda: False
    ):
        target = self.target(day, layer)
        work = self.work(operation, day, layer)
        receipt = work / "checkpoint.json"
        candidate = work / "part-000.parquet"
        if receipt.exists():
            evidence = json.loads(receipt.read_text())
        else:
            count = audit_file(db, candidate, day, layer)
            evidence = {
                "base": base,
                "sha": file_hash(candidate),
                "rows": count,
                "state": "prepared",
                "day": day,
                "layer": layer,
                **metadata,
            }
            save_receipt(receipt, evidence)
        if (evidence["day"], evidence["layer"]) != (day, layer):
            raise StkLimitInvalid("涨跌停价格回执身份不一致")
        if layer == "silver" and file_hash(self.target(day, "raw")) != evidence.get(
            "raw_sha256"
        ):
            raise StkLimitInvalid("Silver 对应的 Raw 已变更")
        target_sha = file_hash(target)
        if target_sha != evidence["sha"]:
            if evidence["state"] == "committed" or target_sha != evidence["base"]:
                raise StkLimitInvalid("涨跌停价格目标文件已被其他写入修改")
            if (
                file_hash(candidate) != evidence["sha"]
                or audit_file(db, candidate, day, layer) != evidence["rows"]
            ):
                raise StkLimitInvalid("涨跌停价格候选文件与回执不一致")
            target.parent.mkdir(parents=True, exist_ok=True)
            if candidate.stat().st_dev != target.parent.stat().st_dev:
                raise StkLimitInvalid("涨跌停价格候选和目标目录不在同一设备")
            verify_not_cancelled(cancelled)
            sync(candidate)
            os.replace(candidate, target)
            sync(target.parent)
        verify_not_cancelled(cancelled)
        if (
            file_hash(target) != evidence["sha"]
            or audit_file(db, target, day, layer) != evidence["rows"]
        ):
            raise StkLimitInvalid("涨跌停价格正式文件读回不一致")
        if evidence["state"] != "committed":
            save_receipt(receipt, {**evidence, "state": "committed"})
        return evidence
