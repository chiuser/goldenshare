"""Monthly repair, isolated DuckDB and local_temp. Business examples from LLD §§25–31."""

from contextlib import ExitStack, nullcontext
from dataclasses import replace
from datetime import timedelta, timezone
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.bootstrap import stock_daily_downstream_serving as serving

from . import test_stock_daily_downstream as pilot
from . import test_stock_daily_downstream_turnover as turnover_lab
from .test_stock_daily_downstream import (
    DAY,
    cli,
    delivery,
    events,
    gold,
    plan,
    work,
)

db, lab, instance, prepared = pilot.db, pilot.lab, pilot.instance, pilot.prepared
APRIL = tuple(
    f"2025-04-{d:02d}"
    for d in (1, 2, 9, 10, 11, 14, 15, 16, 17, 18, 21, 22, 23, 24, 25, 28, 29, 30)
)


@pytest.fixture
def month(prepared, monkeypatch):
    # Reuse the actual isolated daily repair on synthetic DAY only, never a live plan.
    b, _, entry = prepared
    monkeypatch.setattr(plan, "PILOT", ())
    batch = replace(b, operation="month", monthly=True)
    manifest = batch.index()
    token = batch.prepare(work.digest(manifest))
    loaded, data = replace(batch, monthly=False).open_inputs(token)
    assert loaded == replace(batch, plan_dates=(DAY,)) and data == {DAY: entry}
    return loaded, token, entry


def test_scope(prepared):
    b, token, _ = prepared
    assert not b.open_inputs(token)[0].monthly
    m = replace(b, monthly=True, dates=APRIL)
    assert m.scope()["month"] == "2025-04" and len(APRIL) == 18
    for extra in (*plan.PILOT, "2025-05-06"):
        with pytest.raises(ValueError, match="同月非试点"):
            replace(m, dates=APRIL + (extra,)).scope()


def test_month_subset(month):
    b, sha, _ = month
    with pytest.raises(ValueError, match="冻结范围"):
        replace(b, dates=(APRIL[0],)).open_inputs(sha)


def test_exact_slots_on_mixed_resume(instance):
    checks = {
        f"raw_stk_mins_{freq}m": ("contract", "keys") for freq in (1, 5, 15, 30, 60)
    }
    view = {
        d: {
            a: {"missing": ["keys"] if d == APRIL[0] else list(names)}
            for a, names in checks.items()
        }
        for d in APRIL
    }
    for a in checks:
        for d in APRIL[:2]:
            instance.report_runless_asset_event(
                events.AssetCheckEvaluation(
                    asset_key=dg.AssetKey(a),
                    partition=d,
                    check_name="contract",
                    passed=True,
                    blocking=True,
                )
            )
        # The second date still owns the slot after a later materialization.
        instance.report_runless_asset_event(
            dg.AssetMaterialization(asset_key=a, partition=APRIL[1])
        )
    delivery.mark_conflicts(instance, view, checks, group=lambda a: a)
    assert all(v["blocked"] == [[a, "contract"]] for a, v in view[APRIL[1]].items())
    assert all(
        "blocked" not in item
        for d, pair in view.items()
        for item in pair.values()
        if d != APRIL[1]
    )


def test_month_review(month, instance, monkeypatch):
    b, _, _ = month
    path = b.directory / "review.json"
    args = SimpleNamespace(
        environment_reviewed=path, stage="register", confirm="verified"
    )
    review = {
        "operation": "month",
        "storage": "storage",
        "dates": [DAY],
        "stage": "register",
        "confirmation": "verified",
        "conflicts": [],
        "reviewed_at": "2026-12-12",
        "windows": {"job": ["2026-12-11"]},
        "consumer_jobs": ["external"],
        "automatic_dates": [],
        "backfill_dates": [],
        "active_jobs": ["job"],
        "producers": {a: ["job"] for a in gold.CHECKS},
    }
    runs = []
    monkeypatch.setattr(instance, "get_runs", lambda filters: runs)
    for change in (
        {"automatic_dates": [DAY]},
        {"backfill_dates": [DAY]},
        {"active_jobs": ["calendar_only"]},
    ):
        work.checkpoint(path, dict(review, **change))
        with pytest.raises(ValueError):
            cli.review_scope(args, b, instance)
    work.checkpoint(path, review)
    run = SimpleNamespace(
        job_name="external",
        asset_selection=None,
        run_id="another",
        tags={"dagster/partition": "2026-12-11"},
    )
    runs.append(run)
    assert cli.review_scope(args, b, instance) == review
    run.tags["dagster/partition"] = DAY
    with pytest.raises(ValueError, match="排队"):
        cli.review_scope(args, b, instance)
    runs.clear()
    reports = []
    with pytest.raises(ValueError, match="计划外运行"), ExitStack() as stack:
        cli.review_scope(args, b, instance, stack, reports.append)
        runs.append(run)
    assert reports[-1]["unexpected"] == [["another", "external", DAY]]
    assert reports[-1]["end"] >= reports[-1]["start"]


def test_month_review_shanghai_start(month, instance):
    b, _, _ = month
    job = dg.define_asset_job("external_consumer").resolve(
        dg.Definitions(assets=[]).resolve_asset_graph()
    )
    run = instance.create_run_for_job(job, tags={"dagster/partition": DAY})
    # Use the SQL run store's actual UTC timestamp, independent of the CLI clock.
    (record,) = instance.get_run_records(filters=dg.RunsFilter(run_ids=[run.run_id]))
    created = record.create_timestamp

    def review(start):
        return cli.review_runs(b, instance, {job.name}, set(), since=start)

    before = created - timedelta(seconds=1)
    after = created + timedelta(seconds=1)
    expected = [[run.run_id, "external_consumer", DAY]]
    assert review(before.astimezone(timezone.utc)) == expected
    assert review(before.astimezone(events.SHANGHAI)) == expected
    assert review(after.astimezone(events.SHANGHAI)) == []


def test_one_equivalent_one_new(month, lab, instance):
    b, _, entry = month
    pilot.make_gold(lab, update=True)
    items = {DAY: entry}
    gold.prepare(lab.db, b, DAY, entry, {DAY}, pilot.noop)
    a = gold.BREADTH
    view = delivery.publication_view(instance, b, items)
    assert view[DAY][a]["blocked"]
    assert (
        delivery.publish(
            instance, b, items, work.digest(view), pilot.noop, lambda _: None
        )["pending"]
        == 1
    )
    assert (
        gold.pair(b, DAY, entry, published=False)[gold.DISTRIBUTION]["status"]
        == "validated"
    )
    r = gold.receipt(b, DAY, entry, a)
    # Real partitioned evidence for the old file, not a new receipt of this operation.
    mat = dg.AssetMaterialization(
        asset_key=a, partition=DAY, metadata={"file_sha256": r["sha256"]}
    )
    instance.report_runless_asset_event(mat)
    old = events.evidence(instance, [DAY], {a: ()})[a, DAY].materialization
    for name in gold.CHECKS[a]:
        instance.report_runless_asset_event(delivery._event(DAY, a, r, name, old))
    view = delivery.publication_view(instance, b, items)
    delivery.publish(instance, b, items, work.digest(view), pilot.noop, lambda _: None)
    result = pilot.register(instance, b, items)
    assert result[DAY][a]["current"] == old.storage_id
    assert all(len(v["check_ids"]) == 4 for v in result[DAY].values())
    assert pilot.register(instance, b, items) == result


