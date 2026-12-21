import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import dagster as dg
import duckdb
from dagster._core.storage.tags import RUN_KEY_TAG
from pydantic import Field
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.daily_data_audit import dc_member_refresh, dc_member_review
from orchestrator.defs.daily_data_audit.adj_factor_revision import (
    READ_ERRORS,
    CalendarGap,
    next_revision,
    revision_report,
)
from orchestrator.defs.daily_data_audit.board_refresh import next_board_refresh
from orchestrator.defs.daily_data_audit.board_summary import (
    BOARD_CHECKS,
    RAW_CLASSIFICATION,
    SILVER_CLASSIFICATION,
    apply_board_rows,
    mapping_follow_up,
    mapping_pending,
    with_mapping_follow_up,
)
from orchestrator.defs.daily_data_audit.daily_limits import LIMIT_PAIRS
from orchestrator.defs.daily_data_audit.dc_index_review import (
    BASELINE_DAY,
    read_board_review,
    read_dc_index_standard,
)
from orchestrator.defs.daily_data_audit.dependent_evidence import (
    RAW_ADJ,
    SILVER_ADJ,
    apply_dependent_evidence,
    dependent_read_keys,
    expand_dependent_changes,
)
from orchestrator.defs.daily_data_audit.evidence import (
    AUDIT_ASSET_TAG,
    AUDIT_PUBLICATION_TAG,
    BUSINESS_DATE_TAG,
    INDEX_MINUTE_JOB,
    SHANGHAI,
    SUMMARY_JOB,
    SUMMARY_META,
    find_audit_changes,
    load_evidence,
    load_partition_evidence,
    read_summary,
)
from orchestrator.defs.daily_data_audit.index_minute_audit import (
    INDEX_MINUTE_ASSETS,
    SILVER_INPUTS,
    matching_index_minute_result,
)
from orchestrator.defs.daily_data_audit.moneyflow_ths import THS_ASSETS
from orchestrator.defs.daily_data_audit.registry import (
    DC_CONCEPT_CLASSIFICATION,
    ETF_SHARE_SIZE,
    MARGIN_DAILY_ASSETS,
    audit_refresh_dates,
    index_weight_audit_deadline,
    index_weight_audit_partitions,
    read_calendar,
    targets_for_day,
)
from orchestrator.defs.daily_data_audit.summary import (
    ETF_DAILY_INPUTS,
    MACD_KDJ_INDICATOR_INPUTS,
    MACD_KDJ_STATE_INPUTS,
    MONEYFLOW_SILVER_INPUTS,
    STOCK_BASIC_RAW,
    STOCK_DAILY_QFQ_GOLD,
    STOCK_DAILY_SILVER,
    STOCK_MINUTE_QFQ_INPUTS,
    STOCK_MINUTE_SILVER_INPUTS,
    concept_mapping_row,
    make_summary,
    materialization_fields,
    refresh_board_dependents,
    stock_daily_checks_passed,
)
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_ASSET
from orchestrator.defs.io.index_weight_raw import index_weight_runs_in_flight
from orchestrator.defs.io.major_index_mins_reuse import verified_major_index_reuse
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    gold_stock_daily_qfq_path,
)
from orchestrator.defs.run_contracts import limit_list_ths
from orchestrator.defs.run_contracts import stock_limit_streak as streak
from orchestrator.defs.run_contracts.adj_factor import (
    completion_for_run,
    latest_factor_run,
)
from orchestrator.defs.run_contracts.major_index_mins import (
    MAJOR_INDEX_MINS_RAW_ASSET_KEYS,
)
from orchestrator.defs.run_contracts.run_keys import (
    build_asset_update_run_key,
    build_batch_id,
)
from orchestrator.defs.run_contracts.sensor_tags import (
    SensorDomain,
    SensorRole,
    SensorTargetLayer,
    build_sensor_tags,
)


class SummaryConfig(dg.Config):
    business_date: str
    changed_asset_keys: list[str] = Field(default_factory=list)
    board_confirmation_run_id: str | None = None
    board_recheck_run_id: str | None = None
    use_board_history: bool = False
    revision_run_id: str | None = None
    dc_member_review_refresh: bool = False


STOCK_SNAPSHOT_INPUTS = {
    "silver_stock_basic": (STOCK_BASIC_RAW,),
    "silver_stock_lifecycle": (STOCK_BASIC_RAW,),
    "silver_namechange": ("raw_tushare_namechange", "silver_stock_basic"),
    "silver_stock_identity_map": ("silver_stock_lifecycle", "silver_namechange"),
}


