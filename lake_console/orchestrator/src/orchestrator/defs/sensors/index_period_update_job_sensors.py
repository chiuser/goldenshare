"""指数周月线的四个停止态sensor；只编排既有job，不写行情。"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import dagster as dg
from dagster._core.storage.tags import RUN_KEY_TAG

from orchestrator.defs.io.index_period_writer import load_index_period_calendar
from orchestrator.defs.jobs.index_period_update import (
    raw_index_monthly_update_job,
    raw_index_weekly_update_job,
    silver_index_monthly_update_job,
    silver_index_weekly_update_job,
)
from orchestrator.defs.partitions import cn_a_index_months, cn_a_index_week_ends
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts.cursor_payloads import (
    build_cursor_details,
    limit_cursor_samples,
)
from orchestrator.defs.run_contracts.cursors import (
    SensorCursorDecision,
    build_sensor_cursor,
    load_sensor_cursor,
    sensor_cursor_details,
)
from orchestrator.defs.run_contracts.index_period import (
    INDEX_MONTHLY,
    INDEX_PERIOD_START_HOUR,
    INDEX_PERIOD_TICK_SECONDS,
    INDEX_PERIOD_TIMEZONE,
    INDEX_WEEKLY,
    IndexPeriodSilverConfig,
    build_index_period_silver_run_config,
    index_period_bounds,
)
from orchestrator.defs.run_contracts.requests import build_run_request
from orchestrator.defs.run_contracts.run_keys import (
    build_asset_update_run_key,
    build_upstream_triggered_run_key,
)
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)
from orchestrator.defs.sensors.index_period_daily_readiness import (
    index_period_daily_readiness,
    index_period_native_delivery,
    latest_index_period_materialization,
)
from orchestrator.source_readiness.tushare.index_period import (
    index_period_source_published,
)

_ACTIVE_STATUSES = [
    dg.DagsterRunStatus.NOT_STARTED, dg.DagsterRunStatus.QUEUED,
    dg.DagsterRunStatus.STARTING, dg.DagsterRunStatus.STARTED,
    dg.DagsterRunStatus.CANCELING,
]


def _calendar_targets(context, today, period, layer):
    month_start, month_end = index_period_bounds(INDEX_MONTHLY, today.strftime("%Y-%m"))
    previous_start, previous_end = index_period_bounds(
        INDEX_MONTHLY, (month_start - timedelta(days=1)).strftime("%Y-%m")
    )
    week_start, week_end = index_period_bounds(INDEX_WEEKLY, today.isoformat())
    start, end = (
        (week_start, week_end) if period == INDEX_WEEKLY
        else (previous_start, today) if layer == "raw" else (month_start, month_end)
    )
    with context.resources.duckdb.connect() as connection:
        load_index_period_calendar(connection, context.resources.lake_root.root(), start, end)
        rows = connection.execute("SELECT trade_date,is_open FROM index_period_calendar ORDER BY trade_date").fetchall()
    if len(rows) != (end - start).days + 1:
        return None, "calendar_incomplete", None
    opens = [day for day, is_open in rows if is_open]
    if today not in opens:
        return None, "market_closed", None
    week = [day for day in opens if week_start <= day <= week_end]
    month = [day for day in opens if month_start <= day <= month_end]
    if layer == "raw":
        if period == INDEX_WEEKLY:
            return (week[-1].isoformat(), "ready", week[-1]) if today == week[-1] else (None, "not_period_release_day", None)
        previous = [day for day in opens if previous_start <= day <= previous_end]
        return (previous_start.strftime("%Y-%m"), "ready", previous[-1]) if today == month[0] and previous else (None, "not_period_release_day", None)
    return (week[-1].isoformat() if period == INDEX_WEEKLY else month_start.strftime("%Y-%m")), "ready", None


def _result(context, now, period, layer, *, key=None, reason, summary, request=None,
            missing=(), after=None, component="none", daily_from=None, target_day=None):
    asset = period.raw_asset if layer == "raw" else period.silver_asset
    state = {"raw_after_storage_id": after} if after is not None else {}
    if daily_from is not None:
        state["daily_from"] = daily_from
    details = build_cursor_details(
        sensor_name=asset + "_update_job_sensor", job_name=asset + "_update_job",
        asset_family=period.dataset_id, partition_set=period.partition_set,
        reason_code=reason, blocked_component=component, summary=summary,
        next_action="等待本次运行完成。" if request else "上游就绪后等待下一次检查；失败由人工在原job重跑原分区。",
        frontier={"partition_key": key, "trade_date": (target_day or now.date()).isoformat()},
        evidence={"missing_code_count": len(missing), "missing_codes": limit_cursor_samples(missing)},
        runtime_state=state,
    )
    partitions = cn_a_index_week_ends if period == INDEX_WEEKLY else cn_a_index_months
    additions = (
        [partitions.build_add_request([key])]
        if request and not context.instance.has_dynamic_partition(period.partition_set, key) else []
    )
    context.log.info(summary)
    return dg.SensorResult(
        run_requests=[request] if request else [],
        skip_reason=None if request else dg.SkipReason(summary),
        cursor=build_sensor_cursor(
            evaluated_at=now,
            decision=SensorCursorDecision.REQUEST_RUNS if request else SensorCursorDecision.SKIP,
            target_date=key, selected_count=int(request is not None),
            blocked_count=int(request is None and component != "none"), sample_keys=limit_cursor_samples(missing), details=details,
        ),
        dynamic_partitions_requests=additions,
    )


def _existing_attempt(instance, job, run_key):
    runs = instance.get_runs(filters=dg.RunsFilter(job_name=job, tags={RUN_KEY_TAG: run_key}), limit=1)
    return runs[0] if runs else None


def _raw_candidate(instance, period, after):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(period.raw_asset), after_storage_id=after),
        limit=1, ascending=after is not None,
    ).records
    return records[0] if records else None


def _published_day(instance, asset, key):
    record, checked = index_period_native_delivery(instance, asset, key)
    if not record:
        return None, True
    run = instance.get_run_by_id(record.run_id)
    if not checked or not run or run.status != dg.DagsterRunStatus.SUCCESS:
        return None, False
    return date.fromisoformat(record.asset_materialization.metadata["goldenshare/trade_date"].value), True


def _silver_target(context, period, today, daily_from):
    # 旧游标只有 Raw 位置。首次接续从已有的、检查通过的 Silver 交付开始。
    if daily_from is None:
        latest = latest_index_period_materialization(context.instance, period.silver_asset)
        if not latest:
            return today, None
        through, valid = _published_day(context.instance, period.silver_asset, latest.partition_key)
        if not valid:
            # 失败的下一次任务可能只留下红色检查，不能误报成上一交易日没有交付。
            runs = context.instance.get_runs(filters=dg.RunsFilter(
                job_name=period.silver_asset + "_update_job", tags={"dagster/partition": latest.partition_key}
            ), limit=1)
            if runs and runs[0].status in (dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED):
                config = runs[0].run_config["ops"][period.silver_asset]["config"]
                if config["mode"] == "daily":
                    return date.fromisoformat(config["trade_date"]), "daily_attempt_failed"
            return None, "silver_not_ready"
        start = through + timedelta(days=1)
    else:
        start = date.fromisoformat(daily_from)
    if start >= today:
        return today, None
    # 只取接下来一个开市日。先检查其前的自然日连续，不能把缺失日历当成休市。
    with context.resources.duckdb.connect() as connection:
        first, size = connection.execute(
            """WITH days AS (
                   SELECT trade_date, is_open FROM read_parquet(?)
                   WHERE exchange='SSE' AND trade_date BETWEEN ? AND ?
               ), target AS (SELECT min(trade_date) FILTER (WHERE is_open) AS first_open FROM days)
               SELECT first_open, (SELECT count(*) FROM days WHERE trade_date <= coalesce(first_open, ?))
               FROM target""",
            [str(silver_trade_calendar_path(context.resources.lake_root.root())), start, today, today],
        ).fetchone()
    if size != ((first or today) - start).days + 1:
        return None, "calendar_incomplete"
    return first or today, None


def evaluate_index_period_sensor(context, now, *, period, layer):
    now = now.astimezone(ZoneInfo(INDEX_PERIOD_TIMEZONE))
    state = sensor_cursor_details(load_sensor_cursor(context.cursor)).get("runtime_state", {})
    after = state.get("raw_after_storage_id")
    daily_from = state.get("daily_from")
    target = now.date()

    def result(**kwargs):
        return _result(context, now, period, layer, after=after, daily_from=daily_from,
                       target_day=target, **kwargs)

    if layer == "raw" and now.hour < INDEX_PERIOD_START_HOUR:
        return result(reason="outside_window", summary="上海时间19:00至零点前检查指数周月线。")
    if layer == "silver" and now.hour < INDEX_PERIOD_START_HOUR and daily_from and daily_from >= target.isoformat():
        return result(reason="outside_window", summary="没有待接续的历史交易日，当天指数周月线等待上海时间19:00。")
    context.resources.lake_root.ensure_available_for_run()
    asset = period.raw_asset if layer == "raw" else period.silver_asset
    job = asset + "_update_job"
    if context.instance.get_runs(filters=dg.RunsFilter(job_name=job, statuses=_ACTIVE_STATUSES), limit=1):
        return result(reason="job_active", summary=f"{job}已有排队或运行任务，等待完成。", component=job)
    for base in ("silver_trade_calendar",) + (("silver_index_basic",) if layer == "silver" else ()):
        _, ready = index_period_native_delivery(context.instance, base)
        if not ready:
            return result(reason="foundation_not_ready", summary=f"等待{base}及其已有检查通过。", component=base)
    if layer == "silver":
        target, problem = _silver_target(context, period, now.date(), daily_from)
        if problem == "daily_attempt_failed":
            return result(reason=problem, summary=f"截至{target}的日更失败或已取消，请人工在原job重跑原分区。", component=job)
        if problem == "silver_not_ready":
            return result(reason=problem, summary=f"{asset} 最近交付的运行或检查未通过，请核实原任务。", component=asset)
        if problem:
            return result(reason=problem, summary="接续期间交易日历不完整。", component="silver_trade_calendar")
        daily_from = target.isoformat()
        if target == now.date() and now.hour < INDEX_PERIOD_START_HOUR:
            return result(reason="outside_window", summary="没有待接续的历史交易日，当天指数周月线等待上海时间19:00。")
    key, reason, period_end = _calendar_targets(context, target, period, layer)
    if key is None:
        return result(reason=reason, summary="当前不是所选频率发布日、休市或交易日历未完整覆盖。",
                      component="silver_trade_calendar" if reason == "calendar_incomplete" else "none")
    if layer == "raw":
        run_key = build_asset_update_run_key(subject=job, unit_id=key)
        if _existing_attempt(context.instance, job, run_key):
            return result(key=key, reason="attempt_exists", summary=f"{key}原始行情已提交；失败需人工重跑。")
        _, delivered = index_period_native_delivery(context.instance, asset, key)
        if delivered:
            return result(key=key, reason="already_ready", summary=f"{key}原始行情已完成。")
        if not index_period_source_published(period, period_end):
            return result(key=key, reason="source_not_published", summary=f"等待{key}正式指数行情发布。", component=period.dataset_id)
        return result(key=key, reason="raw_requested", summary=f"提交{key}主要指数原始行情更新。",
                      request=build_run_request(run_key=run_key, partition_key=key))

    trade_date = target.isoformat()
    run_key = build_asset_update_run_key(subject=job, unit_id=f"{key}:{trade_date}")
    published, valid = _published_day(context.instance, asset, key)
    completed = published is not None and published >= target
    if completed:
        daily_from = (published + timedelta(days=1)).isoformat()
        if target < now.date():
            return result(key=key, reason="daily_already_handled",
                          summary=f"{key}已交付至{published}，下轮检查后续交易日。")
    attempt = None if completed else _existing_attempt(context.instance, job, run_key)
    if not valid and attempt is None:
        return result(key=key, reason="silver_not_ready", component=asset,
                      summary=f"{key}已有交付的运行或检查未通过，请核实原任务。")
    reason, missing = "daily_already_handled", ()
    if not completed and attempt is None:
        reason, missing = index_period_daily_readiness(
            context.instance, context.resources.duckdb, context.resources.lake_root.root(), trade_date,
        )
        if reason == "ready":
            return result(key=key, reason="daily_requested", summary=f"提交{key}指数行情日更，截至{trade_date}。",
                request=build_run_request(run_key=run_key, partition_key=key,
                    run_config=build_index_period_silver_run_config(period, IndexPeriodSilverConfig(mode="daily", trade_date=trade_date))))

    candidate = _raw_candidate(context.instance, period, after) if now.hour >= INDEX_PERIOD_START_HOUR else None
    # 漏日不能被同周期或更新周期的期末批次越过。更早的独立批次仍按原开市窗口处理。
    if candidate and target < now.date() and (
        candidate.partition_key >= key or _calendar_targets(context, now.date(), period, layer)[0] is None
    ):
        candidate = None
    if candidate is None:
        if attempt is not None and attempt.status in (dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED):
            return result(key=key, reason="daily_attempt_failed", component=job,
                          summary=f"{key}截至{trade_date}的日更失败或已取消，请人工在原job重跑原分区。")
        if reason == "daily_already_handled":
            return result(key=key, reason=reason, summary=(
                f"{key}截至{trade_date}的行情已完成，等待新的正式Raw批次。" if completed
                else f"{key}截至{trade_date}的日更已提交过；若失败，请人工在原job重跑。"
            ))
        summary = {
            "daily_materialization_missing": f"等待{trade_date}DG指数日线成功物化。",
            "daily_run_not_success": f"等待{trade_date}DG指数日线生产运行成功结束。",
            "daily_checks_not_ready": f"等待{trade_date}DG指数日线的四种关联检查通过。",
            "daily_file_missing": f"{trade_date}DG指数日线文件缺失，先补齐上游。",
            "daily_codes_missing": f"{trade_date}DG指数日线缺少{len(missing)}个目标代码，样本{limit_cursor_samples(missing)}。",
        }[reason]
        return result(key=key, reason=reason, missing=missing, component="silver_index_daily",
                      summary=summary)
    metadata = candidate.asset_materialization.metadata
    original_key = candidate.partition_key
    if metadata.get("goldenshare/source_method") and metadata["goldenshare/source_method"].value == "index_period_bootstrap":
        after = candidate.storage_id
        return result(key=original_key, reason="bootstrap_origin", summary="已定位初始化完成位置，不重放历史初始化。")
    producer = context.instance.get_run_by_id(candidate.run_id)
    if producer is None or not producer.is_finished:
        return result(key=original_key, reason="raw_run_pending", summary="等待正式Raw生产运行成功结束。", component=period.raw_asset)
    if producer.status != dg.DagsterRunStatus.SUCCESS:
        after = candidate.storage_id
        return result(key=original_key, reason="raw_run_failed", summary="正式Raw生产运行失败，等待人工重跑。", component=period.raw_asset)
    latest, ready = index_period_native_delivery(context.instance, period.raw_asset, original_key)
    if latest.storage_id != candidate.storage_id:
        after = candidate.storage_id
        return result(key=original_key, reason="raw_superseded", summary="该周期已有更新的Raw批次，下一次检查处理新批次。")
    if not ready:
        return result(key=original_key, reason="raw_checks_not_ready", summary="等待正式Raw与本次物化关联的检查通过。", component=period.raw_asset)
    if original_key == key and not completed:
        failed = attempt is not None and attempt.status in (
            dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED,
        )
        return result(key=key, reason="daily_attempt_failed" if failed else reason,
            missing=missing, component=job if attempt is not None else "silver_index_daily",
            summary=(f"{key}截至{trade_date}的日更失败或已取消，请人工在原job重跑原分区。" if failed
                     else f"等待{trade_date}DG指数日线及当期日更成功后，再提交{key}正式覆盖。"))
    run_key = build_upstream_triggered_run_key(consumer=job, upstream_batch_id=metadata["goldenshare/upstream_batch_id"].value)
    previous = _existing_attempt(context.instance, job, run_key)
    if previous:
        after = candidate.storage_id
        return result(key=original_key, reason="period_attempt_exists", summary="该Raw批次已提交过覆盖；失败需人工在原分区重跑。")
    return result(key=original_key, reason="period_requested", summary=f"提交正式Raw对原周期{original_key}的覆盖。",
        request=build_run_request(run_key=run_key, partition_key=original_key,
            run_config=build_index_period_silver_run_config(period, IndexPeriodSilverConfig(mode="period"))))


def _sensor(job, layer, description):
    return dg.sensor(
        job=job, minimum_interval_seconds=INDEX_PERIOD_TICK_SECONDS,
        default_status=dg.DefaultSensorStatus.STOPPED,
        required_resource_keys={"lake_root", "duckdb"}, description=description,
        tags=build_sensor_tags(sensor_domain=SensorDomain.INDEX_TOPIC,
            target_layer=SensorTargetLayer.RAW if layer == "raw" else SensorTargetLayer.SILVER,
            role=SensorRole.ASSET_UPDATE),
    )


@_sensor(raw_index_weekly_update_job, "raw", "当周行情发布后，触发主要指数周线原始行情更新。")
def raw_index_weekly_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_index_period_sensor(context, datetime.now(ZoneInfo(INDEX_PERIOD_TIMEZONE)), period=INDEX_WEEKLY, layer="raw")


@_sensor(raw_index_monthly_update_job, "raw", "上月行情发布后，触发主要指数月线原始行情更新。")
def raw_index_monthly_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_index_period_sensor(context, datetime.now(ZoneInfo(INDEX_PERIOD_TIMEZONE)), period=INDEX_MONTHLY, layer="raw")


@_sensor(silver_index_weekly_update_job, "silver", "日线就绪后按交易日接续指数周线，当天19点起更新，保留期末覆盖。")
def silver_index_weekly_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_index_period_sensor(context, datetime.now(ZoneInfo(INDEX_PERIOD_TIMEZONE)), period=INDEX_WEEKLY, layer="silver")


@_sensor(silver_index_monthly_update_job, "silver", "日线就绪后按交易日接续指数月线，当天19点起更新，保留期末覆盖。")
def silver_index_monthly_update_job_sensor(context: dg.SensorEvaluationContext):
    return evaluate_index_period_sensor(context, datetime.now(ZoneInfo(INDEX_PERIOD_TIMEZONE)), period=INDEX_MONTHLY, layer="silver")
