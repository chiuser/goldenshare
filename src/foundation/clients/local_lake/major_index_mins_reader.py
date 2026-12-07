from __future__ import annotations

import base64
import binascii
import json
import math
import os
import stat
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from datetime import time as clock_time
from pathlib import Path
from threading import Timer
from typing import Any

from goldenshare_technical_indicators.contracts import MAX_MINUTE_PAGE_ROWS

from src.foundation.clients.local_lake.major_index_mins_contract import (
    EXPECTED_BARS_PER_SESSION,
    GOLD_BAR_COLUMN_SPECS,
    GOLD_INDICATOR_COLUMN_SPECS,
    GOLD_INDICATOR_VERSION,
    GOLD_PARAMS_KEY,
    INDEX_MINUTE_CURSOR_VERSION,
    INDEX_TS_CODE_PATTERN,
    MAX_INDEX_MINUTE_PARTITION_FILES,
    SUPPORTED_INDEX_MINUTE_FREQS,
    TRADE_DATE_PARTITION_PATTERN,
    IndexMinuteDataset,
    major_index_minute_frequency_root,
)


class IndexMinuteReaderError(RuntimeError):
    code = "IM_QUERY_FAILED"


class IndexMinuteRequestError(IndexMinuteReaderError):
    code = "ID_REQUEST_INVALID"


class IndexMinuteSourceContractError(IndexMinuteReaderError):
    code = "IM_SOURCE_CONTRACT_INVALID"


class IndexMinuteQueryError(IndexMinuteReaderError):
    code = "IM_QUERY_FAILED"


@dataclass(frozen=True, slots=True)
class IndexMinuteReadRequest:
    ts_code: str
    freq: int
    start_date: date | None
    end_date: date | None
    limit: int
    cursor: str | None


@dataclass(frozen=True, slots=True)
class IndexMinuteReadPage:
    rows: tuple[dict[str, Any], ...]
    count: int
    has_more: bool
    next_cursor: str | None
    observed_start_date: date | None
    observed_end_date: date | None
    scanned_file_count: int
    elapsed_ms: float


@dataclass(frozen=True, slots=True)
class _PartitionFile:
    trade_date: date
    path: Path


MAX_INDEX_MINUTE_HISTORY_ROWS = 20_000
INDEX_MINUTE_HISTORY_DUCKDB_CONFIG = {"memory_limit": "512MB", "threads": "2"}
# Two independent streams share the original per-request resource envelope.
INDEX_MINUTE_HISTORY_PAIR_DUCKDB_CONFIG = {"memory_limit": "256MB", "threads": "1"}

# Gold five-minute bars end on these two trading-session grids, without the auction anchor.
_FIVE_MINUTE_CLOSE_TIMES = frozenset(
    clock_time(*divmod(minute, 60))
    for start, end in ((9 * 60 + 35, 11 * 60 + 30), (13 * 60 + 5, 15 * 60))
    for minute in range(start, end + 1, 5)
)
_INTRADAY_COLUMNS = ("ts_code", "freq", "trade_date", "trade_time", "close")
_INTRADAY_SCHEMA = tuple((name, dict(GOLD_BAR_COLUMN_SPECS)[name]) for name in _INTRADAY_COLUMNS)


class IndexMinuteHistoryBudgetError(IndexMinuteReaderError):
    """The bounded history read cannot satisfy its resource budget."""