def _board_review(instance, day, previous_trade_date, evidence, *, use_history=False, historical_candidate=None):
    return read_board_review(
        instance, day, previous_trade_date=previous_trade_date,
        raw_evidence=evidence.get(RAW_CLASSIFICATION),
        use_history=use_history,
        lake_root=Path(DEFAULT_LAKE_ROOT),
        historical_candidate=historical_candidate,
    )


def _published_keys(previous):
    return {
        row["scope"]["asset_key"] for row in previous["rows"] if row["update"]["status"] == "updated"
    }


def _published_dependents(changed, published):
    expanded = set(changed)
    expand_dependent_changes(expanded, published)
    expanded.update(
        silver for silver, raw in MONEYFLOW_SILVER_INPUTS.items() if raw in changed and silver in published
    )
    return expanded - changed


def _refresh_board_summary(instance, day, observed_at, previous, config):
    previous_review = None
    if config.board_confirmation_run_id:
        standard = read_dc_index_standard(instance, day)
        if not standard or standard["version"] != config.board_confirmation_run_id:
            raise dg.Failure("所用东方财富板块分类标准集已变更")
        reference = (
            instance.get_run_by_id(standard["reference_version"])
            if standard["reference_version"] else None
        )
        previous_date = date.fromisoformat(reference.tags[BUSINESS_DATE_TAG]) if reference else None
    else:
        previous_review = next(
            row["board_review"] for row in previous["rows"]
            if row["scope"]["asset_key"] == RAW_CLASSIFICATION and "board_review" in row
        )
        reference = previous_review["reference"]
        previous_date = date.fromisoformat(reference["business_date"]) if reference else None
    changed = set(config.changed_asset_keys).intersection(BOARD_CHECKS)
    daily_targets = targets_for_day(day, {day: True})
    active = {target.asset_key: target for target in daily_targets}
    dependents = _published_dependents(changed, _published_keys(previous).intersection(active))
    read_keys = changed | {RAW_CLASSIFICATION} | dependents | dependent_read_keys(dependents)
    if SILVER_CLASSIFICATION in changed:
        read_keys.add(DC_CONCEPT_CLASSIFICATION)
    targets = tuple(target for target in daily_targets if target.asset_key in read_keys)
    evidence = load_evidence(instance, targets, day, observed_at)
    review = _board_review(instance, day, previous_date, evidence, historical_candidate=previous_review)
    if config.board_recheck_run_id and (
        review["standard"] or (review["recheck"] or {}).get("run_id") != config.board_recheck_run_id
    ):
        raise dg.Failure("所用东方财富板块复核结果已变更")
    rows = {
        row["scope"]["asset_key"]: row for row in previous["rows"] if row["scope"]["asset_key"] in active
    }
    version = apply_board_rows(rows, evidence, review, changed)
    refresh_board_dependents(rows, active, day, observed_at, evidence, dependents)
    if DC_CONCEPT_CLASSIFICATION in read_keys and DC_CONCEPT_CLASSIFICATION in rows:
        refreshed = concept_mapping_row(active[DC_CONCEPT_CLASSIFICATION], day, observed_at, evidence)
        original = {**rows[DC_CONCEPT_CLASSIFICATION], "observed_at": refreshed["observed_at"]}
        original.pop("mapping_follow_up", None)
        if refreshed != original:
            rows[DC_CONCEPT_CLASSIFICATION] = refreshed
    report = {
        **previous,
        "rows": list(rows.values()),
        "observed_at": observed_at.isoformat(),
        "generated_at": datetime.now(SHANGHAI).isoformat(),
    }
    if RAW_CLASSIFICATION in changed:
        report["board_standard_version"] = version
    if changed:
        apply_dependent_evidence(report, evidence, daily_targets, changed | dependents)
    return report


