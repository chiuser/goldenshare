"""Stock factor revisions. Literal values and dates come from the history LLD §29.1/§29.5."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.adj_factor_revision import revision_targets
from orchestrator.defs.adj_factor_revision_older import compare_older_day
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.io.adj_factor_silver_publication import (
    file_identity,
    silver_adj_factor_write_lock,
)
from orchestrator.defs.jobs.adj_factor_revision import raw_adj_factor_revision_audit_job
from orchestrator.defs.ops.adj_factor_revision import RevisionConfig, run_revision
from orchestrator.defs.paths import (
    DEFAULT_LAKE_STAGING_ROOT,
    raw_adj_factor_path,
    silver_adj_factor_path,
    silver_stock_lifecycle_path,
    silver_stock_suspend_daily_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource, TushareResource, TushareResult
from orchestrator.defs.schedules.adj_factor_revision import build_revision_schedule
from orchestrator.defs.stock_factor_price_checks import ADJ_FACTOR_PARTITION_SET

PLAN = "2026-12-04"
RECENT = "2026-12-03"
OLDER = "2026-11-16"
CATL, SPDB, BOCOM = "300750.SZ", "600000.SH", "601328.SH"
OLD = {CATL: 1.8928, SPDB: 17.3771}
NEW = {CATL: 1.9568, SPDB: 17.3771}


def table(path, schema, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    with duckdb.connect() as db:
        db.execute(f"CREATE TABLE fixture({schema})")
        db.executemany("INSERT INTO fixture VALUES (" + ",".join("?" for _ in rows[0]) + ")", rows)
        db.execute("COPY fixture TO ? (FORMAT PARQUET)", [str(path)])


def calendar(lake, end, *, closed=(), exclude=()):
    # Synthetic weekdays with explicit calendar exceptions, including every closed day.
    days = [end - timedelta(days=i) for i in range(40)]
    table(silver_trade_calendar_path(lake), "exchange VARCHAR, trade_date DATE, is_open BOOLEAN",
          [("SSE", d, d.weekday() < 5 and d not in closed) for d in days if d not in exclude])


def files(lake, day, raw, silver):
    for function, kind, values in ((raw_adj_factor_path, "VARCHAR", raw), (silver_adj_factor_path, "DATE", silver)):
        stamp = day.replace("-", "") if kind == "VARCHAR" else day
        table(function(lake, day), f"ts_code VARCHAR, trade_date {kind}, adj_factor DOUBLE",
              [(k, stamp, v) for k, v in values.items()])


def rows(path):
    with duckdb.connect() as db:
        return dict(db.execute("SELECT ts_code,adj_factor FROM read_parquet(?,hive_partitioning=false)",
                               [str(path)]).fetchall())


def source(day, values):
    return [{"trade_date": day.replace("-", ""), "ts_code": k, "adj_factor": v} for k, v in values.items()]


def pages(day):
    return [(0, source(day, NEW))]


@pytest.fixture
def case(tmp_path):
    lake = tmp_path.resolve() / "lake"
    staging = lake.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    staging.mkdir()
    calendar(lake, date(2026, 12, 13))
    table(silver_stock_lifecycle_path(lake),
          "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN",
          [(CATL, "L", "2018-06-11", None, True), (SPDB, "L", "1999-11-10", None, True),
           ("600832.SH", "D", "1993-01-01", "2015-05-20", True)])
    files(lake, RECENT, OLD, OLD)
    files(lake, OLDER, NEW, NEW)
    return {"lake": lake, "staging": staging, "run_id": str(uuid4()), "pages": pages,
            "config": RevisionConfig(planned_date=PLAN), "is_registered": lambda _: True, "progress": lambda _: None}


def recover(case, day=RECENT, **config):
    return {**case, "run_id": str(uuid4()), "config": RevisionConfig(
        planned_date=PLAN, resume_run_id=case["run_id"], target_date=day, **config)}


def run_folder(case, result):
    return case["staging"] / "adj_factor" / "history_refresh" / result["operation_id"]


def identities(case, day=RECENT):
    return [file_identity(f(case["lake"], day)) for f in (raw_adj_factor_path, silver_adj_factor_path)]


def test_dates_include_holidays_month_boundary_and_reject_calendar_holes(case):
    lake = case["lake"]
    with duckdb.connect() as db:
        assert revision_targets(db, lake, date(2026, 12, 11)) == {"2026-12-10": 1, "2026-11-23": 14}
        assert revision_targets(db, lake, date(2026, 12, 13)) == {}
        with pytest.raises(ValueError, match="Unknown"):
            revision_targets(db, lake, date(2026, 12, 14))
        end = date(2026, 12, 7)
        calendar(lake, end, closed=[date(2026, 12, i) for i in range(1, 5)])
        assert revision_targets(db, lake, end) == {"2026-11-30": 1, "2026-11-11": 14}
        calendar(lake, end, exclude=[date(2026, 12, 5)])
        with pytest.raises(ValueError, match="Incomplete"):
            revision_targets(db, lake, end)


def test_schedule_only_submits_open_day_with_explicit_scope(case):
    schedule = build_revision_schedule("0 0 * * *", lake=case["lake"])
    assert schedule.default_status == dg.DefaultScheduleStatus.STOPPED
    assert schedule.execution_timezone == "Asia/Shanghai"

    def tick(day):
        with dg.build_schedule_context(scheduled_execution_time=datetime(
                2026, 12, day, 0, tzinfo=ZoneInfo("Asia/Shanghai"))) as context:
            return schedule(context)

    assert isinstance(tick(12), dg.SkipReason)
    request = tick(11)
    assert request.run_key == "raw_adj_factor_revision_audit_job:2026-12-11"
    assert request.run_config["ops"]["raw_adj_factor_revision_audit_op"]["config"] == {
        "planned_date": "2026-12-11", "intervals": [1, 14],
    }
    assert not (case["staging"] / "adj_factor").exists()


def test_real_job_against_isolated_files_and_replaced_provider(case, monkeypatch):
    calls = []

    def call(_, api_name, params, fields):
        calls.append((api_name, params, fields))
        day = date.fromisoformat(params["trade_date"]).isoformat()
        return TushareResult(source(day, NEW), fields, {})

    monkeypatch.setattr(TushareResource, "call", call)
    with dg.DagsterInstance.ephemeral() as instance:
        instance.add_dynamic_partitions(ADJ_FACTOR_PARTITION_SET, [RECENT, OLDER])
        result = raw_adj_factor_revision_audit_job.execute_in_process(
            instance=instance,
            resources={"lake_root": LakeRootResource(root_path=str(case["lake"])),
                       "tushare": TushareResource(token="isolated")},
            run_config={"ops": {"raw_adj_factor_revision_audit_op": {"config": {"planned_date": PLAN}}}},
        )
        assert result.success and not result.get_asset_materialization_events()
        assert not result.get_asset_check_evaluations()
        expected = [("adj_factor", {"trade_date": d, "offset": 0, "limit": 6000},
                     ("ts_code", "trade_date", "adj_factor")) for d in ("20261203", "20261203", "20261116")]
        assert calls == expected
        output = next(e for e in result.all_events if e.is_successful_output)
        assert len(output.step_output_data.metadata["targets"].value) == 2


def test_same_day_repair_preserves_control_and_skips_unchanged_files(case):
    original = identities(case, OLDER)
    changed, same = run_revision(**case)
    assert changed["counts"] == {"update": 1, "retain": 0, "review": 0}
    assert changed["file_status"] == "verified" and changed["latest"]["status"] == "same"
    assert same["file_status"] == "unchanged" and same["latest"]["status"] == "not_requested"
    assert identities(case, OLDER) == original
    assert not list(run_folder(case, same).rglob("*.parquet"))
    assert not list(run_folder(case, same).rglob("source.json"))
    assert rows(raw_adj_factor_path(case["lake"], RECENT)) == NEW
    assert rows(silver_adj_factor_path(case["lake"], RECENT)) == NEW
    assert run_revision(**{**case, "pages": lambda _: pytest.fail("replayed source")}) == [changed, same]


def test_one_layer_only_and_legitimate_adjacent_change(case):
    older = {CATL: 1.9568, SPDB: 17.3771, BOCOM: 2.7920}
    recent = {**older, BOCOM: 2.8474}
    # Use the real Dec 10/11 factor pair as a synthetic two-day control.
    with duckdb.connect() as db:
        p = silver_stock_lifecycle_path(case["lake"])
        db.execute("CREATE TABLE life AS SELECT * FROM read_parquet(?)", [str(p)])
        db.execute("INSERT INTO life VALUES (?, 'L', '2007-05-15', NULL, true)", [BOCOM])
        db.execute("COPY life TO ? (FORMAT PARQUET)", [str(p)])
    files(case["lake"], RECENT, recent, {**recent, CATL: 1.8928})
    files(case["lake"], OLDER, older, older)
    raw_id = identities(case)[0]
    a, b = run_revision(**{**case, "pages": lambda d: [(0, source(d, recent if d == RECENT else older))]})
    assert a["file_status"] == "verified" and b["file_status"] == "unchanged"
    assert identities(case)[0] == raw_id and rows(silver_adj_factor_path(case["lake"], RECENT)) == recent
    assert rows(silver_adj_factor_path(case["lake"], OLDER)) == older


def test_retain_suspension_and_review_source_only_while_updating_valid_keys(case):
    table(silver_stock_suspend_daily_path(case["lake"], RECENT),
          "ts_code VARCHAR, trade_date DATE, suspend_type VARCHAR, suspend_timing VARCHAR",
          [(SPDB, RECENT, "S", None)])  # Synthetic missing response with a full-day suspension.
    case["pages"] = lambda d: [(0, source(d, {CATL: 1.9568, BOCOM: 2.8} if d == RECENT else NEW))]
    changed, _ = run_revision(**case)
    assert changed["counts"] == {"update": 1, "retain": 1, "review": 1}
    assert changed["latest"]["counts"] == {"update": 0, "retain": 1, "review": 1}
    assert changed["latest"]["same_as_prepared"] is True
    with duckdb.connect() as db:
        diff = run_folder(case, changed) / RECENT / changed["differences"]
        assert db.execute("SELECT ts_code, raw_action, full_day_suspension_record FROM read_parquet(?) ORDER BY 1",
                          [str(diff)]).fetchall() == [
            (CATL, "update", None), (SPDB, "retain", True), (BOCOM, "review", None)]
    for f in (raw_adj_factor_path, silver_adj_factor_path):
        assert rows(f(case["lake"], RECENT)) == NEW


def test_missing_silver_key_blocks_day_without_inserting_or_changing_raw(case):
    files(case["lake"], RECENT, OLD, {SPDB: 17.3771})
    original = identities(case)
    blocked, same = run_revision(**case)
    assert blocked["file_status"] == "blocked" and blocked["counts"]["review"] == 1
    assert blocked["counts"]["update"] == 0 and identities(case) == original
    assert blocked["failed_checks"]["silver"]["coverage_missing"] == 1
    assert same["file_status"] == "unchanged"


def test_unregistered_partition_does_not_fetch_or_stop_next_date(case):
    calls = []
    case.update(is_registered=lambda day: day == OLDER, pages=lambda day: calls.append(day) or pages(day))
    blocked, same = run_revision(**case)
    assert calls == [OLDER] and blocked["file_status"] == "incomplete"
    assert same["file_status"] == "unchanged"


@pytest.mark.parametrize("bad", [
    [], [(0, [])], [(0, source(OLDER, NEW))], [(0, source(RECENT, NEW) * 2)],
    [(0, source(RECENT, {CATL: 0}))], [(0, source(RECENT, {CATL: float("nan")}))],
    [(0, source(RECENT, {CATL: float("inf")}))], [(1, source(RECENT, NEW))],
])
def test_invalid_source_cannot_publish_and_second_day_still_runs(case, bad):
    before = identities(case)
    case["pages"] = lambda d: bad if d == RECENT else pages(d)
    failed, same = run_revision(**case)
    assert failed["failed_step"] == "prepare" and failed["file_status"] == "incomplete"
    assert failed["reason"] == "AdjFactorHistoryRefreshError" and identities(case) == before
    assert same["file_status"] == "unchanged"


def test_full_page_requires_terminal_page_and_retry_restarts_from_zero(case, monkeypatch):
    monkeypatch.setattr(history, "PAGE_SIZE", 2)
    calls = []

    def capture(d):
        calls.append(d)
        yield 0, source(d, NEW)
        if len(calls) > 1:
            yield 2, []

    case["pages"] = capture
    failed, same = run_revision(**case)
    assert failed["failed_step"] == "prepare" and same["file_status"] == "unchanged"
    fixed, = run_revision(**recover(case))
    assert calls == [RECENT, OLDER, RECENT, RECENT] and fixed["file_status"] == "verified"
    assert [p["offset"] for p in fixed["observation"]["pages"]] == [0, 2]


def test_recheck_fails_then_only_rechecks_bound_original_date(case, monkeypatch):
    calls = []

    def capture(d):
        calls.append(d)
        if len(calls) == 2:
            raise ConnectionError("private provider response")
        return pages(d)

    case["pages"] = capture
    fixed, same = run_revision(**case)
    assert fixed["file_status"] == "verified" and fixed["latest"]["status"] == "unverified"
    assert fixed["failed_step"] == "recheck" and "private provider" not in str(fixed)
    assert same["file_status"] == "unchanged"
    before = identities(case)
    monkeypatch.setattr(history, "publish_history_refresh", lambda **_: pytest.fail("repeated publish"))
    with pytest.raises(ValueError, match="digest"):
        run_revision(**recover(case))
    with pytest.raises(ValueError, match="digest"):
        run_revision(**recover(case, difference_sha256="wrong"))
    # A new calendar version cannot change which original date the recheck uses.
    calendar(case["lake"], date(2026, 12, 13), closed=[date.fromisoformat(RECENT)])
    checked, = run_revision(**recover(case, difference_sha256=fixed["difference_sha256"]))
    assert checked["latest"]["status"] == "same" and checked["operation_id"] == fixed["operation_id"]
    assert calls == [RECENT, RECENT, OLDER, RECENT] and identities(case) == before


@pytest.mark.parametrize(("second", "status"), [(OLD, "different"), ({SPDB: 17.3771}, "missing")])
def test_source_moves_again_without_rewriting(case, second, status):
    calls = []

    def capture(d):
        calls.append(d)
        return [(0, source(d, second if len(calls) == 2 else NEW))]

    fixed, _ = run_revision(**{**case, "pages": capture})
    assert fixed["file_status"] == "verified" and fixed["latest"]["status"] == status
    assert fixed["latest"]["same_as_prepared"] is False
    assert fixed["latest"]["differences"]["sha256"]
    assert calls == [RECENT, RECENT, OLDER]
    assert rows(raw_adj_factor_path(case["lake"], RECENT)) == NEW
    assert rows(silver_adj_factor_path(case["lake"], RECENT)) == NEW


def test_stale_version_during_recheck_keeps_publication_evidence(case):
    calls = []

    def capture(d):
        calls.append(d)
        if len(calls) == 2:
            files(case["lake"], RECENT, OLD, OLD)
        return pages(d)

    fixed, _ = run_revision(**{**case, "pages": capture})
    assert fixed["file_status"] == "verified" and fixed["latest"]["status"] == "unverified"
    assert fixed["failed_step"] == "recheck" and rows(raw_adj_factor_path(case["lake"], RECENT)) == OLD


def test_stale_inputs_during_prepare_are_never_overwritten(case):
    def capture(d):
        if d == RECENT:
            files(case["lake"], RECENT, {**OLD, CATL: 2.0}, {**OLD, CATL: 2.0})
        return pages(d)

    failed, _ = run_revision(**{**case, "pages": capture})
    assert failed["failed_step"] == "prepare" and "Inputs changed" in failed["detail"]
    assert rows(raw_adj_factor_path(case["lake"], RECENT))[CATL] == 2.0


def test_daily_writer_blocks_only_that_day_and_resume_uses_seal(case):
    before = identities(case)
    with silver_adj_factor_write_lock(case["staging"], RECENT):
        failed, same = run_revision(**case)
    assert failed["failed_step"] == "publish" and identities(case) == before
    assert same["file_status"] == "unchanged"
    calls = []
    case["pages"] = lambda d: calls.append(d) or pages(d)
    fixed, = run_revision(**recover(case))
    assert fixed["file_status"] == "verified" and calls == [RECENT]


@pytest.mark.parametrize("after_receipt", [True, False])
def test_resume_after_raw_replace_with_or_without_receipt(case, monkeypatch, after_receipt):
    original = history._checkpoint

    def stop(path, value):
        if path.name == "raw-publication.json" and value["phase"] == "verified":
            if after_receipt:
                original(path, value)
            raise KeyboardInterrupt
        original(path, value)

    with monkeypatch.context() as m:
        m.setattr(history, "_checkpoint", stop)
        with pytest.raises(KeyboardInterrupt):
            run_revision(**case)
    raw = identities(case)[0]
    assert rows(raw_adj_factor_path(case["lake"], RECENT)) == NEW
    assert rows(silver_adj_factor_path(case["lake"], RECENT)) == OLD
    calls = []
    case["pages"] = lambda d: calls.append(d) or pages(d)
    fixed, = run_revision(**recover(case))
    assert fixed["latest"]["status"] == "same" and calls == [RECENT]
    assert identities(case)[0] == raw and rows(silver_adj_factor_path(case["lake"], RECENT)) == NEW


def test_non_due_days_and_other_intervals_rejected_without_source(case):
    case["pages"] = lambda d: pytest.fail("unexpected source call")
    for settings in ({"target_date": PLAN}, {"intervals": [2, 3]}, {"target_date": "2014-01-02"}):
        with pytest.raises(ValueError):
            run_revision(**{**case, "config": RevisionConfig(planned_date=PLAN, **settings)})
    assert run_revision(**{**case, "config": RevisionConfig(planned_date="2026-12-12")}) == []


def test_old_plan_cannot_cross_implementation_versions(case):
    with silver_adj_factor_write_lock(case["staging"], RECENT):
        pending, _ = run_revision(**case)
    run = run_folder(case, pending)
    first = json.loads((run / "plan.json").read_text())
    assert first["version"] == 2 and set(first["implementation"]) == {"history", "revision"}
    before = identities(case)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(history, "_implementation", lambda: {**first["implementation"], "revision": "new"})
        failed, = run_revision(**recover(case))
    assert failed["file_status"] == "incomplete" and identities(case) == before


def test_auto_never_restores_retired_key_allowed_by_manual_history(case):
    # Same pre-cutover lifecycle exception as test_silver_only_restoration_leaves_raw_identity.
    d = "2014-01-02"
    calendar(case["lake"], date(2014, 1, 3))
    table(silver_stock_lifecycle_path(case["lake"]),
          "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN",
          [(SPDB, "L", "1999-11-10", None, True), ("600832.SH", "D", "1993-01-01", "2015-05-20", True)])
    files(case["lake"], d, {SPDB: 17.3771, "600832.SH": 17.1552}, {SPDB: 17.3771})
    case.update(config=RevisionConfig(planned_date="2014-01-03", target_date=d),
                pages=lambda day: [(0, source(day, {SPDB: 17.3771, "600832.SH": 17.1552}))])
    original = identities(case, d)
    result, = run_revision(**case)
    assert result["counts"] == {"review": 1, "update": 0, "retain": 0}
    assert result["file_status"] == "unchanged" and identities(case, d) == original


def test_mass_revision_uses_all_approved_keys_without_an_amount_threshold(case):
    # §29.5, Dec 3: synthetic identities and values, same cardinalities as the actual partition.
    lake = case["lake"]
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE sample AS
            SELECT lpad(i::VARCHAR, 6, '0') || '.SZ' AS ts_code, 1.0::DOUBLE AS adj_factor
            FROM range(1, 5589) t(i)""")
        db.execute("""COPY (SELECT ts_code, 'L' AS list_status, DATE '2010-01-01' AS list_date,
                      NULL::DATE AS delist_date, true AS is_cny_stock FROM sample)
                      TO ? (FORMAT PARQUET)""", [str(silver_stock_lifecycle_path(lake))])
        for stamp, target in (("'20261203'", raw_adj_factor_path), ("DATE '2026-12-03'", silver_adj_factor_path)):
            db.execute(f"COPY (SELECT ts_code, {stamp} AS trade_date, adj_factor FROM sample) TO ? (FORMAT PARQUET)",
                       [str(target(lake, RECENT))])
    case.update(config=RevisionConfig(planned_date=PLAN, target_date=RECENT))
    expected = {f"{i:06d}.SZ": 2.0 if i <= 5402 else 1.0 for i in range(1, 5589)}
    case["pages"] = lambda d: [(0, source(d, expected))]
    result, = run_revision(**case)
    assert result["counts"] == {"update": 5402, "review": 0, "retain": 0}
    assert result["latest"]["status"] == "same"
    assert rows(raw_adj_factor_path(lake, RECENT)) == expected
    assert rows(silver_adj_factor_path(lake, RECENT)) == expected


