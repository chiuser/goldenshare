"""LLD §30.9–11. Isolated DG, synthetic files and clock, with a replacement Tushare client."""

import hashlib
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import dagster as dg
import pytest

from orchestrator.defs import adj_factor_revision as revision
from orchestrator.defs import adj_factor_revision_older as older
from orchestrator.defs import adj_factor_revision_planning as planning
from orchestrator.defs import adj_factor_revision_tracking as tracking
from orchestrator.defs.resources import TushareResource
from orchestrator.defs.schedules import adj_factor_revision as schedules
from tests import test_adj_factor_revision as samples
from tests import test_adj_factor_revision_decisions as decisions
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


JAN4 = "2027-01-04"
DEC31 = "2026-12-31"
# LLD §30.11.1–2, SSE dates checked independently on 2026-12-14.
NOVEMBER = [f"2026-11-{d:02d}" for d in (
    2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 16, 17, 18, 19, 20, 23, 24, 25, 26, 27, 30,
)]


def older_calendar(lake, *, closed=(), invalid=None):
    # Silver projection from duckdb_sql.silver_trade_calendar_select. Only the three
    # columns used here. Other closures and malformed rows are deliberate counterexamples.
    holidays = {date(2027, 1, 1), *(date(2027, 2, d) for d in (5, 8, 9, 10, 11, 12)), *closed}
    start = date(2026, 11, 1)
    rows = []
    for i in range((date(2027, 2, 28) - start).days + 1):
        day = start + timedelta(days=i)
        rows.append(("SSE", day, day.weekday() < 5 and day not in holidays))
    if invalid == "missing":
        rows.pop(3)
    elif invalid == "duplicate":
        rows.append(rows[3])
    elif invalid == "unknown":
        rows[3] = ("SSE", date(2026, 11, 4), None)
    samples.table(samples.silver_trade_calendar_path(lake),
                  "exchange VARCHAR, trade_date DATE, is_open BOOLEAN", rows)


