"""Partitioned close evidence, restricted registration and coverage-only jobs."""

from datetime import date

import dagster as dg

from orchestrator.defs.checks.etf_daily_checks import (
    silver_etf_daily_basic_coverage_check,
)
from orchestrator.defs.partitions import cn_a_etf_mins_trade_days
from orchestrator.defs.run_contracts.fund_daily_trade import (
    COVERAGE,
    EVIDENCE,
    REGISTER,
)
from orchestrator.maintenance.fund_daily_automation import capture_today, register_today


@dg.op(config_schema={"version": str, "final_attempt": bool})
def capture_fund_close(context: dg.OpExecutionContext):
    counts = capture_today(
        context.instance, date.fromisoformat(context.partition_key),
        context.op_config["version"], context.op_config["final_attempt"],
    )
    context.log.info("基金日线交易所取证结果 %s", counts)


@dg.op(config_schema={"version": str})
def register_fund_close(context: dg.OpExecutionContext):
    counts = register_today(
        context.instance, date.fromisoformat(context.partition_key), context.op_config["version"],
    )
    context.log.info("基金日线成交事实核验及登记结果 %s", counts)


@dg.job(
    name=EVIDENCE, partitions_def=cn_a_etf_mins_trade_days, executor_def=dg.in_process_executor,
    description="取证当日基金日线 Raw 和 ETF 日线 Silver 共同缺少的证券，保留交易所原件。",
)
def silver_etf_daily_trade_evidence_job():
    capture_fund_close()


@dg.job(
    name=REGISTER, partitions_def=cn_a_etf_mins_trade_days, executor_def=dg.in_process_executor,
    description="复核同版交易所证据，仅首次登记当日场内基金成交事实。",
)
def silver_etf_daily_trade_register_job():
    register_fund_close()


silver_etf_daily_coverage_job = dg.define_asset_job(
    name=COVERAGE,
    selection=dg.AssetSelection.checks(silver_etf_daily_basic_coverage_check),
    # No selected materializable asset from which Dagster can infer the partition.
    config=dg.PartitionedConfig(
        partitions_def=cn_a_etf_mins_trade_days, run_config_for_partition_key_fn=lambda _: {},
    ),
    executor_def=dg.in_process_executor,
    description="仅复查 ETF 日线覆盖情况，不重写基金日线或 ETF 日线。",
)