def test_unknown_identity_and_illegal_factor_do_not_get_corrected_automatically(case):
    # Both copies have the same invalid identity. The provider returns it too.
    files(case["lake"], RECENT, {**OLD, BOCOM: 2.0}, {**OLD, BOCOM: 2.0})
    files(case["lake"], OLDER, {**NEW, CATL: -1}, NEW)
    case["pages"] = lambda d: [(0, source(d, {**NEW, BOCOM: 2.1} if d == RECENT else NEW))]
    before = [identities(case, d) for d in (RECENT, OLDER)]
    first, second = run_revision(**case)
    assert first["file_status"] == "blocked" and first["counts"]["review"] == 1
    assert first["reason"] == "candidate_checks_failed" and second["reason"] == "invalid_old_partition"
    assert before == [identities(case, d) for d in (RECENT, OLDER)]


def test_source_requests_hold_neither_writer_lock(case):
    calls = []

    def capture(day):
        with (
            history._operation(case["lake"], case["staging"], str(uuid4())),
            silver_adj_factor_write_lock(case["staging"], day),
        ):
            calls.append(day)
            return pages(day)

    case["pages"] = capture
    fixed, same = run_revision(**case)
    assert calls == [RECENT, RECENT, OLDER]
    assert fixed["latest"]["status"] == "same" and same["file_status"] == "unchanged"