class MajorIndexMinsLakeReader:
    def __init__(self, lake_root: Path) -> None:
        self._lake_root = lake_root.expanduser().resolve()
        self._prepared_history_partitions: dict[tuple[Any, ...], tuple[_PartitionFile, ...]] = {}

    def read_bars(self, request: IndexMinuteReadRequest) -> IndexMinuteReadPage:
        return self._read(request, dataset="bars")

    def read_indicators(self, request: IndexMinuteReadRequest) -> IndexMinuteReadPage:
        return self._read(request, dataset="indicators")

    def read_intraday_closes(
        self, *, trade_date: date, ts_codes: Sequence[str]
    ) -> dict[str, list[float]]:
        """Read one Gold partition and return closes only when the requested indexes are complete."""
        if not ts_codes:
            return {}

        try:
            frequency_root = major_index_minute_frequency_root(self._lake_root, "bars", 5)
            path = frequency_root / f"trade_date={trade_date.isoformat()}" / "part-000.parquet"
            if _contains_symlink(path, stop=self._lake_root):
                raise IndexMinuteSourceContractError("指数分钟分区不得使用符号链接。")
            info = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return {}
        except ValueError as exc:
            raise IndexMinuteSourceContractError("指数分钟分区路径越界。") from exc
        except OSError as exc:
            raise IndexMinuteQueryError("无法检查指数分钟分区。") from exc
        if not stat.S_ISREG(info.st_mode):
            raise IndexMinuteSourceContractError("指数分钟分区不是普通文件。")

        rows = _read_intraday_close_rows(path, ts_codes)
        closes: dict[str, list[float]] = {code: [] for code in ts_codes}
        previous = None
        for code, freq, row_date, stamp, close in rows:
            if (
                freq != 5 or row_date != trade_date or stamp is None or stamp.date() != trade_date
                or stamp.time() not in _FIVE_MINUTE_CLOSE_TIMES
                or close is None or not math.isfinite(close) or close <= 0
            ):
                raise IndexMinuteSourceContractError("指数五分钟行情的频率、日期、时点或收盘点位无效。")
            if (code, stamp) == previous:
                raise IndexMinuteSourceContractError("指数五分钟行情存在重复时点。")
            previous = (code, stamp)
            closes[code].append(close)

        if any(len(prices) != EXPECTED_BARS_PER_SESSION[5] for prices in closes.values()):
            return {}
        return closes

    def history_source_signature(
        self, request: IndexMinuteReadRequest, *, dataset: IndexMinuteDataset
    ) -> tuple[tuple[Any, ...], ...]:
        normalized, _ = normalize_index_minute_read_request(request, dataset=dataset)
        if normalized.cursor is not None:
            raise IndexMinuteRequestError("完整历史读取不接受 cursor。")
        file_stats: dict[Path, os.stat_result] = {}
        parts = _enumerate_partitions(self._lake_root, dataset=dataset, freq=normalized.freq,
                                      start_date=normalized.start_date, end_date=normalized.end_date,
                                      cursor=None, file_stats=file_stats)
        if len(parts) > MAX_INDEX_MINUTE_PARTITION_FILES:
            raise IndexMinuteHistoryBudgetError("完整历史超过分区预算。")
        self._prepared_history_partitions[(dataset, normalized.freq, normalized.start_date, normalized.end_date)] = parts
        while len(self._prepared_history_partitions) > 2:
            self._prepared_history_partitions.pop(next(iter(self._prepared_history_partitions)))
        signature = []
        for part in parts:
            info = file_stats[part.path]
            signature.append((part.trade_date.isoformat(), str(part.path), info.st_dev, info.st_ino,
                              info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        return tuple(signature)

    def read_complete_history(
        self, request: IndexMinuteReadRequest, *, dataset: IndexMinuteDataset,
        max_rows: int = MAX_INDEX_MINUTE_HISTORY_ROWS, timeout_seconds: float,
        value_columns: Sequence[str] | None = None,
        time_window: tuple[datetime, datetime] | None = None,
    ) -> IndexMinuteReadPage:
        """Read one bounded prefix without changing the public paging contract."""
        return self._read_complete_history(request, dataset=dataset, max_rows=max_rows,
            timeout_seconds=timeout_seconds, value_columns=value_columns,
            duckdb_config=INDEX_MINUTE_HISTORY_DUCKDB_CONFIG, time_window=time_window)

    def read_complete_history_pair(
        self, request: IndexMinuteReadRequest, *, timeout_seconds: float,
        max_rows: int = MAX_INDEX_MINUTE_HISTORY_ROWS,
        bar_value_columns: Sequence[str] | None = None,
        indicator_value_columns: Sequence[str] | None = None,
        time_window: tuple[datetime, datetime] | None = None,
    ) -> tuple[IndexMinuteReadPage, IndexMinuteReadPage]:
        """Read bars and indicators with one deadline and the single-read total budget."""
        started = time.perf_counter()
        selections = (("bars", bar_value_columns), ("indicators", indicator_value_columns))
        for dataset, values in selections:
            _history_columns(dataset, values)

        def read(dataset, values):
            remaining = timeout_seconds - (time.perf_counter() - started)
            if remaining <= 0:
                raise IndexMinuteHistoryBudgetError("完整历史读取超时。")
            return self._read_complete_history(request, dataset=dataset, max_rows=max_rows,
                timeout_seconds=remaining, value_columns=values,
                duckdb_config=INDEX_MINUTE_HISTORY_PAIR_DUCKDB_CONFIG, time_window=time_window)

        with ThreadPoolExecutor(max_workers=len(selections)) as pool:
            pending = [pool.submit(read, dataset, values) for dataset, values in selections]
            try:
                # Preserve bars-first error precedence. The executor closes only
                # after both bounded readers have released their connections.
                return pending[0].result(), pending[1].result()
            finally:
                for future in pending:
                    future.cancel()

    def _read_complete_history(
        self, request: IndexMinuteReadRequest, *, dataset: IndexMinuteDataset,
        max_rows: int, timeout_seconds: float, value_columns: Sequence[str] | None,
        duckdb_config: dict[str, str],
        time_window: tuple[datetime, datetime] | None = None,
    ) -> IndexMinuteReadPage:
        started = time.perf_counter()
        normalized, _ = normalize_index_minute_read_request(request, dataset=dataset)
        columns = _history_columns(dataset, value_columns)
        if normalized.cursor is not None:
            raise IndexMinuteRequestError("完整历史读取不接受 cursor。")
        if time_window is not None:
            if (not isinstance(time_window, tuple) or len(time_window) != 2
                    or any(type(stamp) is not datetime or stamp.tzinfo is not None for stamp in time_window)
                    or time_window[0] > time_window[1]
                    or normalized.start_date is None or normalized.end_date is None
                    or time_window[0].date() < normalized.start_date
                    or time_window[1].date() > normalized.end_date):
                raise IndexMinuteRequestError("完整历史时间范围须为请求日期内的上海本地首尾时间。")
        if isinstance(max_rows, bool) or not 1 <= max_rows <= MAX_INDEX_MINUTE_HISTORY_ROWS or timeout_seconds <= 0:
            raise IndexMinuteHistoryBudgetError("完整历史读取预算无效。")
        prepared_key = (dataset, normalized.freq, normalized.start_date, normalized.end_date)
        parts = self._prepared_history_partitions.pop(prepared_key, None)
        if parts is None:
            parts = _enumerate_partitions(self._lake_root, dataset=dataset, freq=normalized.freq,
                                          start_date=normalized.start_date, end_date=normalized.end_date, cursor=None)
        if len(parts) > MAX_INDEX_MINUTE_PARTITION_FILES:
            raise IndexMinuteHistoryBudgetError("完整历史超过分区预算。")
        if not parts:
            return _empty_page(started, scanned_file_count=0)
        import duckdb

        connection = duckdb.connect(database=":memory:", config=duckdb_config)
        timer = Timer(max(0.001, timeout_seconds - (time.perf_counter() - started)), connection.interrupt)
        timer.daemon = True
        timer.start()
        try:
            query_request = IndexMinuteReadRequest(normalized.ts_code, normalized.freq, normalized.start_date,
                                                  normalized.end_date, max_rows, None)
            rows = _query_rows(connection, partitions=parts, dataset=dataset, request=query_request,
                               decoded_cursor=None, columns=columns, time_window=time_window)
            if len(rows) > max_rows:
                raise IndexMinuteHistoryBudgetError("完整历史超过行数预算，不能截取后计算。")
            rows.reverse()
            if time.perf_counter() - started > timeout_seconds:
                raise IndexMinuteHistoryBudgetError("完整历史读取超时。")
        except IndexMinuteReaderError as exc:
            if time.perf_counter() - started >= timeout_seconds:
                raise IndexMinuteHistoryBudgetError("完整历史读取超时。") from exc
            raise
        finally:
            timer.cancel()
            connection.close()
        dates = [row["trade_date"] for row in rows]
        return IndexMinuteReadPage(tuple(rows), len(rows), False, None, min(dates) if dates else None,
                                   max(dates) if dates else None, len(parts), (time.perf_counter() - started) * 1000)

    def _read(
        self,
        request: IndexMinuteReadRequest,
        *,
        dataset: IndexMinuteDataset,
    ) -> IndexMinuteReadPage:
        started = time.perf_counter()
        if type(request.limit) is not int or not 1 <= request.limit <= MAX_MINUTE_PAGE_ROWS:
            raise IndexMinuteRequestError(f"limit 必须在 1 到 {MAX_MINUTE_PAGE_ROWS} 之间。")
        normalized, decoded_cursor = normalize_index_minute_read_request(request, dataset=dataset)
        partitions = _enumerate_partitions(
            self._lake_root,
            dataset=dataset,
            freq=normalized.freq,
            start_date=normalized.start_date,
            end_date=normalized.end_date,
            cursor=decoded_cursor,
        )
        if not partitions:
            return _empty_page(started, scanned_file_count=0)

        try:
            import duckdb
        except ImportError as exc:  # pragma: no cover - capability gate covers startup
            raise IndexMinuteQueryError("local-lake DuckDB 依赖不可用。") from exc

        connection = duckdb.connect(database=":memory:")
        selected_count = min(_initial_partition_count(normalized), len(partitions))
        rows: list[dict[str, Any]] = []
        try:
            while True:
                selected = partitions[:selected_count]
                rows = _query_rows(
                    connection,
                    partitions=selected,
                    dataset=dataset,
                    request=normalized,
                    decoded_cursor=decoded_cursor,
                )
                if len(rows) >= normalized.limit + 1 or selected_count == len(
                    partitions
                ):
                    break
                next_count = min(
                    len(partitions), max(selected_count + 1, selected_count * 2)
                )
                if next_count > MAX_INDEX_MINUTE_PARTITION_FILES:
                    raise IndexMinuteRequestError(
                        "指数分钟查询需要扫描超过 5000 个分区，请缩小日期范围。"
                    )
                selected_count = next_count
        except IndexMinuteReaderError:
            raise
        except Exception as exc:
            raise IndexMinuteQueryError("指数分钟 Lake 查询失败。") from exc
        finally:
            connection.close()

        has_more = len(rows) > normalized.limit
        page_rows = rows[: normalized.limit]
        page_rows.reverse()
        next_cursor = None
        if has_more and page_rows:
            first = page_rows[0]
            next_cursor = encode_index_minute_cursor(
                dataset=dataset,
                request=normalized,
                before_trade_date=first["trade_date"],
                before_trade_time=first["trade_time"],
            )

        observed_dates = [row["trade_date"] for row in page_rows]
        return IndexMinuteReadPage(
            rows=tuple(page_rows),
            count=len(page_rows),
            has_more=has_more,
            next_cursor=next_cursor,
            observed_start_date=min(observed_dates) if observed_dates else None,
            observed_end_date=max(observed_dates) if observed_dates else None,
            scanned_file_count=selected_count,
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )


def normalize_index_minute_read_request(
    request: IndexMinuteReadRequest,
    *,
    dataset: IndexMinuteDataset,
) -> tuple[IndexMinuteReadRequest, dict[str, Any] | None]:
    ts_code = request.ts_code.strip().upper()
    if not INDEX_TS_CODE_PATTERN.fullmatch(ts_code):
        raise IndexMinuteRequestError("tsCode 必须是六位代码加 SH/SZ/BJ 后缀。")
    try:
        freq = int(request.freq)
    except (TypeError, ValueError) as exc:
        raise IndexMinuteRequestError("freq 必须是整数分钟频率。") from exc
    if isinstance(request.freq, bool) or freq not in SUPPORTED_INDEX_MINUTE_FREQS:
        raise IndexMinuteRequestError("不支持的指数分钟频率。")
    if (
        request.start_date is not None
        and request.end_date is not None
        and request.start_date > request.end_date
    ):
        raise IndexMinuteRequestError("startDate 不能晚于 endDate。")

    decoded_cursor = _decode_cursor(request.cursor) if request.cursor else None
    if decoded_cursor is not None:
        if decoded_cursor["dataset"] != dataset:
            raise IndexMinuteRequestError("cursor 与当前数据集不匹配。")
        if decoded_cursor["freq"] != freq or decoded_cursor["tsCode"] != ts_code:
            raise IndexMinuteRequestError("cursor 与当前代码或频率不匹配。")
        if _optional_date(decoded_cursor["startDate"]) != request.start_date:
            raise IndexMinuteRequestError("cursor 与当前 startDate 不匹配。")
        if _optional_date(decoded_cursor["endDate"]) != request.end_date:
            raise IndexMinuteRequestError("cursor 与当前 endDate 不匹配。")

    return (
        IndexMinuteReadRequest(
            ts_code=ts_code,
            freq=freq,
            start_date=request.start_date,
            end_date=request.end_date,
            limit=request.limit,
            cursor=request.cursor,
        ),
        decoded_cursor,
    )


def _enumerate_partitions(
    lake_root: Path,
    *,
    dataset: IndexMinuteDataset,
    freq: int,
    start_date: date | None,
    end_date: date | None,
    cursor: dict[str, Any] | None,
    file_stats: dict[Path, os.stat_result] | None = None,
) -> tuple[_PartitionFile, ...]:
    try:
        frequency_root = major_index_minute_frequency_root(lake_root, dataset, freq)
    except ValueError as exc:
        raise IndexMinuteRequestError(str(exc)) from exc
    if not frequency_root.is_dir():
        return ()

    root = lake_root.expanduser().resolve()
    dataset_root = frequency_root.parent.resolve()
    cursor_date = date.fromisoformat(cursor["beforeTradeDate"]) if cursor is not None else None
    partitions: list[_PartitionFile] = []
    blocked_ancestor = _contains_symlink(frequency_root, stop=root)
    # Directory entries supply parent-link metadata. One non-following stat
    # supplies file type/link checks and, for history signatures, all identity
    # fields. It is reused only within this enumeration, never across requests.
    with os.scandir(frequency_root) as directories:
        for directory in directories:
            match = TRADE_DATE_PARTITION_PATTERN.fullmatch(directory.name)
            if match is None:
                continue
            partition_date = date.fromisoformat(match.group(1))
            if start_date is not None and partition_date < start_date:
                continue
            if end_date is not None and partition_date > end_date:
                continue
            if cursor_date is not None and partition_date > cursor_date:
                continue
            candidate = frequency_root / directory.name / "part-000.parquet"
            try:
                info = os.stat(candidate, follow_symlinks=False)
            except (FileNotFoundError, NotADirectoryError):
                continue
            if blocked_ancestor or directory.is_symlink() or stat.S_ISLNK(info.st_mode):
                raise IndexMinuteSourceContractError("指数分钟分区不得使用符号链接。")
            if not candidate.is_relative_to(root) or not candidate.is_relative_to(dataset_root):
                raise IndexMinuteSourceContractError("指数分钟分区路径越界。")
            if not stat.S_ISREG(info.st_mode):
                continue
            partitions.append(_PartitionFile(trade_date=partition_date, path=candidate))
            if file_stats is not None:
                file_stats[candidate] = info

    partitions.sort(key=lambda item: item.trade_date, reverse=True)
    return tuple(partitions)


def _contains_symlink(path: Path, *, stop: Path) -> bool:
    current = path
    while current != stop:
        if current.is_symlink():
            return True
        parent = current.parent
        if parent == current:
            return True
        current = parent
    return False


def _read_intraday_close_rows(path: Path, ts_codes: Sequence[str]) -> list[tuple]:
    import duckdb

    placeholders = ", ".join("?" for _ in ts_codes)
    columns = ", ".join(_INTRADAY_COLUMNS)
    # A row beyond the full cohort lets the caller detect a malformed oversized partition.
    limit = len(ts_codes) * EXPECTED_BARS_PER_SESSION[5] + 1
    try:
        with duckdb.connect(database=":memory:", config={"threads": 1, "temp_directory": ""}) as conn:
            cursor = conn.execute(
                f"""
                SELECT {columns}
                FROM read_parquet(?, hive_partitioning=false)
                WHERE ts_code IN ({placeholders})
                ORDER BY ts_code, trade_time
                LIMIT ?
                """,
                [str(path), *ts_codes, limit],
            )
            schema = tuple((name, str(column_type)) for name, column_type, *_ in cursor.description)
            if schema != _INTRADAY_SCHEMA:
                raise IndexMinuteSourceContractError("指数五分钟行情列的名称或类型不符合 Gold 合同。")
            return cursor.fetchall()
    except duckdb.Error as exc:
        raise IndexMinuteQueryError("指数五分钟行情分区读取失败。") from exc


def _initial_partition_count(request: IndexMinuteReadRequest) -> int:
    estimated = (
        math.ceil((request.limit + 1) / EXPECTED_BARS_PER_SESSION[request.freq]) + 2
    )
    if estimated > MAX_INDEX_MINUTE_PARTITION_FILES:
        raise IndexMinuteRequestError(
            "指数分钟查询需要扫描超过 5000 个分区，请缩小日期范围。"
        )
    return max(1, estimated)


def _normalize_duckdb_type(value: Any) -> str:
    normalized = str(value).upper()
    if normalized.startswith("TIMESTAMP"):
        return "TIMESTAMP"
    if normalized in {"TEXT", "STRING"}:
        return "VARCHAR"
    return normalized


def _history_columns(dataset: IndexMinuteDataset, values: Sequence[str] | None) -> tuple[str, ...] | None:
    if values is None:
        return None
    specs = GOLD_BAR_COLUMN_SPECS[:-1] if dataset == "bars" else GOLD_INDICATOR_COLUMN_SPECS
    keys = tuple(name for name, _ in specs[:4])
    allowed = {name for name, _ in specs[4:]}
    requested = tuple(values)
    if (not requested or not all(isinstance(name, str) and name in allowed for name in requested)
            or len(set(requested)) != len(requested)):
        raise IndexMinuteRequestError("完整历史值字段不符合原数据集输出合同。")
    return (*keys, *requested)


def _query_rows(
    connection: Any,
    *,
    partitions: Sequence[_PartitionFile],
    dataset: IndexMinuteDataset,
    request: IndexMinuteReadRequest,
    decoded_cursor: dict[str, Any] | None,
    columns: tuple[str, ...] | None = None,
    time_window: tuple[datetime, datetime] | None = None,
) -> list[dict[str, Any]]:
    import duckdb

    specs = GOLD_BAR_COLUMN_SPECS[:-1] if dataset == "bars" else GOLD_INDICATOR_COLUMN_SPECS
    output_columns = columns if columns is not None else tuple(name for name, _ in specs)
    extra = ("params_key", "indicator_version") if dataset == "indicators" else ()
    read_columns = (*output_columns, *(name for name in extra if name not in output_columns))
    projection = ", ".join(read_columns)
    paths = [str(part.path) for part in partitions]
    partition_dates = {str(part.path): part.trade_date for part in partitions}
    parameters: list[Any] = [paths, request.ts_code]
    cursor_where = ""
    if time_window is not None:
        if decoded_cursor is not None:
            raise IndexMinuteRequestError("完整历史时间范围不能与分页游标混用。")
        cursor_where = """
            WHERE trade_time BETWEEN CAST(? AS TIMESTAMP) AND CAST(? AS TIMESTAMP)
               OR trade_time IS NULL
               OR CAST(trade_time AS DATE) <> _partition_date
        """
        parameters.extend(time_window)
    if decoded_cursor is not None:
        before_date = decoded_cursor["beforeTradeDate"]
        before_stamp = f"{before_date} {decoded_cursor['beforeTradeTime']}"
        cursor_where = """
            WHERE _partition_date < CAST(? AS DATE)
               OR (_partition_date = CAST(? AS DATE) AND (
                   trade_time < CAST(? AS TIMESTAMP)
                   OR trade_time IS NULL
                   OR CAST(trade_time AS DATE) <> _partition_date
               ))
        """
        parameters.extend([before_date, before_date, before_stamp])
    parameters.append(request.limit + 1)
    partition_pattern = "trade_date=([0-9]{4}-[0-9]{2}-[0-9]{2})"
    sql = f"""
        WITH target AS (
            SELECT {projection}, filename AS _source_filename,
                   CAST(regexp_extract(filename, '{partition_pattern}', 1) AS DATE) AS _partition_date
            FROM read_parquet(?, filename=true, hive_partitioning=false)
            WHERE ts_code = ?
        )
        SELECT {projection}, _source_filename FROM target
        {cursor_where}
        ORDER BY _partition_date DESC, trade_time DESC NULLS FIRST
        LIMIT ?
    """
    try:
        cursor = connection.execute(sql, parameters)
        expected_types = dict(specs)
        expected = tuple((name, expected_types[name]) for name in read_columns) + (("_source_filename", "VARCHAR"),)
        actual = tuple((item[0], _normalize_duckdb_type(item[1])) for item in cursor.description)
        if actual != expected:
            raise IndexMinuteSourceContractError("指数分钟所用列的名称、顺序或类型不符合合同。")
        names = [item[0] for item in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    except IndexMinuteReaderError:
        raise
    except (duckdb.BinderException, duckdb.ConversionException, duckdb.IOException) as exc:
        raise IndexMinuteSourceContractError("指数分钟所用列或 Parquet 文件不符合合同。") from exc
    except duckdb.InvalidInputException as exc:
        message = str(exc).lower()
        if (("schema mismatch" in message and "column" in message)
                or ("parquet" in message and ("too small" in message or "magic" in message))):
            raise IndexMinuteSourceContractError("指数分钟所用列或 Parquet 文件不符合合同。") from exc
        raise IndexMinuteQueryError("指数分钟 Lake 查询失败。") from exc
    except Exception as exc:
        raise IndexMinuteQueryError("指数分钟 Lake 查询失败。") from exc
    return _validate_target_rows(rows, dataset=dataset, request=request,
                                 output_columns=output_columns, partition_dates=partition_dates)


def _validate_target_rows(
    rows: list[dict[str, Any]], *, dataset: IndexMinuteDataset,
    request: IndexMinuteReadRequest, output_columns: tuple[str, ...],
    partition_dates: dict[str, date],
) -> list[dict[str, Any]]:
    previous = None
    for row in rows:
        day, stamp = row["trade_date"], row["trade_time"]
        filename = row["_source_filename"]
        if (row["ts_code"] != request.ts_code or row["freq"] != request.freq
                or day is None or stamp is None or filename is None
                or filename not in partition_dates or day != partition_dates[filename]
                or stamp.date() != day or stamp.strftime("%H:%M:%S") > "15:00:00"
                or (request.freq != 1 and stamp.strftime("%H:%M:%S") == "09:30:00")):
            raise IndexMinuteSourceContractError("指数分钟目标行的身份、频率、日期或时间不符合合同。")
        if dataset == "bars":
            for name in ("open", "high", "low", "close", "vol", "amount"):
                if name in output_columns and (row[name] is None or not math.isfinite(row[name])):
                    raise IndexMinuteSourceContractError("指数分钟目标行的行情数值不符合合同。")
            if "exchange" in output_columns and row["exchange"] in (None, ""):
                raise IndexMinuteSourceContractError("指数分钟目标行缺少交易所。")
        else:
            if row["params_key"] != GOLD_PARAMS_KEY or row["indicator_version"] != GOLD_INDICATOR_VERSION:
                raise IndexMinuteSourceContractError("指数分钟目标行的指标参数或版本不符合合同。")
            if "observation_count" in output_columns and (row["observation_count"] is None or row["observation_count"] < 1):
                raise IndexMinuteSourceContractError("指数分钟目标行的指标计数不符合合同。")
        current = (day, stamp)
        if previous is not None and not current < previous:
            raise IndexMinuteSourceContractError("指数分钟目标行的时间重复或乱序。")
        previous = current
        row.pop("_source_filename")
        if dataset == "indicators":
            for name in ("params_key", "indicator_version"):
                if name not in output_columns:
                    row.pop(name)
    return rows


def encode_index_minute_cursor(
    *,
    dataset: IndexMinuteDataset,
    request: IndexMinuteReadRequest,
    before_trade_date: date,
    before_trade_time: datetime,
) -> str:
    payload = {
        "v": INDEX_MINUTE_CURSOR_VERSION,
        "dataset": dataset,
        "tsCode": request.ts_code,
        "freq": request.freq,
        "startDate": request.start_date.isoformat() if request.start_date else None,
        "endDate": request.end_date.isoformat() if request.end_date else None,
        "beforeTradeDate": before_trade_date.isoformat(),
        "beforeTradeTime": before_trade_time.strftime("%H:%M:%S.%f"),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode()
    return encoded.rstrip("=")


def _decode_cursor(value: str) -> dict[str, Any]:
    try:
        padded = value + "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    except (
        ValueError,
        UnicodeDecodeError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise IndexMinuteRequestError("cursor 不合法。") from exc
    if not isinstance(payload, dict) or payload.get("v") != INDEX_MINUTE_CURSOR_VERSION:
        raise IndexMinuteRequestError("cursor 版本不支持。")
    required = {
        "dataset",
        "tsCode",
        "freq",
        "startDate",
        "endDate",
        "beforeTradeDate",
        "beforeTradeTime",
    }
    if set(payload) != required | {"v"}:
        raise IndexMinuteRequestError("cursor 字段不完整或包含未知字段。")
    try:
        normalized_code = str(payload["tsCode"]).strip().upper()
        if not INDEX_TS_CODE_PATTERN.fullmatch(normalized_code):
            raise ValueError
        normalized_freq = int(payload["freq"])
        if normalized_freq not in SUPPORTED_INDEX_MINUTE_FREQS:
            raise ValueError
        date.fromisoformat(str(payload["beforeTradeDate"]))
        clock_time.fromisoformat(str(payload["beforeTradeTime"]))
        if payload["startDate"] is not None:
            date.fromisoformat(str(payload["startDate"]))
        if payload["endDate"] is not None:
            date.fromisoformat(str(payload["endDate"]))
    except (TypeError, ValueError) as exc:
        raise IndexMinuteRequestError("cursor 时间或身份边界不合法。") from exc
    if payload["dataset"] not in {"bars", "indicators"}:
        raise IndexMinuteRequestError("cursor 数据集不支持。")
    payload["tsCode"] = normalized_code
    payload["freq"] = normalized_freq
    return payload


def _optional_date(value: Any) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise IndexMinuteRequestError("cursor 日期不合法。") from exc


def _empty_page(started: float, *, scanned_file_count: int) -> IndexMinuteReadPage:
    return IndexMinuteReadPage(
        rows=(),
        count=0,
        has_more=False,
        next_cursor=None,
        observed_start_date=None,
        observed_end_date=None,
        scanned_file_count=scanned_file_count,
        elapsed_ms=(time.perf_counter() - started) * 1000,
    )
