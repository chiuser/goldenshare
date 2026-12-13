"""Validate source units and publish one ETF share-size Raw partition."""

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from operator import itemgetter

import pandas as pd

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_COLUMN_TYPES,
    ETF_SHARE_SIZE_FIELDS,
    ETF_SHARE_SIZE_HISTORY_END,
    ETF_SHARE_SIZE_HISTORY_START,
    EtfShareSizeError,
    etf_share_size_iso_day,
)
from orchestrator.defs.paths import (
    etf_share_size_staging_root,
    raw_etf_share_size_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.sensors.cn_a_trade_day_sensor import (
    is_sse_open_day,
    load_open_day_keys_through_today,
)
from orchestrator.tushare_download import (
    DownloadError,
    DownloadMode,
    DownloadProgressEvent,
    DownloadStatus,
    DownloadTask,
    TimeRange,
    TushareDownloader,
)
from orchestrator.tushare_download.contract_registry import content_digest
from orchestrator.tushare_download.contracts.etf_share_size import (
    ETF_SHARE_SIZE_CONTRACT,
    ETF_SHARE_SIZE_DATASET,
    ETF_SHARE_SIZE_PAGE_SIZE,
)

_VERSION = ETF_SHARE_SIZE_CONTRACT.version
_COLUMNS = ", ".join(f'"{field}"' for field in ETF_SHARE_SIZE_FIELDS)
_DECIMAL_WIDTHS = {
    index: tuple(map(int, kind[8:-1].split(",")))
    for index, kind in enumerate(ETF_SHARE_SIZE_COLUMN_TYPES.values())
    if kind.startswith("DECIMAL(")
}


@dataclass(frozen=True)
class EtfShareSizeFile:
    row_count: int
    trade_dates: tuple[str, ...]
    source_digest: str


def _source_params(days):
    if len(days) == 1:
        return {"trade_date": days[0].replace("-", "")}
    return {
        "start_date": days[0].replace("-", ""),
        "end_date": days[-1].replace("-", ""),
    }


def _validate_source_days(days, mode):
    if (
        not (len(days) == 1 if mode == DownloadMode.BY_POINT else 2 <= len(days) <= 5)
        or tuple(sorted(set(days))) != days
    ):
        raise EtfShareSizeError("ETF 份额规模来源开市日清单不符")
    for day in days:
        etf_share_size_iso_day(day)


def validate_etf_share_size_receipt(source, days, *, mode):
    _validate_source_days(days, mode)
    pages = source["pages"]
    if (
        source["contract"] != ETF_SHARE_SIZE_DATASET
        or source["version"] != _VERSION
        or source["mode"] != mode.name
        or source["days"] != list(days)
        or source["params"] != _source_params(days)
        or not pages
        or any(
            page != [index * ETF_SHARE_SIZE_PAGE_SIZE, ETF_SHARE_SIZE_PAGE_SIZE]
            for index, page in enumerate(pages[:-1])
        )
        or pages[-1][0] != (len(pages) - 1) * ETF_SHARE_SIZE_PAGE_SIZE
        or not 0 <= pages[-1][1] < ETF_SHARE_SIZE_PAGE_SIZE
        or source["termination"] != ("empty" if pages[-1][1] == 0 else "short")
        or source["window_row_count"] != sum(count for _, count in pages)
        or source["request_count"] != len(pages) + source["retry_count"]
        or source["retry_count"] < 0
        or not source["received_at"]
        or not source["download_id"]
    ):
        raise EtfShareSizeError("ETF 份额规模来源与分页终点不符")


def _exact_decimal(value, index):
    if type(value) not in (int, Decimal):
        raise ValueError("必须是源数值")
    value = Decimal(value)
    precision, scale = _DECIMAL_WIDTHS[index]
    with localcontext() as context:
        context.prec = precision + 1
        if not value.is_finite() or value.copy_abs() >= 10 ** (precision - scale):
            raise ValueError("超过 Raw 数值范围")
        # Small source exponents may be arbitrary; quantize is finite and bounded.
        fixed = value.quantize(Decimal(1).scaleb(-scale))
    if fixed != value:
        raise ValueError("不能按 Raw 精度无损保存")
    return fixed if fixed else fixed.copy_abs()


def _validated_rows(records, days):
    source_days = {day.replace("-", "") for day in days}
    keys = set()
    rows = []
    for record in records:
        values = record.as_mapping()
        day, code = values["trade_date"], values["ts_code"]
        if day not in source_days or not isinstance(code, str) or not code.strip():
            raise EtfShareSizeError(f"源日期或 ETF 代码无效：{day!r}，{code!r}")
        key = (day, code)
        if key in keys:
            raise EtfShareSizeError(f"ETF 份额规模源业务键重复：{key!r}")
        keys.add(key)
        row = []
        for index, field in enumerate(ETF_SHARE_SIZE_FIELDS):
            value = values[field]
            try:
                if value is not None:
                    if index in _DECIMAL_WIDTHS:
                        value = _exact_decimal(value, index)
                    elif not isinstance(value, str):
                        raise ValueError("必须是源文本")
            except ValueError as error:
                raise EtfShareSizeError(
                    f"{key!r} 字段 {field} 的源值 {value!r} {error}"
                ) from error
            row.append(value)
        rows.append(tuple(row))
    return rows


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EtfShareSizeError(f"ETF 份额规模交付记录不可读取：{path}") from error


def download_etf_share_size_unit(task, days, *, diagnostics, control=None):
    """Use one existing download session and validate it before preparing files."""
    _validate_source_days(days, task.mode)
    if task.mode == DownloadMode.BY_POINT:
        if task.points != days:
            raise EtfShareSizeError("ETF 份额规模单日请求日期与分区不符")
    elif task.mode != DownloadMode.BY_RANGE or task.time_range != TimeRange(
        days[0], days[-1]
    ):
        raise EtfShareSizeError("ETF 份额规模历史请求区间与开市日清单不符")
    pages = []
    received_at = None

    def observe(event):
        nonlocal received_at
        if event.event == DownloadProgressEvent.PAGE_COMPLETED and event.page_accepted:
            pages.append([event.page_position.offset, event.page_row_count])
            received_at = event.updated_at

    with TushareDownloader.load().download(
        task, control=control, on_progress=observe
    ) as session:
        try:
            (unit,) = tuple(session)
            if (
                session.summary.status != DownloadStatus.SUCCEEDED
                or not unit.termination.all_scopes_complete
                or unit.termination.accepted_scope_count != 1
                or not unit.observed_field_sets
                or any(
                    len(fields) != len(ETF_SHARE_SIZE_FIELDS)
                    or set(fields) != set(ETF_SHARE_SIZE_FIELDS)
                    for fields in unit.observed_field_sets
                )
                or len(pages) != unit.statistics.accepted_page_count
                or not pages
                or unit.termination.last_position.offset != pages[-1][0]
            ):
                raise EtfShareSizeError("ETF 份额规模源列或完整分页证据不符")
            (request_input,) = unit.request_inputs
            receipt = {
                "contract": unit.unit.contract_name,
                "version": unit.unit.contract_version,
                "mode": unit.unit.mode.name,
                "days": list(days),
                "params": dict(request_input),
                "pages": pages,
                "window_row_count": len(unit.records),
                "request_count": unit.statistics.request_count,
                "retry_count": unit.statistics.retry_count,
                "download_id": session.task_id,
                "received_at": received_at,
                "termination": "empty" if pages[-1][1] == 0 else "short",
            }
            validate_etf_share_size_receipt(receipt, days, mode=task.mode)
            return _validated_rows(unit.records, days), receipt
        except (DownloadError, EtfShareSizeError) as error:
            failed = error.source_position if isinstance(error, DownloadError) else None
            _write_json(
                diagnostics,
                {
                    "days": list(days),
                    "pages": pages,
                    "request_count": session.summary.request_count,
                    "failed_offset": failed.offset if failed else None,
                    "reason": str(error),
                },
            )
            raise


def etf_share_size_file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _cursor_rows(cursor):
    while rows := cursor.fetchmany(1024):
        yield from rows


def _row_digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        encoded = [
            format(value, f".{_DECIMAL_WIDTHS[index][1]}f")
            if isinstance(value, Decimal)
            else value
            for index, value in enumerate(row)
        ]
        digest.update(
            json.dumps(encoded, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
            + b"\n"
        )
    return digest.hexdigest()


def inspect_etf_share_size_file(connection, path):
    relation = read_parquet(path, hive_partitioning=False)
    columns = connection.execute(f"DESCRIBE SELECT * FROM {relation}").fetchall()
    if [(name, kind) for name, kind, *_ in columns] != list(
        ETF_SHARE_SIZE_COLUMN_TYPES.items()
    ):
        raise EtfShareSizeError("ETF 份额规模文件物理列或类型不符")
    groups = connection.execute(
        f"""SELECT trade_date, count(*) AS rows,
                   count(DISTINCT ts_code) FILTER (WHERE trim(ts_code) <> '') AS keys
            FROM {relation} GROUP BY trade_date ORDER BY trade_date"""
    ).fetchall()
    for day, count, distinct in groups:
        if day is None or not re.fullmatch(r"[0-9]{8}", day) or count != distinct:
            raise EtfShareSizeError(f"ETF 份额规模文件日期或非空唯一键不符：{day!r}")
        etf_share_size_iso_day(f"{day[:4]}-{day[4:6]}-{day[6:]}")
    cursor = connection.execute(
        f"SELECT {_COLUMNS} FROM {relation} ORDER BY trade_date, ts_code"
    )
    return EtfShareSizeFile(
        sum(count for _, count, _ in groups),
        tuple(day for day, _, _ in groups),
        _row_digest(_cursor_rows(cursor)),
    )


def etf_share_size_rows_digest(rows):
    return _row_digest(sorted(rows, key=itemgetter(0, 1)))


def write_etf_share_size_candidate(connection, path, rows):
    """Write exact source columns and reconcile the result before sealing it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame.from_records(rows, columns=ETF_SHARE_SIZE_FIELDS)
    connection.register("etf_share_size_source", frame)
    projection = ", ".join(
        f'CAST("{field}" AS {kind}) AS "{field}"'
        for field, kind in ETF_SHARE_SIZE_COLUMN_TYPES.items()
    )
    expected = f"SELECT {projection} FROM etf_share_size_source"
    ordered = f"{expected} ORDER BY trade_date, ts_code"
    try:
        source_digest = etf_share_size_rows_digest(rows)
        connection.execute(copy_query_to_parquet(ordered, path))
        relation = read_parquet(path, hive_partitioning=False)
        difference = connection.execute(
            f"""SELECT count(*) FROM (
                ({expected} EXCEPT ALL SELECT * FROM {relation})
                UNION ALL
                (SELECT * FROM {relation} EXCEPT ALL {expected})
            ) differences"""
        ).fetchone()[0]
        if difference:
            raise EtfShareSizeError(f"ETF 份额规模日候选与源相差 {difference} 行")
    finally:
        connection.unregister("etf_share_size_source")
    return {
        "file_sha256": etf_share_size_file_sha256(path),
        "source_row_count": len(rows),
        "source_digest": source_digest,
    }


def _prepare_day(connection, path, day, rows, source, run_id):
    facts = write_etf_share_size_candidate(connection, path, rows)
    return {
        "day": day,
        "history_batch_id": None,
        "window_id": None,
        "candidate_run_id": run_id,
        "file_sha256": facts["file_sha256"],
        "source": {
            **source,
            "source_row_count": facts["source_row_count"],
            "source_digest": facts["source_digest"],
        },
    }


def _run_directory(staging, run_id, day):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise EtfShareSizeError("ETF 份额规模运行编号无效")
    return staging / "runs" / run_id / f"trade_date={day}"


def _history_delivery(connection, calendar, staging, day, batch_id):
    if not re.fullmatch(r"[a-f0-9]{64}", batch_id):
        raise EtfShareSizeError("ETF 份额规模历史批次号无效")
    batch = staging / "history" / batch_id
    directory = batch / f"trade_date={day}"
    plan = _read_json(batch / "plan.json")
    delivery = _read_json(directory / "delivery.json")
    window_id = delivery["window_id"]
    if not isinstance(window_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", window_id):
        raise EtfShareSizeError("ETF 份额规模历史窗口编号无效")
    marker = _read_json(batch / "windows" / f"{window_id}.json")
    window = plan["windows"][window_id]
    days = tuple(etf_share_size_iso_day(item) for item in window["days"])
    if (
        content_digest(plan) != batch_id
        or plan["contract_version"] != _VERSION
        or not days
        or not ETF_SHARE_SIZE_HISTORY_START <= plan["start_date"] <= days[0]
        or not days[-1] <= plan["end_date"]
    ):
        raise EtfShareSizeError("ETF 份额规模历史批次与窗口不一致")
    validate_history_delivery(delivery, batch_id, window_id, window, marker, day)
    if (
        load_open_day_keys_through_today(connection, calendar, days[-1], days[0])
        != days
    ):
        raise EtfShareSizeError("ETF 份额规模历史窗口与 SSE 连续开市日不符")
    return directory, delivery


def validate_history_delivery(delivery, batch_id, window_id, window, marker, day):
    days = tuple(window["days"])
    if (
        not 2 <= len(days) <= 5
        or tuple(sorted(set(days))) != days
        or day not in days
        or day not in window["targets"]
        or delivery["day"] != day
        or delivery["history_batch_id"] != batch_id
        or delivery["window_id"] != window_id
        or marker["history_batch_id"] != batch_id
        or marker["window_id"] != window_id
        or marker["day_evidence"].get(day) != content_digest(delivery)
    ):
        raise EtfShareSizeError("ETF 份额规模历史批次、窗口或日交付记录不一致")
    validate_etf_share_size_receipt(
        delivery["source"], days, mode=DownloadMode.BY_RANGE
    )


def _correction_amounts(correction):
    try:
        nav = _exact_decimal(
            Decimal(correction["nav"]), ETF_SHARE_SIZE_FIELDS.index("nav")
        )
        total = _exact_decimal(
            Decimal(correction["total_size"]), ETF_SHARE_SIZE_FIELDS.index("total_size")
        )
    except (InvalidOperation, ValueError) as error:
        raise EtfShareSizeError("ETF 份额规模批准补值的数值或精度无效") from error
    if nav <= 0 or total <= 0:
        raise EtfShareSizeError("ETF 份额规模批准补值必须为正数")
    return total, nav


def _verify_correction(connection, path, day, source, file, correction):
    fresh = correction["fresh_source"]
    validate_etf_share_size_receipt(fresh, (day,), mode=DownloadMode.BY_POINT)
    relation = read_parquet(path, hive_partitioning=False)
    code = correction["ts_code"]
    values = connection.execute(
        f"SELECT total_size, nav FROM {relation} WHERE ts_code = ?", [code]
    ).fetchall()
    if (
        values != [_correction_amounts(correction)]
        or file.source_digest != correction["published_digest"]
    ):
        raise EtfShareSizeError(f"{day} ETF 份额规模正式文件与批准的补值不符")
    restored = connection.execute(
        f"""SELECT * REPLACE (
                CASE WHEN ts_code = ? THEN NULL ELSE total_size END AS total_size,
                CASE WHEN ts_code = ? THEN NULL ELSE nav END AS nav
              ) FROM {relation} ORDER BY trade_date, ts_code""",
        [code, code],
    )
    if _row_digest(_cursor_rows(restored)) != source["source_digest"]:
        raise EtfShareSizeError(f"{day} ETF 份额规模候选修改了批准范围外的数据")


def verify_etf_share_size_file(connection, path, day, source, *, correction=None):
    file = inspect_etf_share_size_file(connection, path)
    if (
        file.trade_dates != (day.replace("-", ""),)
        or not 0
        < file.row_count
        == source["source_row_count"]
        <= source["window_row_count"]
        or (correction is None and file.source_digest != source["source_digest"])
    ):
        raise EtfShareSizeError(
            f"{day} ETF 份额规模文件与封存源不符，实际 {file.row_count} 行、"
            f"交易日 {file.trade_dates}、摘要 {file.source_digest}，"
            f"预期 {source['source_row_count']} 行、摘要 {source['source_digest']}"
        )
    if correction is not None:
        _verify_correction(connection, path, day, source, file, correction)
    return file


def _prepare_correction(
    connection, staging, target, checkpoint_dir, day, run_id, correction
):
    original = _read_json(
        _run_directory(staging, correction["original_run_id"], day) / "delivery.json"
    )
    if (
        original["day"] != day
        or original["history_batch_id"] is not None
        or "correction" in original
    ):
        raise EtfShareSizeError(f"{day} ETF 份额规模更正须以该日首次发布为依据")
    if (
        not target.is_file()
        or etf_share_size_file_sha256(target) != original["file_sha256"]
    ):
        raise EtfShareSizeError(f"{day} ETF 份额规模更正前的正式文件身份与原发布不符")
    source = original["source"]
    validate_etf_share_size_receipt(source, (day,), mode=DownloadMode.BY_POINT)
    verify_etf_share_size_file(connection, target, day, source)
    relation = read_parquet(target, hive_partitioning=False)
    code = correction["ts_code"]
    expected = _correction_amounts(correction)
    original_row = connection.execute(
        f"SELECT {_COLUMNS} FROM {relation} WHERE ts_code = ?", [code]
    ).fetchone()
    if original_row is None or original_row[4:6] != (None, None):
        raise EtfShareSizeError(f"{day} {code} 的原单位净值和总规模须均为空")
    rows, fresh = download_etf_share_size_unit(
        DownloadTask(ETF_SHARE_SIZE_DATASET, DownloadMode.BY_POINT, points=(day,)),
        (day,),
        diagnostics=checkpoint_dir / "failure.json",
    )
    fresh_row = next((row for row in rows if row[1] == code), None)
    if fresh_row != (*original_row[:4], *expected, *original_row[6:]):
        raise EtfShareSizeError(f"{day} {code} 的源回包与批准的两项补值不符")

    connection.execute(
        """CREATE TEMP TABLE etf_share_size_correction AS
        SELECT ?::VARCHAR AS ts_code, ?::DECIMAL(24,6) AS total_size, ?::DECIMAL(18,8) AS nav""",
        [code, *expected],
    )
    candidate = checkpoint_dir / "part-000.parquet"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    connection.execute(
        copy_query_to_parquet(
            f"""SELECT base.* REPLACE (coalesce(c.total_size, base.total_size) AS total_size,
                                   coalesce(c.nav, base.nav) AS nav)
        FROM {relation} base LEFT JOIN etf_share_size_correction c USING (ts_code)
        ORDER BY base.trade_date, base.ts_code""",
            candidate,
        )
    )
    published = inspect_etf_share_size_file(connection, candidate)
    evidence = {
        **correction,
        "original_file_sha256": original["file_sha256"],
        "fresh_source": {**fresh, "source_digest": etf_share_size_rows_digest(rows)},
        "published_digest": published.source_digest,
    }
    return candidate, {
        **original,
        "candidate_run_id": run_id,
        "file_sha256": etf_share_size_file_sha256(candidate),
        "correction": evidence,
    }


@contextmanager
def etf_share_size_day_lock(staging, day):
    lock_path = staging / "locks" / f"{day}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise EtfShareSizeError(f"{day} ETF 份额规模已有发布作业") from error
        yield


def publish_etf_share_size_day(
    *,
    duckdb,
    lake_root,
    day,
    run_id,
    log,
    previous_run_id=None,
    history_batch_id=None,
    correction=None,
):
    day = etf_share_size_iso_day(day)
    if day < ETF_SHARE_SIZE_HISTORY_START:
        raise EtfShareSizeError(f"{day} 早于 ETF 份额规模历史起点")
    if history_batch_id is None and day <= ETF_SHARE_SIZE_HISTORY_END:
        raise EtfShareSizeError(f"{day} ETF 份额规模历史分区必须提供 history_batch_id")
    if history_batch_id is not None and correction is not None:
        raise EtfShareSizeError("ETF 份额规模单日更正不可与历史批次一起提交")
    target = raw_etf_share_size_path(lake_root, day)
    staging = etf_share_size_staging_root(lake_root)
    with etf_share_size_day_lock(staging, day), duckdb.connect() as connection:
        calendar = silver_trade_calendar_path(lake_root)
        if history_batch_id is not None:
            checkpoint_dir, delivery = _history_delivery(
                connection, calendar, staging, day, history_batch_id
            )
            candidate = checkpoint_dir / "part-000.parquet"
        else:
            if not is_sse_open_day(connection, calendar, day):
                raise EtfShareSizeError(f"{day} ETF 份额规模分区不属于 SSE 开市日")
            checkpoint_dir = _run_directory(staging, run_id, day)
            previous_delivery = (
                _run_directory(staging, previous_run_id, day) / "delivery.json"
                if previous_run_id
                else None
            )
            if previous_delivery is not None and (
                previous_delivery.is_file() or target.exists()
            ):
                delivery = _read_json(previous_delivery)
                if delivery["day"] != day or delivery["history_batch_id"] is not None:
                    raise EtfShareSizeError("ETF 份额规模原运行交付记录不属于本分区")
                previous_correction = delivery.get("correction")
                if (correction is None) != (previous_correction is None) or (
                    correction is not None
                    and any(
                        previous_correction.get(key) != value
                        for key, value in correction.items()
                    )
                ):
                    raise EtfShareSizeError(
                        "ETF 份额规模续跑须保持原已批准的更正范围及数值"
                    )
                candidate = (
                    _run_directory(staging, delivery["candidate_run_id"], day)
                    / "part-000.parquet"
                )
            elif correction is not None:
                candidate, delivery = _prepare_correction(
                    connection, staging, target, checkpoint_dir, day, run_id, correction
                )
            else:
                rows, source = download_etf_share_size_unit(
                    DownloadTask(
                        ETF_SHARE_SIZE_DATASET, DownloadMode.BY_POINT, points=(day,)
                    ),
                    (day,),
                    diagnostics=checkpoint_dir / "failure.json",
                )
                if not rows:
                    _write_json(checkpoint_dir / "failure.json", source)
                    raise EtfShareSizeError(f"{day} 开市日 ETF 份额规模源暂为空")
                candidate = checkpoint_dir / "part-000.parquet"
                delivery = _prepare_day(
                    connection, candidate, day, rows, source, run_id
                )
            validate_etf_share_size_receipt(
                delivery["source"], (day,), mode=DownloadMode.BY_POINT
            )
            _write_json(checkpoint_dir / "delivery.json", delivery)

        metadata, _ = publish_etf_share_size_delivery(
            connection, checkpoint_dir, candidate, target, delivery, run_id, log
        )
        return metadata


def publish_etf_share_size_delivery(
    connection, checkpoint_dir, candidate, target, delivery, run_id, log
):
    day = delivery["day"]
    history_batch_id = delivery["history_batch_id"]
    source = delivery["source"]
    correction = delivery.get("correction")
    candidate_exists = candidate.is_file()
    if candidate_exists:
        verify_etf_share_size_file(
            connection, candidate, day, source, correction=correction
        )
        if etf_share_size_file_sha256(candidate) != delivery["file_sha256"]:
            raise EtfShareSizeError(f"{day} ETF 份额规模候选文件指纹不符")
    if correction is not None and not target.is_file():
        raise EtfShareSizeError(f"{day} ETF 份额规模更正须保有原正式文件")
    replace_original = (
        correction is not None
        and candidate_exists
        and etf_share_size_file_sha256(target) == correction["original_file_sha256"]
    )
    if target.exists() and not replace_original:
        try:
            file = verify_etf_share_size_file(
                connection, target, day, source, correction=correction
            )
        except EtfShareSizeError as error:
            raise EtfShareSizeError(
                f"{day} ETF 份额规模正式文件冲突：{error}"
            ) from error
        target_hash = etf_share_size_file_sha256(target)
        if not candidate_exists and target_hash != delivery["file_sha256"]:
            raise EtfShareSizeError(f"{day} ETF 份额规模恢复时正式文件指纹不符")
        log.info("%s ETF 份额规模复用已发布文件", day)
    else:
        if not candidate_exists:
            raise EtfShareSizeError(f"{day} ETF 份额规模候选文件缺失")
        target.parent.mkdir(parents=True, exist_ok=True)
        if candidate.stat().st_dev != target.parent.stat().st_dev:
            raise EtfShareSizeError("ETF 份额规模候选与正式目标不在同一文件系统")
        os.replace(candidate, target)
        target_hash = etf_share_size_file_sha256(target)
        if target_hash != delivery["file_sha256"]:
            raise EtfShareSizeError(f"{day} ETF 份额规模正式文件提升后指纹不符")
        file = verify_etf_share_size_file(
            connection, target, day, source, correction=correction
        )
        log.info("%s ETF 份额规模发布 %s 行至 %s", day, file.row_count, target)
    file_version = stat_version(target)
    _write_json(
        checkpoint_dir / "checkpoint.json",
        {
            "day": day,
            "file_sha256": target_hash,
            "source_digest": file.source_digest,
            "file_version": file_version,
            "run_id": run_id,
            **({"correction": correction} if correction is not None else {}),
        },
    )
    metadata = build_materialization_metadata(
        uri=target,
        row_count=file.row_count,
        observed_columns=ETF_SHARE_SIZE_FIELDS,
        extra_metadata={
            "trade_date": day,
            "source": source,
            "file_sha256": target_hash,
            "audit_file_version": file_version,
            **({"source_correction": correction} if correction is not None else {}),
            **(
                {"history_batch_id": history_batch_id}
                if history_batch_id is not None
                else {}
            ),
        },
    )
    return metadata, file
