"""Download, verify, and publish one margin Raw partition."""

import hashlib
import json
import os
from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from tempfile import gettempdir
from typing import Any

import dagster as dg

from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.margin_contract import (
    MARGIN_ASSET,
    MARGIN_COLUMN_TYPES,
    MARGIN_FIELDS,
    margin_exchanges_for_day,
    margin_source_day,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_margin_path,
    raw_margin_staging_path,
)
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.tushare_api_io import write_verified_tushare_raw_candidate
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadStatus,
    DownloadTask,
    TimeRange,
)


class MarginValidationError(ValueError):
    """Invalid source or publication evidence for a margin partition."""


@dataclass(frozen=True)
class MarginSourceDay:
    rows: list[dict[str, Any]]
    request_count: int | None
    page_count: int


@dataclass(frozen=True)
class MarginFileAudit:
    row_count: int
    schema_valid: bool
    coverage_valid: bool


def _coverage_issue(rows, source_day, expected_exchanges):
    if any(row_date != source_day or not exchange for row_date, exchange in rows):
        return "日期或交易所键错误"
    exchanges = Counter(exchange for _, exchange in rows)
    if set(exchanges).difference(expected_exchanges) or any(
        n != 1 for n in exchanges.values()
    ):
        return "包含当日不应有的交易所或有重复行"
    missing = sorted(set(expected_exchanges).difference(exchanges))
    return f"等待交易所发布：{', '.join(missing)}" if missing else None


def _download_margin(task, request_params, control):
    with TushareDownloader.load().download(task, control=control) as session:
        (unit,) = session
    if (
        session.summary.status != DownloadStatus.SUCCEEDED
        or not unit.termination.all_scopes_complete
        or len(unit.request_inputs) != 1
        or dict(unit.request_inputs[0]) != request_params
        or unit.statistics.accepted_page_count != 1
    ):
        raise MarginValidationError("融资融券交易汇总下载没有完整结束")
    if not unit.observed_field_sets or any(
        len(fields) != len(MARGIN_FIELDS) or set(fields) != set(MARGIN_FIELDS)
        for fields in unit.observed_field_sets
    ):
        raise MarginValidationError("源响应字段与九列合同不符")

    return [
        record.as_mapping() for record in unit.records
    ], session.summary.request_count


def download_margin_day(
    day: str,
    *,
    control: DownloadControl | None = None,
) -> MarginSourceDay:
    source_day = margin_source_day(day)
    task = DownloadTask("margin", DownloadMode.BY_POINT, points=(day,))
    rows, request_count = _download_margin(task, {"trade_date": source_day}, control)
    issue = _coverage_issue(
        [(row["trade_date"], row["exchange_id"]) for row in rows],
        source_day,
        margin_exchanges_for_day(day),
    )
    if issue:
        raise MarginValidationError(issue)
    return MarginSourceDay(rows, request_count, 1)


def download_margin_range(
    days: tuple[str, ...], *, control: DownloadControl | None = None
) -> tuple[dict[str, MarginSourceDay], int]:
    bounds = TimeRange(days[0], days[-1])
    task = DownloadTask("margin", DownloadMode.BY_RANGE, time_range=bounds)
    rows, request_count = _download_margin(
        task,
        {
            "start_date": margin_source_day(bounds.start),
            "end_date": margin_source_day(bounds.end),
        },
        control,
    )
    by_source_date = defaultdict(list)
    for row in rows:
        by_source_date[row["trade_date"]].append(row)
    expected = {margin_source_day(day): day for day in days}
    if by_source_date.keys() != expected.keys():
        raise MarginValidationError(
            f"区间返回日期与开市日历不符，缺少 {sorted(expected.keys() - by_source_date.keys())}，"
            f"多出 {sorted(by_source_date.keys() - expected.keys())}"
        )
    verified = {}
    for source_day, day in expected.items():
        day_rows = by_source_date[source_day]
        issue = _coverage_issue(
            [(row["trade_date"], row["exchange_id"]) for row in day_rows],
            source_day,
            margin_exchanges_for_day(day),
        )
        if issue:
            raise MarginValidationError(f"{day}：{issue}")
        verified[day] = MarginSourceDay(day_rows, None, 1)
    return verified, request_count


def audit_margin_file(connection, path: Path, day: str) -> MarginFileAudit:
    relation = read_parquet(path, hive_partitioning=False)
    description = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    if [(column[0], column[1]) for column in description] != list(
        MARGIN_COLUMN_TYPES.items()
    ):
        return MarginFileAudit(0, False, False)

    # One row per published exchange. Only the keys are needed to check coverage.
    expected_exchanges = margin_exchanges_for_day(day)
    keys = connection.execute(
        f"SELECT trade_date, exchange_id FROM {relation} LIMIT ?",
        [len(expected_exchanges) + 1],
    ).fetchall()
    keys_present = all(day_value and exchange for day_value, exchange in keys)
    return MarginFileAudit(
        len(keys),
        keys_present,
        _coverage_issue(keys, margin_source_day(day), expected_exchanges) is None,
    )


def margin_materialization(instance, day):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(MARGIN_ASSET), asset_partitions=[day]
        ),
        limit=1,
    ).records
    return records[0] if records else None