def test_month_native_transfer(month, monkeypatch):
    b, _, entry = month
    ch = pilot.ch
    dates = APRIL
    items = dict.fromkeys(dates, entry)
    sent, reads = [], []
    runs = {}

    def submit(job, tags):
        d = tags["dagster/partition"]
        assert d not in runs
        sent.append((d, job))
        runs[d] = SimpleNamespace(
            run_id=d, tags=tags, status=dg.DagsterRunStatus.SUCCESS, is_finished=True
        )
        return d

    def query(filters, limit):
        return [r for r in runs.values() if r.tags == filters.tags]

    instance = SimpleNamespace(get_runs=query, get_run_by_id=runs.get)

    def preview(instance, b, subset, clients, asset):
        reads.append(list(subset))
        result = {}
        for day in subset:
            refresh = day == dates[0]
            done = day in runs
            result[day] = {
                "day": day,
                "asset": asset,
                "source": {"input": work.digest(entry)},
                "action": "verified" if done else "check" if refresh else "sync",
                "job": ch.REFRESH[asset] if refresh and not done else ch.JOBS[asset],
                "refresh_target": 15,
                "before": {"value": 1} if refresh or done else None,
                "proof": {"run": "original" if refresh else day, "id": 15}
                if done
                else None,
                "check_runs": [day] if done else [],
            }
        return result

    monkeypatch.setattr(ch, "preview", preview)

    def run():
        view = ch.month_view(instance, b, items, {}, ch.LOCAL)
        return ch.advance_month(
            instance,
            submit,
            b,
            items,
            {},
            ch.LOCAL,
            view,
            work.digest(view),
            pilot.noop,
            lambda _: None,
        )

    assert run()["rows"] == 18
    assert sent == [(dates[0], ch.REFRESH[ch.LOCAL])] + [
        (d, ch.JOBS[ch.LOCAL]) for d in dates[1:]
    ]
    assert run()["skipped"] == 18
    assert reads == [list(dates)] + [[d] for d in dates for _ in range(2)]


def test_bse_scope():
    # LLD 34.16, the second day has no 60-minute gap.
    m = pilot.minutes
    assert m.bse_supplement("2022-08-03", 1, [{}]) == ()
    for day, freq in (("2022-08-03", 1), ("2023-03-13", 5), ("2024-11-28", 60)):
        with pytest.raises(ValueError, match="补充名单"):
            m.bse_supplement(day, freq, [{"bse_missing": ["920680.BJ"]}])
    # LLD 34.53, the projected 256 additional codes have the same five gaps.
    assert m._BSE_MISSING["2024-11-28"] == (
        (1, 5, 15, 30, 60),
        "7bb1690d329fe1854a60c445e671a0787d3bab75ac1986061426c748e68c6f88",
    )


def test_bound_supplement(month, lab):
    m = pilot.minutes
    b, entry = pilot.minute_setup(month, lab)
    # First two standard codes from the 2022-03-15 preview. Synthetic date,
    # frequency and pointer exercise binding without accessing the real lake.
    unit = {
        "day": DAY,
        "freq": 60,
        "codes": ["920000.BJ", "920010.BJ"],
        "prior": {"input": "old", "digest": "original"},
    }
    assert m.bse_supplement(DAY, 60, [], unit) == ("920000.BJ", "920010.BJ")
    for wrong in (
        dict(unit, day="2022-03-15"),
        dict(unit, freq=1),
        dict(unit, codes=["000001.SZ"]),
        dict(unit, codes=["920000.BJ"] * 2),
    ):
        with pytest.raises(ValueError, match="补充名单"):
            m.bse_supplement(DAY, 60, [], wrong)
    args = (DAY, entry, 60, False, [], None)
    token = m.candidate_token(*args, monthly=True, supplement=unit)
    assert token != m.candidate_token(*args, monthly=True)
    with pytest.raises(ValueError, match="月批原生"):
        m.candidate_token(*args, monthly=True, supplement=unit, correct_open=True)
    day = m.MinuteDay(lab.db, b, DAY, entry)
    with pytest.raises(ValueError, match="原候选"):
        day.build(60, pilot.noop, supplement=unit)
    pointer = day.directory / "60" / "latest.json"
    work.checkpoint(pointer, unit["prior"])
    result = day.build(60, pilot.noop, supplement=unit)
    assert result["supplement"] == unit and result["input"] == token
    work.checkpoint(pointer, {"input": token, "digest": work.digest(result)})
    assert day.build(60, pilot.noop, supplement=unit)["skipped"]


def test_month_supplement(month, lab, instance, monkeypatch):
    m = pilot.minutes
    b, entry = pilot.minute_setup(month, lab)
    # Only the authorization is synthetic. Reuse the three-stock projection and
    # the 60m session from test_month_minute_release, with an extra old code.
    codes = ["000001.SZ"]
    monkeypatch.setitem(m._BSE_MISSING, DAY, ((60,), work.digest(codes)))
    identity = work.paths.silver_stock_identity_map_path(b.lake)
    aliases = """SELECT * FROM (VALUES
        ('000001.SZ','000011.SZ',DATE '2014-01-01',NULL::DATE),
        ('000002.SZ','000012.SZ',DATE '2014-01-01',NULL),
        ('000003.SZ','000003.SZ',DATE '2014-01-01',NULL)
        ) v(latest_ts_code,source_ts_code,valid_from,valid_to)"""
    pilot.write(lab.db, identity, aliases)
    clocks = ["09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00"]

    def session(code):
        return " UNION ALL ".join(pilot.raw_sql(60, code, t) for t in clocks)

    base = session("000003.SZ")
    pilot.write(lab.db, work.paths.raw_stk_mins_path(b.lake, 60, DAY), base)
    pilot.write(lab.db, work.paths.raw_stk_mins_path(b.lake, 1, DAY), pilot.raw_sql(1))
    pilot.write(
        lab.db,
        work.paths.silver_stk_mins_path(b.lake, 60, DAY),
        f"""SELECT ts_code,freq,DATE '{DAY}' trade_date,trade_time,open,high,
        low,close,vol::DOUBLE vol,amount,exchange FROM ({base})""",
    )
    p = b.staging / "extra.parquet"
    pilot.write(lab.db, p, session("000011.SZ") + " UNION ALL " + session("000012.SZ"))
    page = {
        "sources": ["000011.SZ", "000012.SZ"],
        "freq": 60,
        "path": str(p),
        "sha256": work.io._digest(p),
    }
    pages = [dict(page, bse_missing=codes)]
    for date, freq, group in (
        ("2023-03-13", 60, codes),
        (DAY, 1, codes),
        (DAY, 60, []),
        (DAY, 60, codes + ["000003.SZ"]),
        (DAY, 60, sorted(work.FROZEN)),
    ):
        with pytest.raises(ValueError, match="补充名单"):
            m.bse_supplement(date, freq, [{"bse_missing": group}])
    with pytest.raises(ValueError, match="月批原生"):
        m.candidate_token(DAY, entry, 60, True, pages, None, monthly=True)
    cache = m.MonthPages(b, {DAY: {"60": pages}}, [60])
    day = m.MinuteDay(lab.db, b, DAY, entry, cache=cache)
    with pytest.raises(ValueError, match="源页范围"):
        day.build(60, pilot.noop, pages=[page])
    result = day.build(60, pilot.noop, pages=pages)
    assert result["status"] == "candidate" and not result["pending"]
    assert result["added"] == {"000001.SZ": clocks, "000002.SZ": clocks}
    assert result["raw_added"] == {"000011.SZ": clocks, "000012.SZ": clocks}
    assert result["coverage"]["missing_count"] == 0
    assert day.build(60, pilot.noop, pages=pages)["skipped"]
    day._references()
    assert "000001.SZ" not in day.aliases
    work.checkpoint(
        day.directory / "60" / "latest.json",
        {"input": result["input"], "digest": work.digest(result)},
    )
    # A later alias expiry must not block this date, but another source code must.
    for parts in (
        pilot.release.cn_a_stock_mins_trade_days,
        pilot.release.cn_a_stock_mins_silver_trade_days,
    ):
        instance.add_dynamic_partitions(parts.name, [DAY])
    pilot.write(lab.db, identity, aliases.replace("NULL::DATE", "DATE '2025-04-08'"))
    op = pilot.release.Release(instance, b, {DAY: entry}, lab.db, pilot.noop)
    assert set(op.pairs[DAY]) == {"raw_stk_mins_60m", "silver_stk_mins_60m"}
    pilot.write(lab.db, identity, aliases.replace("000011.SZ", "000021.SZ"))
    with pytest.raises(ValueError, match="当日股票身份"):
        pilot.release.Release(instance, b, {DAY: entry}, lab.db, pilot.noop)


