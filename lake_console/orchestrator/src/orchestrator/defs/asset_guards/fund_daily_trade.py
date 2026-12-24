"""Decide the next fund close evidence step from published checks only."""

from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256

import dagster as dg
from dagster._core.storage.tags import PARTITION_NAME_TAG, RUN_KEY_TAG, SENSOR_NAME_TAG

from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.fund_daily_coverage import valid_fund_daily_groups
from orchestrator.defs.run_contracts.etf_daily import (
    ETF_DAILY_SENSOR_WINDOW_START,
    FUND_DAILY_COVERAGE_VERIFICATION,
    RAW_FUND_DAILY_CHECKS,
    SILVER_ETF_DAILY_BLOCKING_CHECKS,
)
from orchestrator.defs.run_contracts.fund_daily_trade import (
    COOLDOWNS,
    COVERAGE,
    EVIDENCE,
    REGISTER,
    SENSOR,
)
from orchestrator.defs.run_contracts.run_keys import build_repair_attempt_run_key
from orchestrator.maintenance.etf_daily_no_trade_inputs import (
    CoverageInputError,
    selected_publications,
)


@dataclass(frozen=True)
class TradeStep:
    job: str
    version: str
    attempt: int


def pending_version(instance, day: date) -> str:
    raw, silver, check = selected_publications(instance, day)
    for asset, names in ((raw, RAW_FUND_DAILY_CHECKS), (silver, SILVER_ETF_DAILY_BLOCKING_CHECKS)):
        record = asset.materialization
        if any(
            (result := asset.checks.get(name)) is None or not result.evaluation
            or not result.evaluation.passed or result.run_id != record.run_id
            for name in names
        ):
            raise CoverageInputError("等待两层同版阻断检查和源数据一致性检查通过。")
        run = instance.get_run_by_id(record.run_id)
        if not run or run.status != dg.DagsterRunStatus.SUCCESS:
            raise CoverageInputError("等待两层日线发布完成。")
    fields = metadata(check.evaluation)
    info = fields.get(FUND_DAILY_COVERAGE_VERIFICATION, {})
    if (
        info.get("verification_status") != "evaluated"
        or info["trade_date"] != day.isoformat()
        or info["raw_materialization_id"] != raw.materialization.storage_id
        or info["silver_materialization_id"] != silver.materialization.storage_id
        or not valid_fund_daily_groups(info, fields, day)
    ):
        raise CoverageInputError("覆盖检查尚未核实当日两个发布版本。")
    if not info["silver"]["pending_count"]:
        raise CoverageInputError("当日没有两层共同缺少且待核实的基金。")
    if info["evidence_read_status"] != "read":
        raise CoverageInputError("覆盖检查未能读取成交登记。")
    inputs = [fields[name] for name in (
        "raw_content_hash", "silver_content_hash", "basic_reference_fingerprint",
    )]
    return sha256(":".join(inputs).encode()).hexdigest()


def next_step(instance, now: datetime) -> TradeStep | str:
    if now.time() < ETF_DAILY_SENSOR_WINDOW_START:
        return "等待当日 19:00 基金日线更新窗口。"
    day = now.date().isoformat()
    try:
        version = pending_version(instance, now.date())
    except CoverageInputError as exc:
        return str(exc)
    for job in (EVIDENCE, REGISTER, COVERAGE):
        for attempt in range(1, len(COOLDOWNS) + 2):
            key = build_repair_attempt_run_key(
                subject=job, repair_scope_id=f"{day}:{version}", attempt=attempt,
            )
            records = instance.get_run_records(
                filters=dg.RunsFilter(job_name=job, tags={
                    PARTITION_NAME_TAG: day, RUN_KEY_TAG: key, SENSOR_NAME_TAG: SENSOR,
                }), limit=1,
            )
            if not records:
                return TradeStep(job, version, attempt)
            record = records[0]
            status = record.dagster_run.status
            if status == dg.DagsterRunStatus.SUCCESS:
                break
            if status != dg.DagsterRunStatus.FAILURE or not record.end_time:
                return f"{job} 已提交，状态为 {status.value}。"
            if attempt > len(COOLDOWNS):
                return f"{job} 续跑后仍失败，请核查原始回执及登记。"
            if now.timestamp() - record.end_time < COOLDOWNS[attempt - 1]:
                return f"{job} 失败，等待后续评估续跑。"
    return "同版取证、首次登记和覆盖复查已执行，仍待核实的证券请查看报告。"