def test_missing_input_has_no_external_read_or_write(case):
    silver = silver_adj_factor_path(case["lake"], RECENT)
    silver.unlink()
    before = identities(case)
    calls = []
    case["pages"] = lambda d: calls.append(d) or pages(d)
    failed, other = run_revision(**case)
    assert calls == [OLDER] and other["file_status"] == "unchanged"
    assert failed["failed_step"] == "prepare" and not silver.exists() and identities(case) == before


# §30.11.3. Use the same Raw VARCHAR and Silver DATE producers as the regular tests.
# The 2026-11-20 projection was also checked against both files and the lifecycle.
def older_comparison(case, *, provider=pages, registered=True):
    state = SimpleNamespace(lake=case["lake"], retained={}, check_cancel=lambda: None)
    return compare_older_day(state, RECENT, case["staging"], provider, lambda _: registered)


def test_older_classifies_keys_and_values_without_writing_either_layer(case):
    lake = case["lake"]
    # Missing Raw, missing Silver, unknown identity, listed too late, and missing both.
    late, unknown, new = "600111.SH", "600112.SH", "600113.SH"
    table(silver_stock_lifecycle_path(lake),
          "ts_code VARCHAR, list_status VARCHAR, list_date DATE, delist_date DATE, is_cny_stock BOOLEAN",
          [(code, "L", "2026-12-04" if code == late else "2012-10-19", None, True)
           for code in (CATL, SPDB, BOCOM, late, new)])
    common = {CATL: 1.8928, late: 1.0, unknown: 2.0}
    files(lake, RECENT, {**common, SPDB: 17.3771}, {**common, BOCOM: 2.8})
    before = identities(case)
    data = {**NEW, late: 1.0, unknown: 2.0, new: 3.0, BOCOM: 2.8}
    result = older_comparison(case, provider=lambda day: [(0, source(day, data))])
    assert result["status"] == "compared" and identities(case) == before
    assert result["counts"] == {"value": 1, "missing_silver": 1, "missing_raw": 1, "missing_both": 1,
                                "unknown_identity": 1, "lifecycle_conflict": 1}
    with duckdb.connect() as db:
        records = db.execute("""SELECT ts_code, revision_reason, old_raw_value, old_silver_value, source_value
            FROM read_parquet(?) ORDER BY ts_code""", [str(case["staging"] / "differences.parquet")]).fetchall()
    assert records == [
        (CATL, "value", 1.8928, 1.8928, 1.9568),
        (SPDB, "missing_silver", 17.3771, None, 17.3771),
        (late, "lifecycle_conflict", 1.0, 1.0, 1.0),
        (unknown, "unknown_identity", 2.0, 2.0, 2.0),
        (new, "missing_both", None, None, 3.0),
        (BOCOM, "missing_raw", None, 2.8, 2.8),
    ]


