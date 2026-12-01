"""Backfill one index daily-indicator year and record delivery per trading day."""

import json
from itertools import groupby
from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)
from pydantic import Field

from orchestrator.defs.bootstrap.index_daily_basic_history import (
    index_daily_basic_checked_materializations,
    prepare_index_daily_basic_history,
)
from orchestrator.defs.checks.index_daily_basic_checks import (
    index_daily_basic_check_results,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_CHECKS,
    INDEX_DAILY_BASIC_HISTORY_JOB,
    INDEX_DAILY_BASIC_PARTITIONS,
    IndexDailyBasicError,
    index_daily_basic_history_indices,
    index_daily_basic_source_day,
)
from orchestrator.defs.io.index_daily_basic_raw import (
    INDEX_DAILY_BASIC_KEY,
    audit_index_daily_basic_file,
    index_daily_basic_delivery_metadata,
    index_daily_basic_evidence_matches,
    index_daily_basic_history_delivery_codes,
    index_daily_basic_staging_root,
    promote_index_daily_basic_candidate,
)
from orchestrator.defs.paths import (
    raw_index_daily_basic_path,
    raw_index_daily_basic_staging_path,
)


class IndexDailyBasicHistoryConfig(dg.Config):
    year: int
    through: str
    requested_dates: list[str]
    history_batch_id: str
    max_source_requests: int = Field(ge=0)
    gap_days: list[str] = Field(default_factory=list)
    confirmed_source_gaps: dict[str, list[str]] = Field(default_factory=dict)


def _monthly_checks(context, published):
    records = context.instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=INDEX_DAILY_BASIC_KEY, asset_partitions=list(published)
        ),
        limit=len(published),
    ).records
    by_day = {record.partition_key: record for record in records}
    if set(by_day) != set(published) or any(
        record.run_id != context.run_id for record in records
    ):
        raise IndexDailyBasicError("本月物化日期或运行 ID 与实际交付不符")
    for day, (target, file_facts, sha) in published.items():
        record = by_day[day]
        binding = AssetCheckEvaluationTargetMaterializationData(
            storage_id=record.storage_id,
            run_id=record.run_id,
            timestamp=record.event_log_entry.timestamp,
        )
        for result in index_daily_basic_check_results(
            target,
            file_facts,
            INDEX_DAILY_BASIC_CHECKS,
            day=day,
            metadata=record.asset_materialization.metadata,
            sha=sha,
        ):
            yield dg.AssetCheckEvaluation(
                asset_key=INDEX_DAILY_BASIC_KEY,
                check_name=result.check_name,
                partition=day,
                passed=result.passed,
                target_materialization_data=binding,
                blocking=True,
                metadata=result.metadata,
            )
            if not result.passed:
                raise IndexDailyBasicError(f"{day} 检查未通过：{result.check_name}")


def _audit_year(context, connection, lake, result, published_days):
    plan, facts = result["plan"], result["facts"]
    days = plan["requested_dates"]
    registered = context.instance.get_dynamic_partitions(INDEX_DAILY_BASIC_PARTITIONS)
    _, checked = index_daily_basic_checked_materializations(context.instance, days)
    if not set(days).issubset(registered) or set(checked) != set(days):
        raise IndexDailyBasicError("年度分区、最新物化或绑定的两项检查不齐")

    samples = set(result["recovered"])
    if published_days:
        samples.update((published_days[0], published_days[-1]))
    units, gap_receipts = {}, []
    total_rows = 0
    confirmed_gap_count = 0
    indices = index_daily_basic_history_indices()
    for day in days:
        target = raw_index_daily_basic_path(lake, day)
        delivery = facts.get(day)
        metadata = checked[day]
        source = metadata["goldenshare/source"].value
        expected = [code for code, listed in indices.items() if listed <= day]
        codes = index_daily_basic_history_delivery_codes(day, expected, source)
        if (
            codes is None
            or not target.is_file()
            or (delivery and codes != delivery["codes"])
            or not index_daily_basic_evidence_matches(
                metadata, day, codes, delivery["file_sha256"] if delivery else None
            )
        ):
            raise IndexDailyBasicError(f"{day} Raw 文件和年度交付证据不符")
        total_rows += len(codes)
        confirmed_gap_count += len(source.get("confirmed_missing_codes", []))
        if delivery:
            source = delivery["source"]
            for code, receipt in source["units"].items():
                if code in units and units[code] != receipt:
                    raise IndexDailyBasicError(f"{code} 的年度区间页账不一致")
                units[code] = receipt
            if source.get("gap_receipts"):
                samples.add(day)
                gap_receipts.extend(source["gap_receipts"])
        if day in samples:
            rows = connection.execute(
                f"SELECT * FROM {read_parquet(target, hive_partitioning=False)} ORDER BY ts_code"
            ).fetchall()
            if [row[:2] for row in rows] != [
                (code, index_daily_basic_source_day(day)) for code in codes
            ]:
                raise IndexDailyBasicError(f"{day} Raw 文件抽读不符")
    saved_sends = sum(
        item["request_count"] for item in (*units.values(), *gap_receipts)
    )
    return total_rows, len(samples), saved_sends, confirmed_gap_count