@pytest.mark.parametrize(
    "use_page,raw_only,prior",
    [
        (False, False, None),
        (True, False, None),
        (True, True, None),
        (True, False, "confirmed"),
        (True, False, "foreign"),
        (True, False, "gap"),
    ],
)
def test_month_minute_release(
    month, lab, instance, monkeypatch, use_page, raw_only, prior
):
    minutes, release = pilot.minutes, pilot.release
    b, entry = pilot.minute_setup(month, lab)
    # 60m endpoints from the production session contract, one BSE tail, not 264.
    clocks = ("09:30:00", "10:30:00", "11:30:00", "14:00:00", "15:00:00")

    def session(code):
        return " UNION ALL ".join(pilot.raw_sql(60, code, t) for t in clocks)

    rows = session("000001.SZ")
    added = session("000012.SZ") + " UNION ALL " + session("000003.SZ")
    raw = work.paths.raw_stk_mins_path(b.lake, 60, DAY)
    pilot.write(
        lab.db,
        raw,
        pilot.raw_sql(60, "000001.SZ")
        if prior == "gap"
        else rows
        if use_page
        else rows + " UNION ALL " + added,
    )
    pilot.write(lab.db, work.paths.raw_stk_mins_path(b.lake, 1, DAY), pilot.raw_sql(1))
    target = work.paths.silver_stk_mins_path(b.lake, 60, DAY)
    tail = pilot.raw_sql(60, "920006.BJ", "15:30:00").replace("SZSE", "BSE")
    previous = (
        rows
        + " UNION ALL "
        + (added.replace("000012.SZ", "000002.SZ") if raw_only else tail)
    )
    pilot.write(
        lab.db,
        target,
        f"""SELECT ts_code,freq,DATE '{DAY}' trade_date,trade_time,
        open,high,low,close,vol::DOUBLE vol,amount,exchange FROM ({previous})""",
    )
    silver_before = work.io._identity(target)
    before = work.io._identity(raw)
    if prior:
        # Native Prod writer hashes the sorted request list, independently of the repaired rows.
        from hashlib import md5

        code = b"000008.SZ" if prior == "foreign" else b"000001.SZ"
        comparison = {
            "file_version": before,
            "inputs": {
                "本次股票分钟线取数名单": md5(code, usedforsecurity=False).hexdigest()
            },
        }
        instance.report_runless_asset_event(
            dg.AssetMaterialization(
                asset_key="raw_stk_mins_60m",
                partition=DAY,
                metadata={"audit_file_version": before, "audit_comparison": comparison},
            )
        )
    pages = []
    if use_page:
        p = b.staging / "cached.parquet"
        pilot.write(lab.db, p, added)
        pages = [
            {
                "sources": ["000012.SZ", "000003.SZ"],
                "freq": 60,
                "path": str(p),
                "sha256": work.io._digest(p),
            }
        ]
    cache = minutes.MonthPages(b, {DAY: {"60": pages}}, [60])
    day = minutes.MinuteDay(lab.db, b, DAY, entry, cache=cache)
    r = day.build(60, pilot.noop, pages=pages)
    if raw_only:
        assert (
            not r["rows"] and set(r["candidates"]) == {"raw"} and not r["excluded_keys"]
        )
    else:
        assert r["rows"] == 10 and r["coverage"]["actual_count"] == 15
        assert r["excluded_keys"] == {"920006.BJ": ["15:30:00"]}
    assert ("raw" in r["candidates"]) == use_page
    work.checkpoint(
        day.directory / "60" / "latest.json",
        {"input": r["input"], "digest": work.digest(r)},
    )
    for parts in (
        release.cn_a_stock_mins_trade_days,
        release.cn_a_stock_mins_silver_trade_days,
    ):
        instance.add_dynamic_partitions(parts.name, [DAY])

    def load():
        return release.Release(instance, b, {DAY: entry}, lab.db, pilot.noop)

    op = load()
    view = op.publication()
    assert len(view[DAY]) == 1 + use_page - raw_only
    if not raw_only:
        assert view[DAY]["silver_stk_mins_60m"]["excluded"] == 1
    assert (
        cli._summary(b, {DAY: entry})["days"][DAY]["minutes_60"]["verified_added"] == 0
    )
    op.publish(view, lambda _: None)
    op = load()
    op.register(work.digest(op.inspect()[0]), lambda _: None)
    assert op.publication() == {}
    assert release.summary(day.directory / "60" / r["input"], r) == "verified"
    assert bool(before != work.io._identity(raw)) == use_page
    summary = cli._summary(b, {DAY: entry})
    if use_page:
        expected = {"confirmed": "complete", "gap": "gap"}.get(prior, "pending")
        assert summary["days"][DAY]["minutes_60"]["coverage"]["raw"] == expected
    if raw_only:
        assert work.io._identity(target) == silver_before
        assert summary["counts"]["silver_stk_mins_60m"] == {"input_evidence_pending": 1}
        return
    assert summary["days"][DAY]["minutes_60"]["verified_added"] == 10
    assert summary["days"][DAY]["minutes_60"]["verified_excluded"] == 1
    mat = op.inspect()[1]["silver_stk_mins_60m", DAY].materialization
    inputs = events.metadata(mat.asset_materialization)["audit_input_versions"]
    assert inputs["raw_stk_mins_60m"] == release.version_string(work.io._identity(raw))
    assert inputs["silver_stock_daily"] == release.version_string(entry["version"])
    assert "raw_stk_mins_1m" in inputs
    assert day.build(60, pilot.noop, pages=pages)["skipped"]
    if use_page:
        _assert_summary_binding(instance, inputs, expected)


