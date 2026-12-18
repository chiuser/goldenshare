"""Read only the selected ETF minute partitions and their DG name reference."""

import asyncio
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
import re
from stat import S_ISDIR, S_ISREG
from threading import Timer
from time import monotonic

import duckdb
import httpx

from src.foundation.clients.local_lake.reference_data_reader import (
    TRADE_CALENDAR_LOCATION,
    LakeTradeCalendarReader,
)

_DUCKDB_CONFIG = {
    "threads": "1",
    "max_temp_directory_size": "0B",
    "autoinstall_known_extensions": "false",
    "autoload_known_extensions": "false",
}
_MINUTE_DIRECTORY = "silver/quote/etf_mins/freq=1min"
_BASIC_DIRECTORY = "silver/basic/etf_basic"
_PART_FILE = "part-000.parquet"
_MINUTE_COLUMNS = {"ts_code": "VARCHAR", "freq": "VARCHAR", "trade_time": "TIMESTAMP", "amount": "DOUBLE"}
_NAME_COLUMNS = dict.fromkeys(("ts_code", "csname", "extname", "cname"), "VARCHAR")
_MATERIALIZATION = """
query EtfMinuteVolumeBasic($day: String!) {
  assetNodeOrError(assetKey: {path: ["silver_etf_mins_1m"]}) {
    __typename
    ... on AssetNode {
      assetMaterializations(partitions: [$day], limit: 1) {
        partition
        metadataEntries {
          label
          ... on TextMetadataEntry { text }
          ... on PathMetadataEntry { path }
          ... on UrlMetadataEntry { url }
        }
      }
    }
  }
}
"""


class EtfMinuteVolumeReadError(RuntimeError):
    """A local DG source could not be read according to its contract."""


