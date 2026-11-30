"""Prepare verified index-weight history candidates for the single-month Raw job."""

import argparse
import json
from pathlib import Path
from time import monotonic

from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_HISTORY_MONTHS,
    index_weight_batch_id,
    index_weight_history_plan,
    split_index_weight_partition,
)
from orchestrator.defs.io.index_weight_raw import (
    IndexWeightError,
    download_index_weight_range,
    history_index_weight_candidate,
    index_weight_file_sha256,
    index_weight_staging_root,
    read_index_weight_checkpoint,
    read_index_weight_history_plan,
    verify_index_weight_staging,
    write_index_weight_candidate,
    write_index_weight_checkpoint,
)
from orchestrator.defs.paths import (
    index_weight_history_staging_path,
    raw_index_weight_path,
)
from orchestrator.defs.resources import DuckDBResource
from orchestrator.tushare_download.contracts.index_weight import INDEX_WEIGHT_PAGE_SIZE
from orchestrator.tushare_download.download_errors import DownloadCancelled
from orchestrator.tushare_download.download_models import DownloadProgressEvent


def index_weight_history_ranges(partitions):
    group = []
    previous_code, previous_month = None, None
    for partition in partitions:
        code, month = split_index_weight_partition(partition)
        ordinal = int(month[:4]) * 12 + int(month[5:])
        if group and (
            code != previous_code
            or ordinal != previous_month + 1
            or len(group) == INDEX_WEIGHT_HISTORY_MONTHS
        ):
            yield tuple(group)
            group = []
        group.append(partition)
        previous_code, previous_month = code, ordinal
    if group:
        yield tuple(group)


def _download_window(window, request_budget, is_cancelled, report_progress):
    budget_hit = False

    def observe(event):
        nonlocal budget_hit
        accepted_page = (
            event.event == DownloadProgressEvent.PAGE_COMPLETED and event.page_accepted
        )
        retry = event.event == DownloadProgressEvent.RETRY_SCHEDULED
        budget_hit = (
            retry or (accepted_page and event.page_row_count == INDEX_WEIGHT_PAGE_SIZE)
        ) and event.request_count >= request_budget
        if accepted_page or retry:
            report_progress(event)

    def stop_requested():
        return budget_hit or (is_cancelled is not None and is_cancelled())

    try:
        return download_index_weight_range(
            window, is_cancelled=stop_requested, on_progress=observe
        )
    except DownloadCancelled as error:
        if budget_hit:
            raise IndexWeightError("指数成分权重历史下载已达到本次请求预算") from error
        raise


def prepare_index_weight_history(
    *,
    duckdb,
    lake_root: Path,
    partitions: tuple[str, ...],
    through: str,
    batch_id: str,
    max_requests: int,
    is_cancelled=None,
    report=None,
) -> tuple[str, ...]:
    """Prepare only the frozen selection and return the months with empty responses."""
    plan = index_weight_history_plan(partitions, through)
    if batch_id != index_weight_batch_id(plan) or max_requests < 1:
        raise IndexWeightError("历史批次号必须匹配冻结清单，且需要提供已批准的请求预算")
    staging = index_weight_staging_root(lake_root)
    plan_path = index_weight_history_staging_path(staging, batch_id) / "plan.json"
    if plan_path.is_file():
        read_index_weight_history_plan(staging, batch_id)

    remaining = []
    for partition in plan["partitions"]:
        target = raw_index_weight_path(lake_root, partition)
        candidate = history_index_weight_candidate(staging, batch_id, partition)
        target_sha = index_weight_file_sha256(target)
        if candidate.with_name("checkpoint.json").is_file():
            evidence = read_index_weight_checkpoint(
                candidate, target, partition, batch_id
            )
            if target_sha == evidence["file_sha256"]:
                continue
            if (
                not evidence["published"]
                and target_sha == evidence["original_sha256"]
                and index_weight_file_sha256(candidate) == evidence["file_sha256"]
            ):
                continue
            raise IndexWeightError(f"{partition} 的候选或 Raw 指纹和记录不符")
        if target_sha is not None:
            raise IndexWeightError(
                f"{partition} 已有 Raw 文件，需先核对再决定是否纳入历史批次"
            )
        verify_index_weight_staging(staging, lake_root, target)
        remaining.append(partition)

    if not plan_path.is_file():
        write_index_weight_checkpoint(plan_path, plan)

    started = monotonic()
    sends = 0
    pending = []
    complete = len(plan["partitions"]) - len(remaining)
    for window in index_weight_history_ranges(remaining):
        if sends >= max_requests:
            raise IndexWeightError("指数成分权重历史下载已达到本次请求预算")

        def report_progress(event, window=window, sends=sends):
            if report is not None:
                report(
                    {
                        "stage": "download",
                        "first_partition": window[0],
                        "last_partition": window[-1],
                        "offset": event.page_position.offset,
                        "page_rows": event.page_row_count,
                        "sends": sends + event.request_count,
                        "elapsed_seconds": round(monotonic() - started, 3),
                    }
                )

        by_partition, download = _download_window(
            window,
            max_requests - sends,
            is_cancelled,
            report_progress,
        )
        sends += download["source_request_count"]
        for partition, rows in by_partition.items():
            if is_cancelled is not None and is_cancelled():
                raise IndexWeightError("指数成分权重历史下载已取消")
            if rows:
                write_index_weight_candidate(
                    duckdb=duckdb,
                    partition=partition,
                    target=raw_index_weight_path(lake_root, partition),
                    candidate=history_index_weight_candidate(
                        staging, batch_id, partition
                    ),
                    rows=rows,
                    download=download,
                    batch_id=batch_id,
                    original_sha=None,
                )
                complete += 1
            else:
                pending.append(partition)
            if report is not None:
                report(
                    {
                        "stage": "staging",
                        "partition": partition,
                        "rows": len(rows),
                        "prepared": complete,
                        "total": len(plan["partitions"]),
                        "pending": len(pending),
                        "sends": sends,
                        "elapsed_seconds": round(monotonic() - started, 3),
                    }
                )
    return tuple(pending)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lake-root", type=Path, required=True)
    parser.add_argument(
        "--partition-file", type=Path, required=True, help="每行一个指数月份键"
    )
    parser.add_argument(
        "--through", required=True, help="已确认发布完成的截止月 YYYY-MM"
    )
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--batch-id")
    parser.add_argument("--max-requests", type=int)
    args = parser.parse_args()
    if not args.lake_root.is_absolute():
        parser.error("--lake-root 必须为绝对路径")
    partitions = tuple(
        key
        for line in args.partition_file.read_text(encoding="utf-8").splitlines()
        if (key := line.strip())
    )
    plan = index_weight_history_plan(partitions, args.through)
    batch_id = index_weight_batch_id(plan)
    if not args.prepare:
        print(json.dumps({"batch_id": batch_id, **plan}, ensure_ascii=False))
        return 0
    if args.batch_id != batch_id or args.max_requests is None:
        parser.error("--prepare 需要匹配的 --batch-id 和获批的 --max-requests")
    pending = prepare_index_weight_history(
        duckdb=DuckDBResource(),
        lake_root=args.lake_root,
        partitions=partitions,
        through=args.through,
        batch_id=batch_id,
        max_requests=args.max_requests,
        report=lambda facts: print(json.dumps(facts, ensure_ascii=False), flush=True),
    )
    print(
        json.dumps(
            {"batch_id": batch_id, "pending_partitions": pending}, ensure_ascii=False
        )
    )
    return 2 if pending else 0


if __name__ == "__main__":
    raise SystemExit(main())
