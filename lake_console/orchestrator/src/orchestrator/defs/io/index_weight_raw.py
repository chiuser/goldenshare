"""Download, check and publish a complete index-weight Raw partition."""

import hashlib
import json
import os
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import gettempdir

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    INDEX_WEIGHT_COLUMN_TYPES,
    INDEX_WEIGHT_FIELDS,
    INDEX_WEIGHT_JOB,
    index_weight_batch_id,
    index_weight_history_plan,
    index_weight_month_bounds,
    split_index_weight_partition,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    index_weight_history_staging_path,
    raw_index_weight_path,
    raw_index_weight_staging_path,
)
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.tushare_api_io import write_verified_tushare_raw_candidate
from orchestrator.tushare_download import TushareDownloader
from orchestrator.tushare_download.contracts.index_weight import (
    INDEX_WEIGHT_PAGE_SIZE,
)
from orchestrator.tushare_download.download_errors import DownloadCancelled
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadProgressEvent,
    DownloadStatus,
    DownloadTask,
    TimeRange,
)


class IndexWeightError(ValueError):
    """Source or publication evidence for index weights is invalid."""


@dataclass(frozen=True)
class IndexWeightFileAudit:
    schema_valid: bool
    coverage_valid: bool
    batch_rows: dict


def _source_day(day: date) -> str:
    return day.isoformat().replace("-", "")


def _is_source_day(value: str | None) -> bool:
    try:
        return bool(value and _source_day(date.fromisoformat(value)) == value)
    except ValueError:
        return False


def download_index_weight_range(
    partitions: tuple[str, ...],
    *,
    max_source_requests: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    on_progress=None,
) -> tuple[dict, dict]:
    """Consume the one complete range before returning any partition for staging."""
    index_code, first = split_index_weight_partition(partitions[0])
    _, last = split_index_weight_partition(partitions[-1])
    start = index_weight_month_bounds(first)[0]
    end = index_weight_month_bounds(last)[1]
    source_start, source_end = _source_day(start), _source_day(end)
    task = DownloadTask(
        "index_weight",
        DownloadMode.BY_OBJECT_RANGE,
        objects=(index_code,),
        time_range=TimeRange(start.isoformat(), end.isoformat()),
    )
    page_ledger = []
    budget_hit = False

    def observe(event):
        nonlocal budget_hit
        accepted_page = (
            event.event == DownloadProgressEvent.PAGE_COMPLETED and event.page_accepted
        )
        if accepted_page:
            page_ledger.append([event.page_position.offset, event.page_row_count])
        if max_source_requests is not None and event.request_count >= max_source_requests:
            retry = event.event == DownloadProgressEvent.RETRY_SCHEDULED
            full_page = accepted_page and event.page_row_count == INDEX_WEIGHT_PAGE_SIZE
            budget_hit = budget_hit or retry or full_page
        if on_progress is not None:
            on_progress(event)

    def stop_requested():
        return budget_hit or (is_cancelled is not None and is_cancelled())

    try:
        with TushareDownloader.load().download(
            task, control=DownloadControl(stop_requested), on_progress=observe
        ) as session:
            (unit,) = session
    except DownloadCancelled as error:
        if budget_hit:
            raise IndexWeightError(
                f"指数成分权重下载已达到本次请求预算（{max_source_requests} 次）"
            ) from error
        raise
    expected = {
        "index_code": index_code,
        "start_date": source_start,
        "end_date": source_end,
    }
    if (
        session.summary.status != DownloadStatus.SUCCEEDED
        or not unit.termination.all_scopes_complete
        or len(unit.request_inputs) != 1
        or dict(unit.request_inputs[0]) != expected
        or len(page_ledger) != unit.statistics.accepted_page_count
    ):
        raise IndexWeightError("指数成分权重区间下载未完整结束")
    if not unit.observed_field_sets or any(
        len(fields) != len(INDEX_WEIGHT_FIELDS)
        or set(fields) != set(INDEX_WEIGHT_FIELDS)
        for fields in unit.observed_field_sets
    ):
        raise IndexWeightError("指数成分权重源字段与四列合同不符")

    by_partition = {partition: [] for partition in partitions}
    seen = set()
    for record in unit.records:
        row = record.as_mapping()
        code, component, day, weight = (row[field] for field in INDEX_WEIGHT_FIELDS)
        if (
            code != index_code
            or not isinstance(component, str)
            or not component.strip()
        ):
            raise IndexWeightError("指数代码或成分代码不符")
        if (
            not isinstance(day, str)
            or not _is_source_day(day)
            or not source_start <= day <= source_end
        ):
            raise IndexWeightError(f"源批次日期超出区间或非法：{day}")
        key = (code, day, component)
        if key in seen:
            raise IndexWeightError(f"指数成分权重重复键：{key}")
        if weight is not None and (
            not isinstance(weight, (int, Decimal))
            or isinstance(weight, bool)
            or not Decimal(weight).is_finite()
            or abs(weight) >= 10**12
            or Decimal(weight).quantize(Decimal("0.00000001")) != weight
        ):
            raise IndexWeightError(f"源权重无法无损写入 DECIMAL(20,8)：{key}")
        partition = f"{code}__{day[:4]}-{day[4:6]}"
        if partition not in by_partition:
            raise IndexWeightError(f"源批次日期超出计划月份：{day}")
        seen.add(key)
        by_partition[partition].append(row)

    return by_partition, {
        "source_download_id": session.task_id,
        "source_range": expected,
        "pages": page_ledger,
        "source_page_count": len(page_ledger),
        "source_request_count": session.summary.request_count,
        "download_complete": True,
    }