def _assert_summary_binding(instance, inputs, expected):
    from orchestrator.defs.daily_data_audit import summary as audit

    raw, silver = "raw_stk_mins_60m", "silver_stk_mins_60m"
    active = {
        events.ASSET: events.CHECKS,
        raw: pilot.release.NAMES["raw"],
        silver: pilot.release.NAMES["silver"],
    }
    bundles = {k: b for (k, _), b in events.evidence(instance, [DAY], active).items()}
    now = events.datetime.now(events.SHANGHAI)
    d = events.date.fromisoformat(DAY)
    rows = {}
    for key, names in active.items():
        target = events.AuditTarget(
            events.get_lake_asset_catalog_entry(key), DAY, d, True, names, False, "日更"
        )
        rows[key] = audit._row(target, d, now, bundles[key], rows, None, False)
    daily = audit.materialization_fields(bundles[events.ASSET])
    assert rows[events.ASSET]["version"]["target_version"] == daily["file_sha256"]
    assert rows[raw]["version"]["target_version"] == inputs[raw]
    assert rows[raw]["completeness"]["status"] == expected
    # Only the unchanged 1m row is substituted. The 60m and daily evidence comes from actual events.
    rows["raw_stk_mins_1m"] = {
        "scope": {"asset_key": "raw_stk_mins_1m"},
        "completeness": {"status": "complete"},
        "version": {"target_version": inputs["raw_stk_mins_1m"]},
    }

    def refresh():
        audit._stock_minute_silver(
            rows[silver], bundles[silver], bundles, rows, (raw, "raw_stk_mins_1m")
        )
        return rows[silver]["completeness"]["status"]

    assert refresh() == ("complete" if expected == "complete" else "pending")
    if expected == "complete":
        rows[raw]["version"]["target_version"] = "changed"
        assert refresh() == "pending"


def test_month_page_is_read_once(month, lab, monkeypatch):
    minutes = pilot.minutes
    b = replace(month[0], dates=APRIL[:2], plan_dates=APRIL[:2])
    p = b.staging / "multi.parquet"
    pilot.write(
        lab.db,
        p,
        " UNION ALL ".join(pilot.raw_sql(60).replace(DAY, d) for d in APRIL[:3]),
    )
    page = {
        "path": str(p),
        "sha256": work.io._digest(p),
        "freq": 60,
        "source": "000012.SZ",
    }
    manifest = {day: {"60": [page]} for day in b.dates}
    cache = minutes.MonthPages(b, manifest, [60])
    with pytest.raises(ValueError, match="超出"):
        minutes.MonthPages(
            replace(b, dates=APRIL[:1], plan_dates=APRIL[:1]), manifest, [60]
        )

    def interrupt():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        cache.select(lab.db, page, b.dates[0], {}, interrupt)
    assert not list((b.directory / "pages").glob("*/slices.json"))
    path = cache.select(lab.db, page, b.dates[0], {}, pilot.noop)
    monkeypatch.setattr(minutes, "_read", lambda *_: pytest.fail("重复解码源页"))
    other = minutes.MonthPages(b, manifest, [60]).select(
        lab.db, page, b.dates[1], {}, pilot.noop
    )
    assert path != other
    assert lab.db.execute(
        "SELECT trade_time::DATE::VARCHAR FROM read_parquet(?)", [str(other)]
    ).fetchall() == [(APRIL[1],)]


def test_month_page_separate_starts(month, lab, monkeypatch):
    # The real monthly plan and input.json layout from Batch.prepare. Only the
    # file identity is consumed here, never the contents of the daily input.
    minutes = pilot.minutes
    b, sha, entry = month
    frozen = work.read_json(b.directory / "plans" / f"{sha}.json")
    days = {}
    for day in APRIL[:3]:
        daily = work.paths.silver_stock_daily_path(b.lake, day)
        daily.parent.mkdir(parents=True, exist_ok=True)
        daily.write_bytes(day.encode())
        days[day] = dict(entry, version=work.io._identity(daily))
        work.checkpoint(b.directory / day / "input.json", {"days": {day: days[day]}})
    frozen["days"] = days
    token = work.digest(frozen)
    work.checkpoint(b.directory / "plans" / f"{token}.json", frozen)
    page_path = b.staging / "shared.parquet"
    pilot.write(
        lab.db,
        page_path,
        " UNION ALL ".join(pilot.raw_sql(60).replace(DAY, d) for d in APRIL[:4]),
    )
    page = {
        "path": str(page_path),
        "sha256": work.io._digest(page_path),
        "freq": 60,
        "source": "000012.SZ",
    }
    later = dict(page, path=str(b.staging / "later.parquet"))
    manifest = {d: {"60": [page]} for d in APRIL[:2]}
    manifest[APRIL[2]] = {"60": [later]}

    def start(day):
        selected, items = replace(b, dates=(day,)).open_inputs(token)
        cache = minutes.MonthPages(selected, manifest, [60])
        assert set(cache.units) == {(day, 60)}
        view = cli._files(selected, items, "minutes", (60,), False)
        view["source_pages"] = manifest
        preview = cli._candidate_preview(selected, view, items)
        assert list(preview["preview"]["days"]) == [day]
        return cache

    first = start(APRIL[0])
    assert not (b.directory / "pages").exists()
    part = first.select(lab.db, page, APRIL[0], {}, pilot.noop)
    assert sorted(p.stem for p in part.parent.glob("*.parquet")) == list(APRIL[:2])
    assert not (b.directory / APRIL[1] / "minutes").exists()
    second = start(APRIL[1])
    with monkeypatch.context() as patch:
        patch.setattr(minutes, "_read", lambda *_: pytest.fail("重复解码源页"))
        patch.setattr(work.io, "_digest", lambda *_: pytest.fail("重复核验源页摘要"))
        other = second.select(lab.db, page, APRIL[1], {}, pilot.noop)
    assert lab.db.execute(
        "SELECT trade_time::DATE::VARCHAR FROM read_parquet(?)", [str(other)]
    ).fetchall() == [(APRIL[1],)]
    for day in (APRIL[3], "2025-05-06"):
        with pytest.raises(ValueError, match="超出"):
            minutes.MonthPages(second.batch, {day: {"60": [page]}}, [60])
    with pytest.raises(ValueError, match="超出"):
        minutes.MonthPages(second.batch, manifest, [1])
    other.write_bytes(b"damaged slice")
    with pytest.raises(ValueError, match="版本已变化"):
        second.select(lab.db, page, APRIL[1], {}, pilot.noop)
    page_path.write_bytes(b"changed page")
    with pytest.raises(ValueError, match="源页摘要不符"):
        second.select(lab.db, page, APRIL[1], {}, pilot.noop)


sample = turnover_lab.sample


