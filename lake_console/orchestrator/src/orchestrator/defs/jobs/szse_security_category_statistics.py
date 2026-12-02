"""Publish the approved Shenzhen exchange reports through one native Dagster run."""

import fcntl
import json
import os
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import dagster as dg
import duckdb as duckdb_package
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    PATH_TEMPLATE_LAKE_ROOT,
    PATH_TEMPLATE_PARTITION_KEY,
    lake_path_template,
    raw_daily_info_path,
    raw_szse_security_category_statistics_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
    build_check_metadata,
    build_materialization_metadata,
)
from orchestrator.defs.szse_security_category_statistics_contract import (
    SZSE_STATISTICS_ASSET,
    SZSE_STATISTICS_CHECK,
    SZSE_STATISTICS_CONTRACT,
    SZSE_STATISTICS_DATASET,
    SZSE_STATISTICS_REPAIR_DATES,
    SZSE_STATISTICS_REPAIR_ROWS_PER_DAY,
    SZSE_STATISTICS_REPORT_URL,
    SZSE_STATISTICS_SOURCE_DOC,
)

_HEADER = ("证券类别", "数量(只)", "成交金额(元)", "总市值(元)", "流通市值(元)")
_XML = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_SCHEMA = tuple((col.name, col.type) for col in RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA)
_COLUMNS = tuple(name for name, _ in _SCHEMA)
_A_SHARE = ("主板A股", "创业板A股")

ReportRow = tuple[str, str, int, Decimal | None, Decimal | None, Decimal | None]


@dataclass(frozen=True, slots=True)
class ExchangeReport:
    trade_date: str
    source_sha256: str
    rows: tuple[ReportRow, ...]


def _cell_text(cell, strings):
    if cell.get("t") == "inlineStr":
        return "".join(node.text or "" for node in cell.findall(".//s:t", _XML)).strip()
    value = cell.findtext("s:v", namespaces=_XML)
    if value is None:
        return ""
    return strings[int(value)] if cell.get("t") == "s" else value.strip()


def _amount(cell: str) -> Decimal | None:
    if cell in ("-", "—", ""):
        return None
    value = Decimal(cell.replace(",", ""))
    if not value.is_finite() or value < 0 or value != value.quantize(Decimal("0.01")):
        raise ValueError("深交所报表金额必须为非负元金额，精确到分")
    return value


def _validate_rows(day: str, rows: tuple[ReportRow, ...]) -> None:
    categories = {row[1]: row[2:] for row in rows}
    if (
        len(rows) != SZSE_STATISTICS_REPAIR_ROWS_PER_DAY
        or len(categories) != len(rows)
        or any(row[0] != day or not row[1] or row[2] is None or row[2] < 0 for row in rows)
    ):
        raise ValueError(f"{day} 官网报表日期、类别键或行数不一致")
    for category in ("股票", *_A_SHARE):
        entry = categories.get(category)
        if entry is None or any(value is None or value <= 0 for value in entry):
            raise ValueError(f"{day} 官网报表的{category}数据不完整")


def read_szse_statistics_report(day: str, payload: bytes) -> ExchangeReport:
    with ZipFile(BytesIO(payload)) as archive:
        shared = "xl/sharedStrings.xml"
        strings = (
            ["".join(node.itertext()).strip() for node in ET.fromstring(archive.read(shared)).findall("s:si", _XML)]
            if shared in archive.namelist() else []
        )
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        table = []
        for row in sheet.findall(".//s:row", _XML):
            cells = {
                cell.attrib["r"].rstrip("0123456789"): _cell_text(cell, strings)
                for cell in row.findall("s:c", _XML)
            }
            if any(cells.values()):
                table.append(tuple(cells.get(column, "") for column in "ABCDE"))
    if not table or table[0] != _HEADER:
        raise ValueError(f"{day} 官网 XLSX 表头不符")
    rows = tuple(sorted(
        ((day, category, int(count.replace(",", "")), _amount(amount), _amount(total), _amount(floating))
         for category, count, amount, total, floating in table[1:]),
        key=lambda row: row[1],
    ))
    _validate_rows(day, rows)
    return ExchangeReport(day, sha256(payload).hexdigest(), rows)


