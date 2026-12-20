from datetime import date, datetime
from decimal import Decimal
from functools import partial

import dagster as dg
import pytest

from orchestrator.defs.assets import limit_list_d as assets
from orchestrator.defs.assets.limit_list_d import (
    materialization_metadata,
    raw_tushare_limit_list_d,
    silver_limit_list_d,
)
from orchestrator.defs.catalog.lake_assets import LAKE_ASSET_CATALOG
from orchestrator.defs.checks.limit_list_d_checks import (
    raw_tushare_limit_list_d_partition_contract_check,
    silver_limit_list_d_partition_contract_check,
)
from orchestrator.defs.daily_data_audit.evidence import (
    SHANGHAI,
    load_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import make_summary
from orchestrator.defs.io.limit_list_d import (
    LimitListError,
    LimitListStore,
    fingerprint,
    read_partition,
    write_source,
)
from orchestrator.defs.jobs.limit_list_d import raw_limit_list_d_update_job
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.sensors.limit_list_d_sensor import (
    raw_limit_list_d_update_job_sensor,
)
from orchestrator.tushare_download.contracts.limit_list_d import LIMIT_LIST_D_CONTRACT
from tests.test_limit_list_d_contract import DAY, FIELDS, event
from tests.tushare_download.fixtures import build


@pytest.fixture()
def lake(tmp_path):
    return LimitListStore((tmp_path / "lake").resolve())


def test_files_preserve_null_and_decimal_and_validate_silver(lake):
    raw = lake.target(DAY, "raw")
    silver = lake.target(DAY, "silver")
    assert (
        raw.relative_to(lake.root).as_posix()
        == f"raw/tushare/limit_list_d/trade_date={DAY}/part-000.parquet"
    )
    assert (
        silver.relative_to(lake.root).as_posix()
        == f"silver/stock/limit_list_d/trade_date={DAY}/part-000.parquet"
    )
    work = lake.operation("test")
    work.mkdir(parents=True)
    source = work / "source.parquet"
    rows = [dict(zip(FIELDS, event("920092.BJ", swing=Decimal("7.20")), strict=True))]
    with lake.lock(DAY), lake.connect("test") as db:
        write_source(db, rows, source)
        raw_receipt = lake.publish(db, "test", DAY, "raw", baseline=None, source=source)
        source.unlink()
        assert lake.publish(db, "test", DAY, "raw", baseline=None) == raw_receipt
        receipt = lake.publish(db, "test", DAY, "silver", baseline=None)
        assert "goldenshare/raw_sha256" not in materialization_metadata(
            raw, raw_receipt
        )
        assert materialization_metadata(silver, receipt)[
            "goldenshare/raw_sha256"
        ] == fingerprint(raw)
        assert read_partition(db, raw).project(
            "trade_date, ts_code, limit_amount, swing"
        ).fetchone() == (
            "20261202",
            "920092.BJ",
            None,
            Decimal("7.2000"),
        )
        assert read_partition(db, silver).project(
            "trade_date, limit_amount, swing"
        ).fetchone() == (
            date(2026, 12, 2),
            None,
            Decimal("7.2000"),
        )
        assert lake.audit(db, DAY, "silver") == {
            "rows": 1,
            "up": 0,
            "down": 0,
            "broken": 1,
        }
        good = fingerprint(silver)
        corrupted = work / "bad.parquet"
        read_partition(db, silver).project(
            "* REPLACE (0::DECIMAL(12,4) AS swing)"
        ).write_parquet(str(corrupted))
        with pytest.raises(LimitListError, match="字段值不一致"):
            lake.audit(db, DAY, "silver", path=corrupted)
        assert fingerprint(silver) == good


def test_zero_and_unexpected_existing_target_cannot_publish(lake):
    work = lake.operation("test")
    work.mkdir(parents=True)
    source = work / "zero.parquet"
    with lake.lock(DAY), lake.connect("test") as db:
        write_source(db, [], source)
        with pytest.raises(LimitListError, match="行数错误"):
            lake.publish(db, "test", DAY, "raw", baseline=None, source=source)
        assert not lake.target(DAY, "raw").exists()
        assert not lake.checkpoint("test", DAY, "raw").exists()
        target = lake.target(DAY, "raw")
        target.parent.mkdir(parents=True)
        target.write_bytes(b"external")
        with pytest.raises(LimitListError, match="目标文件已变更"):
            lake.publish(db, "test", DAY, "raw", baseline=None, source=source)
        assert target.read_bytes() == b"external"


def test_definition_and_registry_have_the_same_contract():
    assets = raw_tushare_limit_list_d, silver_limit_list_d
    assert (
        raw_tushare_limit_list_d.key
        in silver_limit_list_d.asset_deps[silver_limit_list_d.key]
    )
    for asset in assets:
        key = asset.key
        assert asset.partitions_def == cn_a_stock_trade_days
        assert (
            tuple(
                col.name
                for col in asset.metadata_by_key[key][
                    "dagster/column_schema"
                ].schema.columns
            )
            == FIELDS
        )
        item = next(
            item
            for item in LAKE_ASSET_CATALOG
            if item.asset_key == key.to_user_string()
        )
        assert item.blocking_check_names == (
            f"{key.to_user_string()}_partition_contract_check",
        )


@pytest.fixture()
def daily_job(lake):
    definitions = dg.Definitions(
        assets=[
            dg.AssetSpec("silver_trade_calendar"),
            raw_tushare_limit_list_d,
            silver_limit_list_d,
        ],
        asset_checks=[
            raw_tushare_limit_list_d_partition_contract_check,
            silver_limit_list_d_partition_contract_check,
        ],
        jobs=[raw_limit_list_d_update_job],
        sensors=[raw_limit_list_d_update_job_sensor],
        resources={
            "lake_root": LakeRootResource(root_path=str(lake.root)),
            "duckdb": DuckDBResource(),
        },
    )
    dg.Definitions.validate_loadable(definitions)
    return definitions.resolve_job_def("raw_limit_list_d_update_job")


def test_job_resolves_with_both_checks_and_only_the_intended_assets(daily_job):
    assert {node.name for node in daily_job.graph.node_defs} == {
        "raw_tushare_limit_list_d",
        "silver_limit_list_d",
        "raw_tushare_limit_list_d_raw_tushare_limit_list_d_partition_contract_check",
        "silver_limit_list_d_silver_limit_list_d_partition_contract_check",
    }


@pytest.mark.usefixtures("isolated_hierarchy_duckdb")
def test_daily_job_records_raw_input_and_both_checks_for_report(
    tmp_path, lake, daily_job, monkeypatch
):
    # Fake one source page and an open day. Exercise both publishers, checks and the reader.
    for name in ("raw", "silver", "gold", "_tmp"):
        (lake.root / name).mkdir(parents=True)
    monkeypatch.setattr(assets, "is_sse_open_day", lambda *_: True)
    downloader, calls, _, _ = build(
        lambda *_: [event("920092.BJ", "U")], definition=LIMIT_LIST_D_CONTRACT
    )
    monkeypatch.setattr(
        assets,
        "download_day",
        partial(assets.download_day, downloader_factory=lambda: downloader),
    )
    day = date.fromisoformat(DAY)
    raw, silver = "raw_tushare_limit_list_d", "silver_limit_list_d"
    selected = tuple(
        t for t in targets_for_day(day, {day: True}) if t.asset_key in (raw, silver)
    )
    with dg.DagsterInstance.local_temp(
        str(tmp_path), overrides={"telemetry": {"enabled": False}}
    ) as instance:
        instance.add_dynamic_partitions(cn_a_stock_trade_days.name, [DAY])
        assert daily_job.execute_in_process(
            instance=instance, partition_key=DAY
        ).success
        now = datetime.now(SHANGHAI)
        evidence = load_evidence(instance, selected, day, now)
        fields = metadata(evidence[silver].materialization.asset_materialization)
        assert len(calls) == 1
        assert fields["raw_sha256"] == fingerprint(lake.target(DAY, "raw"))
        report = make_summary(day, now, selected, evidence)
        assert report["summary"]["complete"] == 2
        for row in report["rows"]:
            assert (
                "涨停 1 条、跌停 0 条、炸板 0 条"
                in row["completeness"]["reason"]["message"]
            )