def test_turnover_month_mixed(sample, lab, instance):
    t = turnover_lab.pilot
    day = turnover_lab.DAY
    batch = replace(sample.batch, monthly=True)
    entry = dict(sample.entry, impact={"codes": ["000001.SZ"]})
    # Only 60m had business changes. Other four already have verified publications.
    pilot.write(
        lab.db,
        sample.target,
        f"""SELECT * REPLACE (IF(freq=60,1,security_count)::INTEGER AS security_count,
            TIMESTAMP '2020-01-01' AS built_at) FROM ({sample.query})""",
    )
    old = t._rows(
        lab.db, turnover_lab.read_parquet(sample.target, hive_partitioning=False)
    )
    for f, n in [(1, 241), (5, 49), (15, 17), (30, 9), (60, 5)]:
        base = batch.directory / day / "minutes" / str(f)
        raw = base / "seed"
        path = work.paths.silver_stk_mins_path(batch.lake, f, day)
        version = work.io._identity(path)
        r = {
            "day": day,
            "freq": f,
            "pending": 0,
            "status": "covered",
            "candidates": {},
            "versions": {str(path): version},
            "unchanged_counts": [n * 2, 2],
            "rows": 0,
        }
        if f == 60:
            r.update(candidates={"silver": "used"}, rows=1, status="candidate")
            file = raw / "silver" / "file.json"
            state = work.read_json(file)
            state["result"]["input"] = work.digest(r)
            work.checkpoint(file, state)
            ev = raw / "silver" / "events.json"
            work.checkpoint(ev, dict(work.read_json(ev), receipt=work.digest(state)))
        else:
            a = f"silver_stk_mins_{f}m"
            # assets/stk_mins.py binds both Raw paths and daily in audit_input_versions.
            raw_path = work.paths.raw_stk_mins_path(batch.lake, f, day)
            pilot.write(lab.db, raw_path, pilot.raw_sql(f).replace(DAY, day))
            inputs = {
                "silver_stock_daily": pilot.release.version_string(entry["version"])
            }
            for raw_f in {1, f}:
                source = work.paths.raw_stk_mins_path(batch.lake, raw_f, day)
                inputs[f"raw_stk_mins_{raw_f}m"] = pilot.release.version_string(
                    work.io._identity(source)
                )
            instance.report_runless_asset_event(
                dg.AssetMaterialization(
                    asset_key=a,
                    partition=day,
                    metadata={
                        "audit_file_version": version,
                        "audit_input_versions": inputs,
                    },
                )
            )
            mat = events.evidence(instance, [day], {a: ()})[a, day].materialization
            for name in pilot.minutes.SILVER_STK_MINS_CHECK_NAMES:
                instance.report_runless_asset_event(
                    events.AssetCheckEvaluation(
                        asset_key=dg.AssetKey(a),
                        partition=day,
                        check_name=name,
                        passed=True,
                        blocking=True,
                        target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                            storage_id=mat.storage_id,
                            run_id=mat.run_id,
                            timestamp=mat.timestamp,
                        ),
                    )
                )
        work.checkpoint(raw / "result.json", r)
        work.checkpoint(
            base / "latest.json", {"input": "seed", "digest": work.digest(r)}
        )
    assert t.month_impact(batch, day, entry)[0] == "rebuild"
    assert t.month_impact(batch, "2024-11-28", entry)[0] == "minutes_pending"
    assert t.month_impact(batch, "2020-04-30", entry)[0] == "historical_exception"
    sample.start = lambda: t.Pilot(
        instance, batch, {day: entry}, lab.db, pilot.noop, lambda _: None
    )
    # A changed Raw input invalidates an old Silver binding even if its checks passed.
    raw_path = work.paths.raw_stk_mins_path(batch.lake, 1, day)
    with pytest.MonkeyPatch.context() as mp:
        real = work.io._identity
        mp.setattr(
            work.io,
            "_identity",
            lambda p: [1, 2, 3, 4, 5] if p == raw_path else real(p),
        )
        assert sample.start().excluded == {day: "minute_evidence_pending"}
    for stage in t.STAGES[:3]:
        turnover_lab.stage(sample, stage)
    result = work.read_json(sample.folder / "file.json")["result"]
    assert result["changed"] == [60]
    assert (
        lab.db.execute(
            "SELECT count(*) FROM read_parquet(?) WHERE built_at=TIMESTAMP '2020-01-01'",
            [str(sample.target)],
        ).fetchone()[0]
        == 4
    )
    partial = turnover_lab.Store(old[:-1])
    blocked = turnover_lab.stage(sample, "prod-turnover", partial)
    assert blocked["pending"] == 1 and not partial.transport.executemany_calls
    empty = turnover_lab.Store([])
    assert turnover_lab.stage(sample, "prod-turnover", empty)["pending"] == 1
    assert not empty.transport.executemany_calls
    resource = turnover_lab.Store(old)
    assert turnover_lab.stage(sample, "prod-turnover", resource)["rows"] == 5
    assert turnover_lab.stage(sample, "prod-turnover", resource)["total"] == 0
    assert len(resource.transport.executemany_calls) == 1


def test_turnover_selection(month):
    batch, _, entry = month
    for f in (1, 5, 15, 30, 60):
        base = batch.directory / DAY / "minutes" / str(f)
        path = str(work.paths.silver_stk_mins_path(batch.lake, f, DAY))
        r = {
            "day": DAY,
            "freq": f,
            "status": "covered",
            "pending": 0,
            "candidates": {},
            "versions": {path: []},
            "rows": 0,
            "unchanged_counts": [1, 1],
            "excluded_post_close": 10,
        }
        work.checkpoint(base / "unit" / "result.json", r)
        work.checkpoint(
            base / "latest.json", {"input": "unit", "digest": work.digest(r)}
        )
    assert turnover_lab.pilot.month_impact(batch, DAY, entry)[0] == "unaffected"
    bse = dict(entry, impact={"codes": ["920680.BJ"]})
    assert turnover_lab.pilot.month_impact(batch, DAY, bse)[0] == "rebuild"


@pytest.mark.parametrize(
    "day",
    [
        "2021-11-15",
        "2021-11-16",
        "2023-04-12",
        "2023-05-11",
        "2023-07-11",
        "2024-11-28",
        "2025-12-11",
    ],
)
def test_turnover_requires_five_verified_silver_releases(month, day):
    batch, _, entry = month
    entry = dict(entry, impact={"codes": ["920680.BJ"]})
    receipts = {}
    impact = turnover_lab.pilot.month_impact
    for freq in (1, 5, 15, 30, 60):
        assert impact(batch, day, entry, receipts)[0] == "minutes_pending"
        row = {
            "day": day,
            "freq": freq,
            "status": "candidate",
            "pending": 0,
            "candidates": {"silver": "candidate.parquet"},
            "rows": 1,
        }
        receipts[freq] = (row, {"silver": "verified"})
    assert impact(batch, day, entry, receipts)[0] == "rebuild"
    assert impact(batch, "2015-07-08", entry, receipts)[0] == "historical_exception"
    receipts[1][1]["silver"] = "pending"
    assert impact(batch, day, entry, receipts)[0] == "minutes_pending"
    receipts[1][1]["silver"] = "verified"
    path = str(work.paths.silver_stk_mins_path(batch.lake, 1, day))
    receipts[1][0].update(
        status="covered",
        rows=0,
        candidates={},
        versions={path: [1, 2, 3, 4, 5]},
        unchanged_counts=[241, 1],
    )
    assert impact(batch, day, entry, receipts)[0] == "minutes_pending"


def test_moneyflow_classification(month, lab, instance, monkeypatch):
    from orchestrator.defs.run_contracts.moneyflow_daily import daily_schema

    flow = cli.flow
    b, _, entry = month
    pilot.make_gold(lab)
    gold.prepare(lab.db, b, DAY, entry, {DAY}, pilot.noop)
    instance.add_dynamic_partitions(flow.CONTRACT.partition_set, [DAY])
    # Historical materializations use file_sha256 and may predate audit_coverage.
    fields = []
    for c in daily_schema("moneyflow_dc"):
        value = {"ts_code": "code", "trade_date": "'20250407'"}.get(c.name, "NULL")
        fields.append(f"{value}::{c.type} AS {c.name}")
    path = work.paths.raw_moneyflow_path(b.lake, "moneyflow_dc", DAY)
    pilot.write(
        lab.db,
        path,
        "SELECT "
        + ",".join(fields)
        + " FROM (VALUES ('000001.SZ'),('000002.SZ'),('839680.BJ')) t(code)",
    )
    instance.report_runless_asset_event(
        dg.AssetMaterialization(
            asset_key=flow.RAW,
            partition=DAY,
            metadata={"file_sha256": work.io._digest(path)},
        )
    )
    mat = events.evidence(instance, [DAY], {flow.RAW: ()})[
        flow.RAW, DAY
    ].materialization
    instance.report_runless_asset_event(
        events.AssetCheckEvaluation(
            asset_key=dg.AssetKey(flow.RAW),
            partition=DAY,
            check_name=flow.CONTRACT.raw_check,
            passed=True,
            blocking=True,
            target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
                storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
            ),
        )
    )
    view = flow.preview(instance, b, {DAY: entry})
    assert view[DAY]["layers"][flow.RAW]["status"] == "compare"
    assert view[DAY]["check_only"][0]["asset_selection"] == []
    assert view[DAY]["check_only"][0]["asset_check_keys"] == [
        [flow.RAW, flow.CONTRACT.raw_check]
    ]
    assert view[DAY]["layers"][flow.SILVER]["status"] == "file_missing"
    assert not flow.receipt(b, DAY).exists()

    def run():
        return flow.execute(
            lab.db, b, view, work.digest(view), pilot.noop, lambda _: None
        )

    assert run()["pending"] == 1
    check = work.read_json(flow.receipt(b, DAY))["result"]
    assert check[flow.RAW] == "source_gap"
    assert check["difference"] == {
        "expected": 3,
        "actual": 3,
        "missing": ["000003.SZ"],
        "extra": ["839680.BJ"],
    }
    monkeypatch.setattr(flow, "_compare", lambda *_: pytest.fail("重复核对"))
    monkeypatch.setattr(work.io, "_digest", lambda *_: pytest.fail("重复核验历史文件"))
    assert run()["skipped"] == 1
    summary = cli._summary(b, {DAY: entry})
    assert summary["counts"][flow.RAW] == {"source_gap": 1}
    assert summary["counts"][flow.SILVER] == {"file_missing": 1}
    assert summary["days"][DAY][cli.turnover.ASSET] == "minutes_pending"


