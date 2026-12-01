"""Index daily indicator download, candidate validation and single-file publication."""

import hashlib
import json
import os
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import gettempdir

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG

from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_ABS_LIMITS,
    INDEX_DAILY_BASIC_ASSET,
    INDEX_DAILY_BASIC_COLUMN_TYPES,
    INDEX_DAILY_BASIC_FIELDS,
    INDEX_DAILY_BASIC_JOB,
    INDEX_DAILY_BASIC_QUANTUM,
    INDEX_DAILY_BASIC_START,
    IndexDailyBasicError,
    index_daily_basic_history_indices,
    index_daily_basic_iso_day,
    index_daily_basic_range_params,
    index_daily_basic_source_day,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    raw_index_daily_basic_path,
    raw_index_daily_basic_staging_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.tushare_api_io import write_verified_tushare_raw_candidate
from orchestrator.tushare_download import TushareDownloader
from orchestrator.tushare_download.contract_registry import content_digest
from orchestrator.tushare_download.contracts.index_daily_basic import (
    INDEX_DAILY_BASIC_CONTRACT,
    INDEX_DAILY_BASIC_PAGE_SIZE,
)
from orchestrator.tushare_download.download_errors import DownloadCancelled
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadProgressEvent,
    DownloadStatus,
    DownloadTask,
)

INDEX_DAILY_BASIC_KEY = dg.AssetKey(INDEX_DAILY_BASIC_ASSET)


def index_daily_basic_receipt_complete(receipt: dict) -> bool:
    pages = receipt["pages"]
    return bool(pages) and (
        receipt["request_count"] >= receipt["page_count"] == len(pages)
        and all(
            page == [index * INDEX_DAILY_BASIC_PAGE_SIZE, INDEX_DAILY_BASIC_PAGE_SIZE]
            for index, page in enumerate(pages[:-1])
        )
        and pages[-1][0] == (len(pages) - 1) * INDEX_DAILY_BASIC_PAGE_SIZE
        and 0 <= pages[-1][1] < INDEX_DAILY_BASIC_PAGE_SIZE
        and receipt["termination"] == ("empty" if pages[-1][1] == 0 else "short")
    )


def index_daily_basic_open_days(
    connection, lake_root: Path, start: str, end: str
) -> tuple[str, ...]:
    first = date.fromisoformat(index_daily_basic_iso_day(start))
    last = date.fromisoformat(index_daily_basic_iso_day(end))
    if start < INDEX_DAILY_BASIC_START or first > last:
        raise IndexDailyBasicError("请求日期超出指数每日指标范围")
    calendar = read_parquet(silver_trade_calendar_path(lake_root))
    days = connection.execute(
        f"""SELECT trade_date, is_open FROM {calendar}
            WHERE exchange='SSE' AND trade_date BETWEEN ? AND ?
            ORDER BY trade_date""",
        [first, last],
    ).fetchall()
    if len(days) != (last - first).days + 1 or any(
        (day - first).days != offset or is_open is None
        for offset, (day, is_open) in enumerate(days)
    ):
        raise IndexDailyBasicError(f"SSE 日历未完整覆盖 {start} 至 {end}")
    return tuple(day.isoformat() for day, is_open in days if is_open)


def index_daily_basic_update_in_flight(instance: dg.DagsterInstance, day: str) -> bool:
    return bool(
        instance.get_runs(
            filters=dg.RunsFilter(
                job_name=INDEX_DAILY_BASIC_JOB,
                tags={PARTITION_NAME_TAG: day},
                statuses=[
                    dg.DagsterRunStatus.QUEUED,
                    dg.DagsterRunStatus.STARTING,
                    dg.DagsterRunStatus.STARTED,
                    dg.DagsterRunStatus.CANCELING,
                ],
            ),
            limit=1,
        )
    )


def validate_index_daily_basic_rows(
    rows: list[dict], days: set[str], code: str | None = None
):
    seen = set()
    for row in rows:
        if row.keys() != INDEX_DAILY_BASIC_COLUMN_TYPES.keys():
            raise IndexDailyBasicError("指数每日指标字段与 12 列源合同不符")
        actual, day = row["ts_code"], row["trade_date"]
        if (
            not isinstance(actual, str)
            or not actual.strip()
            or (code is not None and actual != code)
            or day not in days
        ):
            raise IndexDailyBasicError(f"源代码或交易日越界：{actual} {day}")
        key = (actual, day)
        if key in seen:
            raise IndexDailyBasicError(f"指数每日指标存在重复键：{key}")
        seen.add(key)
        for field, absolute_limit in INDEX_DAILY_BASIC_ABS_LIMITS.items():
            value = row[field]
            if value is not None and (
                type(value) not in (Decimal, int)
                or not Decimal(value).is_finite()
                or abs(Decimal(value)) >= absolute_limit
                or Decimal(value).quantize(INDEX_DAILY_BASIC_QUANTUM) != value
            ):
                raise IndexDailyBasicError(f"{key} {field} 无法无损写入 Raw")


