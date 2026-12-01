"""Isolate the Silver job and check using Raw fixtures grounded in LLD §15."""

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.assets.top10_floatholders_silver import (
    silver_stock_top10_floatholders,
)
from orchestrator.defs.checks.top10_floatholders_silver_checks import (
    silver_stock_top10_floatholders_contract_check,
)
from orchestrator.defs.io import top10_floatholders_silver as execution
from orchestrator.defs.jobs.top10_floatholders_silver import (
    silver_stock_top10_floatholders_job,
)
from orchestrator.defs.paths import (
    raw_top10_floatholders_path,
    silver_stock_top10_floatholders_path,
    silver_stock_top10_floatholders_workdir,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.top10_floatholders import TOP10_FLOAT_HOLDERS_ASSET
from orchestrator.defs.run_contracts.top10_floatholders_silver import (
    SILVER_TOP10_FLOATHOLDERS_ASSET,
    SILVER_TOP10_FLOATHOLDERS_CHECK,
    SILVER_TOP10_FLOATHOLDERS_JOB,
)

PERIOD = "2026-09-30"
END_DATE = "20260930"
ANNOUNCED = "20261028"
OTHER_DATE = "20261107"
CODE = "603728.SH"
OTHER_CODE = "600955.SH"

# Column definitions are from the actual Raw producer contract and the §15 readback.
RAW_COLUMNS = (
    "ts_code VARCHAR, ann_date VARCHAR, end_date VARCHAR, holder_name VARCHAR, "
    "hold_amount VARCHAR, hold_ratio VARCHAR, hold_float_ratio VARCHAR, "
    "hold_change VARCHAR, holder_type VARCHAR"
)


def _rows(code=CODE, ann=ANNOUNCED, names=None, amounts=None):
    names = names or [f"股东 {i:02}" for i in range(10)]
    amounts = amounts if amounts is not None else [10000 - i for i in range(len(names))]
    return [
        (code, ann, END_DATE, name, str(amount), "1.2500", None, "0.0", "一般企业")
        for name, amount in zip(names, amounts, strict=True)
    ]


def _add_variant(row, *, name=None, ann=None, amount=None, ratio=None):
    variants = list(row)
    for index, value in [(1, ann), (3, name), (4, amount), (5, ratio)]:
        if value is not None:
            variants[index] = value
    return tuple(variants)


def _write_raw(root, rows):
    path = raw_top10_floatholders_path(root, PERIOD)
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(f"CREATE TABLE source ({RAW_COLUMNS})")
        connection.executemany(
            "INSERT INTO source VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
        )
        connection.execute("COPY source TO ? (FORMAT PARQUET)", [str(path)])
    return path


def _read_silver(root):
    path = silver_stock_top10_floatholders_path(root, PERIOD)
    with duckdb.connect() as connection:
        return connection.execute(
            """
            SELECT ts_code, holder_name, holder_name_key, hold_amount, ann_date,
                   hold_ratio, hold_float_ratio, hold_change
            FROM read_parquet(?, hive_partitioning=false)
            ORDER BY ts_code, holder_name_key
        """,
            [str(path)],
        ).fetchall()


def _result(root, run):
    work = silver_stock_top10_floatholders_workdir(root, run.run_id)
    return json.loads((work / "result.json").read_text())


def _case(result, code=CODE):
    return next(row for row in result["groups"] if row["ts_code"] == code)


def _review(review_dir, result, code, expected, selected_date=None):
    """Bind an operator decision to row IDs read from the actual exception output."""
    with duckdb.connect() as connection:
        rows = connection.execute(
            """
            SELECT holder_name_key, hold_amount, ann_date, row_sha
            FROM read_parquet(?) WHERE ts_code = ? AND side = 'Raw'
        """,
            [result["exceptions_path"], code],
        ).fetchall()
    choices = [
        row_sha
        for name, amount, ann, row_sha in rows
        if expected.get(name) == Decimal(amount)
        and (selected_date is None or ann == selected_date)
    ]
    assert len(choices) == len(expected)
    case = _case(result, code)
    review_dir.mkdir(exist_ok=True)
    (review_dir / f"{PERIOD}.json").write_text(
        json.dumps(
            {
                "report_period": PERIOD,
                "reviews": [
                    {
                        "ts_code": code,
                        "raw_group_sha": case["raw_group_sha"],
                        "old_group_sha": case["old_group_sha"],
                        "selected_raw_rows": choices,
                        "disclosure_date": "2026-11-07",
                        "disclosure_url": "https://example.invalid/report",
                        "disclosure_scope": f"公告披露 {len(expected)} 项",
                        "reviewer": "isolated",
                        "reason": "按测试样本明确的披露名单选取",
                    }
                ],
            }
        )
    )


def _isolated_job(root):
    for layer in ("raw", "silver", "gold"):
        (root / layer).mkdir(parents=True)
    definitions = dg.Definitions(
        assets=[
            dg.AssetSpec(TOP10_FLOAT_HOLDERS_ASSET),
            silver_stock_top10_floatholders,
        ],
        jobs=[silver_stock_top10_floatholders_job],
        asset_checks=[silver_stock_top10_floatholders_contract_check],
        resources={"lake_root": LakeRootResource(root_path=str(root))},
    )
    return definitions.resolve_job_def(SILVER_TOP10_FLOATHOLDERS_JOB)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "data_lake"
    review_dir = root.parent / "reviews"
    monkeypatch.setattr(execution, "_REVIEW_DIRECTORY", review_dir)
    job = _isolated_job(root)
    instance = dg.DagsterInstance.ephemeral()

    def run(**overrides):
        config = {"report_period": PERIOD, **overrides}
        return job.execute_in_process(
            instance=instance,
            run_config={"ops": {SILVER_TOP10_FLOATHOLDERS_ASSET: {"config": config}}},
            raise_on_error=False,
        )

    yield root, review_dir, run
    instance.dispose()


def test_deduplication_and_short_lists_publish_with_warning_only_for_shenzhen(isolated):
    root, _, run = isolated
    names = [
        "平安人寿－传统－普通保险产品",
        "平安人寿－分红－个险分红",
        "交通银行－易方达50",
        "工商银行－广发聚丰",
        *[f"其他股东 {i}" for i in range(6)],
    ]
    # §15 浦发银行 has four spelling-only pairs and two distinct life-insurance accounts.
    rows = _rows(names=names)
    variants = [_add_variant(row, name=row[3].replace("－", "-")) for row in rows[:4]]
    short_sz = "000100.SZ"
    short_bj = "920136.BJ"
    raw = _write_raw(root, rows + variants + _rows(short_sz)[:9] + _rows(short_bj)[:2])
    before = raw.read_bytes()
    result = run()
    assert result.success
    assert raw.read_bytes() == before
    detail = _result(root, result)
    assert detail["publishable_stocks"] == 3
    assert detail["error_stocks"] == 0
    assert detail["warning_stocks"] == 1
    assert _case(detail)["duplicate_rows"] == 4
    assert _case(detail, short_sz)["selected_rows"] == 9
    assert "少于十条" in _case(detail, short_sz)["warning"]
    assert _case(detail, short_bj)["selected_rows"] == 2
    assert _case(detail, short_bj)["warning"] is None
    observed = _read_silver(root)
    assert len(observed) == 21
    assert {row[2] for row in observed if row[0] == CODE} == {
        name.replace("－", "-") for name in names
    }
    assert all(row[5:] == (Decimal("1.2500"), None, 0) for row in observed)
    checks = result.get_asset_check_evaluations()
    assert [check.check_name for check in checks] == [SILVER_TOP10_FLOATHOLDERS_CHECK]
    assert (
        checks[0].passed
        and checks[0].target_materialization_data.run_id == result.run_id
    )

    version = silver_stock_top10_floatholders_path(root, PERIOD).stat()
    unchanged = run()
    assert unchanged.success
    assert not unchanged.get_asset_materialization_events()
    assert not unchanged.get_asset_check_evaluations()
    assert (
        silver_stock_top10_floatholders_path(root, PERIOD).stat().st_ino
        == version.st_ino
    )


def test_reviewed_short_list_publish_only_after_same_day_conflict_is_resolved(isolated):
    root, reviews, run = isolated
    # §26 秦川物联: the second row for the same account is discarded by operator decision.
    shared_names = [f"股东 {i:02}" for i in range(8)]
    holders = {
        "富荣福耀": 911737,
        **dict(zip(shared_names, range(1000, 992, -1), strict=True)),
    }
    valid_rows = _rows(names=list(holders), amounts=list(holders.values()))
    _write_raw(root, [*valid_rows, _add_variant(valid_rows[0], amount="851969")])
    initial = _result(root, run())
    assert "冲突" in _case(initial)["error"]
    assert initial["warning_stocks"] == 0
    _review(reviews, initial, CODE, holders)
    resolved = _result(root, run())
    assert resolved["error_stocks"] == 0
    assert resolved["warning_stocks"] == 1
    assert {row[2]: row[3] for row in _read_silver(root)} == holders


def test_equal_disclosures_use_earliest_but_changed_fields_use_latest(isolated):
    root, _, run = isolated
    first = _rows()
    other = _rows(OTHER_CODE)
    _write_raw(
        root,
        first
        + first[:1]
        + [_add_variant(row, ann=OTHER_DATE) for row in first]
        + other
        + [
            _add_variant(row, ann=OTHER_DATE, ratio="0" if i == 0 else None)
            for i, row in enumerate(other)
        ],
    )
    result = run()
    assert result.success
    detail = _result(root, result)
    assert _case(detail)["duplicate_rows"] == 1
    assert _case(detail)["source_announcement_dates"] == [ANNOUNCED, OTHER_DATE]
    assert _case(detail, OTHER_CODE)["discarded_disclosure_rows"] == 10
    assert detail["error_stocks"] == 0
    actual = _read_silver(root)
    assert len(actual) == 20
    assert {row[4] for row in actual if row[0] == CODE} == {date(2026, 10, 28)}
    assert {row[4] for row in actual if row[0] == OTHER_CODE} == {date(2026, 11, 7)}
    assert (
        next(row[5] for row in actual if (row[0], row[2]) == (OTHER_CODE, "股东 00"))
        == 0
    )


@pytest.mark.parametrize("first_count", [6, 10])
def test_short_latest_disclosure_does_not_mix_or_fall_back(isolated, first_count):
    root, _, run = isolated
    first = _rows(names=[f"首份股东 {i:02}" for i in range(first_count)])
    second = _rows(ann=OTHER_DATE, names=[f"次份股东 {i:02}" for i in range(6)])
    _write_raw(root, first + second)
    result = run()
    detail = _case(_result(root, result))
    assert result.success
    assert detail["raw_rows"] == detail["unresolved_source_rows"] == first_count + 6
    assert detail["selected_rows"] == 6
    assert detail["accepted_source_rows"] == 0
    assert "少于十条" in detail["error"]
    assert not result.get_asset_materialization_events()


@pytest.mark.parametrize("unknown_date", [None, "20261131", "2026-11-07"])
def test_conflicting_disclosures_without_definite_date_order_require_review(
    isolated, unknown_date
):
    root, _, run = isolated
    first = _rows()
    second = _rows(ann=unknown_date, amounts=[20000, *range(9999, 9990, -1)])
    _write_raw(root, first + second)
    result = run()
    assert result.success
    detail = _case(_result(root, result))
    assert detail["accepted_source_rows"] == 0
    assert "公告名单有差异" in detail["error"]
    assert not result.get_asset_materialization_events()


@pytest.mark.parametrize("first_has_replaced_holder", [False, True])
def test_latest_disclosure_can_add_or_replace_a_holder(
    isolated, first_has_replaced_holder
):
    root, _, run = isolated
    # §25 阿科力 replaced 姜东 (861,500) with 张文泉 (860,064) in the later filing.
    shared = [f"股东 {i:02}" for i in range(9)]
    early_names = [*shared, "姜东"] if first_has_replaced_holder else shared
    early_amounts = [*range(900_000, 899_991, -1), 861_500][: len(early_names)]
    late_amounts = [*range(900_000, 899_991, -1), 860_064]
    first = _rows(names=early_names, amounts=early_amounts)
    second = _rows(ann=OTHER_DATE, names=[*shared, "张文泉"], amounts=late_amounts)
    _write_raw(root, second + first)
    result = run()
    assert result.success
    detail = _case(_result(root, result))
    assert detail["discarded_disclosure_rows"] == len(early_names)
    actual = _read_silver(root)
    assert {row[2]: row[3] for row in actual} == {
        **dict(zip(shared, range(900_000, 899_991, -1), strict=True)),
        "张文泉": 860_064,
    }
    assert {row[4] for row in actual} == {date(2026, 11, 7)}


def test_same_day_mixed_versions_require_review_then_select_disclosed_amount(isolated):
    root, reviews, run = isolated
    names = ["新永恒公司", "太平洋人寿-个人分红", *[f"股东 {i}" for i in range(8)]]
    original = [17148170, 2443392, *[900 - i for i in range(8)]]
    corrected = [16059070, 3298615, *[800 - i for i in range(6)], 894, 893]
    # §15 鸣志电器: 18 same-date rows, two unchanged names, amounts move in both directions.
    _write_raw(
        root,
        _rows(names=names, amounts=original)[:8]
        + _rows(names=names, amounts=corrected),
    )
    initial = run()
    detail = _result(root, initial)
    assert detail["source_file_rows"] == 18
    assert _case(detail)["duplicate_rows"] == 0
    assert _case(detail)["selected_rows"] == 18
    assert "冲突" in _case(detail)["error"]
    assert not initial.get_asset_materialization_events()
    assert not initial.get_asset_check_evaluations()
    assert not silver_stock_top10_floatholders_path(root, PERIOD).exists()

    expected = dict(zip(names, corrected, strict=True))
    _review(reviews, detail, CODE, expected)
    applied = run(ts_codes=[CODE])
    assert applied.success
    assert {row[2]: row[3] for row in _read_silver(root)} == expected
    assert _case(_result(root, applied))["discarded_disclosure_rows"] == 8
    repeated = run(ts_codes=[CODE])
    assert repeated.success and not repeated.get_asset_materialization_events()
    assert _result(root, repeated)["error_stocks"] == 0


@pytest.mark.parametrize("second_suffix", [2, 1], ids=["publish", "collision"])
def test_numbered_same_name_review(isolated, second_suffix):
    root, reviews, run = isolated
    name = "东吴人寿保险股份有限公司-自有资金"
    # LLD §32: the issuer lists both holdings under that exact name in one table.
    rows = _rows(names=[name, name], amounts=[740860, 434480]) + _rows()[:8]
    path = _write_raw(root, rows)
    initial = _result(root, run())
    assert _case(initial)["error"] == "同一名单存在有冲突的账户记录"
    with duckdb.connect() as connection:
        reviewed = connection.execute(
            "SELECT holder_name, hold_amount, row_sha FROM read_parquet(?) WHERE side = 'Raw'",
            [initial["exceptions_path"]],
        ).fetchall()
    by_amount = {int(amount): row_sha for holder, amount, row_sha in reviewed if holder == name}
    select_all = [row_sha for _, _, row_sha in reviewed]
    review = {
        "ts_code": CODE,
        "raw_group_sha": _case(initial)["raw_group_sha"],
        "old_group_sha": None,
        "selected_raw_rows": select_all,
        "holder_name_suffixes": {by_amount[740860]: 1, by_amount[434480]: second_suffix},
        "disclosure_date": "2025-10-31",
        "disclosure_url": "https://static.cninfo.com.cn/finalpage/2025-10-31/1224771733.PDF#page=5",
        "disclosure_scope": "无限售条件股东表分列两笔持仓",
        "reviewer": "isolated",
        "reason": "两条原行均在同一张公告表内",
    }
    reviews.mkdir()
    (reviews / f"{PERIOD}.json").write_text(json.dumps({"report_period": PERIOD, "reviews": [review]}))
    applied = run(ts_codes=[CODE])
    assert applied.success
    assert _case(_result(root, applied))["selected_rows"] == 10
    if second_suffix == 1:
        assert _case(_result(root, applied))["error"] == "同一名单存在有冲突的账户记录"
        assert not silver_stock_top10_floatholders_path(root, PERIOD).exists()
        return

    output = _read_silver(root)
    matched = [r[1:4] for r in output if r[1].startswith(name)]
    assert matched == [(name + "1", name + "1", 740860), (name + "2", name + "2", 434480)]
    assert len(output) == 10
    assert applied.get_asset_check_evaluations()[0].passed
    repeated = run(ts_codes=[CODE])
    assert repeated.success and not repeated.get_asset_materialization_events()
    path.unlink()
    _write_raw(root, [_add_variant(rows[0], amount=740861), *rows[1:]])
    changed = run(ts_codes=[CODE])
    assert _case(_result(root, changed))["error"] == "人工核验依据已变化"
    assert _read_silver(root) == output


@pytest.mark.parametrize(
    ("names", "old_amounts", "new_amounts"),
    [
        (
            ["黄春霖", "信澳新能源产业基金", "高盛公司"],
            [850000, 675671, 541293],
            [831113, 774590, 744692],
        ),
        (["孙陶然"], [77353920], [19338480]),
    ],
    ids=["filed-correction", "total-versus-float"],
)
def test_initial_generation_selects_latest_disclosure_with_changed_amounts(
    isolated,
    names,
    old_amounts,
    new_amounts,
):
    root, _, run = isolated
    # §15 气派科技 had three corrected amounts. For 拉卡拉 only the unrestricted amount
    # belongs to this dataset, even though the restructuring filing gave a valid total.
    remaining = list(range(100, 100 - (10 - len(names)), -1))
    accounts = [*names, *[f"其他股东 {i}" for i in range(len(remaining))]]
    original = _rows(names=accounts, amounts=[*old_amounts, *remaining])
    corrected = _rows(
        ann=OTHER_DATE, names=accounts, amounts=[*new_amounts, *remaining]
    )
    _write_raw(root, original + corrected)
    trial = run()
    assert trial.success
    detail = _result(root, trial)
    assert _case(detail)["error"] is None
    assert _case(detail)["discarded_disclosure_rows"] == 10
    expected = dict(zip(accounts, [*new_amounts, *remaining], strict=True))
    assert {row[2]: row[3] for row in _read_silver(root)} == expected


def test_true_ties_and_extended_disclosure_can_exceed_ten(isolated):
    root, _, run = isolated
    tied_names = [f"并列股东 {i:02}" for i in range(24)]
    tied = _rows(
        ann=OTHER_DATE,
        names=tied_names,
        amounts=[100 - i for i in range(9)] + [90] * 15,
    )
    extended_names = [f"扩展股东 {i:02}" for i in range(20)]
    extended = _rows(
        OTHER_CODE, names=extended_names, amounts=[100 - i for i in range(20)]
    )
    _write_raw(root, _rows() + tied + extended)
    initial = _result(root, run())
    assert initial["error_stocks"] == 0
    observed = _read_silver(root)
    assert {row[2] for row in observed if row[0] == CODE} == set(tied_names)
    assert {row[2]: row[3] for row in observed if row[0] == OTHER_CODE} == dict(
        zip(extended_names, range(100, 80, -1), strict=True)
    )


def test_layout_duplicates_merge_without_merging_different_products(isolated):
    root, _, run = isolated
    # §27: only formatting differences may be merged, and only when values match.
    rows = _rows(
        names=[
            "资管(深圳)-基金12号",
            "资管(深圳)-基金13号",
            *[f"股东{i}" for i in range(8)],
        ],
        amounts=[12500000, 12500000, *range(8, 0, -1)],
    )
    spelling = "资管（深圳）——基金１２号"
    conflict = [(*row[:1], OTHER_DATE, *row[2:]) for row in _rows(OTHER_CODE)]
    conflict += [_add_variant(conflict[0], name="股东００", ratio="1.1999")]
    _write_raw(root, rows + [_add_variant(rows[0], name=spelling)] + conflict)

    result = run()
    assert result.success
    report = _result(root, result)
    assert _case(report)["duplicate_rows"] == 1
    assert _case(report)["discarded_disclosure_rows"] == 0
    assert _case(report, OTHER_CODE)["error"] == "同一名单存在有冲突的账户记录"
    assert {row[2]: row[3] for row in _read_silver(root)} == {
        "资管(深圳)-基金12号": 12500000,
        "资管(深圳)-基金13号": 12500000,
        **{f"股东{i}": 8 - i for i in range(8)},
    }

    latest = [
        _add_variant(row, ann=OTHER_DATE, name=spelling if i == 0 else None)
        for i, row in enumerate(rows)
    ]
    _write_raw(root, rows + latest)
    result = run(ts_codes=[CODE])
    assert result.success
    assert not result.get_asset_materialization_events()
    assert _case(_result(root, result))["discarded_disclosure_rows"] == 10
    assert {row[4] for row in _read_silver(root)} == {date(2026, 10, 28)}

    _write_raw(root, latest)
    result = run(ts_codes=[CODE])
    assert result.success
    assert not result.get_asset_materialization_events()
    assert _case(_result(root, result))["error"] is None


def test_refresh_preserves_old_group_until_decision_and_keeps_other_stocks(isolated):
    root, reviews, run = isolated
    original = _rows()
    _write_raw(root, original)
    assert run().success
    old = _read_silver(root)
    incoming = [
        _add_variant(row, ann=OTHER_DATE, amount="20000" if i == 0 else None)
        for i, row in enumerate(original)
    ]
    _write_raw(root, original + incoming + _rows(OTHER_CODE))
    refreshed = run()
    detail = _result(root, refreshed)
    assert refreshed.success
    assert _case(detail)["error"] == "已发布名单有变化，待人工确认"
    assert (
        detail["publishable_stocks"]
        == detail["preserved_stocks"]
        == detail["error_stocks"]
        == 1
    )
    with duckdb.connect() as connection:
        differences = connection.execute(
            """
            SELECT DISTINCT holder_name_key, change, changed_fields
            FROM read_parquet(?) WHERE change IS NOT NULL
        """,
            [detail["exceptions_path"]],
        ).fetchall()
    assert differences == [("股东 00", "候选字段变化", ["hold_amount"])]
    assert [row for row in _read_silver(root) if row[0] == CODE] == old
    other = [row for row in _read_silver(root) if row[0] == OTHER_CODE]

    expected = {f"股东 {i:02}": 10000 - i for i in range(10)}
    expected["股东 00"] = 20000
    _review(reviews, detail, CODE, expected, selected_date=OTHER_DATE)
    decision = reviews / f"{PERIOD}.json"
    approved = decision.read_text()
    outdated = json.loads(approved)
    outdated["reviews"][0]["old_group_sha"] = "0" * 64
    decision.write_text(json.dumps(outdated))
    rejected = run(ts_codes=[CODE])
    assert "核验依据已变化" in _case(_result(root, rejected))["error"]
    assert [row for row in _read_silver(root) if row[0] == CODE] == old
    decision.write_text(approved)
    assert run(ts_codes=[CODE]).success
    assert {row[2]: row[3] for row in _read_silver(root) if row[0] == CODE} == expected
    assert [row for row in _read_silver(root) if row[0] == OTHER_CODE] == other

    _write_raw(
        root,
        [_add_variant(incoming[0], amount="30000"), *incoming[1:]] + _rows(OTHER_CODE),
    )
    stale = run(ts_codes=[CODE])
    assert stale.success
    assert "核验依据已变化" in _case(_result(root, stale))["error"]
    assert not stale.get_asset_materialization_events()
    assert {row[2]: row[3] for row in _read_silver(root) if row[0] == CODE} == expected


def test_refresh_with_only_display_spelling_or_announcement_change_is_noop(isolated):
    root, _, run = isolated
    rows = _rows(names=["甲－保险账户", *[f"股东 {i}" for i in range(9)]])
    _write_raw(root, rows)
    assert run().success
    old = _read_silver(root)
    updated = [
        _add_variant(row, name=row[3].replace("－", "-"), ann=OTHER_DATE)
        for row in rows
    ]
    _write_raw(root, updated)
    rerun = run()
    assert rerun.success and not rerun.get_asset_materialization_events()
    assert _result(root, rerun)["error_stocks"] == 0
    assert _read_silver(root) == old


def test_conflicting_account_is_reported_as_conflict_on_refresh(isolated):
    root, _, run = isolated
    original = _rows()
    _write_raw(root, original)
    assert run().success
    old = _read_silver(root)
    _write_raw(
        root,
        [
            _add_variant(original[0], amount="20000"),
            _add_variant(original[0], amount="30000"),
            *original[1:],
        ],
    )
    refreshed = run()
    assert refreshed.success
    assert _read_silver(root) == old
    detail = _result(root, refreshed)
    assert "冲突" in _case(detail)["error"]
    with duckdb.connect() as connection:
        conflicts = connection.execute(
            """
            SELECT side, hold_amount, change, changed_fields
            FROM read_parquet(?) WHERE holder_name_key = '股东 00'
            ORDER BY side, hold_amount
        """,
            [detail["exceptions_path"]],
        ).fetchall()
    assert conflicts == [
        ("Raw", "20000", "候选账户有多个版本", None),
        ("Raw", "30000", "候选账户有多个版本", None),
        ("Silver", "10000", "候选账户有多个版本", None),
    ]


def test_invalid_values_do_not_round_or_write_and_missing_stock_does_not_erase(
    isolated,
):
    root, _, run = isolated
    _write_raw(root, _rows())
    assert run().success
    old = _read_silver(root)
    rows = _rows(OTHER_CODE)
    rows[0] = _add_variant(rows[0], amount="9007199254740993.001")
    extra = _rows("600000.SH")
    extra[0] = _add_variant(extra[0], ratio="1.25001")
    _write_raw(root, rows + extra)
    result = run()
    summary = _result(root, result)
    assert summary["error_stocks"] == 3
    assert "缺少当期股票" in _case(summary)["error"]
    assert "无损转换" in _case(summary, OTHER_CODE)["error"]
    assert "无损转换" in _case(summary, "600000.SH")["error"]
    assert _read_silver(root) == old


@pytest.mark.parametrize("after_replace", [False, True])
def test_interrupted_publication_recovers_exact_file_or_rebuilds(
    isolated, monkeypatch, after_replace
):
    root, _, run = isolated
    source = _write_raw(root, _rows())
    destination = silver_stock_top10_floatholders_path(root, PERIOD)
    original_replace = execution.os.replace

    def stop_at_replace(before, target):
        if target == destination:
            if after_replace:
                original_replace(before, target)
            raise OSError("isolated interrupted write")
        original_replace(before, target)

    with monkeypatch.context() as patch:
        patch.setattr(execution.os, "replace", stop_at_replace)
        interrupted = run(ts_codes=[CODE])
    assert not interrupted.success
    assert destination.is_file() is after_replace
    inode = destination.stat().st_ino if after_replace else None
    resumed = run(original_run_id=interrupted.run_id)
    assert resumed.success
    assert len(_read_silver(root)) == 10
    proof = _result(root, resumed)
    assert bool(proof.get("recovered_from_run_id")) is after_replace
    if after_replace:
        assert destination.stat().st_ino == inode
    assert source.is_file()
    assert resumed.get_asset_check_evaluations()[0].passed


def test_recovery_refuses_to_overwrite_a_third_version(isolated, monkeypatch):
    root, _, run = isolated
    _write_raw(root, _rows())
    destination = silver_stock_top10_floatholders_path(root, PERIOD)
    original_replace = execution.os.replace

    def stop_after_replace(before, target):
        original_replace(before, target)
        if target == destination:
            raise OSError("isolated interrupted write")

    with monkeypatch.context() as patch:
        patch.setattr(execution.os, "replace", stop_after_replace)
        failed = run()
    assert not failed.success
    _write_raw(root, _rows() + _rows(OTHER_CODE))
    assert run().success
    before = destination.read_bytes()
    recovery = run(original_run_id=failed.run_id)
    assert not recovery.success
    assert any(
        "第三个版本" in str(event.step_failure_data.error)
        for event in recovery.all_events
        if event.is_step_failure
    )
    assert destination.read_bytes() == before


def test_missing_or_nonquarter_raw_does_not_publish(isolated):
    root, _, run = isolated
    assert not run().success
    _write_raw(root, _rows())
    assert not run(report_period="2026-09-29").success
    assert not silver_stock_top10_floatholders_path(root, PERIOD).exists()


def test_numeric_values_keep_precision_and_nullable_fields(isolated):
    root, _, run = isolated
    source = _rows(ann=None)
    source[0] = (
        CODE,
        None,
        END_DATE,
        "股东 00",
        "9007199254740993.0",
        "-1.234500",
        "0.0000",
        "-2.0",
        None,
    )
    _write_raw(root, source)
    completed = run()
    assert completed.success
    row = _read_silver(root)[0]
    assert row[3:] == (
        9007199254740993,
        None,
        Decimal("-1.2345"),
        Decimal("0.0000"),
        -2,
    )


def test_candidate_contract_violation_preserves_previous_file(isolated, monkeypatch):
    root, _, run = isolated
    _write_raw(root, _rows())
    assert run().success
    destination = silver_stock_top10_floatholders_path(root, PERIOD)
    previous = destination.read_bytes()
    _write_raw(root, _rows() + _rows(OTHER_CODE))
    normal = execution.candidate_holders_sql
    monkeypatch.setattr(
        execution,
        "candidate_holders_sql",
        lambda: f"SELECT * FROM ({normal()}) UNION ALL SELECT * FROM ({normal()})",
    )
    failed = run()
    assert not failed.success
    assert any(
        "主键不符" in str(event.step_failure_data.error)
        for event in failed.all_events
        if event.is_step_failure
    )
    assert destination.read_bytes() == previous


@pytest.mark.parametrize(
    "omitted_code", [CODE, OTHER_CODE], ids=["preserved", "approved"]
)
def test_candidate_omitting_a_complete_group_is_refused(
    isolated, monkeypatch, omitted_code
):
    root, _, run = isolated
    _write_raw(root, _rows())
    assert run().success
    destination = silver_stock_top10_floatholders_path(root, PERIOD)
    previous = destination.read_bytes()
    _write_raw(root, _rows() + _rows(OTHER_CODE))
    normal = execution.candidate_holders_sql
    monkeypatch.setattr(
        execution,
        "candidate_holders_sql",
        lambda: f"SELECT * FROM ({normal()}) WHERE ts_code <> '{omitted_code}'",
    )
    failed = run()
    assert not failed.success
    assert any(
        "候选与获准写入的名单不一致" in str(event.step_failure_data.error)
        for event in failed.all_events
        if event.is_step_failure
    )
    assert destination.read_bytes() == previous


def test_maximum_observed_quarter_shape_in_isolation(isolated, monkeypatch):
    root, _, run = isolated
    path = raw_top10_floatholders_path(root, PERIOD)
    path.parent.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute(
            """
            COPY (
                SELECT concat(lpad((i // 10)::VARCHAR, 6, '0'), '.SZ') AS ts_code,
                       '20261028'::VARCHAR AS ann_date, '20260930'::VARCHAR AS end_date,
                       concat('股东 ', (i % 10)::VARCHAR) AS holder_name,
                       (10000 - i % 10)::VARCHAR AS hold_amount, '1.2500'::VARCHAR AS hold_ratio,
                       NULL::VARCHAR AS hold_float_ratio, '0'::VARCHAR AS hold_change,
                       '一般企业'::VARCHAR AS holder_type
                FROM range(55959) ranks(i)
            ) TO ? (FORMAT PARQUET)
        """,
            [str(path)],
        )
    connect = execution.connect_configured_duckdb

    def bounded_connection(settings):
        settings.temp_directory.mkdir(parents=True, exist_ok=True)
        return connect(
            replace(settings, memory_limit="128MB", threads=2),
            temp_policy="existing_no_spill",
        )

    monkeypatch.setattr(execution, "connect_configured_duckdb", bounded_connection)
    first = run()
    assert first.success
    summary = _result(root, first)
    assert summary["source_file_rows"] == 55959
    assert summary["published"]["row_count"] == 55959
    assert summary["error_stocks"] == 0
    assert summary["warning_stocks"] == 1
    second = run()
    assert second.success and not second.get_asset_materialization_events()
    tail = _result(root, second)
    recovery_root = root.parent / "recovery" / "data_lake"
    definition = _isolated_job(recovery_root)
    recovery_raw = raw_top10_floatholders_path(recovery_root, PERIOD)
    recovery_raw.parent.mkdir(parents=True)
    recovery_raw.write_bytes(path.read_bytes())

    destination = silver_stock_top10_floatholders_path(recovery_root, PERIOD)
    native_replace = execution.os.replace
    with dg.DagsterInstance.ephemeral() as instance:

        def run_recovery(original_id=None):
            config = {"report_period": PERIOD, "original_run_id": original_id}
            return definition.execute_in_process(
                instance=instance,
                run_config={
                    "ops": {SILVER_TOP10_FLOATHOLDERS_ASSET: {"config": config}}
                },
                raise_on_error=False,
            )

        def interrupt_before_replace(source, target):
            if target == destination:
                raise OSError("isolated interrupted write before replace")
            native_replace(source, target)

        def interrupt_after_replace(source, target):
            native_replace(source, target)
            if target == destination:
                raise OSError("isolated interrupted write after replace")

        with monkeypatch.context() as patch:
            patch.setattr(execution.os, "replace", interrupt_before_replace)
            interrupted = run_recovery()
        assert not interrupted.success and not destination.exists()
        with monkeypatch.context() as patch:
            patch.setattr(execution.os, "replace", interrupt_after_replace)
            rebuilt = run_recovery(interrupted.run_id)
        assert not rebuilt.success and destination.exists()
        restored = run_recovery(rebuilt.run_id)
        assert restored.success and restored.get_asset_check_evaluations()[0].passed
        recovery = _result(recovery_root, restored)
        assert recovery["published"]["row_count"] == 55959
        assert recovery["recovered_from_run_id"] == rebuilt.run_id

    workspace = silver_stock_top10_floatholders_workdir(root, first.run_id)
    print(
        json.dumps(
            {
                "initial_seconds": summary["elapsed_seconds"],
                "initial_stages": summary["stage_seconds"],
                "same_input_refresh_seconds": tail["elapsed_seconds"],
                "rebuild_measured_stages": recovery["stage_seconds"],
                "verify_interrupted_publication_seconds": recovery["elapsed_seconds"],
                "initial_staging_bytes": sum(
                    p.stat().st_size for p in workspace.rglob("*") if p.is_file()
                ),
                "published_bytes": silver_stock_top10_floatholders_path(root, PERIOD)
                .stat()
                .st_size,
            }
        )
    )