def test_coverage_versions_and_zero_volume(lab, tmp_path):
    f = cli.flow
    raw = tmp_path / "raw.parquet"
    projection = tmp_path / "codes.parquet"
    pilot.write(lab.db, raw, "SELECT '000001.SZ' ts_code,'20250407' trade_date")
    pilot.write(
        lab.db,
        projection,
        "SELECT * FROM (VALUES ('000001.SZ',true),('000002.SZ',false)) v(ts_code,has_volume)",
    )
    assert f._compare(lab.db, DAY, str(raw), str(projection))["missing"] == []
    coverage = {
        "file_version": [8],
        "inputs": {"silver_stock_daily": "[7]"},
        "rule_version": "moneyflow_expected_codes_v1",
        "status": "complete",
        "missing_count": 0,
    }
    target = {"version": [8], "coverage": coverage}
    assert f._coverage_action(target, [7]) == "verified"
    assert f._coverage_action(target, [6]) == "compare"
    coverage["status"] = "gap"
    assert f._coverage_action(target, [7]) == "known_gap"
    assert f._coverage_action(dict(target, version=[9]), [7]) == "compare"


@pytest.mark.parametrize("asset, count", [(cli.ch.LOCAL, 2), (cli.ch.PROD, 4)])
def test_native_month_jobs(asset, count, monkeypatch, instance):
    # Actual job selections from jobs/*market_breadth*. Only replace the external execution.
    ch = cli.ch
    calls = []

    def execute(job, **kwargs):
        calls.append((job, kwargs))
        return SimpleNamespace(run_id=str(len(calls)))

    monkeypatch.setattr(dg.JobDefinition, "execute_in_process", execute)
    submit = ch.partition_submitter(instance, asset)
    for i, name in enumerate((ch.JOBS[asset], ch.JOBS[asset], ch.REFRESH[asset])):
        day = APRIL[i]
        tags = {"dagster/partition": day, "repair/operation": "test"}
        assert submit(name, tags) == str(i + 1)
        job, kwargs = calls[-1]
        assert job.name == name
        assert kwargs == {
            "instance": instance,
            "partition_key": day,
            "tags": tags,
            "raise_on_error": False,
        }
        assert job.asset_layer.executable_asset_keys == (
            {dg.AssetKey(asset)} if i < 2 else set()
        )
        assert len(job.nodes) == count + int(i < 2)
        assert all(
            asset + "_" + check in {node.name for node in job.nodes}
            for check in ch.CHECKS[asset]
        )
    assert calls[0][0] is calls[1][0]


def test_native_month_instance_identity(tmp_path, monkeypatch):
    s = cli.storage
    monkeypatch.setattr(s, "_INSTANCE_HOME", tmp_path)
    monkeypatch.delenv("DAGSTER_HOME", raising=False)
    with ExitStack() as stack:
        with pytest.raises(ValueError, match="目录"):
            cli._job_instance(stack, "storage")
        monkeypatch.setenv("DAGSTER_HOME", str(tmp_path))
        monkeypatch.setattr(s, "_instance_configuration", lambda _: ("", tmp_path, 1))
        seen = []
        monkeypatch.setattr(s.publication, "_verify_evidence", seen.append)
        monkeypatch.setattr(s, "_storage_identity", lambda url: url)
        ins = SimpleNamespace(
            is_persistent=True,
            root_directory=str(tmp_path),
            event_log_storage=SimpleNamespace(postgres_url="storage"),
            run_storage=SimpleNamespace(postgres_url="wrong"),
            schedule_storage=SimpleNamespace(postgres_url="storage"),
        )
        monkeypatch.setattr(dg.DagsterInstance, "get", lambda: nullcontext(ins))
        with pytest.raises(ValueError, match="存储"):
            cli._job_instance(stack, "storage")
        ins.run_storage.postgres_url = "storage"
        assert cli._job_instance(stack, "storage") is ins
        assert seen == [1]


def test_monthly_offline_cli(month, lab, instance, monkeypatch):
    b, token, _ = month
    pilot.make_gold(lab)
    monkeypatch.setattr(cli.storage, "_storage_identity", lambda _: "storage")
    monkeypatch.setattr(
        cli.storage, "existing_event_instance", lambda **_: nullcontext(instance)
    )
    monkeypatch.setattr(
        cli, "connect_configured_duckdb", lambda **_: nullcontext(lab.db)
    )
    instance.add_dynamic_partitions(cli.cn_a_stock_trade_days.name, [DAY])
    args = SimpleNamespace(
        operation=b.operation,
        dates=[DAY],
        plan=token,
        storage="",
        freq=[1],
        aggregate=False,
        environment_reviewed=lab.staging / "review.json",
    )

    def run():
        return cli.execute(args, pilot.noop, lambda _: None)

    args.stage, args.apply, args.in_process = "gold", False, True
    with pytest.raises(ValueError, match="市场宽度"):
        run()
    args.in_process = False
    for stage in ("gold", "publish", "register"):
        args.stage = stage
        args.apply = False
        view = run()
        if stage == "gold":
            assert view["files"]["distinct"] == 3
            assert not (b.directory / "timings").exists()
        args.confirm = view["confirmation"]
        work.checkpoint(
            args.environment_reviewed,
            {
                "operation": b.operation,
                "dates": [DAY],
                "storage": "storage",
                "stage": stage,
                "confirmation": args.confirm,
                "conflicts": [],
                "active_jobs": ["active"],
                "producers": {a: ["active"] for a in gold.CHECKS},
                "consumer_jobs": [],
                "automatic_dates": [],
                "backfill_dates": [],
                "reviewed_at": "2026-12-12",
                "windows": {"active": ["2026-12-11"]},
            },
        )
        args.apply = True
        run()
    args.stage = "summary"
    args.apply = False
    result = run()
    assert all(result["counts"][a] == {"verified": 1} for a in gold.CHECKS)
    assert [t["stage"] for t in result["timings"]] == ["gold", "publish", "register"]
    assert all(t["process_peak_bytes"] > 0 for t in result["timings"])