@pytest.fixture
def january(automatic, case, monkeypatch):
    class TestDate(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is samples.history.SHANGHAI:
                return cls(2027, 1, 5, 18, tzinfo=tz)
            return datetime.now(tz)

    monkeypatch.setattr(handoff.ops, "datetime", TestDate)
    monkeypatch.setattr(samples.history, "datetime", TestDate)
    run, instance, root, responses, calls = automatic
    older_calendar(case["lake"])
    samples.files(case["lake"], DEC31, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, [DEC31])
    assert run(FIRST, first_planned_date=FIRST).success
    calls.clear()
    return run, instance, root, responses, calls


def test_older_disabled_preserves_the_original_scheduled_scope(january):
    run, instance, root, _, calls = january
    result = run(JAN4, tags=SCHEDULED)
    data = summary(instance, result)
    attempt = json.loads((root / result.run_id / "attempt.json").read_bytes())
    assert result.success and calls == [DEC31, FIRST]
    assert attempt["targets"] == {DEC31: 1, FIRST: 14}
    assert "older_review" not in data and "older_review" not in attempt


def test_older_scope_is_separate_and_only_new_scheduled_plans_can_claim_it(january, case, monkeypatch):
    run, instance, root, _, calls = january
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    for day in NOVEMBER[:2]:
        samples.files(case["lake"], day, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, NOVEMBER[:2])
    first = run(JAN4, tags=SCHEDULED)
    assert first.success
    assert calls == [DEC31, FIRST, "2026-11-02", "2026-11-03"]
    data = summary(instance, first)
    attempt = json.loads((root / first.run_id / "attempt.json").read_bytes())
    plan = attempt["older_review"]
    assert plan["dates"] == NOVEMBER and plan["selected"] == NOVEMBER[:2]
    assert plan["available"] == 20 and plan["due"] == "2026-12-18"
    assert plan["previous"] == attempt["previous"]
    assert attempt["targets"] == {DEC31: 1, FIRST: 14}
    assert set(attempt["work"]) == set(data["days"]) == {DEC31, FIRST}
    assert not set(NOVEMBER[:2]).intersection(data["pending"])
    assert set(data["retained"]) == {"2026-11-19", "2026-11-20"}
    assert set(data["older_review"]["days"]) == set(NOVEMBER[:2])
    assert data["older_review"]["remaining"] == NOVEMBER[2:]
    assert data["older_review"]["last_run"]["requests"] == 2
    assert not any((root / first.run_id / t).exists() for t in NOVEMBER[:2])
    assert data["older_review"]["scope"] == {"run_id": first.run_id, "sha256": data["attempt_sha256"]}
    for repeat in (run(JAN4, tags=SCHEDULED), run(JAN4, target_date=FIRST)):
        assert repeat.success
        scope = json.loads((root / repeat.run_id / "attempt.json").read_bytes())
        assert "older_review" not in scope
        assert summary(instance, repeat)["older_review"] == data["older_review"]


def test_older_never_publishes_even_when_regular_work_repairs(january, case, monkeypatch):
    run, instance, root, _, calls = january
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    for day in (DEC31, *NOVEMBER[:2]):
        samples.files(case["lake"], day, samples.OLD, samples.OLD)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, NOVEMBER[:2])
    before = [samples.identities(case, day) for day in NOVEMBER[:2]]
    prepared = []
    prepare = samples.history.prepare_history_refresh

    def record_preparation(**kwargs):
        prepared.append(kwargs["start"])
        return prepare(**kwargs)

    monkeypatch.setattr(samples.history, "prepare_history_refresh", record_preparation)
    result = run(JAN4, tags=SCHEDULED)
    assert result.success and calls == [DEC31, DEC31, FIRST, *NOVEMBER[:2]]
    assert prepared == [DEC31, FIRST]
    assert samples.rows(samples.silver_adj_factor_path(case["lake"], DEC31)) == samples.NEW
    assert before == [samples.identities(case, day) for day in NOVEMBER[:2]]
    data = summary(instance, result)
    assert data["days"][DEC31]["latest_status"] == "same"
    for day in NOVEMBER[:2]:
        assert data["older_review"]["days"][day]["counts"]["value"] == 1
        assert samples.rows(samples.raw_adj_factor_path(case["lake"], day)) == samples.OLD
        assert samples.rows(samples.silver_adj_factor_path(case["lake"], day)) == samples.OLD
        folder = root / result.run_id / "older_review" / day
        assert {p.name for p in folder.iterdir()} == {"receipt.json", "differences.parquet"}


def test_older_failed_source_is_separate_and_only_unfinished_dates_repeat(january, case, monkeypatch):
    run, instance, root, responses, calls = january
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    for day in [JAN4, SECOND, *NOVEMBER[:3]]:
        samples.files(case["lake"], day, samples.NEW, samples.NEW)
    instance.add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, [JAN4, *NOVEMBER[:3]])
    responses[NOVEMBER[0]] = [RuntimeError("private transport detail")]
    first = run(JAN4, tags=SCHEDULED)
    data = summary(instance, first)
    assert first.success and calls == [DEC31, FIRST, *NOVEMBER[:2]]
    assert not set(NOVEMBER[:2]).intersection(data["pending"])
    older = data["older_review"]
    assert set(older["days"]) == {NOVEMBER[1]} and older["last_run"]["requests"] == 2
    assert older["incomplete"][NOVEMBER[0]]["reason"] == "RuntimeError"
    path = root / first.run_id / "older_review" / NOVEMBER[0] / "receipt.json"
    assert "private transport detail" not in path.read_text() + json.dumps(older)
    calls.clear()
    again = run("2027-01-05", tags=SCHEDULED)
    assert again.success and calls == [JAN4, SECOND, NOVEMBER[0], NOVEMBER[2]]
    after = summary(instance, again)["older_review"]
    assert not after["incomplete"] and after["remaining"] == NOVEMBER[3:]
    assert after["days"][NOVEMBER[1]] == older["days"][NOVEMBER[1]]


