"""Stock adjustment factor business dates and daily completion requests."""

import dagster as dg

ADJ_FACTOR_RETIRED_RETENTION_START_DATE = "2026-10-28"


class AdjFactorCompletion(dg.Config):
    attempt: int
    missing_count: int
    sample: list[str]


class RawAdjFactorConfig(dg.Config):
    completion: AdjFactorCompletion | None = None


def build_adj_factor_completion_config(attempt: int, missing: tuple[str, ...]) -> dict:
    # Use the same sample size as the lifecycle rebuild assessment.
    completion = AdjFactorCompletion(attempt=attempt, missing_count=len(missing), sample=list(missing[:5]))
    return {"ops": {"raw_tushare_adj_factor": {"config": {"completion": completion.model_dump()}}}}


def completion_for_run(run) -> AdjFactorCompletion | None:
    if run is None:
        return None
    config = run.run_config.get("ops", {}).get("raw_tushare_adj_factor", {}).get("config", {})
    return AdjFactorCompletion(**config["completion"]) if config.get("completion") else None


def latest_factor_run(instance, day: str, *, layer: str):
    records = instance.get_run_records(
        filters=dg.RunsFilter(job_name=f"{layer}_adj_factor_update_job", tags={"dagster/partition": day}),
        limit=1,
    )
    return records[0].dagster_run if records else None