@dg.op(out=dg.Out(dg.Nothing))
def generate_data_audit_summary(
    context: dg.OpExecutionContext, config: SummaryConfig
) -> None:
    day = date.fromisoformat(config.business_date)
    if config.use_board_history and day < BASELINE_DAY:
        raise dg.Failure("东方财富板块分类历史接续从 2026-11-19 开始")
    observed_at = datetime.now(SHANGHAI)
    try:
        calendar = read_calendar(Path(DEFAULT_LAKE_ROOT), day)
    except (OSError, duckdb.Error) as error:
        raise dg.Failure(f"交易日历暂不可读取: {error}") from error
    if reason := _closed_or_unknown_day(day, calendar):
        raise dg.Failure(reason)
    context.instance.add_run_tags(context.run_id, {BUSINESS_DATE_TAG: day.isoformat()})
    previous = read_summary(context.instance, day) if (
        config.changed_asset_keys or config.use_board_history or config.revision_run_id
        or config.dc_member_review_refresh
    ) else None

    def publish(report):
        if any(mapping_pending(row) for row in report["rows"]):
            report = with_mapping_follow_up(
                report, observed_at, context.instance.event_log_storage.index_connection,
                previous or read_summary(context.instance, day),
            )
        report = dc_member_refresh.merge(context.instance, day, calendar, observed_at, report)
        context.add_output_metadata({SUMMARY_META: dg.MetadataValue.json(report)})

    if config.dc_member_review_refresh:
        if (
            not previous or not dc_member_refresh.enabled(day)
            or config.changed_asset_keys or config.use_board_history
            or config.board_confirmation_run_id is not None or config.board_recheck_run_id is not None
            or config.revision_run_id is not None
        ):
            raise dg.Failure("单独刷新东方财富板块成分复查栏需要已启用的已有日报，不能混用其他刷新参数")
        publish({**previous, "generated_at": datetime.now(SHANGHAI).isoformat()})
        return

    def emit(report):
        section = revision_report(
            context.instance, Path(DEFAULT_LAKE_ROOT), day, calendar, observed_at,
            prior=(previous or {}).get("adj_factor_revision"),
        )
        if config.revision_run_id and (
            config.revision_run_id not in section["evidence"]["runs"] or section["status"] == "unavailable"
        ):
            raise dg.Failure("无法核实该日报对应的股票复权因子复查运行")
        publish({**report, "adj_factor_revision": section})

    if config.revision_run_id is not None:
        if (not previous or not config.revision_run_id or config.changed_asset_keys or config.use_board_history
                or config.board_confirmation_run_id or config.board_recheck_run_id):
            raise dg.Failure("单独刷新股票复权因子复查栏需要已有日报及独立的复查运行编号")
        emit({**previous, "generated_at": datetime.now(SHANGHAI).isoformat()})
        return
    if (config.board_confirmation_run_id or config.board_recheck_run_id) and previous:
        result = _refresh_board_summary(
            context.instance, day, observed_at, previous, config,
        )
        emit(result)
        return
    targets = targets_for_day(day, calendar)
    active_keys = {target.asset_key for target in targets}
    changed = active_keys.intersection(config.changed_asset_keys) if previous else set()
    for pair in LIMIT_PAIRS:
        if changed.intersection(pair):
            changed.update(pair)
    if changed.intersection(THS_ASSETS):
        changed.update(THS_ASSETS)
    if changed.intersection((limit_list_ths.RAW_ASSET, limit_list_ths.SILVER_ASSET)):
        changed.update((limit_list_ths.RAW_ASSET, limit_list_ths.SILVER_ASSET))
    if config.use_board_history and previous:
        changed.add(RAW_CLASSIFICATION)
    for silver, raw in ETF_DAILY_INPUTS.items():
        if changed.intersection({silver, raw}):
            changed.update({silver, raw})
    changed.update(
        silver for silver, raw in MONEYFLOW_SILVER_INPUTS.items() if raw in changed
    )
    for key, inputs in STOCK_SNAPSHOT_INPUTS.items():
        if changed.intersection(inputs):
            changed.add(key)
    if STOCK_DAILY_SILVER in changed:
        changed.add(STOCK_DAILY_QFQ_GOLD)
        changed.update(STOCK_MINUTE_SILVER_INPUTS)
    changed.update(
        key
        for key, sources in STOCK_MINUTE_SILVER_INPUTS.items()
        if changed.intersection(sources)
    )
    changed.update(
        key for key, source in STOCK_MINUTE_QFQ_INPUTS.items() if source in changed
    )
    changed.update(
        key for key, source in MACD_KDJ_INDICATOR_INPUTS.items() if source in changed
    )
    changed.update(
        key for key, source in MACD_KDJ_STATE_INPUTS.items() if source in changed
    )
    minute_input_by_asset = {
        row["scope"]["asset_key"]: {item["asset_key"] for item in row["version"]["inputs"]}
        for row in previous["rows"] if row["scope"]["asset_key"] in SILVER_INPUTS
    } if previous else {}
    for silver, source in SILVER_INPUTS.items():
        inputs = minute_input_by_asset.get(silver) or {source}
        if changed.intersection(inputs):
            changed.add(silver)
    board_changes = changed.intersection(BOARD_CHECKS) if previous else active_keys.intersection(BOARD_CHECKS)
    if previous and changed:
        published = _published_keys(previous).intersection(active_keys)
        if RAW_CLASSIFICATION in changed:
            # A failed check clears the version. Its recovery may first arrive here.
            affected = active_keys if previous.get("board_standard_version") else published
            board_changes.update(affected.intersection(BOARD_CHECKS))
        changed.update(_published_dependents(changed | board_changes, published))
    changed.intersection_update(active_keys)
    if previous and SILVER_CLASSIFICATION in board_changes and DC_CONCEPT_CLASSIFICATION in active_keys:
        changed.add(DC_CONCEPT_CLASSIFICATION)
    read_keys = changed | board_changes if changed else set()
    if DC_CONCEPT_CLASSIFICATION in changed:
        read_keys.add(SILVER_CLASSIFICATION)
    if changed:
        read_keys.update(dependent_read_keys(changed))
        if RAW_ADJ in changed:
            read_keys.add(SILVER_ADJ)
    if board_changes and changed:
        read_keys.add(RAW_CLASSIFICATION)
    if STOCK_DAILY_QFQ_GOLD in changed or changed.intersection(
        STOCK_MINUTE_SILVER_INPUTS
    ):
        read_keys.add(STOCK_DAILY_SILVER)
    selected = tuple(
        target for target in targets if not previous or target.asset_key in read_keys
    )
    evidence = {}
    previous_stock_basic = None
    previous_streak = (None, None)
    try:
        evidence = load_evidence(context.instance, selected, day, observed_at)
        if (not previous or streak.ASSET in changed) and streak.ASSET in evidence and evidence[streak.ASSET].materialization:
            prior_day = max((d for d, opened in calendar.items() if d < day and opened), default=None)
            current = next(t for t in selected if t.asset_key == streak.ASSET)
            if prior_day and current.requires_update:
                prior = replace(current, partition=prior_day.isoformat(), expected_date=prior_day)
                earlier = load_partition_evidence(context.instance, (prior,), prior_day, observed_at)
                previous_streak = (prior.partition, earlier.get((streak.ASSET, prior.partition)))
        if STOCK_BASIC_RAW in evidence and calendar.get(day):
            previous_day = max(
                (
                    day_key
                    for day_key, is_open in calendar.items()
                    if is_open and day_key < day
                ),
                default=None,
            )
            if previous_day:
                target = next(
                    target for target in selected if target.asset_key == STOCK_BASIC_RAW
                )
                previous_stock_basic = load_evidence(
                    context.instance,
                    (replace(target, expected_date=previous_day),),
                    previous_day,
                    observed_at,
                ).get(STOCK_BASIC_RAW)
    except SQLAlchemyError as error:
        context.log.warning(f"产出和 Check 记录暂不可读取: {error}")
    qfq_run_ids = {
        key: bundle.materialization.run_id
        for key, bundle in evidence.items()
        if bundle.materialization
        and (key == STOCK_DAILY_QFQ_GOLD or key in STOCK_MINUTE_QFQ_INPUTS)
    }
    stock_basic = evidence.get(STOCK_BASIC_RAW)
    stock_basic_run_ids = set()
    if stock_basic and stock_basic.materialization and previous_stock_basic and previous_stock_basic.materialization:
        stock_basic_run_ids = {
            stock_basic.materialization.run_id, previous_stock_basic.materialization.run_id,
        }
    run_ids = sorted(set(qfq_run_ids.values()) | stock_basic_run_ids)
    successful_run_ids = set()
    if run_ids:
        try:
            successful_run_ids = {
                run.run_id
                for run in context.instance.get_runs(
                    filters=dg.RunsFilter(
                        run_ids=run_ids, statuses=[dg.DagsterRunStatus.SUCCESS]
                    ),
                    limit=len(run_ids),
                )
            }
        except SQLAlchemyError as error:
            context.log.warning(f"任务终态暂不可读取: {error}")
    successful_deliveries = {
        key for key, run_id in qfq_run_ids.items() if run_id in successful_run_ids
    }
    stock_basic_runs_succeeded = bool(stock_basic_run_ids) and stock_basic_run_ids <= successful_run_ids
    file_exists = None
    if stock_daily_checks_passed(evidence) and any(
        target.asset_key == STOCK_DAILY_QFQ_GOLD and target.requires_update
        for target in selected
    ):
        try:
            file_exists = gold_stock_daily_qfq_path(
                Path(DEFAULT_LAKE_ROOT), day.isoformat()
            ).is_file()
        except OSError as error:
            context.log.warning(f"前复权日线文件存在情况暂无法确认: {error}")
    minute_results = {}
    identities = {}
    for target in selected:
        key = target.asset_key
        if key not in INDEX_MINUTE_ASSETS or target.excluded_reason or (changed and key not in changed):
            continue
        bundle = evidence.get(key)
        try:
            minute_results[key] = matching_index_minute_result(
                context.instance, key, day, bundle.materialization if bundle else None,
                observed_at, Path(DEFAULT_LAKE_ROOT), identities,
            )
        except SQLAlchemyError as error:
            context.log.warning(f"{key} 独立审计结果暂不可读取: {error}")
            minute_results[key] = None
    weight_evidence, weight_in_flight = {}, ()
    weight = next((target for target in selected if target.asset_key == INDEX_WEIGHT_ASSET), None)
    partitions = index_weight_audit_partitions(day) if weight else ()
    if partitions:
        try:
            weight_evidence = load_partition_evidence(
                context.instance, tuple(replace(weight, partition=p) for p in partitions), day, observed_at,
            )
            missing = [p for p in partitions if not weight_evidence[INDEX_WEIGHT_ASSET, p].materialization]
            if missing and observed_at >= index_weight_audit_deadline(day):
                weight_in_flight = index_weight_runs_in_flight(context.instance, missing)
        except SQLAlchemyError as error:
            context.log.warning(f"指数成分权重发布记录暂不可读取: {error}")
    reuse_versions = {}
    for key in MAJOR_INDEX_MINS_RAW_ASSET_KEYS:
        bundle = evidence.get(key)
        if not bundle or (changed and key not in changed):
            continue
        fields = materialization_fields(bundle)
        if fields.get("write_mode") == "reuse_existing":
            record = bundle.materialization
            proof = verified_major_index_reuse(
                context.instance, Path(DEFAULT_LAKE_ROOT), key, day.isoformat(), fields,
                record.run_id, before_id=record.storage_id,
            )
            if proof:
                reuse_versions[key] = proof["source_revision"]
    review = None
    if board_changes and any(
        target.asset_key in board_changes and not target.excluded_reason for target in selected
    ):
        previous_trade_date = max(
            (candidate for candidate, is_open in calendar.items() if candidate < day and is_open),
            default=None,
        )
        review = _board_review(
            context.instance, day, previous_trade_date, evidence,
            use_history=config.use_board_history,
        )
    result = make_summary(
        day,
        observed_at,
        targets,
        evidence,
        previous,
        changed,
        board_review=review,
        board_changes=board_changes,
        stock_daily_qfq_file_exists=file_exists,
        qfq_successful_deliveries=successful_deliveries,
        previous_stock_basic=previous_stock_basic,
        stock_basic_runs_succeeded=stock_basic_runs_succeeded,
        index_minute_results=minute_results,
        major_index_reuse_versions=reuse_versions,
        index_weight_evidence=weight_evidence,
        index_weight_in_flight=weight_in_flight,
    )
    if not previous or changed:
        result = apply_dependent_evidence(
            result, evidence, targets, changed, previous_streak=previous_streak
        )
    if not previous or SILVER_ADJ in changed:
        _explain_missing_factors(context.instance, result, day)
    emit(result)