def download_index_weight_month(
    partition: str, *, max_source_requests: int | None = None
) -> tuple[list[dict], dict]:
    partitions, evidence = download_index_weight_range(
        (partition,), max_source_requests=max_source_requests
    )
    if not partitions[partition]:
        raise IndexWeightError(f"{partition} 源端未返回数据，待核对发布情况")
    return partitions[partition], evidence


def audit_index_weight_file(
    connection, path: Path, partition: str
) -> IndexWeightFileAudit:
    code, month = split_index_weight_partition(partition)
    start, end = index_weight_month_bounds(month)
    relation = read_parquet(path, hive_partitioning=False)
    columns = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    if [(column[0], column[1]) for column in columns] != list(
        INDEX_WEIGHT_COLUMN_TYPES.items()
    ):
        return IndexWeightFileAudit(False, False, {})

    by_day = connection.execute(
        f"""SELECT trade_date, count(*), count(DISTINCT (index_code, con_code)),
                   count(*) FILTER (WHERE index_code IS NULL OR index_code = ''
                       OR con_code IS NULL OR trim(con_code) = ''
                       OR trade_date IS NULL OR trade_date = ''),
                   count(*) FILTER (WHERE index_code IS DISTINCT FROM ?)
            FROM {relation} GROUP BY trade_date ORDER BY trade_date""",
        [code],
    ).fetchall()
    schema_valid = all(empty_keys == 0 for _, _, _, empty_keys, _ in by_day)
    coverage_valid = bool(by_day) and all(
        _is_source_day(day)
        and _source_day(start) <= day <= _source_day(end)
        and count == unique_count
        and empty_keys == wrong_codes == 0
        for day, count, unique_count, empty_keys, wrong_codes in by_day
    )
    return IndexWeightFileAudit(
        schema_valid,
        coverage_valid,
        {day: count for day, count, *_ in by_day if day is not None},
    )


def index_weight_staging_root(lake_root: Path) -> Path:
    root = lake_root.resolve()
    if root == Path(DEFAULT_LAKE_ROOT):
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if staging.resolve() == staging and staging.is_dir():
            return staging
        raise IndexWeightError("正式候选目录不可用")
    if not any(
        root.is_relative_to(temp)
        for temp in (Path("/private/tmp"), Path(gettempdir()).resolve())
    ):
        raise IndexWeightError("指数成分权重只接受正式或隔离临时 Lake")
    staging = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if staging.resolve() != staging:
        raise IndexWeightError("隔离候选目录指向其他位置")
    return staging


