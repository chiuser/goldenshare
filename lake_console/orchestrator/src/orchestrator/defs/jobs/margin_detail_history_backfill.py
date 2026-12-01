"""Publish a month of margin details with one source request per trading day."""

from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.checks.margin_detail_checks import margin_detail_check_result
from orchestrator.defs.io.margin_detail_raw import (
    audit_margin_detail_file,
    margin_detail_sha256,
    margin_detail_staging_root,
    publish_margin_detail_history_day,
    verify_margin_detail_staging,
)
from orchestrator.defs.margin_detail_contract import (
    MARGIN_DETAIL_ASSET,
    MARGIN_DETAIL_CHECKS,
    MARGIN_DETAIL_DAILY_START,
    MARGIN_DETAIL_FIELDS,
    MARGIN_DETAIL_HISTORY_JOB,
    MARGIN_DETAIL_HISTORY_START,
    MARGIN_DETAIL_PARTITIONS,
    margin_detail_source_day,
)
from orchestrator.defs.paths import raw_margin_detail_path, silver_trade_calendar_path
from orchestrator.defs.run_contracts.metadata import build_materialization_metadata
from orchestrator.defs.source_readiness.margin_detail import (
    MarginDetailValidationError,
    download_margin_detail_history_day,
)
from orchestrator.tushare_download.download_api import TushareDownloader

_ASSET = dg.AssetKey(MARGIN_DETAIL_ASSET)
_CHECKS = [dg.AssetCheckKey(_ASSET, name) for name in MARGIN_DETAIL_CHECKS]
_PUBLISH_BATCH_DAYS = 3


class MarginDetailHistoryConfig(dg.Config):
    start_date: str
    end_date: str
    target_dates: list[str]


def _latest_records(instance, dates):
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        _ASSET, dg.DagsterEventType.ASSET_MATERIALIZATION, partitions=set(dates)
    )
    if not ids:
        return {}
    events = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=_ASSET, storage_ids=list(ids.values())),
        limit=len(ids),
    ).records
    return {event.partition_key: event for event in events}


def plan_margin_detail_history(instance, root, connection, start, end):
    """Compare the month's calendar to file and Dagster evidence without writes."""
    margin_detail_source_day(start)
    margin_detail_source_day(end)
    if not (
        MARGIN_DETAIL_HISTORY_START <= start <= end < MARGIN_DETAIL_DAILY_START
        and start[:7] == end[:7]
    ):
        raise MarginDetailValidationError(
            "区间必须位于已确认的明细历史范围内，且处于同一自然月"
        )
    dates = tuple(
        row[0]
        for row in connection.execute(
            """SELECT DISTINCT CAST(trade_date AS VARCHAR) AS day
               FROM read_parquet(?, hive_partitioning=false)
               WHERE exchange = 'SSE' AND is_open AND trade_date BETWEEN ? AND ?
               ORDER BY day""",
            [str(silver_trade_calendar_path(root)), start, end],
        ).fetchall()
    )
    if not dates or (dates[0], dates[-1]) != (start, end):
        raise MarginDetailValidationError("区间首尾必须是开市日")

    materializations = _latest_records(instance, dates)
    passed = {day: set() for day in materializations}
    if materializations:
        for info in instance.event_log_storage.get_asset_check_partition_info(
            _CHECKS, partition_keys=list(materializations)
        ):
            if (
                info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id
                == materializations[info.partition_key].storage_id
            ):
                passed[info.partition_key].add(info.check_key.name)
    pending = []
    for day in dates:
        path = raw_margin_detail_path(root, day)
        event = materializations.get(day)
        if event is None and not path.exists():
            pending.append(day)
            continue
        if not (path.is_file() and event and passed[day] == set(MARGIN_DETAIL_CHECKS)):
            raise MarginDetailValidationError(
                f"{day} 正式文件、物化和两项检查不一致，请核对"
            )
        digest = event.asset_materialization.metadata.get("goldenshare/file_sha256")
        if not digest or digest.value != margin_detail_sha256(path):
            raise MarginDetailValidationError(f"{day} 正式明细与物化指纹不一致，请核对")
    registered = set(instance.get_dynamic_partitions(MARGIN_DETAIL_PARTITIONS))
    return dates, tuple(pending), tuple(day for day in pending if day not in registered)