def test_older_missing_november_day_does_not_fail_january_regular_pair(january, case, monkeypatch):
    run, instance, root, _, calls = january
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    older_calendar(case["lake"], invalid="missing")
    result = run(JAN4, tags=SCHEDULED)
    assert result.success and calls == [DEC31, FIRST]
    data = summary(instance, result)
    assert set(data["days"]) == {DEC31, FIRST} and "older_review" not in data
    attempt = json.loads((root / result.run_id / "attempt.json").read_bytes())
    assert attempt["calendar_error"] is None and attempt["older_review"]["reason"] == "calendar"
    assert attempt["older_review"]["selected"] == []


@pytest.fixture
def older_state(case, monkeypatch):
    older_calendar(case["lake"])
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    # Real tracking/limiting logic. This fixture bypasses the DG persistence layer only.
    ctx = SimpleNamespace(instance=None, run_id=case["run_id"], job_name="audit",
                          op=SimpleNamespace(name="op"), run=SimpleNamespace(tags=SCHEDULED))
    return tracking.RevisionTracking(ctx, case["lake"], case["staging"], case["run_id"], JAN4)


def older_plan(state, *, work=(DEC31, FIRST), missed=()):
    return planning.plan_older_review(state, dict.fromkeys(work),
                                      {"through": state.planned, "missed": dict.fromkeys(missed)})


def test_older_activation_and_strict_month_boundary(older_state, monkeypatch):
    state = older_state
    state.planned = "2026-12-31"
    assert older_plan(state) is None
    state.planned = JAN4
    state.scheduled = False
    assert older_plan(state) is None
    state.scheduled = True
    assert planning.plan_older_review(state, {}, {}) is None
    assert planning.plan_older_review(state, {}, {"handoff": {}}) is None
    # The first open day can itself be the 14th day. A later D in January
    # must still use that month's first open day, not today's cutoff.
    state.planned = "2027-01-05"
    older_calendar(state.lake, closed=[date(2026, 12, d) for d in range(18, 32)])
    plan = older_plan(state)
    assert plan["selected"] == [] and plan["reason"] == "not_due"
    older_calendar(state.lake, closed=[date(2026, 12, d) for d in range(19, 32)])
    plan = older_plan(state)
    assert plan["due"] == "2026-12-18" and plan["selected"] == NOVEMBER[:2]
    assert plan["available"] == 19
    # A plan month before the whole target month has passed T+14 is also ineligible.
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2026, 12, 15))
    state.planned = "2026-12-21"
    assert older_plan(state)["reason"] == "not_due"


def test_older_month_allocates_one_extra_date_once_then_stops(older_state):
    state = older_state
    verified = {}
    selected = []
    # Simulate input from the verified progress index. No new receipt is produced here.
    for d in (4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 25, 26, 27, 28, 29):
        state.planned = f"2027-01-{d:02d}"
        plan = older_plan(state)
        assert len(plan["selected"]) == (2 if d == 4 else 1)
        selected.extend(plan["selected"])
        verified.update(dict.fromkeys(plan["selected"]))
        state.older_review = {"month": "2026-11", "dates": NOVEMBER, "days": verified}
    assert selected == NOVEMBER
    state.planned = "2027-02-01"
    assert older_plan(state) is None


@pytest.mark.parametrize("invalid", ["unknown", "missing", "duplicate"])
def test_older_invalid_calendar_pauses_only_older_dates(older_state, invalid):
    older_calendar(older_state.lake, invalid=invalid)
    plan = older_plan(older_state)
    assert plan["reason"] == "calendar" and not plan["selected"]