def index_weight_file_sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_index_weight_checkpoint(path: Path, evidence: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def history_index_weight_candidate(
    staging: Path, batch_id: str, partition: str
) -> Path:
    code, month = split_index_weight_partition(partition)
    return (
        index_weight_history_staging_path(staging, batch_id)
        / f"month={month}"
        / f"index_code={code}"
        / "part-000.parquet"
    )


def read_index_weight_history_plan(staging: Path, batch_id: str) -> dict:
    path = index_weight_history_staging_path(staging, batch_id) / "plan.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    plan = index_weight_history_plan(tuple(saved["partitions"]), saved["through"])
    if saved != plan or batch_id != index_weight_batch_id(plan):
        raise IndexWeightError("指数成分权重的历史清单、批次号或源契约不符")
    return plan


def verify_index_weight_staging(staging: Path, lake_root: Path, target: Path) -> None:
    candidate_device = staging if staging.is_dir() else staging.parent
    target_device = target.parent if target.parent.is_dir() else lake_root / "raw"
    if candidate_device.stat().st_dev != target_device.stat().st_dev:
        raise IndexWeightError("候选目录与 Raw 目标必须位于同一文件系统")
    if os.statvfs(candidate_device).f_bavail < 1:
        raise IndexWeightError("候选目录空间不足")


def write_index_weight_candidate(
    *,
    duckdb,
    partition: str,
    target: Path,
    candidate: Path,
    rows: list[dict],
    download: dict,
    batch_id: str | None,
    original_sha: str | None,
) -> dict:
    if index_weight_file_sha256(target) != original_sha:
        raise IndexWeightError("源下载期间 Raw 目标发生变化")
    with duckdb.connect() as connection:
        write_verified_tushare_raw_candidate(
            duckdb=duckdb,
            rows=rows,
            fields=INDEX_WEIGHT_FIELDS,
            column_types=INDEX_WEIGHT_COLUMN_TYPES,
            target_path=candidate,
            connection=connection,
        )
        audit = audit_index_weight_file(connection, candidate, partition)
    batch_rows = dict(Counter(row["trade_date"] for row in rows))
    if (
        not audit.schema_valid
        or not audit.coverage_valid
        or audit.batch_rows != batch_rows
    ):
        raise IndexWeightError("候选文件字段、日期、主键或批次行数不符")
    evidence = {
        **download,
        "partition": partition,
        "history_batch_id": batch_id,
        "target": str(target),
        "original_sha256": original_sha,
        "file_sha256": index_weight_file_sha256(candidate),
        "batch_rows": batch_rows,
        "published": False,
    }
    write_index_weight_checkpoint(candidate.with_name("checkpoint.json"), evidence)
    return evidence


def read_index_weight_checkpoint(
    candidate: Path, target: Path, partition: str, batch_id: str | None
) -> dict:
    path = candidate.with_name("checkpoint.json")
    evidence = json.loads(path.read_text(encoding="utf-8"))
    code, month = split_index_weight_partition(partition)
    start, end = index_weight_month_bounds(month)
    pages = evidence["pages"]
    request = evidence["source_range"]
    if not (
        evidence["partition"] == partition
        and evidence["target"] == str(target)
        and evidence["history_batch_id"] == batch_id
        and evidence["download_complete"] is True
        and evidence["file_sha256"]
        and evidence["batch_rows"]
        and request["index_code"] == code
        and request["start_date"]
        <= _source_day(start)
        <= _source_day(end)
        <= request["end_date"]
        and len(pages) == evidence["source_page_count"] > 0
        and evidence["source_request_count"] >= len(pages)
        and pages[-1][1] < INDEX_WEIGHT_PAGE_SIZE
        and pages[:-1]
        == [
            [offset * INDEX_WEIGHT_PAGE_SIZE, INDEX_WEIGHT_PAGE_SIZE]
            for offset in range(len(pages) - 1)
        ]
        and pages[-1][0] == (len(pages) - 1) * INDEX_WEIGHT_PAGE_SIZE
    ):
        raise IndexWeightError("候选记录的分区、区间、分页或目标不符")
    return evidence


def index_weight_materialization(instance, partition: str):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(INDEX_WEIGHT_ASSET), asset_partitions=[partition]
        ),
        limit=1,
    ).records
    return records[0] if records else None


def index_weight_runs_in_flight(instance: dg.DagsterInstance, partitions: list[str]):
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=INDEX_WEIGHT_JOB,
            tags={PARTITION_NAME_TAG: partitions},
            statuses=[
                dg.DagsterRunStatus.QUEUED,
                dg.DagsterRunStatus.NOT_STARTED,
                dg.DagsterRunStatus.STARTING,
                dg.DagsterRunStatus.STARTED,
                dg.DagsterRunStatus.CANCELING,
            ],
        ),
        limit=len(partitions) + 1,
    )
    if len(runs) > len(partitions):
        raise IndexWeightError("指数成分权重在途作业数超过目标分区数，请核对重复作业")
    return {run.tags[PARTITION_NAME_TAG]: run for run in runs}


