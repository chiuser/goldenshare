"""Native annual DG job for market statistics with one request per source window."""

from calendar import monthrange
from itertools import groupby
from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.checks.daily_info_checks import daily_info_check_result
from orchestrator.defs.daily_info_contract import (
    DAILY_INFO_CHECKS,
    DAILY_INFO_HISTORY_JOB,
    DAILY_INFO_PARTITIONS,
    daily_info_daily_start,
    daily_info_source_day,
)
from orchestrator.defs.io.daily_info_delivery import (
    DAILY_INFO_ASSET_KEY,
    daily_info_delivery_states,
    daily_info_latest_materializations,
)
from orchestrator.defs.io.daily_info_raw import (
    audit_daily_info_file,
    daily_info_evidence,
    daily_info_file_matches,
    daily_info_materialization_metadata,
    daily_info_staging_root,
    publish_daily_info_file,
    verify_daily_info_staging,
)
from orchestrator.defs.paths import raw_daily_info_path, silver_trade_calendar_path
from orchestrator.defs.source_readiness.daily_info import (
    DailyInfoValidationError,
    download_daily_info_window,
)
from orchestrator.tushare_download.download_api import TushareDownloader


class DailyInfoHistoryConfig(dg.Config):
    year: int
    start_date: str
    end_date: str
    target_dates: list[str]


def _history_dates(connection, root, year, start, end):
    daily_info_source_day(start)
    daily_info_source_day(end)
    daily_start = daily_info_daily_start()
    if (
        start > end
        or not (int(start[:4]) == int(end[:4]) == year)
        or (daily_start and end >= daily_start)
    ):
        raise DailyInfoValidationError("历史区间须在同一自然年内，且早于正式日更起点")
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
        raise DailyInfoValidationError("历史范围首尾必须是正式 SSE 交易日")
    return dates