def _explain_missing_factors(instance, report, day):
    row = next((r for r in report["rows"] if r["scope"]["asset_key"] == SILVER_ADJ), None)
    if not row or row["update"]["status"] != "overdue":
        return
    run = latest_factor_run(instance, day.isoformat(), layer="raw")
    completion = completion_for_run(run)
    if completion:
        row["update"]["reason"]["message"] = (
            f"标准股票复权因子逾期。第 {completion.attempt} 次补数提交时，"
            f"原始文件缺少 {completion.missing_count} 只应有股票，样本 {', '.join(completion.sample)}。"
            f"补数运行 {run.run_id} 状态为 {run.status.value}，请核对原始文件和标准文件的检查结果。"
        )


@dg.job(name=SUMMARY_JOB)
def daily_data_audit_summary_job():
    generate_data_audit_summary()


def _request(
    day: date, run_key: str, changed: list[str] | None = None,
    *, board_confirmation_run_id: str | None = None,
    board_recheck_run_id: str | None = None,
    revision_run_id: str | None = None,
    dc_member_review_refresh: bool = False,
) -> dg.RunRequest:
    return dg.RunRequest(
        job_name=SUMMARY_JOB,
        run_key=build_asset_update_run_key(subject=SUMMARY_JOB, unit_id=run_key),
        tags={BUSINESS_DATE_TAG: day.isoformat()},
        run_config=dg.RunConfig(
            ops={
                "generate_data_audit_summary": SummaryConfig(
                    business_date=day.isoformat(),
                    changed_asset_keys=changed or [],
                    board_confirmation_run_id=board_confirmation_run_id,
                    board_recheck_run_id=board_recheck_run_id,
                    revision_run_id=revision_run_id,
                    dc_member_review_refresh=dc_member_review_refresh,
                )
            },
        ),
    )