@pytest.mark.parametrize("fault", [
    "unregistered", "missing_raw", "missing_silver", "missing_lifecycle",
    "empty", "wrong_date", "duplicate", "nonpositive", "nonfinite", "schema",
])
def test_older_rejects_unusable_inputs_before_source(case, fault):
    lake = case["lake"]
    raw = raw_adj_factor_path(lake, RECENT)
    silver = silver_adj_factor_path(lake, RECENT)
    if fault.startswith("missing_"):
        {"missing_raw": raw, "missing_silver": silver, "missing_lifecycle": silver_stock_lifecycle_path(lake)}[fault].unlink()
    elif fault == "empty":
        with duckdb.connect() as db:
            db.execute("COPY (SELECT 'x' ts_code, 'x' trade_date, 1::DOUBLE adj_factor WHERE FALSE) TO ? (FORMAT PARQUET)",
                       [str(raw)])
    elif fault == "schema":
        table(raw, "ts_code VARCHAR, trade_date DATE, adj_factor DOUBLE", [(CATL, RECENT, 1.0)])
    elif fault in ("wrong_date", "duplicate", "nonpositive", "nonfinite"):
        value = {"nonpositive": 0, "nonfinite": float("inf")}.get(fault, 1.0)
        row = (CATL, OLDER if fault == "wrong_date" else RECENT, value)
        table(silver, "ts_code VARCHAR, trade_date DATE, adj_factor DOUBLE", [row] * (2 if fault == "duplicate" else 1))
    before = identities(case)
    calls = []
    result = older_comparison(case, provider=lambda day: calls.append(day) or pages(day),
                              registered=fault != "unregistered")
    assert result["status"] == "incomplete" and not calls and before == identities(case)
    assert result["failed_step"] == ("partition" if fault == "unregistered" else "inputs")
    assert not list(case["staging"].iterdir())