def test_older_capacity_overlap_and_rollover_preserve_scope(older_state):
    state = older_state
    state.pending = {NOVEMBER[0]: {}}
    state.retained = {NOVEMBER[2]: {}}
    assert older_plan(state, missed=[NOVEMBER[1]])["selected"] == NOVEMBER[2:4]
    assert older_plan(state, work=(NOVEMBER[1], DEC31, FIRST))["selected"] == [NOVEMBER[2]]
    state.pending.clear()
    # Only verified receipt keys count. The earliest hole must survive month end.
    state.older_review = {"month": "2026-11", "dates": NOVEMBER, "days": dict.fromkeys(NOVEMBER[1:-1])}
    state.planned = "2027-01-29"
    assert older_plan(state)["selected"] == [NOVEMBER[0], NOVEMBER[-1]]
    state.planned = "2027-02-01"
    plan = older_plan(state)
    assert plan["available"] == 14 and plan["selected"] == [NOVEMBER[0]]
    # An updated plan-month calendar changes B without changing eligible November dates.
    older_calendar(state.lake, closed=[date(2027, 2, 2)])
    changed = older_plan(state)
    assert changed["calendar_sha256"] != plan["calendar_sha256"]
    assert changed["available"] == 13 and changed["selected"] == [NOVEMBER[0]]
    older_calendar(state.lake, closed=[date(2026, 11, 3)])
    changed = older_plan(state)
    assert changed["reason"] == "scope_changed" and not changed["selected"]
    assert changed["removed"] == [NOVEMBER[1]] and changed["added"] == []
    assert state.older_review["dates"] == NOVEMBER
    state.older_review["days"] = dict.fromkeys(NOVEMBER)
    assert older_plan(state) is None


def ready_for_older(state):
    state.attempt = {"targets": {DEC31: 1, FIRST: 14}, "older_review": older_plan(state)}
    state.days = {day: {"file_status": "unchanged", "failed_step": None} for day in (DEC31, FIRST)}


@pytest.mark.parametrize("failure", [{"file_status": "blocked"}, {"file_status": "incomplete"},
                                     {"failed_step": "recheck"}])
def test_older_waits_for_successful_regular_work(older_state, failure):
    state = older_state
    ready_for_older(state)
    state.days[FIRST].update(failure)
    assert not list(state.older_review_dates())
    del state.days[FIRST]
    assert not list(state.older_review_dates())


@pytest.mark.parametrize("used, full, expected", [
    (2, False, 2), (4, True, 1), (5, False, 1), (5, True, 0), (6, False, 0),
])
def test_older_uses_remaining_pages_only(older_state, monkeypatch, used, full, expected):
    state = older_state
    ready_for_older(state)
    calls = []
    monkeypatch.setattr(samples.history, "PAGE_SIZE", 2)

    def provider(day):
        calls.append((day, 0))
        if full and day in NOVEMBER:
            yield 0, samples.source(day, samples.NEW)
            calls.append((day, 2))
            yield 2, []
        else:
            yield 0, samples.source(day, {samples.CATL: 1.0})

    def read(day):
        return samples.history._read_day_source(day, lambda d: state.pages(provider, d), lambda: None)

    for _ in range(used):
        read(DEC31)
    done = []
    try:
        for day in state.older_review_dates():
            read(day)
            done.append(day)
    except tracking.RevisionRequestLimit:
        assert used == 5 and full
    assert done == NOVEMBER[:expected]
    assert len(calls) == min(6, used + 2) and state.requests_remaining == 6 - len(calls)
    if full:
        assert calls[used:] == [(NOVEMBER[0], 0), (NOVEMBER[0], 2)][:6 - used]


@pytest.fixture
def older_recovery(january, case, monkeypatch):
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", date(2027, 1, 4))
    for day in (JAN4, SECOND, *NOVEMBER[:4]):
        values = samples.OLD if day == NOVEMBER[0] else samples.NEW
        samples.files(case["lake"], day, values, values)
    january[1].add_dynamic_partitions(handoff.ADJ_FACTOR_PARTITION_SET, [JAN4, *NOVEMBER[:4]])
    return january


def stop_before_output(*args, **kwargs):
    raise RuntimeError("test interruption before DG output")