@dg.op(required_resource_keys={"duckdb", "lake_root"}, out={})
def index_daily_basic_history_backfill_op(
    context,
    config: IndexDailyBasicHistoryConfig,
):
    started = monotonic()
    context.resources.lake_root.ensure_available_for_run()
    lake = context.resources.lake_root.root()
    duckdb = context.resources.duckdb
    staging = index_daily_basic_staging_root(lake)
    batch = config.history_batch_id
    context.log.info(f"{config.year} 指数每日指标年度准备，批次 {batch}")
    with duckdb.connect() as connection:
        result = prepare_index_daily_basic_history(
            instance=context.instance,
            duckdb=duckdb,
            connection=connection,
            lake_root=lake,
            year=config.year,
            through=config.through,
            partitions=config.requested_dates,
            batch_id=batch,
            max_requests=config.max_source_requests,
            gap_days=config.gap_days,
            confirmed_source_gaps=config.confirmed_source_gaps,
            on_progress=lambda facts: context.log.info(
                json.dumps(facts, ensure_ascii=False)
            ),
        )
        if result["pending"]:
            raise IndexDailyBasicError(f"年度候选还有待核日期：{result['pending']}")
        planned = result["plan"]
        todo = sorted(result["facts"].keys() - result["completed"])
        context.log.info(
            f"年度准备 {monotonic() - started:.3f} 秒，"
            f"候选 {len(result['facts'])} 日，待发布 {len(todo)} 日，源发送 {result['sends']} 次"
        )
        if todo:
            missing = sorted(
                set(todo)
                - set(
                    context.instance.get_dynamic_partitions(
                        INDEX_DAILY_BASIC_PARTITIONS
                    )
                )
            )
            if missing:
                context.instance.add_dynamic_partitions(
                    INDEX_DAILY_BASIC_PARTITIONS, missing
                )
        checked_days = len(planned["ready"]) + len(result["completed"])
        for month, days in groupby(todo, key=lambda day: day[:7]):
            month_started = monotonic()
            delivered = {}
            for day in days:
                target = raw_index_daily_basic_path(lake, day)
                candidate = raw_index_daily_basic_staging_path(
                    staging, day, history_batch_id=batch
                )
                facts = result["facts"][day]
                sha = promote_index_daily_basic_candidate(
                    candidate, target, day, facts, context.log
                )
                physical = audit_index_daily_basic_file(connection, target, day)
                if not all(physical[:2]) or physical[2] != facts["codes"]:
                    raise IndexDailyBasicError(f"{day} 提升后的 Raw 文件校验失败")
                delivered[day] = (target, physical, sha)
                yield dg.AssetMaterialization(
                    INDEX_DAILY_BASIC_KEY,
                    partition=day,
                    metadata=index_daily_basic_delivery_metadata(target, facts),
                )
                context.log.info(
                    f"{day} 已发布，累计 {checked_days + len(delivered)}/{len(planned['requested_dates'])} 日"
                )
            checks_started = monotonic()
            yield from _monthly_checks(context, delivered)
            checked_days += len(delivered)
            context.log.info(
                f"{month} 文件与物化 {checks_started - month_started:.3f} 秒，"
                f"检查 {monotonic() - checks_started:.3f} 秒，"
                f"累计已验收 {checked_days}/{len(planned['requested_dates'])} 日"
            )
        audit_started = monotonic()
        rows, samples, saved_sends, gap_count = _audit_year(
            context, connection, lake, result, todo
        )
        context.log.info(
            f"{config.year} 终验通过，{checked_days} 日、{rows} 行，抽读 {samples} 日，"
            f"已确认缺口 {gap_count} 条，"
            f"已接受页账 {saved_sends} 次发送，本次新增 {result['sends']} 次，"
            f"终验 {monotonic() - audit_started:.3f} 秒，总计 {monotonic() - started:.3f} 秒"
        )


@dg.job(
    name=INDEX_DAILY_BASIC_HISTORY_JOB,
    executor_def=dg.in_process_executor,
    description="一次补录一个自然年的指数每日指标 Raw，逐日记录物化和两项检查。",
)
def raw_tushare_index_daily_basic_history_backfill_job():
    index_daily_basic_history_backfill_op()