def _closed_or_unknown_day(day: date, calendar: dict[date, bool]) -> str | None:
    if day not in calendar:
        return f"交易日历没有 {day}，无法确认是否开市"
    if not calendar[day]:
        return f"{day} 休市，无需生成日报"
    return None


@dg.schedule(
    job=daily_data_audit_summary_job,
    cron_schedule="0 0 * * *",
    execution_timezone="Asia/Shanghai",
    default_status=dg.DefaultScheduleStatus.STOPPED,
)
def daily_data_audit_summary_schedule(
    context: dg.ScheduleEvaluationContext,
) -> dg.RunRequest | dg.SkipReason:
    local_date = context.scheduled_execution_time.astimezone(SHANGHAI).date()
    day = local_date - timedelta(days=1)
    try:
        calendar = read_calendar(Path(DEFAULT_LAKE_ROOT), day)
    except (OSError, duckdb.Error) as error:
        return dg.SkipReason(f"交易日历暂不可读取: {error}")
    if reason := _closed_or_unknown_day(day, calendar):
        return dg.SkipReason(reason)
    return _request(day, day.isoformat())


def _minute_result_refresh(instance, cursor, observed_at):
    state = json.loads(cursor)
    after = state.get("index_minute_after")
    records = instance.get_run_records(
        filters=dg.RunsFilter(
            job_name=INDEX_MINUTE_JOB, statuses=[dg.DagsterRunStatus.SUCCESS],
            updated_after=datetime.fromisoformat(after) if after else None,
        ),
        order_by="update_timestamp", ascending=True, limit=len(INDEX_MINUTE_ASSETS),
    )
    if not records:
        return None, cursor
    run_day = None
    candidates = []
    for record in records:
        run = record.dagster_run
        asset = run.tags.get(AUDIT_ASSET_TAG)
        publication_run = run.tags.get(AUDIT_PUBLICATION_TAG)
        if asset in INDEX_MINUTE_ASSETS and publication_run:
            day = date.fromisoformat(run.tags[BUSINESS_DATE_TAG])
            if run_day is not None and run_day != day:
                break
            if run_day is None:
                run_day = day
                report = read_summary(instance, day)
                rows = {row["scope"]["asset_key"]: row for row in report["rows"]} if report else {}
            if asset in rows and record.update_timestamp > datetime.fromisoformat(rows[asset]["observed_at"]):
                candidates.append((asset, publication_run, run.run_id))
        state["index_minute_after"] = record.update_timestamp.isoformat()
    next_cursor = json.dumps(state)
    if not candidates:
        return None, next_cursor
    keys = {asset for asset, _, _ in candidates}
    targets = tuple(target for target in targets_for_day(run_day, {run_day: True}) if target.asset_key in keys)
    evidence = load_evidence(instance, targets, run_day, observed_at)
    assets = set()
    run_ids = set()
    for asset, publication_run, run_id in candidates:
        delivery = evidence.get(asset)
        if delivery and delivery.materialization and delivery.materialization.run_id == publication_run:
            assets.add(asset)
            run_ids.add(run_id)
    if not assets:
        return None, next_cursor
    expand_dependent_changes(assets, {
        key for key, row in rows.items() if row["update"]["status"] == "updated"
    })
    unit = f"index-minute:{run_day}:{','.join(sorted(run_ids))}"
    request = _request(run_day, unit, sorted(assets))
    existing = instance.get_runs(
        filters=dg.RunsFilter(job_name=SUMMARY_JOB, tags={RUN_KEY_TAG: request.run_key}), limit=1,
    )
    if existing:
        return None, cursor
    # Keep the cursor until a report has incorporated these results.
    return request, cursor


