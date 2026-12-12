"""Audit existing stock adjustment factors without materializing the daily assets."""

import dagster as dg

from orchestrator.defs.ops.adj_factor_revision import raw_adj_factor_revision_audit_op


@dg.job(
    executor_def=dg.in_process_executor,
    description="按计划复查日核对 T+1、T+14 股票复权因子，限已有键改值，逐日读回并重新取源。",
)
def raw_adj_factor_revision_audit_job():
    raw_adj_factor_revision_audit_op()