def remaining_seconds(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("本地 ETF 分钟成交额读取超时")
    return remaining


@contextmanager
def _connection(deadline: float) -> Iterator[duckdb.DuckDBPyConnection]:
    remaining_seconds(deadline)
    try:
        with duckdb.connect(":memory:", config=_DUCKDB_CONFIG) as connection:
            timer = Timer(remaining_seconds(deadline), connection.interrupt)
            timer.daemon = True
            timer.start()
            try:
                yield connection
                remaining_seconds(deadline)
            finally:
                timer.cancel()
                timer.join()
    except duckdb.InterruptException as exc:
        raise TimeoutError("本地 ETF 分钟成交额读取超时") from exc
    except duckdb.Error as exc:
        raise EtfMinuteVolumeReadError("DG ETF 分钟图 Parquet 读取或计算失败") from exc


def _check_columns(connection, paths: list[str], expected: Mapping[str, str]) -> None:
    rows = connection.execute(
        """SELECT file_name, name, duckdb_type FROM parquet_schema(?)
           WHERE name IN (SELECT unnest(?::VARCHAR[]))""",
        [paths, list(expected)],
    ).fetchall()
    columns = {(filename, name): kind for filename, name, kind in rows}
    for path in paths:
        if any(columns.get((path, name)) != kind for name, kind in expected.items()):
            raise EtfMinuteVolumeReadError(f"DG ETF 文件字段类型与合同不符：{path}")


async def _minute_materialization(day: date, deadline: float) -> httpx.Response:
    timeout = remaining_seconds(deadline)
    # HTTPX timeouts are per transport phase, so keep an overall deadline as well.
    async with asyncio.timeout(timeout), httpx.AsyncClient(trust_env=False) as client:
        return await client.post(
            "http://127.0.0.1:3000/graphql",
            json={"query": _MATERIALIZATION, "variables": {"day": day.isoformat()}},
            timeout=timeout,
        )


class EtfMinuteVolumeLakeReader:
    def __init__(self, root: Path | None) -> None:
        self.root = root
        self._calendar = LakeTradeCalendarReader(root, connection_config=_DUCKDB_CONFIG)

    def _formal_path(self, relative: str) -> Path:
        if self.root is None:
            raise EtfMinuteVolumeReadError("ETF 分钟图未配置正式 DG 根目录")
        path = self.root / relative
        try:
            if path.resolve() == path:
                return path
        except (OSError, RuntimeError, ValueError) as exc:
            raise EtfMinuteVolumeReadError(f"无法解析 DG 路径：{relative}") from exc
        raise EtfMinuteVolumeReadError(f"DG 路径不在正式位置：{relative}")

    @property
    def calendar(self) -> LakeTradeCalendarReader:
        self._formal_path(f"{TRADE_CALENDAR_LOCATION}/full/{_PART_FILE}")
        return self._calendar

    def minute_files(self, dates: Sequence[date], *, deadline: float) -> dict[date, Path]:
        directory = self._formal_path(_MINUTE_DIRECTORY)
        try:
            if not S_ISDIR(directory.stat().st_mode):
                raise EtfMinuteVolumeReadError("正式 DG ETF 1 分钟目录不可读")
            files = {}
            for day in dates:
                remaining_seconds(deadline)
                path = self._formal_path(f"{_MINUTE_DIRECTORY}/trade_date={day}/{_PART_FILE}")
                try:
                    mode = path.stat().st_mode
                except FileNotFoundError:
                    continue
                if not S_ISREG(mode):
                    raise EtfMinuteVolumeReadError(f"DG ETF 1 分钟文件无效：{day}")
                files[day] = path
            return files
        except OSError as exc:
            raise EtfMinuteVolumeReadError("无法定位 DG ETF 1 分钟分区") from exc

    def query_minutes(
        self, sql: str, parameters: list, *, files: Mapping[date, Path], deadline: float,
    ) -> list[tuple]:
        if not files:
            return []
        paths = [str(path) for path in files.values()]
        with _connection(deadline) as connection:
            # Check every file so projection cannot silently cast a later day's columns.
            _check_columns(connection, paths, _MINUTE_COLUMNS)
            return connection.execute(sql, [*parameters, list(files), paths]).fetchall()

    def query_minute_trades(
        self, sql: str, parameters: list, *, files: Mapping[date, Path], deadline: float,
    ) -> list[tuple]:
        """Project volume as shares as well as turnover for a multi-month window."""
        if not files:
            return []
        paths = [str(path) for path in files.values()]
        with _connection(deadline) as connection:
            connection.execute("SET threads = 2")
            _check_columns(connection, paths, {**_MINUTE_COLUMNS, "vol": "BIGINT"})
            return connection.execute(sql, [paths, list(files), *parameters]).fetchall()

    def names(
        self, *, day: date, minute_file: Path, codes: Sequence[str], deadline: float,
    ) -> dict[str, str | None]:
        path = self._names_file(day, minute_file, deadline)
        with _connection(deadline) as connection:
            _check_columns(connection, [str(path)], _NAME_COLUMNS)
            return dict(connection.execute("""
                SELECT ts_code, any_value(coalesce(nullif(trim(csname), ''),
                    nullif(trim(extname), ''), nullif(trim(cname), '')))
                FROM read_parquet(?, hive_partitioning=false)
                WHERE ts_code IN (SELECT unnest(?::VARCHAR[]))
                GROUP BY ts_code
                HAVING count(*) = 1
            """, [str(path), list(codes)]).fetchall())

    def _names_file(self, day: date, minute_file: Path, deadline: float) -> Path:
        try:
            response = asyncio.run(_minute_materialization(day, deadline))
            response.raise_for_status()
            payload = response.json()
            remaining_seconds(deadline)
            if payload.get("errors"):
                raise ValueError("DG GraphQL 查询失败")
            asset = payload["data"]["assetNodeOrError"]
            if asset["__typename"] != "AssetNode":
                raise ValueError("DG ETF 1 分钟资产不可用")
            events = asset["assetMaterializations"]
            if len(events) != 1 or events[0]["partition"] != day.isoformat():
                raise ValueError("缺少 ETF 1 分钟同日物化记录")
            metadata = {
                entry["label"]: entry.get("text", entry.get("path", entry.get("url")))
                for entry in events[0]["metadataEntries"]
            }
            if metadata["dagster/uri"] != str(minute_file):
                raise ValueError("DG 物化路径与当前 ETF 分钟文件不一致")
            snapshot = metadata["goldenshare/basic_raw_snapshot_hash"]
            if not re.fullmatch(r"[a-f0-9]{64}", snapshot):
                raise ValueError("DG ETF 基础信息快照标识无效")
            return self._formal_path(f"{_BASIC_DIRECTORY}/snapshot_id={snapshot}/{_PART_FILE}")
        except (httpx.HTTPError, AttributeError, KeyError, TypeError, ValueError) as exc:
            raise EtfMinuteVolumeReadError("无法获得 DG ETF 基础信息快照引用") from exc