MORNING_AUDIT_ASSETS = MARGIN_DAILY_ASSETS | {ETF_SHARE_SIZE}


def _weight_waiting_partitions(row):
    return {
        part["name"] for part in row["completeness"]["components"]
        if part["reason"]["code"] == "delivery_in_progress"
    }


def _report_refresh_request(context, day, observed_at, only_keys=None, *, summary=None):
    if summary is None:
        summary = read_summary(context.instance, day)
    if summary is None:
        return None
    rows = {
        row["scope"]["asset_key"]: row for row in summary["rows"]
        if only_keys is None or row["scope"]["asset_key"] in only_keys
    }
    targets = tuple(
        replace(target, check_names=())
        if target.asset_key in BOARD_CHECKS and summary.get("board_standard_version")
        else target
        for target in targets_for_day(day, {})
        if target.asset_key in rows
    )
    rows = {target.asset_key: rows[target.asset_key] for target in targets}
    weight_partitions = index_weight_audit_partitions(day) if INDEX_WEIGHT_ASSET in rows else ()
    watch = {INDEX_WEIGHT_ASSET: weight_partitions}
    if streak.ASSET in rows and rows[streak.ASSET]["update"]["status"] == "updated":
        prior = rows[streak.ASSET]["version"].get("previous_trade_date")
        if prior:
            watch[streak.ASSET] = (day.isoformat(), prior)
    changes = find_audit_changes(
        context.instance, targets, rows, day, observed_at,
        partitions_by_asset=watch,
    )
    deadlines = {
        key: update["deadline_at"]
        for key in rows.keys() & MORNING_AUDIT_ASSETS - changes.keys()
        if (update := rows[key]["update"])["status"] == "not_due"
        and update["deadline_at"]
        and datetime.fromisoformat(update["deadline_at"]) <= observed_at
    }
    if weight_partitions and INDEX_WEIGHT_ASSET not in changes:
        row = rows[INDEX_WEIGHT_ASSET]
        cutoff = index_weight_audit_deadline(day)
        if observed_at >= cutoff:
            if datetime.fromisoformat(row["observed_at"]) < cutoff:
                deadlines[INDEX_WEIGHT_ASSET] = cutoff.isoformat()
            elif waiting := _weight_waiting_partitions(row):
                settled = waiting - index_weight_runs_in_flight(context.instance, sorted(waiting)).keys()
                if settled:
                    deadlines[INDEX_WEIGHT_ASSET] = f"{cutoff.isoformat()}:settled:{','.join(sorted(settled))}"
    changed = set(changes) | deadlines.keys()
    if not changed:
        row = rows.get(DC_CONCEPT_CLASSIFICATION)
        if row and mapping_pending(row):
            updated = mapping_follow_up(row, observed_at, context.instance.event_log_storage.index_connection)
            if updated is not row:
                progress = updated["mapping_follow_up"]
                unit = build_batch_id(
                    producer="audit-refresh", scope=day.isoformat(),
                    payload={
                        "producer_run_id": progress["run_id"],
                        "original": [item["record_id"] for item in row["completeness"]["evidence"]],
                        "publication": progress["publication_id"], "check": progress["check_id"],
                    },
                )
                return _request(day, unit, [DC_CONCEPT_CLASSIFICATION])
        return None
    if changed & (MORNING_AUDIT_ASSETS | {INDEX_WEIGHT_ASSET}):
        evidence = load_partition_evidence(
            context.instance,
            tuple(
                replace(
                    target,
                    partition=partition,
                    expected_date=(
                        date.fromisoformat(expected)
                        if (expected := rows[target.asset_key]["update"]["expected_date"])
                        else None
                    ),
                )
                for target in targets if target.asset_key in changes
                for partition in (
                    weight_partitions if target.asset_key == INDEX_WEIGHT_ASSET
                    else (rows[target.asset_key]["scope"]["partition_key"],)
                )
            ),
            day,
            observed_at,
        ) if changes else {}
        deliveries = {
            f"{key}:{partition}" if partition else key: {
                "run": bundle.materialization.run_id,
                "fingerprint": materialization_fields(bundle).get("file_sha256"),
                "checks": {
                    name: [check.run_id, check.evaluation.passed]
                    for name, check in bundle.checks.items()
                },
            }
            for (key, partition), bundle in evidence.items() if bundle.materialization
        }
        if deliveries:
            unit = build_batch_id(
                producer="audit-refresh", scope=day.isoformat(),
                payload={
                    "producer_run_id": sorted({delivery["run"] for delivery in deliveries.values()}),
                    "deadlines": deadlines,
                    "deliveries": deliveries,
                },
            )
        else:
            unit = f"deadline:{day}:{','.join(f'{key}={deadlines[key]}' for key in sorted(deadlines))}"
    else:
        unit = f"{day.isoformat()}-{max(changes.values())}"
    graph = context.repository_def.asset_graph
    pending = [dg.AssetKey(key) for key in changed if graph.has(dg.AssetKey(key))]
    while pending:
        for child in graph.get_children(graph.get(pending.pop())):
            key = child.key.to_user_string()
            if key in rows and key not in changed:
                pending.append(child.key)
                changed.add(key)
    return _request(day, unit, sorted(changed))