def _read_published_rows(connection, path: Path, day: str) -> tuple[ReportRow, ...]:
    schema = connection.execute("DESCRIBE SELECT * FROM read_parquet(?, hive_partitioning=false)", [str(path)])
    if tuple(row[:2] for row in schema.fetchall()) != _SCHEMA:
        raise ValueError(f"{day} 深交所分区物理字段不一致")
    rows = tuple(connection.execute(
        "SELECT * FROM read_parquet(?, hive_partitioning=false) ORDER BY security_category", [str(path)],
    ).fetchall())
    _validate_rows(day, rows)
    return rows


def _validate_report_dates(connection, root: Path, reports: list[ExchangeReport]) -> None:
    paths = [str(raw_daily_info_path(root, item.trade_date)) for item in reports]
    rows = connection.execute("""
        SELECT trade_date, count(*), min(float_mv)::DECIMAL(24,2), min(amount)::DECIMAL(24,2)
        FROM read_parquet(?, hive_partitioning=false)
        WHERE exchange = 'SZ' AND ts_code = 'SZ_MARKET'
        GROUP BY trade_date
    """, [paths]).fetchall()
    market = {day: (count, cap, amount) for day, count, cap, amount in rows}
    for report in reports:
        stock = next(row for row in report.rows if row[1] == "股票")
        cap, amount = [
            (value / 100_000_000).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            for value in (stock[5], stock[3])
        ]
        if market.get(report.trade_date.replace("-", "")) != (1, cap, amount):
            raise ValueError(f"{report.trade_date} 官网股票合计与 DG 同日参考不一致")


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return sha256(file.read()).hexdigest()


raw_szse_security_category_statistics = dg.AssetSpec(
    key=SZSE_STATISTICS_ASSET,
    partitions_def=dg.StaticPartitionsDefinition(SZSE_STATISTICS_REPAIR_DATES),
    group_name="quote",
    tags=build_asset_tags(layer=AssetLayer.RAW, data_domain=DataDomain.QUOTE_DATA),
    description="经核验并通过人工批量作业发布的深交所官网证券类别统计历史日报。",
    metadata=build_asset_definition_metadata(
        dataset_id=SZSE_STATISTICS_DATASET,
        source_system=SourceSystem.SZSE,
        source_api="1803_sczm",
        source_doc=SZSE_STATISTICS_SOURCE_DOC,
        data_contract=SZSE_STATISTICS_CONTRACT,
        column_schema=RAW_SZSE_SECURITY_CATEGORY_STATISTICS_SCHEMA,
        path_template=lake_path_template(
            raw_szse_security_category_statistics_path(PATH_TEMPLATE_LAKE_ROOT, PATH_TEMPLATE_PARTITION_KEY)
        ),
    ),
)


def _check_metadata(path: Path, count: int, message: str):
    return build_check_metadata(
        check_scope="reconciliation", file_path=path, checked_row_count=count,
        extra_metadata={"summary": message},
    )


@dg.asset_check(
    asset=dg.AssetKey(SZSE_STATISTICS_ASSET), name=SZSE_STATISTICS_CHECK, blocking=True,
    partitions_def=raw_szse_security_category_statistics.partitions_def,
)
def check_szse_security_category_statistics(
    context: dg.AssetCheckExecutionContext, lake_root: LakeRootResource, duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    day = context.partition_key
    target = raw_szse_security_category_statistics_path(lake_root.root(), day)
    record = context.instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(SZSE_STATISTICS_ASSET), asset_partitions=[day]), limit=1,
    ).records
    with duckdb.connect() as connection:
        try:
            rows = _read_published_rows(connection, target, day)
            expected = record[0].asset_materialization.metadata.get("goldenshare/file_sha256") if record else None
            if expected is None or expected.value != _digest(target):
                raise ValueError("官网日报文件与同日物化指纹不一致")
        except (ValueError, OSError, duckdb_package.Error) as error:
            return dg.AssetCheckResult(passed=False, metadata=_check_metadata(target, 0, str(error)))
    return dg.AssetCheckResult(passed=True, metadata=_check_metadata(target, len(rows), "官网日报核对通过"))


class SzseStatisticsBackfillConfig(dg.Config):
    reports_directory: str