@pytest.mark.parametrize("point,done", [
    ("before_source", 0), ("page", 0), ("details", 0), ("receipt", 1), ("output", 2),
])
def test_older_restart_uses_only_durable_receipts(older_recovery, monkeypatch, point, done):
    run, instance, root, responses, calls = older_recovery
    offsets = []
    call = TushareResource.call

    def request(self, api_name, params, fields):
        if params["trade_date"] == "20261102":
            offsets.append(params["offset"])
            if point == "page" and params["offset"] == 2:
                raise dg.DagsterExecutionInterruptedError()
        return call(self, api_name, params, fields)

    monkeypatch.setattr(TushareResource, "call", request)
    checkpoint = older._checkpoint

    def interrupt(path, data):
        if point == "receipt":
            checkpoint(path, data)
        raise dg.DagsterExecutionInterruptedError()

    with monkeypatch.context() as patch:
        if point == "before_source":
            patch.setattr(older, "compare_older_day", stop_before_output)
        elif point == "page":
            patch.setattr(samples.history, "PAGE_SIZE", 2)
            patch.setattr(revision, "PAGE_SIZE", 2)
            for day in (DEC31, FIRST):
                responses[day] = [samples.NEW, {}]
        elif point == "output":
            patch.setattr(tracking.RevisionTracking, "finish", stop_before_output)
        else:
            patch.setattr(older, "_checkpoint", interrupt)
        first = run(JAN4, tags=SCHEDULED)
        assert not first.success
    directory = root / first.run_id / "older_review" / NOVEMBER[0]
    assert (directory / "receipt.json").exists() == bool(done)
    assert (directory / "differences.parquet").exists() == (point in ("details", "receipt", "output"))
    assert offsets == ([] if point == "before_source" else [0, 2] if point == "page" else [0])
    # An additional crash while merging must not duplicate the first run's progress.
    calls.clear()
    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "finish", stop_before_output)
        assert not run(JAN4, tags=SCHEDULED).success
    resumed = summary(instance, run(JAN4, tags=SCHEDULED))
    assert not calls
    assert [set(row["days"]) for row in resumed["recovered"]] == [{DEC31, FIRST}, set()]
    progress = resumed["older_review"]
    assert progress["scope"]["run_id"] == first.run_id
    assert progress["remaining"] == NOVEMBER[done:]
    assert set(progress["days"]) == set(NOVEMBER[:done])
    assert all(ref["run_id"] == first.run_id for ref in progress["days"].values())
    assert resumed["registered_through"] == JAN4
    assert set(resumed["retained"]) == {"2026-11-19", "2026-11-20"}
    assert set(resumed["pending"]).isdisjoint(NOVEMBER[:4])
    again = summary(instance, run("2027-01-05", tags=SCHEDULED))
    expected = NOVEMBER[done:3] if done else NOVEMBER[:2]
    assert calls == [JAN4, SECOND, *expected]
    assert again["older_review"]["remaining"] == NOVEMBER[3 if done else 2:]
    if point == "page":
        assert offsets == [0, 2, 0]


@pytest.mark.parametrize("damage", [
    "signature", "binding", "attempt", "details", "confirmed_missing", "confirmed_changed", "confirmed_details",
])
def test_older_evidence_damage_pauses_one_date_only(older_recovery, monkeypatch, damage):
    run, instance, root, _, calls = older_recovery
    with monkeypatch.context() as patch:
        if not damage.startswith("confirmed"):
            patch.setattr(tracking.RevisionTracking, "finish", stop_before_output)
        first = run(JAN4, tags=SCHEDULED)
    assert first.success == damage.startswith("confirmed")
    directory = root / first.run_id / "older_review" / NOVEMBER[0]
    receipt = directory / "receipt.json"
    if damage == "confirmed_missing":
        receipt.unlink()
    elif damage in ("details", "confirmed_details"):
        (directory / "differences.parquet").write_bytes(b"corrupted")
    elif damage == "binding":
        # A valid signature cannot make a receipt from another date fit this scope.
        receipt.write_bytes((directory.parent / NOVEMBER[1] / "receipt.json").read_bytes())
    else:
        data = json.loads(receipt.read_bytes())
        if damage == "attempt":
            # Re-sign independently so that only the link to attempt.json is wrong.
            del data["sha256"]
            data["attempt_sha256"] = "a" * 64
            data["sha256"] = hashlib.sha256(json.dumps(
                data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            ).encode()).hexdigest()
        else:
            data["requests"] = 77
        receipt.write_text(json.dumps(data))
    calls.clear()
    again = summary(instance, run("2027-01-05", tags=SCHEDULED))
    assert calls == [JAN4, SECOND, NOVEMBER[2], NOVEMBER[3]]
    assert set(again["days"]) == {JAN4, SECOND} and again["registered_through"] == "2027-01-05"
    history = again["older_review"]
    assert set(history["days"]) == set(NOVEMBER[1:4])
    assert history["remaining"] == [NOVEMBER[0], *NOVEMBER[4:]]
    assert history["unverified"][NOVEMBER[0]]["run_id"] == first.run_id
    assert history["unverified"][NOVEMBER[0]]["reason"]
    assert history["last_run"]["deferred"][NOVEMBER[0]] == "unverified_evidence"
    assert NOVEMBER[0] not in again["pending"]


