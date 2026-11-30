"""Download a margin history interval and publish its missing daily partitions."""

from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.checks.margin_checks import margin_check_result
from orchestrator.defs.io.margin_raw import (
    MarginValidationError,
    audit_margin_file,
    download_margin_range,
    margin_delivery_metadata,
    margin_file_sha256,
    margin_staging_root,
    publish_margin_day,
    verify_margin_staging,
)
from orchestrator.defs.margin_contract import (
    MARGIN_ASSET,
    MARGIN_CHECKS,
    MARGIN_DAILY_START,
    MARGIN_HISTORY_JOB,
    MARGIN_HISTORY_START,
    MARGIN_PARTITIONS,
    margin_source_day,
)
from orchestrator.defs.paths import (
    raw_margin_path,
    raw_margin_staging_path,
    silver_trade_calendar_path,
)

_ASSET = dg.AssetKey(MARGIN_ASSET)
_CHECK_KEYS = [dg.AssetCheckKey(_ASSET, name) for name in MARGIN_CHECKS]


class MarginHistoryBackfillConfig(dg.Config):
    start_date: str
    end_date: str
    target_dates: list[str]
    resume_run_id: str | None = None


def _history_dates(connection, lake_root, start, end):
    margin_source_day(start)
    margin_source_day(end)
    if not (
        MARGIN_HISTORY_START <= start <= end < MARGIN_DAILY_START
        and start[:4] == end[:4]
    ):
        raise MarginValidationError("回补区间必须位于已确认的历史范围内，且不跨自然年")
    dates = tuple(
        row[0]
        for row in connection.execute(
            """SELECT DISTINCT CAST(trade_date AS VARCHAR) AS day
               FROM read_parquet(?, hive_partitioning=false)
               WHERE exchange = 'SSE' AND is_open AND trade_date BETWEEN ? AND ?
               ORDER BY day""",
            [str(silver_trade_calendar_path(lake_root)), start, end],
        ).fetchall()
    )
    if not dates or (dates[0], dates[-1]) != (start, end):
        raise MarginValidationError("回补区间首尾必须是开市日")
    return dates


def _latest_materializations(instance, days):
    if not days:
        return {}
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        _ASSET, dg.DagsterEventType.ASSET_MATERIALIZATION, partitions=set(days)
    )
    if not ids:
        return {}
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=_ASSET, storage_ids=list(ids.values())),
        limit=len(ids),
    ).records
    return {record.partition_key: record for record in records}


def _passed_checks(instance, days, materializations):
    passed = {day: set() for day in days}
    if not materializations:
        return passed
    infos = instance.event_log_storage.get_asset_check_partition_info(
        _CHECK_KEYS, partition_keys=list(materializations)
    )
    for info in infos:
        if (
            info.latest_execution_status.value == "SUCCEEDED"
            and info.latest_target_materialization_storage_id
            == materializations[info.partition_key].storage_id
        ):
            passed[info.partition_key].add(info.check_key.name)
    return passed


def plan_margin_history(instance, lake_root, connection, start, end):
    """Read the bounded calendar, files and Dagster state without registering anything."""
    dates = _history_dates(connection, lake_root, start, end)
    materializations = _latest_materializations(instance, dates)
    passed = _passed_checks(instance, dates, materializations)
    physical = {day for day in dates if raw_margin_path(lake_root, day).is_file()}
    ready = set()
    for day in physical & materializations.keys():
        if passed[day] == set(MARGIN_CHECKS):
            fingerprint = materializations[day].asset_materialization.metadata.get(
                "goldenshare/file_sha256"
            )
            if not fingerprint or fingerprint.value != margin_file_sha256(
                raw_margin_path(lake_root, day)
            ):
                raise MarginValidationError(f"{day} 已验收文件的指纹与物化不一致")
            ready.add(day)
    registered = set(instance.get_dynamic_partitions(MARGIN_PARTITIONS))
    return dates, ready, registered, physical, materializations, passed


def _resume_runs(context, config):
    run_id = config.resume_run_id or context.run.get_parent_run_id()
    previous_runs = []
    while run_id and run_id not in previous_runs:
        run = context.instance.get_run_by_id(run_id)
        if (
            not run
            or run.job_name != MARGIN_HISTORY_JOB
            or run.status
            not in (dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED)
        ):
            raise MarginValidationError(
                "只能从失败或取消的融资融券交易汇总区间作业恢复"
            )
        prior = run.run_config["ops"]["margin_history_backfill_op"]["config"]
        if (prior["start_date"], prior["end_date"]) != (
            config.start_date,
            config.end_date,
        ):
            raise MarginValidationError("续跑作业的区间与原运行不一致")
        previous_runs.append(run_id)
        run_id = prior.get("resume_run_id") or run.get_parent_run_id()
    return previous_runs


