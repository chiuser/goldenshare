"""Real partitioned jobs and registry in isolation. Only exchange HTTP and the clock are simulated."""

import json
import os
from datetime import datetime, timedelta
from functools import partial
from types import SimpleNamespace

import dagster as dg
import pytest
from dagster._core.storage.tags import RUN_KEY_TAG

from orchestrator.defs import confirmed_business_facts as facts
from orchestrator.defs.asset_guards import fund_daily_trade as guard
from orchestrator.defs.assets.etf_daily import silver_etf_daily
from orchestrator.defs.checks.etf_daily_checks import (
    silver_etf_daily_basic_coverage_check,
)
from orchestrator.defs.jobs import fund_daily_trade as jobs
from orchestrator.defs.resources import (
    ConfirmedBusinessFactsResource,
    DuckDBResource,
    LakeRootResource,
)
from orchestrator.defs.run_contracts.etf_daily import (
    RAW_FUND_DAILY_CHECKS,
    SILVER_ETF_DAILY_BLOCKING_CHECKS,
)
from orchestrator.defs.run_contracts.fund_daily_trade import (
    COVERAGE,
    EVIDENCE,
    REGISTER,
    SENSOR,
)
from orchestrator.defs.sensors import fund_daily_trade_sensor as sensor
from orchestrator.maintenance import etf_daily_no_trade_audit as audit
from orchestrator.maintenance import fund_daily_automation as auto
from orchestrator.maintenance.etf_daily_no_trade_exchange import ExchangeRequestError
from tests import test_confirmed_business_facts as registry_tests
from tests import test_etf_daily_no_trade_audit as sample