def download_index_daily_basic_units(
    task: DownloadTask,
    *,
    max_requests: int | None = None,
    is_cancelled=None,
    on_progress=None,
) -> Iterator[tuple[dict, list[dict], dict]]:
    """Yield only complete units, with their actual source parameters and page evidence."""
    if max_requests is not None and max_requests <= 0:
        raise IndexDailyBasicError("指数每日指标已达到本次请求预算")
    offsets = []
    budget_hit = False

    def observe(event):
        nonlocal budget_hit
        if event.event == DownloadProgressEvent.PAGE_COMPLETED and event.page_accepted:
            offsets.append([event.page_position.offset, event.page_row_count])
            if (
                max_requests is not None
                and event.page_row_count == INDEX_DAILY_BASIC_PAGE_SIZE
            ):
                budget_hit = event.request_count >= max_requests
        elif event.event == DownloadProgressEvent.RETRY_SCHEDULED:
            if max_requests is not None:
                budget_hit = event.request_count >= max_requests
        if on_progress is not None:
            on_progress(event)

    def should_stop():
        return budget_hit or (is_cancelled is not None and is_cancelled())

    try:
        with TushareDownloader.load().download(
            task, control=DownloadControl(should_stop), on_progress=observe
        ) as session:
            for unit in session:
                pages = offsets.copy()
                offsets.clear()
                if (
                    not unit.termination.all_scopes_complete
                    or len(unit.request_inputs) != 1
                    or not unit.observed_field_sets
                    or any(
                        len(fields) != len(INDEX_DAILY_BASIC_FIELDS)
                        or set(fields) != set(INDEX_DAILY_BASIC_FIELDS)
                        for fields in unit.observed_field_sets
                    )
                    or len(pages) != unit.statistics.accepted_page_count
                    or not pages
                    or not 0 <= pages[-1][1] < INDEX_DAILY_BASIC_PAGE_SIZE
                ):
                    raise IndexDailyBasicError(
                        "指数每日指标区间未完整结束或分页字段不符"
                    )
                receipt = {
                    "unit_id": unit.unit.unit_id,
                    "download_id": session.task_id,
                    "page_count": len(pages),
                    "pages": pages,
                    "request_count": unit.statistics.request_count,
                    "termination": "empty" if pages[-1][1] == 0 else "short",
                }
                if not index_daily_basic_receipt_complete(receipt):
                    raise IndexDailyBasicError("指数每日指标分页记录不完整")
                yield (
                    dict(unit.request_inputs[0]),
                    [row.as_mapping() for row in unit.records],
                    receipt,
                )
                if (
                    max_requests is not None
                    and session.summary.request_count >= max_requests
                ):
                    budget_hit = not session.download_complete
        if session.summary.status != DownloadStatus.SUCCEEDED:
            raise IndexDailyBasicError("指数每日指标下载会话未完整结束")
    except DownloadCancelled as error:
        if budget_hit:
            raise IndexDailyBasicError("指数每日指标已达到本次请求预算") from error
        raise


def download_index_daily_basic_day(day: str, *, allow_empty=False, **download_options):
    task = DownloadTask("index_daily_basic", DownloadMode.BY_POINT, points=(day,))
    ((params, rows, receipt),) = download_index_daily_basic_units(
        task, **download_options
    )
    source_day = index_daily_basic_source_day(day)
    if params != {"trade_date": source_day} or (not rows and not allow_empty):
        raise IndexDailyBasicError(f"{day} 指数每日指标源未返回可发布的数据")
    validate_index_daily_basic_rows(rows, {source_day})
    return rows, {**receipt, "params": params}


def audit_index_daily_basic_file(connection, path: Path, day: str):
    relation = read_parquet(path, hive_partitioning=False)
    columns = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    if [(column[0], column[1]) for column in columns] != list(
        INDEX_DAILY_BASIC_COLUMN_TYPES.items()
    ):
        return False, False, []
    keys = connection.execute(
        f"SELECT ts_code, trade_date, count(*) FROM {relation} GROUP BY 1, 2 ORDER BY 1, 2"
    ).fetchall()
    schema_valid = all(
        code and code.strip() and trade_date for code, trade_date, _ in keys
    )
    source_day = index_daily_basic_source_day(day)
    coverage_valid = (
        bool(keys)
        and schema_valid
        and all(
            trade_date == source_day and count == 1 for _, trade_date, count in keys
        )
    )
    return schema_valid, coverage_valid, [code for code, _, _ in keys]


