"""Run configuration for the same-day fund close workflow."""

EVIDENCE = "silver_etf_daily_trade_evidence_job"
REGISTER = "silver_etf_daily_trade_register_job"
COVERAGE = "silver_etf_daily_coverage_job"
SENSOR = EVIDENCE + "_sensor"
COOLDOWNS = (600, 1800)


def build_fund_trade_run_config(job: str, version: str, attempt: int) -> dict:
    if job == EVIDENCE:
        return {"ops": {"capture_fund_close": {"config": {
            "version": version, "final_attempt": attempt > len(COOLDOWNS),
        }}}}
    if job == REGISTER:
        return {"ops": {"register_fund_close": {"config": {"version": version}}}}
    return {}