@dg.op(required_resource_keys={"lake_root", "duckdb"}, out={})
def margin_history_backfill_op(context, config: MarginHistoryBackfillConfig):
    started = monotonic()
    lake = context.resources.lake_root
    lake.ensure_available_for_run()
    root = lake.root()
    duckdb = context.resources.duckdb
    instance = context.instance
    staging = margin_staging_root(root)
    with duckdb.connect() as connection:
        dates, ready, registered, physical, materializations, passed = (
            plan_margin_history(
                instance, root, connection, config.start_date, config.end_date
            )
        )
        pending = tuple(day for day in dates if day not in ready)
        targets = config.target_dates
        if targets != sorted(set(targets)) or not (
            set(pending) <= set(targets) <= set(dates)
        ):
            raise MarginValidationError(
                "目标清单须包含区间内全部待补开市日，不得包含区间外日期"
            )
        if missing_registration := set(dates) - registered:
            raise MarginValidationError(
                f"以下汇总分区尚未登记：{sorted(missing_registration)}"
            )
        if not pending:
            context.log.info(f"区间已验收，跳过 {len(ready)} 日，源请求 0 次")
            return

        previous_runs = _resume_runs(context, config)
        recovery = {}
        for day in pending:
            target = raw_margin_path(root, day)
            verify_margin_staging(staging, root, target)
            recovery[day] = next(
                (
                    run_id
                    for run_id in previous_runs
                    if raw_margin_staging_path(staging, run_id, day)
                    .with_name("checkpoint.json")
                    .is_file()
                ),
                None,
            )
            record = materializations.get(day)
            if (day in physical and not recovery[day]) or (
                record and (day not in physical or record.run_id not in previous_runs)
            ):
                raise MarginValidationError(
                    f"{day} 已有正式交付，无法从指定的原运行恢复"
                )

        context.log.info(
            f"汇总历史回补 {dates[0]} 至 {dates[-1]}，待补 {len(pending)} 日，跳过 {len(ready)} 日"
        )
        download_started = monotonic()
        source, request_count = (
            download_margin_range(dates) if None in recovery.values() else ({}, 0)
        )
        context.log.info(
            f"区间下载完成，实际请求 {request_count} 次，耗时 {monotonic() - download_started:.3f} 秒"
        )
        publish_started = monotonic()
        new_days = []
        for index, day in enumerate(pending, 1):
            path, evidence = publish_margin_day(
                duckdb=duckdb,
                lake_root=root,
                day=day,
                run_id=context.run_id,
                previous_run_id=recovery[day],
                source=source.get(day),
                connection=connection,
            )
            metadata = margin_delivery_metadata(path, day, evidence)
            record = materializations.get(day)
            if record is None:
                new_days.append(day)
                yield dg.AssetMaterialization(
                    asset_key=_ASSET, partition=day, metadata=metadata
                )
            elif (
                record.asset_materialization.metadata["goldenshare/file_sha256"].value
                != evidence["file_sha256"]
            ):
                raise MarginValidationError(f"{day} 的正式文件与已有物化不一致")
            context.log.info(f"{day} 文件已核对，已完成文件 {index}/{len(pending)}")

        new_records = _latest_materializations(instance, new_days)
        if set(new_records) != set(new_days) or any(
            r.run_id != context.run_id for r in new_records.values()
        ):
            raise MarginValidationError("本次区间作业的日期与物化记录不一致")
        materializations.update(new_records)
        check_started = monotonic()
        for day in pending:
            path = raw_margin_path(root, day)
            audit = audit_margin_file(connection, path, day)
            record = materializations[day]
            metadata = {
                key: value.value
                for key, value in record.asset_materialization.metadata.items()
            }
            target = AssetCheckEvaluationTargetMaterializationData(
                storage_id=record.storage_id,
                run_id=record.run_id,
                timestamp=record.event_log_entry.timestamp,
            )
            for index, name in enumerate(MARGIN_CHECKS):
                if name in passed[day]:
                    continue
                result = margin_check_result(
                    path, day, audit, metadata, coverage=index == 1
                )
                yield dg.AssetCheckEvaluation(
                    asset_key=_ASSET,
                    check_name=name,
                    partition=day,
                    passed=result.passed,
                    target_materialization_data=target,
                    blocking=True,
                    severity=result.severity,
                    metadata=result.metadata,
                )
                if not result.passed:
                    raise MarginValidationError(f"{day} {name} 检查未通过")
        ended = monotonic()
        context.log.info(
            f"区间完成 {len(pending)} 日，源请求 {request_count} 次，"
            f"写入及物化 {check_started - publish_started:.3f} 秒，"
            f"检查 {ended - check_started:.3f} 秒，总耗时 {ended - started:.3f} 秒"
        )


@dg.job(
    name=MARGIN_HISTORY_JOB,
    executor_def=dg.in_process_executor,
    tags={"dagster/priority": "-1"},
    description="共享下载器按区间取得融资融券交易汇总，补齐现有 Raw 资产的历史日分区和两项检查。",
)
def raw_tushare_margin_history_backfill_job():
    margin_history_backfill_op()