publication = sample.publication
registry_urls = registry_tests.registry_urls
registry = registry_tests.registry
DAY = sample.DAY
NOW = datetime.fromisoformat("2026-12-09T19:10:00+08:00")


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def test_automation_requires_same_day_and_published_content(monkeypatch, tmp_path):
    monkeypatch.setattr(auto, "datetime", Clock)
    monkeypatch.setattr(facts, "datetime", Clock)
    monkeypatch.setenv("DAGSTER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auto, "pending_version", lambda *_: "current")
    with pytest.raises(ValueError, match="当日"):
        auto.evidence_directory(None, DAY - timedelta(days=1), "current")
    with pytest.raises(ValueError, match="已变更"):
        auto.evidence_directory(None, DAY, "stale")
    with pytest.raises(facts.ConfirmedFactsError, match="当日"):
        facts.record_today_fund_trade(day=DAY - timedelta(days=1), code=sample.SSE, evidence=())
    assert isinstance(guard.next_step(None, NOW.replace(hour=18)), str)
    monkeypatch.setenv(facts.READ_URL, "host=example.org user=nonlocal")
    with pytest.raises(facts.ConfirmedFactsError, match="本机"):
        facts._fund_trade_writer_dsn()


def test_failed_step_is_bounded_and_cancellation_does_not_restart(monkeypatch):
    monkeypatch.setattr(guard, "pending_version", lambda *_: "same-files")
    record = SimpleNamespace(
        dagster_run=SimpleNamespace(status=dg.DagsterRunStatus.FAILURE),
        end_time=NOW.timestamp(),
    )
    history = [record]

    def records(*, filters, limit):
        assert limit == 1
        attempt = int(filters.tags[RUN_KEY_TAG].split(":")[-1])
        return history[attempt - 1:attempt]

    instance = SimpleNamespace(get_run_records=records)
    assert "等待" in guard.next_step(instance, NOW)
    assert guard.next_step(instance, NOW + timedelta(minutes=10)).attempt == 2
    history.extend([record, record])
    assert "仍失败" in guard.next_step(instance, NOW + timedelta(minutes=30))
    record.dagster_run.status = dg.DagsterRunStatus.CANCELED
    assert "CANCELED" in guard.next_step(instance, NOW)


def test_recover_transport_failure_without_repeating_valid_responses(publication, tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "_now", lambda: sample.CAPTURED.isoformat())
    output = tmp_path / "retry"
    calls = []

    def request(spec, timeout):
        calls.append(spec.source)
        if spec.source == audit.SZSE_SNAPSHOT and len(calls) == 2:
            raise ExchangeRequestError("request_timeout")
        return sample._response(spec)

    partial_report = sample._audit(publication, output, fetch=request, defer_failed_requests=True)
    assert partial_report["run_status"] == "in_progress"
    assert not (output / audit.REPORT).exists()
    report = sample._audit(publication, output, fetch=request, resume=True)
    assert calls == [audit.SZSE_REPORT, audit.SZSE_SNAPSHOT, audit.SSE_DAYK, audit.SZSE_SNAPSHOT]
    assert report["counts"]["no_trade"] == 2
    assert len(auto.read_fund_trade_report(output / audit.REPORT, DAY, lake_root=publication[1])) == 2


def test_sensor_jobs_through_check_only(registry, registry_urls, publication, tmp_path, monkeypatch):
    instance, lake, _, publish_check, raw_id, silver_id = publication
    # These two runless fixture publications have no parent run in the test instance.
    raw, silver, _ = guard.selected_publications(instance, DAY)
    ids = {raw.materialization.run_id, silver.materialization.run_id}
    original = instance.get_run_by_id

    def get_run(run_id):
        if run_id in ids:
            return SimpleNamespace(status=dg.DagsterRunStatus.SUCCESS)
        return original(run_id)

    monkeypatch.setattr(instance, "get_run_by_id", get_run)
    for mod in (facts, auto, sensor):
        monkeypatch.setattr(mod, "datetime", Clock)
    monkeypatch.setenv("DAGSTER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(facts.WRITE_URL)
    monkeypatch.setattr(facts, "_fund_trade_writer_dsn", lambda: registry_urls[1])
    monkeypatch.setattr(auto, "DEFAULT_LAKE_ROOT", lake)
    monkeypatch.setattr(audit, "_now", lambda: NOW.isoformat())
    calls = []

    def fetch(spec, timeout):
        calls.append(spec.ts_code)
        return sample._response(spec, queried_at=NOW)

    monkeypatch.setattr(auto, "run_audit", partial(audit.run_audit, fetch=fetch))
    assert isinstance(guard.next_step(instance, NOW), str)
    for key, names in ((sample.RAW, RAW_FUND_DAILY_CHECKS), (sample.SILVER, SILVER_ETF_DAILY_BLOCKING_CHECKS)):
        for name in names:
            publish_check({}, key=key, check_name=name, same_run=True)
    # Same shape as the formal coverage evaluation, with one present and two absent.
    layer = {"expected_count": 3, "actual_count": 1, "pending_count": 2,
             "confirmed_missing_count": 0, "extra_count": 0, "samples": []}
    publish_check(sample.BASELINE | {"fund_daily_coverage_verification": {
        "schema_version": 1, "verification_status": "evaluated", "trade_date": DAY.isoformat(),
        "raw_materialization_id": raw_id, "silver_materialization_id": silver_id,
        "eligible_before_no_trade_count": 3, "no_trade_count": 0, "evidence_read_status": "read",
        "raw": layer, "silver": layer, "evidence_refs": [],
    }})
    defs = dg.Definitions(
        assets=[silver_etf_daily], asset_checks=[silver_etf_daily_basic_coverage_check],
        jobs=[jobs.silver_etf_daily_trade_evidence_job, jobs.silver_etf_daily_trade_register_job,
              jobs.silver_etf_daily_coverage_job],
        sensors=[sensor.silver_etf_daily_trade_evidence_job_sensor],
        resources={"lake_root": LakeRootResource(root_path=str(lake)), "duckdb": DuckDBResource(),
                   "confirmed_business_facts": ConfirmedBusinessFactsResource()},
    )
    instance.add_dynamic_partitions(silver_etf_daily.partitions_def.name, [DAY.isoformat()])
    version = guard.pending_version(instance, DAY)
    for job in (EVIDENCE, REGISTER, COVERAGE):
        with dg.partition_loading_context(dynamic_partitions_store=instance), dg.build_sensor_context(
            instance=instance, definitions=defs
        ) as context:
            request, = defs.resolve_sensor_def(SENSOR).evaluate_tick(context).run_requests
        assert request.job_name == job and request.tags["dagster/partition"] == DAY.isoformat()
        result = defs.resolve_job_def(job).execute_in_process(
            instance=instance, partition_key=DAY.isoformat(), run_config=request.run_config,
            tags={**request.tags, RUN_KEY_TAG: request.run_key},
        )
        assert not result.get_asset_materialization_events()
        if job == EVIDENCE:
            assert auto.capture_today(instance, DAY, version, False)["no_trade"] == 2
            output = auto.evidence_directory(instance, DAY, version)
            report_path = output / audit.REPORT
            original_report = report_path.read_bytes()
            damaged = json.loads(original_report)
            damaged["inputs"]["raw_content_hash"] = "0" * 64
            report_path.write_text(json.dumps(damaged))
            with pytest.raises(ValueError, match="已变化"):
                auto.register_today(instance, DAY, version)
            report_path.write_bytes(original_report)
        if job == REGISTER:
            assert auto.register_today(instance, DAY, version) == {"verified": 2, "pending": 0}
            assert facts.WRITE_URL not in os.environ
    assert calls == [sample.SZSE, sample.SZSE, sample.SSE]
    check, = result.get_asset_check_evaluations()
    assert check.passed
    value = check.metadata["goldenshare/fund_daily_coverage_verification"].value
    assert value["no_trade_count"] == 2 and value["silver"]["expected_count"] == 1
    assert [ref["revision"] for ref in value["evidence_refs"]] == [1, 1]
    assert "没有" in guard.next_step(instance, NOW)