def _publish_batch(context, connection, root, downloader, dates):
    downloads = {}
    for day in dates:
        context.log.info(f"开始下载融资融券交易明细 {day}")
        started = monotonic()
        records, source_window = download_margin_detail_history_day(downloader, day)
        downloads[day] = (records, source_window)
        context.log.info(
            f"{day} 下载完成，{source_window['request_count']} 次请求、"
            f"{source_window['page_count']} 页、{source_window['row_count']} 行，"
            f"耗时 {monotonic() - started:.3f} 秒"
        )
        del records
    downloaded = monotonic()
    published = {}
    for day in dates:
        records, source_window = downloads.pop(day)
        context.log.info(f"发布融资融券交易明细 {day}")
        path, evidence = publish_margin_detail_history_day(
            connection, root, day, context.run_id, records, source_window
        )
        del records
        published[day] = path
        metadata = build_materialization_metadata(
            uri=path,
            row_count=evidence["source_row_count"],
            observed_columns=MARGIN_DETAIL_FIELDS,
            extra_metadata={
                key: evidence[key]
                for key in (
                    "trade_date",
                    "source_row_count",
                    "markets",
                    "download_complete",
                    "file_sha256",
                    "source_window",
                )
            },
        )
        yield dg.AssetMaterialization(
            asset_key=_ASSET, partition=day, metadata=metadata
        )
    checking = monotonic()
    records = _latest_records(context.instance, dates)
    bounds = f"{dates[0]} 至 {dates[-1]}"
    if set(records) != set(dates) or any(
        record.run_id != context.run_id for record in records.values()
    ):
        raise MarginDetailValidationError(f"{bounds} 物化日期与本次作业交付不一致")
    for day, path in published.items():
        record = records[day]
        evidence = {
            key.removeprefix("goldenshare/"): value.value
            for key, value in record.asset_materialization.metadata.items()
        }
        audit = audit_margin_detail_file(connection, path, day)
        binding = AssetCheckEvaluationTargetMaterializationData(
            storage_id=record.storage_id,
            run_id=record.run_id,
            timestamp=record.event_log_entry.timestamp,
        )
        for index, name in enumerate(MARGIN_DETAIL_CHECKS):
            result = margin_detail_check_result(
                path, day, audit, evidence, coverage=index == 1
            )
            yield dg.AssetCheckEvaluation(
                asset_key=_ASSET,
                check_name=name,
                partition=day,
                passed=result.passed,
                target_materialization_data=binding,
                blocking=True,
                severity=result.severity,
                metadata=result.metadata,
            )
            if not result.passed:
                raise MarginDetailValidationError(f"{day} {name} 检查未通过")
    context.log.info(
        f"{bounds} 完成 {len(dates)} 日，写入及物化 {checking - downloaded:.3f} 秒，"
        f"两项检查 {monotonic() - checking:.3f} 秒"
    )


@dg.op(required_resource_keys={"lake_root", "duckdb"}, out={})
def margin_detail_history_backfill_op(context, config: MarginDetailHistoryConfig):
    context.resources.lake_root.ensure_available_for_run()
    root = context.resources.lake_root.root()
    with context.resources.duckdb.connect() as connection:
        _, pending, unregistered = plan_margin_detail_history(
            context.instance, root, connection, config.start_date, config.end_date
        )
        if list(pending) != config.target_dates:
            raise MarginDetailValidationError("目标日期须与区间内实际缺口一致")
        if unregistered:
            raise MarginDetailValidationError(
                f"以下明细分区尚未登记：{', '.join(unregistered)}"
            )
        if not pending:
            context.log.info("全区间已验收，待补 0 日")
            return
        verify_margin_detail_staging(
            margin_detail_staging_root(root),
            root,
            raw_margin_detail_path(root, pending[0]),
        )
        downloader = TushareDownloader.load()
        completed = 0
        for offset in range(0, len(pending), _PUBLISH_BATCH_DAYS):
            batch = pending[offset : offset + _PUBLISH_BATCH_DAYS]
            yield from _publish_batch(context, connection, root, downloader, batch)
            completed += len(batch)
            context.log.info(f"本次明细历史区间已完成 {completed}/{len(pending)} 日")


@dg.job(
    name=MARGIN_DETAIL_HISTORY_JOB,
    executor_def=dg.in_process_executor,
    tags={"dagster/priority": "-1"},
    description="按月回补融资融券交易明细，每日单次下载、写 Raw 并记录两项检查。",
)
def raw_tushare_margin_detail_history_backfill_job():
    margin_detail_history_backfill_op()
