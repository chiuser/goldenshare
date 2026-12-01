"""Run single-date ETF share-unit screening and log evidence for manual review."""

import json
from time import monotonic

import dagster as dg

from orchestrator.defs.io.major_etf_share_unit_screening import (
    load_major_etf_codes,
    screen_etf_share_units,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource


class MajorEtfShareUnitScreeningConfig(dg.Config):
    trade_date: str
    source_run_id: str | None = None


@dg.op(out={})
def screen_major_etf_share_units(
    context: dg.OpExecutionContext,
    config: MajorEtfShareUnitScreeningConfig,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    started = monotonic()
    codes = load_major_etf_codes()
    with duckdb.connect() as connection:
        result = screen_etf_share_units(
            connection,
            context.instance,
            lake_root.root(),
            config.trade_date,
            codes,
        )
    result["source_run_id"] = config.source_run_id
    result["elapsed_ms"] = round((monotonic() - started) * 1000, 3)
    result["summary"] = (
        f"完成 {result['compared_count']} / {len(codes)} 只比较，疑似 {result['suspected_count']} 只"
        if result["compared_count"]
        else "全部无法比较"
    )
    context.log.info(
        "ETF份额单位筛查结果 %s",
        json.dumps(result, ensure_ascii=False, allow_nan=False),
    )


@dg.job(description="读取 DG 已发布的单日 ETF 份额规模，记录主要 ETF 疑似拆分或折算。")
def major_etf_share_unit_screening_job():
    screen_major_etf_share_units()