def _publish_reports(context, connection, root, batch_stage, reports):
    _validate_report_dates(connection, root, reports)
    table_schema = ", ".join(f"{name} {kind}" for name, kind in _SCHEMA)
    connection.execute(f"CREATE TEMP TABLE exchange_report ({table_schema})")
    prepared = []
    for report in reports:
        day = report.trade_date
        candidate = batch_stage / f"{day}.parquet"
        target = raw_szse_security_category_statistics_path(root, day)
        if not target.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"{day} 官网日报目标超出正式 Raw")
        connection.execute("DELETE FROM exchange_report")
        connection.executemany("INSERT INTO exchange_report VALUES (?, ?, ?, ?, ?, ?)", report.rows)
        connection.execute(copy_query_to_parquet("SELECT * FROM exchange_report ORDER BY security_category", candidate))
        if _read_published_rows(connection, candidate, day) != report.rows:
            raise ValueError(f"{day} 官网日报候选与报表原值不一致")
        if target.exists() and _read_published_rows(connection, target, day) != report.rows:
            raise ValueError(f"{day} 已有不同的正式官网日报")
        prepared.append((report, candidate, target))

    for report, candidate, target in prepared:
        day = report.trade_date
        target.parent.mkdir(parents=True, exist_ok=True)
        existing = target.exists()
        fingerprint = _digest(target if existing else candidate)
        evidence = {
            "trade_date": day, "source_url": SZSE_STATISTICS_REPORT_URL + day,
            "source_sha256": report.source_sha256, "file_sha256": fingerprint,
        }
        (batch_stage / f"{day}.json").write_text(json.dumps(evidence))
        if not existing:
            os.replace(candidate, target)
        else:
            candidate.unlink()
        if _digest(target) != fingerprint:
            raise ValueError(f"{day} 官网日报原子发布后指纹不一致")
        metadata = build_materialization_metadata(
            uri=target, row_count=len(report.rows), observed_columns=_COLUMNS, extra_metadata=evidence,
        )
        yield dg.AssetMaterialization(asset_key=SZSE_STATISTICS_ASSET, partition=day, metadata=metadata)
        records = context.instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=dg.AssetKey(SZSE_STATISTICS_ASSET), asset_partitions=[day]), limit=1,
        ).records
        if not records or records[0].run_id != context.run_id:
            raise ValueError(f"{day} 未读回本次官网日报物化")
        record = records[0]
        yield dg.AssetCheckEvaluation(
            asset_key=dg.AssetKey(SZSE_STATISTICS_ASSET), check_name=SZSE_STATISTICS_CHECK,
            partition=day, passed=True, blocking=True,
            target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
                storage_id=record.storage_id, run_id=record.run_id, timestamp=record.event_log_entry.timestamp,
            ),
            metadata=_check_metadata(target, len(report.rows), "官网日报核对通过"),
        )


@dg.op(out={})
def publish_szse_security_category_statistics(
    context: dg.OpExecutionContext, config: SzseStatisticsBackfillConfig,
    lake_root: LakeRootResource, duckdb: DuckDBResource,
):
    root = lake_root.root()
    reports_dir = Path(config.reports_directory).resolve(strict=True)
    temporary_root = Path("/private/tmp")
    if not reports_dir.is_relative_to(temporary_root):
        raise ValueError("官网报表输入目录必须位于 /private/tmp")
    reports = [
        read_szse_statistics_report(day, (reports_dir / f"szse-{day}.xlsx").read_bytes())
        for day in SZSE_STATISTICS_REPAIR_DATES
    ]
    if root.resolve() != Path(DEFAULT_LAKE_ROOT) and not root.resolve().is_relative_to(temporary_root):
        raise ValueError("只接受正式 Lake 或隔离 Lake")
    lake_root.ensure_available_for_run()
    staging_root = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    if staging_root.is_symlink() or staging_root.stat().st_dev != root.stat().st_dev:
        raise ValueError("官网日报 staging 必须与正式目录同文件系统")
    staging = staging_root / SZSE_STATISTICS_DATASET
    if staging.resolve() != staging:
        raise ValueError("官网日报 staging 不允许符号链接")
    staging.mkdir(exist_ok=True)
    with (staging / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        batch_stage = staging / context.run_id
        batch_stage.mkdir()
        with duckdb.connect() as connection:
            yield from _publish_reports(context, connection, root, batch_stage, reports)


@dg.job
def raw_szse_security_category_statistics_backfill_job():
    publish_szse_security_category_statistics()