@pytest.mark.parametrize("bad", [
    [], [(0, [])], [(0, source(OLDER, NEW))], [(0, source(RECENT, NEW) * 2)],
    [(0, source(RECENT, {CATL: 0}))], [(0, source(RECENT, {CATL: float("nan")}))],
    [(0, source(RECENT, {CATL: float("inf")}))], [(1, source(RECENT, NEW))],
    [(0, [{"trade_date": "20261203", "ts_code": CATL}])],
])
def test_older_invalid_source_is_not_a_complete_comparison(case, bad):
    before = identities(case)
    outcome = older_comparison(case, provider=lambda _: bad)
    assert outcome["status"] == "incomplete" and outcome["failed_step"] == "source"
    assert identities(case) == before and not list(case["staging"].iterdir())


@pytest.mark.parametrize("layer", ["raw", "silver", "lifecycle", "suspension"])
def test_older_detects_input_replacement_before_confirming(case, monkeypatch, layer):
    lake = case["lake"]
    suspension = silver_stock_suspend_daily_path(lake, RECENT)
    table(suspension, "ts_code VARCHAR, trade_date DATE, suspend_type VARCHAR, suspend_timing VARCHAR",
          [(SPDB, RECENT, "S", None)])
    path = {"raw": raw_adj_factor_path(lake, RECENT), "silver": silver_adj_factor_path(lake, RECENT),
            "lifecycle": silver_stock_lifecycle_path(lake), "suspension": suspension}[layer]
    write = history.write_differences

    def replace_after_read(db, target):
        result = write(db, target)
        other = path.with_suffix(".changed")
        other.write_bytes(path.read_bytes())
        other.replace(path)
        return result

    monkeypatch.setattr(history, "write_differences", replace_after_read)
    result = older_comparison(case, provider=lambda d: [(0, source(d, {CATL: 1.9568}))])
    assert result["status"] == "incomplete" and result["reason"] == "changed_" + layer