def test_monthly_sparse_evidence(instance):
    assets = ("raw_stk_mins_1m", "silver_stk_mins_60m")
    rows = delivery.scoped_evidence(
        instance,
        {day: {asset: ()} for day, asset in zip(APRIL[:2], assets, strict=True)},
    )
    assert set(rows) == {(assets[0], APRIL[0]), (assets[1], APRIL[1])}


@pytest.fixture
def serving_month(month, lab, instance):
    # Real Gold writer + local_temp event store. Only ClickHouse transport is replaced.
    b, _, entry = month
    pilot.make_gold(lab)
    items = {DAY: entry}
    gold.prepare(lab.db, b, DAY, entry, {DAY}, pilot.noop)
    view = delivery.publication_view(instance, b, items)
    delivery.publish(instance, b, items, work.digest(view), pilot.noop, lambda _: None)
    pilot.register(instance, b, items)
    return b, items, {a: pilot._FakeClickHouseClient([]) for a in pilot.ch.CHECKS}


def _batch(instance, b, clients, asset, v):
    return serving.advance(
        instance, b, clients, asset, v, work.digest(v), pilot.noop, lambda _: None
    )


def test_serving_batch_readback(serving_month, instance, monkeypatch):
    b, items, clients = serving_month
    ch = pilot.ch

    def preview(a):
        return serving.preview(instance, b, items, clients, a)

    with pytest.raises(ValueError, match="本机"):
        _batch(instance, b, clients, ch.PROD, preview(ch.PROD))
    assert not clients[ch.PROD].insert_batches
    view = preview(ch.LOCAL)
    assert not (b.directory / DAY / ch.LOCAL).exists()
    with pytest.raises(ValueError, match="预览"):
        serving.advance(
            instance, b, clients, ch.LOCAL, view, "bad", pilot.noop, lambda _: None
        )
    assert not clients[ch.LOCAL].insert_batches

    # A crash just after the instance recorded the first materialization.
    original = instance.report_runless_asset_event

    def crash(event):
        original(event)
        raise InterruptedError()

    monkeypatch.setattr(instance, "report_runless_asset_event", crash)
    with pytest.raises(InterruptedError):
        _batch(instance, b, clients, ch.LOCAL, view)
    monkeypatch.setattr(instance, "report_runless_asset_event", original)
    assert preview(ch.LOCAL)[DAY]["action"] == "register"
    for a, n in [(ch.LOCAL, 2), (ch.PROD, 4)]:
        assert _batch(instance, b, clients, a, preview(a))["rows"] == 1
        assert _batch(instance, b, clients, a, preview(a))["skipped"] == 1
        assert len(clients[a].insert_batches) == 1
        # Three negative daily returns in the independent test_stock_daily_history fixture.
        row = clients[a].rows[0]
        assert (
            row[0].isoformat() == DAY and row[1:6] == (0, 3, 0, 3, 0.0) and row[7] == 3
        )
        result = work.read_json(b.directory / DAY / a / "sync.json")
        live = ch.serving_evidence(instance, {DAY: {a: ch.CHECKS[a]}})[a, DAY]
        assert result["status"] == "verified" and len(result["proof"]["check_ids"]) == n
        assert ch._proof(a, DAY, live)["id"] == result["proof"]["id"]
    assert clients[ch.PROD].rows == clients[ch.LOCAL].rows
    assert ch.preview(instance, b, items, clients, ch.PROD)[DAY]["action"] == "verified"


@pytest.mark.parametrize("wrong", ["time", "field"])
def test_serving_batch_wrong_readback(serving_month, instance, monkeypatch, wrong):
    b, items, clients = serving_month
    ch = pilot.ch
    for a in [ch.LOCAL, ch.PROD]:
        v = serving.preview(instance, b, items, clients, a)
        if a == ch.LOCAL:
            _batch(instance, b, clients, a, v)
            continue
        apply = ch.serving._replace_clickhouse_partitions

        def changed(client, *args, apply=apply):
            apply(client, *args)
            row = list(client.rows[0])
            if wrong == "time":
                row[-1] -= timedelta(seconds=1)
            else:
                row[1] += 1
            client.rows[0] = tuple(row)

        monkeypatch.setattr(ch.serving, "_replace_clickhouse_partitions", changed)
        with pytest.raises(ValueError, match="实表"):
            _batch(instance, b, clients, a, v)
        with pytest.raises(ValueError, match="冲突"):
            serving.preview(instance, b, items, clients, a)
        assert not (b.directory / DAY / a / "events.json").exists()


def test_serving_batch_recover_subset(serving_month, instance):
    b, items, clients = serving_month
    a = pilot.ch.LOCAL
    view = serving.preview(instance, b, items, clients, a)

    # Transport-only exercise of a sparse group, independent of real Gold evidence above.
    def row(d):
        item = view[DAY]
        source = item["source"]
        return dict(
            item,
            day=d,
            source=dict(source, expected=dict(source["expected"], trade_date=d)),
        )

    d1, d2 = APRIL[0], APRIL[-1]
    targets = {d: row(d) for d in (d1, d2)}
    other = serving._values(serving._intent(row(APRIL[1]))["row"])
    c = clients[a]
    c.rows = [other]
    c.skip_insert_dates = {d2}
    with pytest.raises(RuntimeError, match="exactly one"):
        _batch(instance, b, clients, a, targets)
    assert len(c.insert_batches) == 1 and len(c.insert_batches[0]) == 2
    assert other in c.rows
    assert not (b.directory / d1 / a / "events.json").exists()
    c.skip_insert_dates.clear()
    for d, v in targets.items():
        stored = work.read_json(b.directory / d / a / "prior.json")
        v["intent"] = work.digest(stored)
        if d == d1:
            v.update(action="register", before=stored["row"])
    assert _batch(instance, b, clients, a, targets)["rows"] == 2
    assert c.insert_batches[1] == [c.insert_batches[0][1]]
    assert other in c.rows


def test_serving_batch_blocked(serving_month, instance):
    b, items, clients = serving_month
    a = pilot.ch.LOCAL
    instance.report_runless_asset_event(
        events.AssetCheckEvaluation(
            asset_key=dg.AssetKey(a),
            partition=DAY,
            check_name=pilot.ch.CHECKS[a][0],
            passed=True,
            blocking=True,
        )
    )
    view = serving.preview(instance, b, items, clients, a)
    with pytest.raises(ValueError, match="冲突"):
        _batch(instance, b, clients, a, view)
    assert "delete" not in clients[a].operations
    for stage, job in [("gold", False), ("local", True)]:
        with pytest.raises(ValueError, match="批量同步"):
            cli.execute(
                SimpleNamespace(stage=stage, batch_serving=True, in_process=job),
                pilot.noop,
            )


def _opening_lab(month, lab, count=241, wrong=""):
    # Monthly fixture uses the native Raw stock-minute columns and historical alias.
    b, entry = pilot.minute_setup(month, lab)
    clocks = sorted(pilot.minutes.source.expected_clocks(1))[:count]
    data = ",".join(f"'{v}'" for v in clocks)
    one = pilot.raw_sql(1)
    if wrong == "vol":
        one = one.replace("100::BIGINT", "99::BIGINT")
    if wrong == "amount":
        one = one.replace("1050::DOUBLE", "1049::DOUBLE")
    pilot.minute_files(
        lab,
        1,
        f"SELECT r.* REPLACE(DATE '{DAY}'+t::TIME AS trade_time) FROM ({one}) r,unnest([{data}]) u(t)",
    )
    for f in (5, 15):
        # Like 2017-01-03, opening price outside the range. A later valid bar differs from 1m.
        bad = pilot.raw_sql(f).replace("10::DOUBLE low", "11::DOUBLE low")
        normal = pilot.raw_sql(f, clock=f"09:{30 + f}:00").replace(
            "11::DOUBLE high", "12::DOUBLE high"
        )
        pilot.minute_files(lab, f, bad + " UNION ALL " + normal)
    return pilot.minutes.MinuteDay(lab.db, b, DAY, entry)


