from datetime import date
from decimal import Decimal

import dagster as dg
import pytest

from orchestrator.defs.assets.limit_list_d import (
    raw_tushare_limit_list_d,
    silver_limit_list_d,
)
from orchestrator.defs.catalog.lake_assets import LAKE_ASSET_CATALOG
from orchestrator.defs.checks.limit_list_d_checks import (
    raw_tushare_limit_list_d_partition_contract_check,
    silver_limit_list_d_partition_contract_check,
)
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
from tests.test_limit_list_d_contract import DAY, FIELDS, event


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
        lake.publish(db, "test", DAY, "silver", baseline=None)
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


def test_job_resolves_with_both_checks_and_only_the_intended_assets(tmp_path):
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
            "lake_root": LakeRootResource(root_path=str(tmp_path)),
            "duckdb": DuckDBResource(),
        },
    )
    dg.Definitions.validate_loadable(definitions)
    job = definitions.resolve_job_def("raw_limit_list_d_update_job")
    assert {node.name for node in job.graph.node_defs} == {
        "raw_tushare_limit_list_d",
        "silver_limit_list_d",
        "raw_tushare_limit_list_d_raw_tushare_limit_list_d_partition_contract_check",
        "silver_limit_list_d_silver_limit_list_d_partition_contract_check",
    }
