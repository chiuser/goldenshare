"""LLD §30.9–10. Isolated DG, synthetic files and clock, with a replacement Tushare client."""

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import dagster as dg
import pytest

from orchestrator.defs import adj_factor_revision as revision
from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.schedules import adj_factor_revision as schedules
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_handoff as handoff
from tests.test_adj_factor_revision_handoff import (
    FIRST,
    FRIDAY,
    NOV24,
    NOV25,
    NOV26,
    SECOND,
    THIRD,
    summary,
)

case = samples.case
audit = handoff.audit
automatic = handoff.automatic
# DagsterRun.tags_for_schedule() adds this tag to a scheduled run.
SCHEDULED = {"dagster/schedule_name": "raw_adj_factor_revision_audit_schedule"}


def test_project_loads_one_revision_schedule_and_job(monkeypatch):
    from orchestrator.definitions import defs

    monkeypatch.delenv("DAGSTER_HOME", raising=False)
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    definitions = defs()
    dg.Definitions.validate_loadable(definitions)
    repo = definitions.get_repository_def()
    name = "raw_adj_factor_revision_audit_job"
    assert [job.name for job in repo.get_all_jobs()].count(name) == 1
    assert [s.name for s in repo.schedule_defs if s.job_name == name] == ["raw_adj_factor_revision_audit_schedule"]


def test_registered_schedule_uses_the_approved_window_and_only_reads_the_calendar(case):
    schedule = schedules.raw_adj_factor_revision_audit_schedule
    assert schedule.name == "raw_adj_factor_revision_audit_schedule"
    assert schedule.job_name == "raw_adj_factor_revision_audit_job"
    assert schedule.default_status == dg.DefaultScheduleStatus.STOPPED
    assert (schedule.cron_schedule, schedule.execution_timezone) == ("14 0 * * *", "Asia/Shanghai")
    # Isolate the calendar path, keeping the registered schedule and its actual start date.
    path = samples.silver_trade_calendar_path(case["lake"])
    samples.calendar(case["lake"], date(2026, 12, 20))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(revision, "silver_trade_calendar_path", lambda _: path)
        patch.setattr(schedules, "_connect", lambda _: samples.history._connect(case["lake"]))

        def tick(day):
            local = datetime(2026, 12, day, 0, 14, tzinfo=ZoneInfo("Asia/Shanghai"))
            with dg.build_schedule_context(scheduled_execution_time=local) as context:
                return schedule(context)

        assert isinstance(tick(14), dg.SkipReason)
        assert isinstance(tick(19), dg.SkipReason)
        request = tick(15)
        assert request.run_key == tick(15).run_key == "raw_adj_factor_revision_audit_job:2026-12-15"
        assert request.run_config == {"ops": {"raw_adj_factor_revision_audit_op": {
            "config": {"planned_date": SECOND, "intervals": [1, 14]}}}}
        samples.calendar(case["lake"], date(2026, 12, 20), exclude={date(2026, 12, 12)})
        with pytest.raises(revision.RevisionCalendarError, match="Incomplete"):
            tick(15)


def test_six_requests_suffice_for_three_repairs_and_other_dates_stay_pending(automatic, case):
    run, instance, root, responses, calls = automatic
    for day in (FRIDAY, NOV24, FIRST, NOV25):
        samples.files(case["lake"], day, samples.OLD, samples.OLD)
    responses.update({FRIDAY: [RuntimeError()], NOV24: [RuntimeError()]})
    initial = summary(instance, run(FIRST, first_planned_date=FIRST))
    calls.clear()
    result = run(SECOND, tags=SCHEDULED)
    after = summary(instance, result)
    assert result.success and calls == [NOV24, NOV24, FIRST, FIRST, NOV25, NOV25]
    assert after["pending"] == {FRIDAY: initial["pending"][FRIDAY]}
    assert not (root / result.run_id / FRIDAY).exists()
    for day in (NOV24, FIRST, NOV25):
        assert after["days"][day]["latest_status"] == "same"
        assert samples.rows(samples.silver_adj_factor_path(case["lake"], day)) == samples.NEW
    assert not summary(instance, run(SECOND, tags=SCHEDULED))["days"]
    assert not summary(instance, run(THIRD, tags=SCHEDULED))["pending"]
    assert calls[6:] == [FRIDAY, FRIDAY, SECOND, NOV26]