def test_correct_open(month, lab, monkeypatch):
    day = _opening_lab(month, lab)
    with pytest.raises(RuntimeError, match="could not be recomputed"):
        day.build(5, pilot.noop)
    loads = []
    original = day._load_raw

    def load(freq, path):
        loads.append(freq)
        return original(freq, path)

    monkeypatch.setattr(day, "_load_raw", load)
    for f in (5, 15):
        result = day.build(f, pilot.noop, correct_open=True)
        assert result["corrected_open"] == {"000002.SZ": ["09:30:00"]}
        assert result["normalization"]["recomputed_row_count"] == 1
        assert result["normalization"]["missing_source_fallback_row_count"] == 0
        assert result["pending"] and result["rows"] == 2 and not result.get("derived")
        assert "raw" not in result["candidates"]
        assert lab.db.execute(
            """SELECT open,high,low,close,vol,amount FROM read_parquet(?)
            WHERE ts_code='000002.SZ' ORDER BY trade_time""",
            [result["candidates"]["silver"]],
        ).fetchall() == [(10, 11, 10, 11, 100, 1050), (10, 12, 10, 11, 100, 1050)]
        assert lab.db.execute(
            """SELECT open,high,low FROM read_parquet(?)
            WHERE trade_time::TIME=TIME '09:30:00'""",
            [str(work.paths.raw_stk_mins_path(lab.root, f, DAY))],
        ).fetchall() == [(10, 11, 11)]
        assert day.build(f, pilot.noop, correct_open=True)["skipped"]
    assert loads.count(1) == 1


@pytest.mark.parametrize("count,wrong", [(240, ""), (241, "vol"), (241, "amount")])
def test_correct_open_incomplete(month, lab, count, wrong):
    day = _opening_lab(month, lab, count, wrong)
    with pytest.raises(ValueError, match="缺完整一分钟来源或量额不符"):
        day.build(5, pilot.noop, correct_open=True)


def test_correct_open_scope():
    for stage, freq, aggregate in [
        ("publish-minutes", (5,), False),
        ("minutes", (1, 5), False),
        ("minutes", (5,), True),
    ]:
        with pytest.raises(ValueError, match="开盘修正"):
            cli.execute(
                SimpleNamespace(
                    stage=stage, freq=freq, aggregate=aggregate, correct_open=True
                ),
                pilot.noop,
            )


def _zero_day(month, lab, wrong=""):
    # 2015-06-02 300309.SZ, LLD §34.5. The rest of the day is a flat synthetic series.
    b, entry = pilot.minute_setup(month, lab)
    ticks = sorted(pilot.minutes.source.expected_clocks(1))
    if wrong == "missing":
        ticks.pop()
    clocks = ",".join(f"'{v}'" for v in ticks)
    one = f"""WITH ticks AS (SELECT t::TIME AS clock,
        IF(t::TIME<TIME '09:32:00',29.04,31.94)::DOUBLE price,
        CASE WHEN t IN ('09:32:00','09:33:00') THEN 300 WHEN t='09:35:00' THEN 5700 ELSE 0 END::BIGINT v
        FROM unnest([{clocks}]) u(t))
        SELECT r.* REPLACE(DATE '{DAY}'+clock AS trade_time,
        price AS open,price AS high,price AS low,price AS close,
        v AS vol,CASE v WHEN 300 THEN 9582 WHEN 5700 THEN 182058 ELSE 0 END::DOUBLE AS amount)
        FROM ({pilot.raw_sql(1)}) r,ticks"""
    pilot.minute_files(lab, 1, one)
    for f in (5, 15):
        k = f"09:{30 + f}:00"
        q = f"""SELECT r.* REPLACE(DATE '{DAY}'+clock::TIME AS trade_time,o::DOUBLE AS open,
        h::DOUBLE AS high,l::DOUBLE AS low,h::DOUBLE AS close,
        v::BIGINT AS vol,a::DOUBLE AS amount)
        FROM ({pilot.raw_sql(f)}) r,(VALUES
            ('09:30:00',0,0,0,0,0),
            ('{k}',0,31.94,0,{6299 if wrong == "volume" else 6300},{201221 if wrong == "amount" else 201222}),
            ('11:30:00',{33 if wrong == "nonzero" else 31},32,30,300,9600)) t(clock,o,h,l,v,a)"""
        pilot.minute_files(lab, f, q)
    day = pilot.minutes.MinuteDay(lab.db, b, DAY, entry)
    day._references()
    lab.db.execute(
        "INSERT INTO ds_stops BY NAME SELECT '000002.SZ' ts_code, ? suspend_type, '09:30-13:00' suspend_timing",
        ["S" if wrong == "suspended" else "R"],
    )
    return day


def test_correct_zero(month, lab, monkeypatch):
    day = _zero_day(month, lab)
    with pytest.raises(RuntimeError, match="could not be recomputed"):
        day.build(5, pilot.noop)
    loads = []
    load = day._load_raw

    def counted(freq, path):
        loads.append(freq)
        return load(freq, path)

    monkeypatch.setattr(day, "_load_raw", counted)
    for f in (5, 15):
        rec = day.build(f, pilot.noop, correct_zero=True)
        assert rec["corrected_zero"] == {"000002.SZ": ["09:30:00", f"09:{30 + f}:00"]}
        assert rec["pending"] and rec["rows"] == 3 and "raw" not in rec["candidates"]
        assert rec["normalization"]["missing_source_fallback_row_count"] == 0
        assert rec["normalization"]["recomputed_row_count"] == 2
        assert lab.db.execute(
            """SELECT open,high,low,close,vol,amount FROM read_parquet(?)
          WHERE ts_code='000002.SZ' ORDER BY trade_time""",
            [rec["candidates"]["silver"]],
        ).fetchall() == [
            (29.04, 29.04, 29.04, 29.04, 0, 0),
            (29.04, 31.94, 29.04, 31.94, 6300, 201222),
            (31, 32, 30, 32, 300, 9600),
        ]
        assert lab.db.execute(
            "SELECT count(*) FROM read_parquet(?) WHERE open=0",
            [str(work.paths.raw_stk_mins_path(lab.root, f, DAY))],
        ).fetchone() == (2,)
        assert day.build(f, pilot.noop, correct_zero=True)["skipped"]
    assert loads.count(1) == 1


@pytest.mark.parametrize(
    "wrong", ["volume", "amount", "missing", "suspended", "nonzero"]
)
def test_correct_zero_rejects(month, lab, wrong):
    day = _zero_day(month, lab, wrong)
    with pytest.raises(ValueError, match="零价修正"):
        day.build(5, pilot.noop, correct_zero=True)


def test_correct_zero_scope():
    for stage, freq, aggregate, opening in [
        ("publish-minutes", (5,), False, False),
        ("minutes", (1,), False, False),
        ("minutes", (5,), True, False),
        ("minutes", (5,), False, True),
    ]:
        with pytest.raises(ValueError, match="零价修正"):
            cli.execute(
                SimpleNamespace(
                    stage=stage,
                    freq=freq,
                    aggregate=aggregate,
                    correct_zero=True,
                    correct_open=opening,
                ),
                pilot.noop,
            )