def test_older_confirmed_receipt_same_bytes_still_prove_the_day(older_recovery):
    run, instance, root, _, calls = older_recovery
    first = run(JAN4, tags=SCHEDULED)
    before = summary(instance, first)["older_review"]
    receipt = root / first.run_id / "older_review" / NOVEMBER[0] / "receipt.json"
    receipt.touch()
    calls.clear()
    after = summary(instance, run("2027-01-05", tags=SCHEDULED))["older_review"]
    assert calls == [JAN4, SECOND, NOVEMBER[2]]
    assert after["remaining"] == NOVEMBER[3:]
    assert after["days"][NOVEMBER[0]]["sha256"] == before["days"][NOVEMBER[0]]["sha256"]


def test_older_failed_receipt_survives_interruption_and_disable(older_recovery, monkeypatch):
    run, instance, _, responses, calls = older_recovery
    responses[NOVEMBER[0]] = [RuntimeError("private")]
    with monkeypatch.context() as patch:
        patch.setattr(tracking.RevisionTracking, "finish", stop_before_output)
        failed = run(JAN4, tags=SCHEDULED)
        assert not failed.success
    calls.clear()
    monkeypatch.setattr(planning, "OLDER_REVIEW_START", None)
    data = summary(instance, run("2027-01-05", tags=SCHEDULED))
    assert calls == [JAN4, SECOND]
    progress = data["older_review"]
    assert progress["incomplete"][NOVEMBER[0]]["reason"] == "RuntimeError"
    assert progress["incomplete"][NOVEMBER[0]]["requests"] == 1
    assert progress["days"][NOVEMBER[1]]["run_id"] == failed.run_id
    assert progress["remaining"] == [NOVEMBER[0], *NOVEMBER[2:]]
    assert summary(instance, run("2027-01-05", tags=SCHEDULED))["older_review"] == progress


def test_older_manual_decision_and_regular_failure_keep_progress(older_recovery, case):
    run, instance, _, responses, calls = older_recovery
    decisions.suspension(case, day=DEC31)
    responses[DEC31] = [decisions.MISSING]
    first = run(JAN4, tags=SCHEDULED)
    initial = summary(instance, first)
    assert first.success and set(initial["older_review"]["days"]) == set(NOVEMBER[:2])
    approval = decisions.decision(older_recovery, first, day=DEC31)
    calls.clear()
    manual = summary(instance, run(JAN4, target_date=DEC31, manual_decision=approval))
    assert not calls and manual["older_review"] == initial["older_review"]
    assert manual["retained"][DEC31]["count"] == 1 and DEC31 not in manual["pending"]
    responses[JAN4] = [RuntimeError("offline")]
    failed = run("2027-01-05", tags=SCHEDULED)
    assert not failed.success and calls == [JAN4, SECOND]
    final = summary(instance, failed)
    assert final["older_review"]["days"] == initial["older_review"]["days"]
    assert final["older_review"]["remaining"] == NOVEMBER[2:]
    assert final["retained"] == manual["retained"] and JAN4 in final["pending"]