def test_overlap_uses_one_recheck_without_consuming_extra_date(automatic, case):
    run, instance, root, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError()]
    responses[NOV24] = [RuntimeError()]
    summary(instance, run(FIRST, first_planned_date=FIRST))
    calls.clear()
    # Dec 11's recheck is also due as T+14 on Dec 31 in the fixture's weekday calendar.
    result = run("2026-12-31", tags=SCHEDULED)
    assert result.success and calls == [FRIDAY, NOV24, "2026-12-30"]
    receipt = json.loads((root / result.run_id / FRIDAY / "receipt.json").read_bytes())
    assert receipt["plans"] == {FIRST: 1, "2026-12-31": 14}


def test_resume_recheck_precedes_older_preparation(automatic, case):
    run, instance, _, responses, calls = automatic
    samples.files(case["lake"], FRIDAY, samples.OLD, samples.OLD)
    responses[FRIDAY] = [samples.NEW, RuntimeError()]
    responses[NOV24] = [RuntimeError()]
    initial = summary(instance, run(FIRST, first_planned_date=FIRST))
    calls.clear()
    result = summary(instance, run(SECOND, tags=SCHEDULED))
    assert calls == [FRIDAY, FIRST, NOV25]
    assert result["pending"] == {NOV24: initial["pending"][NOV24]}


def test_registration_interruption_preserves_both_targets(automatic, monkeypatch):
    run, instance, _, _, calls = automatic
    assert run(FIRST, first_planned_date=FIRST).success
    begin = tracking.RevisionTracking.begin

    def interrupt(self, *args):
        begin(self, *args)
        raise RuntimeError("stop after registration and before the first target")

    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "begin", interrupt)
        assert not run(SECOND, tags=SCHEDULED).success
    resumed = summary(instance, run(SECOND, tags=SCHEDULED))
    assert set(resumed["days"]) == {FIRST, NOV25} and not resumed["pending"]
    assert sorted(calls[2:]) == [NOV25, FIRST]


@pytest.mark.parametrize("old_fails", [True, False])
def test_request_limit_includes_failed_calls_full_pages_and_rechecks(automatic, case, monkeypatch, old_fails):
    run, instance, root, responses, calls = automatic
    if old_fails:
        responses[NOV24] = [RuntimeError(), RuntimeError()]
    summary(instance, run(FIRST, first_planned_date=FIRST))
    for day in (FIRST, NOV25):
        samples.files(case["lake"], day, samples.OLD, samples.OLD)
        responses[day] = [samples.NEW, {}, samples.NEW, {}]
    before = samples.identities(case, NOV25)
    calls.clear()
    # Two rows fill one reduced page. Each full response also needs an empty terminal page.
    with monkeypatch.context() as patch:
        patch.setattr(samples.history, "PAGE_SIZE", 2)
        patch.setattr(revision, "PAGE_SIZE", 2)
        result = run(SECOND, tags=SCHEDULED)
    assert not result.success
    assert calls == ([NOV24] if old_fails else []) + [FIRST] * 4 + [NOV25] * (1 if old_fails else 2)
    data = summary(instance, result)
    assert data["days"][FIRST]["latest_status"] == "same"
    row = json.loads((root / result.run_id / NOV25 / "receipt.json").read_bytes())["result"]
    step = "prepare" if old_fails else "recheck"
    assert row["failed_step"] == step and row["reason"] == "RevisionRequestLimit"
    assert data["pending"][NOV25]["next_steps"] == [step]
    assert (before == samples.identities(case, NOV25)) == old_fails
    saved = samples.identities(case, NOV25)
    responses.clear()
    resumed = summary(instance, run(THIRD, tags=SCHEDULED))
    if old_fails:
        assert NOV25 in resumed["pending"] and NOV24 not in resumed["pending"]
        assert samples.identities(case, NOV25) == before
        assert run(SECOND, target_date=NOV25).success
        assert samples.rows(samples.raw_adj_factor_path(case["lake"], NOV25)) == samples.NEW
    else:
        assert not resumed["pending"] and calls[6:] == [NOV25, SECOND, NOV26]
        assert samples.identities(case, NOV25) == saved


def test_manual_run_still_finishes_more_than_six_pages(automatic, case, monkeypatch):
    run, instance, _, responses, calls = automatic
    assert run(FIRST, first_planned_date=FIRST).success
    calls.clear()
    monkeypatch.setattr(samples.history, "PAGE_SIZE", 2)
    monkeypatch.setattr(revision, "PAGE_SIZE", 2)
    for day in (FIRST, NOV25):
        samples.files(case["lake"], day, samples.OLD, samples.OLD)
        responses[day] = [samples.NEW, {}, samples.NEW, {}]
    manual = run(SECOND)
    assert manual.success and calls == [FIRST] * 4 + [NOV25] * 4
    assert not summary(instance, manual)["pending"]
