"""Daily publication and bound file checks for Tushare limit events and prices."""

from datetime import date, datetime
from functools import partial
from types import SimpleNamespace

import dagster as dg
import pytest

from orchestrator.defs.assets import stk_limit as price_assets
from orchestrator.defs.checks import stk_limit_checks
from orchestrator.defs.daily_data_audit import jobs
from orchestrator.defs.daily_data_audit.evidence import (
    DeliveryEvidence,
    load_evidence,
    read_summary,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.jobs.stk_limit import raw_stk_limit_update_job
from orchestrator.defs.partitions import cn_a_stock_current_trade_days
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_CONTRACT
from tests import test_stk_limit_contract as prices
from tests.tushare_download.fixtures import build

price_store = prices.store

DAY = date(2026, 12, 18)
AT = datetime.fromisoformat("2026-12-20T20:01:18+08:00")
EVENTS = "raw_tushare_limit_list_d", "silver_limit_list_d"
PRICES = "raw_tushare_stk_limit", "silver_stk_limit"
KEYS = EVENTS + PRICES


def targets():
    return tuple(t for t in targets_for_day(DAY, {DAY: True}) if t.asset_key in KEYS)[
        ::-1
    ]


def delivery(
    key,
    *,
    run="daily",
    check_run=None,
    passed=True,
    omit=(),
    check=None,
    count=3,
    storage_id=None,
    **changes,
):
    # Published fields and unprefixed check counts from the 2026-12-18 daily jobs.
    # Simulate the result after load_evidence has bound checks to publications.
    raw = key in (EVENTS[0], PRICES[0])
    fields = {"file_sha256": ("a" if raw else "b") * 64, "source": "tushare"}
    if not raw:
        fields.update(raw_sha256="a" * 64, source=EVENTS[0] if key in EVENTS else "raw")
    if key in EVENTS:
        fields.update(limit_up_rows=2, limit_down_rows=0, failed_limit_up_rows=1)
        counts = {"rows": 3, "up": 2, "down": 0, "broken": 1}
    else:
        if raw:
            fields.update(
                lifecycle_sha256="c" * 64, expected_codes=2, outside_lifecycle=1
            )
        counts = {"row_count": 3}
    fields.update(changes)
    published = dg.AssetMaterialization(
        asset_key=key,
        partition=DAY.isoformat(),
        metadata={
            "dagster/row_count": count,
            **{f"goldenshare/{k}": v for k, v in fields.items() if k not in omit},
        },
    )
    record = SimpleNamespace(
        asset_materialization=published,
        timestamp=AT.timestamp(),
        run_id=run,
        storage_id=storage_id or (11 if raw else 13),
    )
    if passed is None:
        return DeliveryEvidence(record)
    result = SimpleNamespace(
        id=17,
        run_id=run if check_run is None else check_run,
        event=SimpleNamespace(timestamp=AT.timestamp()),
        evaluation=dg.AssetCheckResult(
            passed=passed, metadata=counts if check is None else check
        ),
    )
    return DeliveryEvidence(record, {f"{key}_partition_contract_check": result})


def report(**overrides):
    evidence = {key: delivery(key) for key in KEYS}
    result = make_summary(DAY, AT, targets(), evidence | overrides)
    return {r["scope"]["asset_key"]: r for r in result["rows"]}


@pytest.mark.parametrize("same_run", [False, True])
def test_empty_event_category_and_covered_prices_with_outside_stocks(same_run):
    silver = (
        delivery(EVENTS[1], omit=("raw_sha256",))
        if same_run
        else delivery(EVENTS[1], run="retry")
    )
    rows = report(**{EVENTS[1]: silver})
    assert set(rows) == set(KEYS)
    for key, row in rows.items():
        c = row["completeness"]
        assert row["update"]["status"] == "updated" and c["status"] == "complete"
        assert [ref["type"] for ref in c["evidence"]] == ["materialization", "check"]
        if key in EVENTS:
            assert c["expected_count"] is None and c["actual_count"] == 3
            assert "涨停 2 条、跌停 0 条、炸板 1 条" in c["reason"]["message"]
        else:
            assert c["expected_count"] == c["actual_count"] == 2
            assert c["missing_count"] == c["extra_count"] == 0
            assert "文件 3 行，名单外 1 行" in c["evidence"][0]["message"]
    assert rows[PRICES[0]]["version"]["inputs"] == [
        {"asset_key": "silver_stock_lifecycle", "scope": {}, "target_version": "c" * 64}
    ]
    for raw, silver in (EVENTS, PRICES):
        assert rows[silver]["version"]["inputs"] == [
            {"asset_key": raw, "scope": rows[raw]["scope"], "target_version": "a" * 64}
        ]


@pytest.mark.parametrize("pair", [EVENTS, PRICES])
@pytest.mark.parametrize(
    "bad",
    [
        {"passed": None},
        {"passed": False},
        {"file_sha256": "invalid"},
        {"source": "unknown"},
        {"count": 4},
    ],
)
def test_weak_raw_evidence_leaves_both_pending(pair, bad):
    rows = report(**{pair[0]: delivery(pair[0], **bad)})
    assert {
        k for k, r in rows.items() if r["completeness"]["status"] == "pending"
    } == set(pair)
    if pair == PRICES:
        for k in pair:
            c = rows[k]["completeness"]
            assert c["expected_count"] is c["actual_count"] is None
            assert c["missing_count"] is c["extra_count"] is None
            assert "message" not in c["evidence"][0]


@pytest.mark.parametrize(
    "key,bad",
    [
        (
            EVENTS[0],
            {"limit_up_rows": 1, "check": {"rows": 3, "up": 1, "down": 0, "broken": 1}},
        ),
        (
            EVENTS[0],
            {
                "limit_up_rows": 3,
                "limit_down_rows": -1,
                "check": {"rows": 3, "up": 3, "down": -1, "broken": 1},
            },
        ),
        (EVENTS[0], {"check": {"rows": 3, "up": 1, "down": 1, "broken": 1}}),
        (EVENTS[0], {"check": {"row_count": 3}}),
        (
            EVENTS[0],
            {
                "count": 0,
                "limit_up_rows": 0,
                "failed_limit_up_rows": 0,
                "check": {"rows": 0, "up": 0, "down": 0, "broken": 0},
            },
        ),
        (PRICES[0], {"lifecycle_sha256": "bad"}),
        (PRICES[0], {"expected_codes": 3}),
        (PRICES[0], {"expected_codes": 0, "outside_lifecycle": 3}),
        (PRICES[0], {"expected_codes": 4, "outside_lifecycle": -1}),
        (PRICES[0], {"omit": ("outside_lifecycle",)}),
    ],
)
def test_bad_categories_or_lifecycle_counts(key, bad):
    rows = report(**{key: delivery(key, **bad)})
    assert rows[key]["completeness"]["status"] == "pending"


@pytest.mark.parametrize(
    "key,bad",
    [
        (EVENTS[1], {"omit": ("raw_sha256",), "run": "retry"}),
        (EVENTS[1], {"omit": ("raw_sha256",), "check_run": "other"}),
        (EVENTS[1], {"omit": ("raw_sha256",), "storage_id": 10}),
        (EVENTS[1], {"raw_sha256": "d" * 64}),
        (EVENTS[1], {"omit": ("raw_sha256",), "passed": False}),
        (
            EVENTS[1],
            {
                "limit_up_rows": 1,
                "limit_down_rows": 1,
                "check": {"rows": 3, "up": 1, "down": 1, "broken": 1},
            },
        ),
        (PRICES[1], {"omit": ("raw_sha256",)}),
        (PRICES[1], {"raw_sha256": "d" * 64}),
        (PRICES[1], {"passed": None}),
        (PRICES[1], {"count": 2, "check": {"row_count": 2}}),
        (PRICES[1], {"check": {"row_count": 2}}),
    ],
)
def test_silver_needs_current_raw_and_its_own_check(key, bad):
    rows = report(**{key: delivery(key, **bad)})
    assert {k for k, r in rows.items() if r["completeness"]["status"] == "pending"} == {
        key
    }
    if key in PRICES:
        c = rows[key]["completeness"]
        assert c["expected_count"] is c["actual_count"] is None
        assert c["missing_count"] is c["extra_count"] is None
        assert "message" not in c["evidence"][0]
        assert rows[PRICES[0]]["completeness"]["evidence"][0]["message"] == (
            "文件 3 行，名单外 1 行。"
        )


@pytest.mark.parametrize("run,check_run", [("", ""), ("daily", "other")])
def test_missing_input_digest_needs_one_identifiable_run(run, check_run):
    rows = report(
        **{
            EVENTS[0]: delivery(EVENTS[0], run=run, check_run=check_run),
            EVENTS[1]: delivery(EVENTS[1], omit=("raw_sha256",), run=run),
        }
    )
    assert rows[EVENTS[1]]["completeness"]["status"] == "pending"


def test_later_lifecycle_snapshot_does_not_replace_validated_price_scope():
    # The stock snapshot publishes a stat version. Prices capture a SHA-256 while
    # validating the morning codes, before the afternoon replaces the snapshot.
    lifecycle = "silver_stock_lifecycle"
    selected = tuple(
        t
        for t in targets_for_day(DAY, {DAY: True})
        if t.asset_key in (*PRICES, lifecycle)
    )
    afternoon = dg.AssetMaterialization(
        asset_key=lifecycle,
        metadata={
            "goldenshare/stock_basic_stage": "afternoon",
            "goldenshare/trade_date": DAY.isoformat(),
            "goldenshare/audit_file_version": dg.MetadataValue.json([1, 2, 3, 4, 5]),
            "dagster/row_count": 4,
        },
    )
    evidence = {
        PRICES[0]: delivery(PRICES[0], expected_codes=3, outside_lifecycle=0),
        PRICES[1]: delivery(PRICES[1]),
        lifecycle: DeliveryEvidence(
            SimpleNamespace(
                asset_materialization=afternoon,
                timestamp=AT.timestamp(),
                run_id="later",
                storage_id=15,
            )
        ),
    }
    result = make_summary(DAY, AT, selected, evidence)
    rows = {r["scope"]["asset_key"]: r for r in result["rows"]}
    assert rows[lifecycle]["version"]["target_version"] == "[1,2,3,4,5]"
    assert rows[PRICES[0]]["version"]["inputs"][0]["target_version"] == "c" * 64
    for key in PRICES:
        c = rows[key]["completeness"]
        assert c["status"] == "complete" and c["expected_count"] == 3
        assert c["extra_count"] == 0 and "名单外 0 行" in c["evidence"][0]["message"]


def test_price_report_counts_only_the_release_scope_on_december_18():
    # DG price releases 9092649 and 9092667. Both bound checks counted 5660 rows.
    published = {"count": 5660, "check": {"row_count": 5660}}
    rows = report(
        **{
            PRICES[0]: delivery(
                PRICES[0], expected_codes=5582, outside_lifecycle=78, **published
            ),
            PRICES[1]: delivery(PRICES[1], **published),
        }
    )
    for key in PRICES:
        c = rows[key]["completeness"]
        assert c["status"] == "complete"
        assert c["expected_count"] == c["actual_count"] == 5582
        assert c["missing_count"] == c["extra_count"] == 0
        assert "发布时 A 股名单" in c["reason"]["message"]
        assert "文件" not in c["reason"]["message"]
        assert "名单外" not in c["reason"]["message"]
        publication, check = c["evidence"]
        assert publication["type"] == "materialization"
        assert publication["message"] == "文件 5660 行，名单外 78 行。"
        assert check["type"] == "check" and check["message"] is None


@pytest.mark.usefixtures("isolated_hierarchy_duckdb")
def test_price_job_keeps_outside_stocks_without_inflating_coverage(
    price_store, tmp_path, monkeypatch
):
    # The fixture's two listed A shares include 920092.BJ. Add a B share and
    # a synthetic newly listed stock absent from that morning's scope.
    for name in ("raw", "gold", "_tmp"):
        (price_store.root / name).mkdir()
    stocks = [
        *prices.STOCKS,
        prices.OUTSIDE_B_SHARE,
        prices.row("920097.BJ", 10, 20, 0, "BSE"),
    ]
    downloader, calls, _, _ = build(
        lambda *_: [tuple(r.values()) for r in stocks], definition=STK_LIMIT_CONTRACT
    )
    monkeypatch.setattr(
        price_assets,
        "download_day",
        partial(price_assets.download_day, downloader_factory=lambda: downloader),
    )
    # Isolate the upstream availability signal, not the lifecycle file or code comparison.
    monkeypatch.setattr(
        price_assets,
        "silver_stock_lifecycle_ready_without_freshness",
        lambda _: SimpleNamespace(ready=True),
    )
    monkeypatch.setattr(price_assets, "ready_for_price", lambda *a, **kw: True)
    defs = dg.Definitions(
        assets=[
            dg.AssetSpec("silver_stock_lifecycle"),
            price_assets.raw_tushare_stk_limit,
            price_assets.silver_stk_limit,
        ],
        asset_checks=[
            stk_limit_checks.raw_tushare_stk_limit_partition_contract_check,
            stk_limit_checks.silver_stk_limit_partition_contract_check,
        ],
        jobs=[raw_stk_limit_update_job],
        resources={
            "lake_root": LakeRootResource(root_path=str(price_store.root)),
            "duckdb": DuckDBResource(),
        },
    )
    day = date.fromisoformat(prices.DAY)
    selected = tuple(
        t for t in targets_for_day(day, {day: True}) if t.asset_key in PRICES
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        instance.add_dynamic_partitions(
            cn_a_stock_current_trade_days.name, [prices.DAY]
        )
        job = defs.resolve_job_def("raw_stk_limit_update_job")
        assert job.execute_in_process(
            instance=instance, partition_key=prices.DAY
        ).success
        now = datetime.now(AT.tzinfo)
        evidence = load_evidence(instance, selected, day, now)
        result = make_summary(day, now, selected, evidence)
        assert len(calls) == 1 and result["summary"]["complete"] == 2
        for row in result["rows"]:
            c = row["completeness"]
            assert c["expected_count"] == c["actual_count"] == 2
            assert c["missing_count"] == c["extra_count"] == 0
            assert "文件 4 行，名单外 2 行" in c["evidence"][0]["message"]


def test_refresh_from_either_layer_reads_only_its_pair(tmp_path, monkeypatch):
    # Real summary job and instance, with the calendar and bound deliveries isolated.
    evidence = {key: delivery(key) for key in KEYS}
    seen = []

    def load(instance, selected, *args):
        seen.append({t.asset_key for t in selected})
        return {k: evidence[k] for k in seen[-1]}

    monkeypatch.setattr(jobs, "DEFAULT_LAKE_ROOT", str(tmp_path / "lake"))
    monkeypatch.setattr(jobs, "read_calendar", lambda *_: {DAY: True})
    monkeypatch.setattr(jobs, "targets_for_day", lambda *_: targets())
    monkeypatch.setattr(jobs.dc_member_refresh, "enabled", lambda _: False)
    monkeypatch.setattr(jobs, "load_evidence", load)

    def refresh(changed):
        config = {"business_date": DAY.isoformat(), "changed_asset_keys": changed}
        result = jobs.daily_data_audit_summary_job.execute_in_process(
            instance=instance,
            run_config={"ops": {"generate_data_audit_summary": {"config": config}}},
        )
        assert result.success
        return read_summary(instance, DAY)["summary"]

    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        assert refresh([])["complete"] == 4
        for raw, silver in (EVENTS, PRICES):
            evidence[raw] = delivery(raw, file_sha256="d" * 64)
            assert refresh([raw])["pending"] == 1 and seen[-1] == {raw, silver}
            evidence[silver] = delivery(silver, raw_sha256="d" * 64)
            assert refresh([silver])["complete"] == 4 and seen[-1] == {raw, silver}