def latest_index_weight_run(instance: dg.DagsterInstance, partition: str):
    runs = instance.get_runs(
        filters=dg.RunsFilter(
            job_name=INDEX_WEIGHT_JOB,
            tags={PARTITION_NAME_TAG: partition},
        ),
        limit=1,
    )
    return runs[0] if runs else None


def index_weight_delivery_metadata(target, evidence):
    batch_rows = evidence["batch_rows"]
    return build_materialization_metadata(
        uri=target,
        row_count=sum(batch_rows.values()),
        observed_columns=INDEX_WEIGHT_FIELDS,
        extra_metadata={
            "partition": evidence["partition"],
            "batch_rows": batch_rows,
            "source_range": evidence["source_range"],
            "source_download_id": evidence["source_download_id"],
            "source_page_count": evidence["source_page_count"],
            "source_request_count": evidence["source_request_count"],
            "pages": evidence["pages"],
            "file_sha256": evidence["file_sha256"],
            "download_complete": evidence["download_complete"],
            **(
                {"history_batch_id": evidence["history_batch_id"]}
                if evidence["history_batch_id"]
                else {}
            ),
        },
    )


def publish_index_weight_month(
    *,
    duckdb,
    lake_root: Path,
    partition: str,
    run_id: str,
    previous_run_id: str | None = None,
    history_batch_id: str | None = None,
    max_source_requests: int | None = None,
    resume_from_checkpoint_only: bool = False,
) -> tuple[Path, dict]:
    staging = index_weight_staging_root(lake_root)
    target = raw_index_weight_path(lake_root, partition)
    verify_index_weight_staging(staging, lake_root, target)

    if history_batch_id is not None:
        plan = read_index_weight_history_plan(staging, history_batch_id)
        if partition not in plan["partitions"]:
            raise IndexWeightError(f"{partition} 不在历史批次清单")
        candidate = history_index_weight_candidate(staging, history_batch_id, partition)
        evidence = read_index_weight_checkpoint(
            candidate, target, partition, history_batch_id
        )
    else:
        candidate = raw_index_weight_staging_path(staging, partition, run_id=run_id)
        if (
            previous_run_id is not None
            and not candidate.with_name("checkpoint.json").is_file()
        ):
            previous = raw_index_weight_staging_path(
                staging, partition, run_id=previous_run_id
            )
            if previous.with_name("checkpoint.json").is_file():
                candidate = previous
        if candidate.with_name("checkpoint.json").is_file():
            evidence = read_index_weight_checkpoint(candidate, target, partition, None)
        else:
            if resume_from_checkpoint_only:
                raise IndexWeightError(f"{partition} 无可用检查点，停止恢复")
            original_sha = index_weight_file_sha256(target)
            rows, download = download_index_weight_month(
                partition, max_source_requests=max_source_requests
            )
            evidence = write_index_weight_candidate(
                duckdb=duckdb,
                partition=partition,
                target=target,
                candidate=candidate,
                rows=rows,
                download=download,
                batch_id=None,
                original_sha=original_sha,
            )

    current_sha = index_weight_file_sha256(target)
    if current_sha != evidence["file_sha256"]:
        if evidence["published"] or current_sha != evidence["original_sha256"]:
            raise IndexWeightError("Raw 目标与候选准备时的状态冲突")
        if index_weight_file_sha256(candidate) != evidence["file_sha256"]:
            raise IndexWeightError("候选文件的指纹不符")
        target.parent.mkdir(parents=True, exist_ok=True)
        if candidate.stat().st_dev != target.parent.stat().st_dev:
            raise IndexWeightError("候选文件与 Raw 目标不在同一文件系统")
        os.replace(candidate, target)
        if index_weight_file_sha256(target) != evidence["file_sha256"]:
            raise IndexWeightError("提升后的 Raw 文件指纹不符")
    write_index_weight_checkpoint(
        candidate.with_name("checkpoint.json"), {**evidence, "published": True}
    )
    return target, evidence