def index_daily_basic_staging_root(lake_root: Path) -> Path:
    root = lake_root.resolve()
    if root == Path(DEFAULT_LAKE_ROOT):
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if staging.is_dir() and staging.resolve() == staging:
            return staging
        raise IndexDailyBasicError("正式候选目录不可用")
    if not any(
        root.is_relative_to(temp)
        for temp in (Path("/private/tmp"), Path(gettempdir()).resolve())
    ):
        raise IndexDailyBasicError("指数每日指标只接受正式 Lake 或隔离临时 Lake")
    staging = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if staging.resolve() != staging:
        raise IndexDailyBasicError("隔离候选目录指向其他位置")
    return staging


def verify_index_daily_basic_staging(
    lake_root: Path, staging: Path, target: Path
) -> None:
    source_root = staging if staging.is_dir() else staging.parent
    target_root = target.parent if target.parent.is_dir() else lake_root / "raw"
    if source_root.stat().st_dev != target_root.stat().st_dev:
        raise IndexDailyBasicError("候选与正式 Raw 必须位于同一文件系统")
    if os.statvfs(source_root).f_bavail < 1:
        raise IndexDailyBasicError("候选目录空间不足")


def index_daily_basic_file_sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_index_daily_basic_record(path: Path, facts: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = path.with_suffix(".tmp")
    candidate.write_text(json.dumps(facts, sort_keys=True), encoding="utf-8")
    os.replace(candidate, path)


def index_daily_basic_history_identity() -> dict:
    return {
        "source_contract": content_digest(INDEX_DAILY_BASIC_CONTRACT),
        "index_list": content_digest(dict(index_daily_basic_history_indices())),
    }


def read_index_daily_basic_history_plan(root: Path, batch_id: str) -> dict:
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    if (
        content_digest(plan) != batch_id
        or plan["identity"] != index_daily_basic_history_identity()
    ):
        raise IndexDailyBasicError("指数每日指标历史计划指纹或版本不符")
    return plan


def read_index_daily_basic_checkpoint(
    candidate, target, day, batch_id, *, history_plan=None, confirmed_missing_codes=()
):
    facts = json.loads(
        candidate.with_name("checkpoint.json").read_text(encoding="utf-8")
    )
    if (
        facts["date"] != day
        or facts["target"] != str(target)
        or facts["history_batch_id"] != batch_id
        or not facts["codes"]
        or not facts["file_sha256"]
        or not facts["source"]
    ):
        raise IndexDailyBasicError(f"{day} 的历史候选或单日记录不符")
    source = facts["source"]
    if batch_id is None:
        complete = source["params"] == {
            "trade_date": index_daily_basic_source_day(day)
        } and index_daily_basic_receipt_complete(source)
    else:
        expected = history_plan["expected_codes"][day]
        if tuple(source.get("confirmed_missing_codes", ())) != tuple(
            confirmed_missing_codes
        ) or facts["codes"] != index_daily_basic_history_delivery_codes(
            day, expected, source
        ):
            raise IndexDailyBasicError(f"{day} 指数代码与冻结的历史清单不符")
        units = source["units"]
        complete = (
            set(units) == set(expected)
            and all(
                unit["file_sha256"]
                and unit["params"]
                == index_daily_basic_range_params(code, *history_plan["ranges"][code])
                and index_daily_basic_receipt_complete(unit)
                for code, unit in units.items()
            )
            and all(
                receipt["params"] == {"trade_date": index_daily_basic_source_day(day)}
                and index_daily_basic_receipt_complete(receipt)
                for receipt in source.get("gap_receipts", [])
            )
        )
    if not complete:
        raise IndexDailyBasicError(f"{day} 的源请求区间或分页记录不符")
    return facts


def write_index_daily_basic_candidate(
    duckdb,
    connection,
    candidate,
    target,
    day,
    rows,
    source,
    *,
    original_sha: str | None,
    batch_id: str | None,
) -> dict:
    if index_daily_basic_file_sha(target) != original_sha:
        raise IndexDailyBasicError(f"{day} 的 Raw 目标在准备后发生变化")
    write_verified_tushare_raw_candidate(
        duckdb=duckdb,
        rows=rows,
        fields=INDEX_DAILY_BASIC_FIELDS,
        column_types=INDEX_DAILY_BASIC_COLUMN_TYPES,
        target_path=candidate,
        connection=connection,
    )
    schema_valid, coverage_valid, codes = audit_index_daily_basic_file(
        connection, candidate, day
    )
    if (
        not schema_valid
        or not coverage_valid
        or codes != sorted(row["ts_code"] for row in rows)
    ):
        raise IndexDailyBasicError(f"{day} 指数每日指标候选文件校验失败")
    facts = {
        "date": day,
        "target": str(target),
        "history_batch_id": batch_id,
        "source": source,
        "codes": codes,
        "file_sha256": index_daily_basic_file_sha(candidate),
        "original_sha256": original_sha,
        "published": False,
    }
    save_index_daily_basic_record(candidate.with_name("checkpoint.json"), facts)
    return facts


def publish_index_daily_basic_day(
    *,
    duckdb,
    lake_root: Path,
    day: str,
    run_id: str,
    log,
    previous_run_id: str | None = None,
    max_source_requests: int | None = None,
):
    target = raw_index_daily_basic_path(lake_root, day)
    staging = index_daily_basic_staging_root(lake_root)
    verify_index_daily_basic_staging(lake_root, staging, target)
    with duckdb.connect() as connection:
        if not index_daily_basic_open_days(connection, lake_root, day, day):
            raise IndexDailyBasicError(f"{day} 为休市日")
        candidate = raw_index_daily_basic_staging_path(staging, day, run_id=run_id)
        if previous_run_id and not candidate.with_name("checkpoint.json").is_file():
            previous = raw_index_daily_basic_staging_path(
                staging, day, run_id=previous_run_id
            )
            if previous.with_name("checkpoint.json").is_file():
                candidate = previous
        if candidate.with_name("checkpoint.json").is_file():
            facts = read_index_daily_basic_checkpoint(candidate, target, day, None)
        else:
            original_sha = index_daily_basic_file_sha(target)
            rows, receipt = download_index_daily_basic_day(
                day, max_requests=max_source_requests
            )
            log.info(
                "指数每日指标 %s 源返回 %d 行，接受 %d 页，发送 %d 次",
                day,
                len(rows),
                receipt["page_count"],
                receipt["request_count"],
            )
            facts = write_index_daily_basic_candidate(
                duckdb,
                connection,
                candidate,
                target,
                day,
                rows,
                receipt,
                original_sha=original_sha,
                batch_id=None,
            )

    promote_index_daily_basic_candidate(candidate, target, day, facts, log)
    return target, facts


def promote_index_daily_basic_candidate(candidate, target, day, facts, log):
    current = index_daily_basic_file_sha(target)
    if current != facts["file_sha256"]:
        if facts["published"] or current != facts["original_sha256"]:
            raise IndexDailyBasicError(f"{day} 正式文件与准备记录冲突")
        if index_daily_basic_file_sha(candidate) != facts["file_sha256"]:
            raise IndexDailyBasicError(f"{day} 候选文件的指纹不符")
        target.parent.mkdir(parents=True, exist_ok=True)
        if candidate.stat().st_dev != target.parent.stat().st_dev:
            raise IndexDailyBasicError("候选文件与 Raw 目标不在同一文件系统")
        log.info("指数每日指标 %s 候选校验通过，提升至 %s", day, target)
        os.replace(candidate, target)
        current = index_daily_basic_file_sha(target)
        if current != facts["file_sha256"]:
            raise IndexDailyBasicError(f"{day} 提升后的文件指纹不符")
    else:
        log.info("指数每日指标 %s 复用已发布文件和原候选记录", day)
    save_index_daily_basic_record(
        candidate.with_name("checkpoint.json"), {**facts, "published": True}
    )
    return current


def index_daily_basic_history_delivery_codes(day, expected, source):
    missing = source.get("confirmed_missing_codes", [])
    if not missing:
        return expected
    observed = [code for code in expected if code not in missing]
    receipts = source.get("gap_receipts", [])
    if (
        not observed
        or len(observed) + len(missing) != len(expected)
        or not receipts
        or receipts[-1]["params"] != {"trade_date": index_daily_basic_source_day(day)}
        or not index_daily_basic_receipt_complete(receipts[-1])
        or sum(rows for _, rows in receipts[-1]["pages"]) != len(observed)
    ):
        return None
    return observed


def index_daily_basic_evidence_matches(
    metadata, day, codes, file_sha=None, *, historical=False
):
    values = {key: value.value for key, value in metadata.items()}
    source = values.get("goldenshare/source", {})
    if historical:
        codes = index_daily_basic_history_delivery_codes(day, codes, source)
    return (
        codes is not None
        and values.get("goldenshare/trade_date") == day
        and values.get("goldenshare/codes") == codes
        and values.get("dagster/row_count") == len(codes)
        and bool(source)
        and bool(values.get("goldenshare/file_sha256"))
        and (file_sha is None or values["goldenshare/file_sha256"] == file_sha)
    )


def index_daily_basic_delivery_metadata(target, facts):
    return build_materialization_metadata(
        uri=target,
        row_count=len(facts["codes"]),
        observed_columns=INDEX_DAILY_BASIC_FIELDS,
        extra_metadata={
            "trade_date": facts["date"],
            "codes": facts["codes"],
            "file_sha256": facts["file_sha256"],
            "source": facts["source"],
            **(
                {"history_batch_id": facts["history_batch_id"]}
                if facts["history_batch_id"]
                else {}
            ),
        },
    )