def _member_refresh(instance, requests, day, calendar, observed_at, report):
    action = dc_member_refresh.next_action(instance, day, calendar, observed_at, report)
    if isinstance(action, dg.RunRequest):
        requests.append(action)
    elif action and not any(r.tags[BUSINESS_DATE_TAG] == day.isoformat() for r in requests):
        request = _request(day, action, dc_member_review_refresh=True)
        existing = instance.get_runs(
            filters=dg.RunsFilter(job_name=SUMMARY_JOB, tags={RUN_KEY_TAG: request.run_key}), limit=1,
        )
        if not existing:
            requests.append(request)
        elif existing[0].is_finished:
            return f"{day} 东方财富板块成分复查尚未纳入日报，请核对并续办汇总 {existing[0].run_id}"
    return None


@dg.sensor(
    jobs=[daily_data_audit_summary_job, dc_member_review.silver_dc_member_review_job],
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.PLATFORM_OBSERVABILITY,
        target_layer=SensorTargetLayer.PLATFORM,
        role=SensorRole.ASSET_UPDATE,
    ),
    minimum_interval_seconds=600,
    default_status=dg.DefaultSensorStatus.STOPPED,
)
def daily_data_audit_summary_refresh_sensor(context: dg.SensorEvaluationContext):
    observed_at = datetime.now(SHANGHAI)
    board, cursor = next_board_refresh(context.instance, context.cursor, observed_at)
    if board:
        return dg.SensorResult(
            cursor=cursor,
            run_requests=[_request(
                board.day, board.unit_id, list(board.assets),
                board_confirmation_run_id=board.standard_version,
                board_recheck_run_id=board.recheck_run_id,
            )],
        )
    minute, cursor = _minute_result_refresh(context.instance, cursor, observed_at)
    if minute:
        return dg.SensorResult(cursor=cursor, run_requests=[minute])
    today = observed_at.date()
    yesterday = today - timedelta(days=1)
    extra = {}
    try:
        calendar = read_calendar(Path(DEFAULT_LAKE_ROOT), today)
    except (OSError, duckdb.Error) as error:
        return dg.SensorResult(cursor=cursor, skip_reason=f"交易日历暂不可读取: {error}")
    if yesterday not in calendar:
        return dg.SensorResult(cursor=cursor, skip_reason=f"交易日历没有 {yesterday}，无法定位前一交易日")
    previous, etf_day, month_end = audit_refresh_dates(today, calendar)
    if etf_day is not None and etf_day != previous:
        extra.setdefault(etf_day, set()).add(ETF_SHARE_SIZE)
    state = json.loads(cursor)
    monthly_report = None
    if month_end is not None and state.get("index_weight_closed_month") != month_end.isoformat():
        monthly_report = read_summary(context.instance, month_end)
        month_row = next((row for row in monthly_report["rows"] if row["scope"]["asset_key"] == INDEX_WEIGHT_ASSET), None) if monthly_report else None
        cutoff = index_weight_audit_deadline(month_end)
        if observed_at < cutoff or month_row and (
            datetime.fromisoformat(month_row["observed_at"]) < cutoff or _weight_waiting_partitions(month_row)
        ):
            if monthly_report and month_end != previous:
                extra.setdefault(month_end, set()).add(INDEX_WEIGHT_ASSET)
        else:
            state["index_weight_closed_month"] = month_end.isoformat()
            cursor = json.dumps(state)
    scopes = {previous: None} if previous is not None else {}
    scopes.update(extra)
    reports = {day: monthly_report if day == month_end and monthly_report else read_summary(context.instance, day)
               for day in scopes}
    requests = [
        request for day, keys in scopes.items() if reports[day]
        if (request := _report_refresh_request(context, day, observed_at, keys, summary=reports[day])) is not None
    ]
    reason = "没有晚到产出或 Check"
    try:
        staging = Path(DEFAULT_LAKE_ROOT).parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
        revision = next_revision(context.instance, state, calendar, observed_at, staging)
        if revision:
            day, run_id, position = revision
            report = reports[day] if day in reports else read_summary(context.instance, day)
            section = (report or {}).get("adj_factor_revision", {})
            if run_id in section.get("evidence", {}).get("runs", []) and section["status"] != "unavailable":
                state["revision_after"] = position
                cursor = json.dumps(state)
            elif report and not any(r.tags[BUSINESS_DATE_TAG] == day.isoformat() for r in requests):
                request = _request(day, f"adj-factor-revision:{day}:{run_id}", revision_run_id=run_id)
                existing = context.instance.get_runs(
                    filters=dg.RunsFilter(job_name=SUMMARY_JOB, tags={RUN_KEY_TAG: request.run_key}), limit=1,
                )
                if not existing:
                    requests.append(request)
                elif existing[0].is_finished:
                    reason = f"{day} 股票复权因子复查 {run_id} 尚未纳入日报，请核对并续办汇总 {existing[0].run_id}"
            elif not report:
                reason = f"{day} 股票复权因子复查等待首版日报"
    except CalendarGap as error:
        reason = str(error)
    except READ_ERRORS as error:
        reason = f"股票复权因子复查运行暂不可核实（{type(error).__name__}）"
    if previous and reports.get(previous) and dc_member_refresh.enabled(previous):
        try:
            reason = _member_refresh(
                context.instance, requests, previous, calendar, observed_at, reports[previous]
            ) or reason
        except READ_ERRORS as error:
            reason = f"东方财富板块成分复查暂不可核实（{type(error).__name__}）"
    return dg.SensorResult(run_requests=requests, cursor=cursor, skip_reason=None if requests else reason)