def _quarter_windows(dates, start, end):
    year = int(start[:4])
    for quarter, group in groupby(dates, key=lambda day: (int(day[5:7]) - 1) // 3):
        first_month = quarter * 3 + 1
        last_month = first_month + 2
        window_start = max(start, f"{year:04d}-{first_month:02d}-01")
        window_end = min(
            end, f"{year:04d}-{last_month:02d}-{monthrange(year, last_month)[1]}"
        )
        yield window_start, window_end, tuple(group)


def plan_daily_info_history(instance, connection, root, year, start, end):
    """Read the frozen interval and classify it without source requests or writes."""
    dates = _history_dates(connection, root, year, start, end)
    registered = set(instance.get_dynamic_partitions(DAILY_INFO_PARTITIONS))
    ready, pending, conflicts = daily_info_delivery_states(
        instance, root, dates, registered
    )
    return dates, registered, ready, pending, conflicts


def _publish_window(context, connection, root, stage, rows, delivery, targets):
    published = {}
    for day in targets:
        path, evidence, audit = publish_daily_info_file(
            connection,
            root,
            stage,
            day,
            context.run_id,
            rows[day],
            delivery,
        )
        published[day] = (path, audit)
        yield dg.AssetMaterialization(
            asset_key=DAILY_INFO_ASSET_KEY,
            partition=day,
            metadata=daily_info_materialization_metadata(path, evidence),
        )

    events = daily_info_latest_materializations(context.instance, targets)
    if set(events) != set(targets) or any(
        event.run_id != context.run_id for event in events.values()
    ):
        raise DailyInfoValidationError("沪深统计本批物化日期或运行与候选交付不一致")
    for day, (path, audit) in published.items():
        event = events[day]
        evidence = daily_info_evidence(event)
        binding = AssetCheckEvaluationTargetMaterializationData(
            storage_id=event.storage_id,
            run_id=event.run_id,
            timestamp=event.event_log_entry.timestamp,
        )
        for name, coverage in zip(DAILY_INFO_CHECKS, (False, True), strict=True):
            result = daily_info_check_result(
                path, day, audit, evidence, coverage=coverage
            )
            yield dg.AssetCheckEvaluation(
                asset_key=DAILY_INFO_ASSET_KEY,
                check_name=name,
                partition=day,
                passed=result.passed,
                target_materialization_data=binding,
                blocking=True,
                severity=result.severity,
                metadata=result.metadata,
            )
            if not result.passed:
                raise DailyInfoValidationError(f"{day} 的检查 {name} 未通过")


def _reconcile_year(instance, connection, root, dates):
    registered = set(instance.get_dynamic_partitions(DAILY_INFO_PARTITIONS))
    ready, pending, conflicts = daily_info_delivery_states(
        instance, root, dates, registered
    )
    if ready != dates or pending or conflicts:
        raise DailyInfoValidationError(
            f"年度交付对账失败。缺少日期 {pending}。冲突日期 {conflicts}。"
        )
    sample = tuple(dict.fromkeys((dates[0], dates[-1])))
    events = daily_info_latest_materializations(instance, sample)
    for day in sample:
        path = raw_daily_info_path(root, day)
        if not daily_info_file_matches(
            path,
            audit_daily_info_file(connection, path, day),
            day,
            daily_info_evidence(events.get(day)),
        ):
            raise DailyInfoValidationError(f"{day} 年度首末抽样读回失败")


@dg.op(required_resource_keys={"lake_root", "duckdb"}, out={})
def daily_info_history_backfill_op(context, config: DailyInfoHistoryConfig):
    context.resources.lake_root.ensure_available_for_run()
    root = context.resources.lake_root.root()
    instance = context.instance
    with context.resources.duckdb.connect() as connection:
        dates, registered, _, pending, conflicts = plan_daily_info_history(
            instance,
            connection,
            root,
            config.year,
            config.start_date,
            config.end_date,
        )
        if conflicts:
            raise DailyInfoValidationError(
                f"以下日期的文件、物化或检查不一致：{conflicts}"
            )
        if list(pending) != config.target_dates:
            raise DailyInfoValidationError("提交的目标日期须与冻结区间内实际缺口一致")
        if not pending:
            _reconcile_year(instance, connection, root, dates)
            context.log.info("获批区间已通过验收，待补 0 日。")
            return

        stage = daily_info_staging_root(root)
        verify_daily_info_staging(stage, root)
        unregistered = [day for day in pending if day not in registered]
        if unregistered:
            instance.add_dynamic_partitions(DAILY_INFO_PARTITIONS, unregistered)

        downloader = TushareDownloader.load()
        pending_dates = set(pending)
        for start, end, window_dates in _quarter_windows(
            dates, config.start_date, config.end_date
        ):
            targets = tuple(day for day in window_dates if day in pending_dates)
            if not targets:
                continue
            started = monotonic()
            rows, delivery = download_daily_info_window(
                downloader, start, end, window_dates
            )
            downloaded = monotonic()
            source = delivery["source_window"]
            context.log.info(
                f"{start} 至 {end} 下载 {source['row_count']} 行，"
                f"{source['request_count']} 次请求，耗时 {downloaded - started:.3f} 秒。"
            )
            yield from _publish_window(
                context, connection, root, stage, rows, delivery, targets
            )
            context.log.info(
                f"发布 {len(targets)} 日，耗时 {monotonic() - downloaded:.3f} 秒。"
            )
        started = monotonic()
        _reconcile_year(instance, connection, root, dates)
        context.log.info(
            f"年度交付对账通过，共 {len(dates)} 日，耗时 {monotonic() - started:.3f} 秒。"
        )


@dg.job(
    name=DAILY_INFO_HISTORY_JOB,
    executor_def=dg.in_process_executor,
    tags={"dagster/priority": "-1"},
    description="一个自然年一个原生作业，按季度区间下载并按日交付沪深市场每日交易统计 Raw。",
)
def raw_tushare_daily_info_history_backfill_job():
    daily_info_history_backfill_op()