def margin_file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def margin_staging_root(lake_root: Path) -> Path:
    root = lake_root.resolve()
    if root == Path(DEFAULT_LAKE_ROOT):
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if staging.resolve() != staging or not staging.is_dir():
            raise MarginValidationError("正式候选目录不可用")
        return staging
    temporary_roots = (Path("/private/tmp").resolve(), Path(gettempdir()).resolve())
    if not any(root.is_relative_to(temp) for temp in temporary_roots):
        raise MarginValidationError("融资融券交易汇总只接受正式 Lake 或隔离临时 Lake")
    staging = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if staging.resolve() != staging:
        raise MarginValidationError("隔离候选目录不能指向其他位置")
    return staging


def _save_checkpoint(path: Path, evidence: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(evidence), encoding="utf-8")
    os.replace(temporary, path)


def _verify_file(duckdb, path: Path, day: str, evidence: dict, connection=None) -> None:
    if margin_file_sha256(path) != evidence["file_sha256"]:
        raise MarginValidationError("文件指纹与候选记录不一致")
    with (duckdb.connect() if connection is None else nullcontext(connection)) as reader:
        audit = audit_margin_file(reader, path, day)
    if not (
        audit.schema_valid
        and audit.coverage_valid
        and audit.row_count == evidence["source_row_count"]
    ):
        raise MarginValidationError("文件字段、交易所范围或源行数不一致")


def verify_margin_staging(staging_root: Path, lake_root: Path, target: Path) -> None:
    staging_device = staging_root if staging_root.is_dir() else staging_root.parent
    target_device = target.parent if target.parent.is_dir() else lake_root / "raw"
    if staging_device.stat().st_dev != target_device.stat().st_dev:
        raise MarginValidationError("候选目录与正式目标必须位于同一文件系统")
    if os.statvfs(staging_device).f_bavail < 1:
        raise MarginValidationError("候选目录没有可用的文件系统分配块")


def margin_delivery_metadata(target, day, evidence):
    extra = {
        "trade_date": day,
        "exchanges": list(margin_exchanges_for_day(day)),
        "source_row_count": evidence["source_row_count"],
        "source_page_count": evidence["source_page_count"],
        "download_complete": evidence["download_complete"],
        "file_sha256": evidence["file_sha256"],
    }
    if evidence["source_request_count"] is not None:
        extra["source_request_count"] = evidence["source_request_count"]
    return build_materialization_metadata(
        uri=target,
        row_count=evidence["source_row_count"],
        observed_columns=MARGIN_FIELDS,
        extra_metadata=extra,
    )


def publish_margin_day(
    *, duckdb, lake_root: Path, day: str, run_id: str, previous_run_id: str | None,
    source: MarginSourceDay | None = None, connection=None,
):
    staging_root = margin_staging_root(lake_root)
    target = raw_margin_path(lake_root, day)
    candidate = raw_margin_staging_path(staging_root, run_id, day)
    checkpoint = candidate.with_name("checkpoint.json")
    verify_margin_staging(staging_root, lake_root, target)
    prior = None
    if previous_run_id and previous_run_id != run_id:
        prior = raw_margin_staging_path(staging_root, previous_run_id, day).with_name(
            "checkpoint.json"
        )
    saved = checkpoint if checkpoint.is_file() else prior

    if saved and saved.is_file():
        evidence = json.loads(saved.read_text(encoding="utf-8"))
        if evidence["trade_date"] != day or evidence["target"] != str(target):
            raise MarginValidationError("候选记录的分区或目标文件不匹配")
        candidate = raw_margin_staging_path(
            staging_root, evidence["candidate_run_id"], day
        )
    else:
        if target.exists():
            raise MarginValidationError("已有正式文件缺少可核对的候选记录")
        if source is None:
            if connection is not None:
                raise MarginValidationError(f"{day} 没有区间源数据或可恢复候选")
            source = download_margin_day(day)
        write_verified_tushare_raw_candidate(
            duckdb=duckdb,
            rows=source.rows,
            fields=MARGIN_FIELDS,
            column_types=MARGIN_COLUMN_TYPES,
            target_path=candidate,
            connection=connection,
        )
        evidence = {
            "trade_date": day,
            "target": str(target),
            "candidate_run_id": run_id,
            "file_sha256": margin_file_sha256(candidate),
            "source_row_count": len(source.rows),
            "source_request_count": source.request_count,
            "source_page_count": source.page_count,
            "download_complete": True,
            "published": False,
        }

    if target.exists():
        _verify_file(duckdb, target, day, evidence, connection)
    else:
        if evidence["published"]:
            raise MarginValidationError("原先已发布的正式文件缺失")
        _verify_file(duckdb, candidate, day, evidence, connection)
        target.parent.mkdir(parents=True, exist_ok=True)
        if candidate.stat().st_dev != target.parent.stat().st_dev:
            raise MarginValidationError("候选文件与正式目标必须位于同一文件系统")
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        _save_checkpoint(checkpoint, evidence)
        os.replace(candidate, target)
        _verify_file(duckdb, target, day, evidence, connection)

    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    _save_checkpoint(checkpoint, {**evidence, "published": True})
    return target, evidence
