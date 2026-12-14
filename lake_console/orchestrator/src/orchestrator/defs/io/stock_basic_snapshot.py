"""Publish the three stock snapshots using the existing per-file receipt."""

from datetime import datetime
from zoneinfo import ZoneInfo

from orchestrator.defs.checks.daily_audit_coverage import snapshot_comparison
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.stock_period_raw import file_digest
from orchestrator.defs.io.stock_silver_publication import publish_stock_silver_file
from orchestrator.defs.run_contracts.stock_basic import (
    AFTERNOON,
    CLOSE_REFRESH,
    DAY_KEY,
    SOURCE_KEY,
    STAGE_KEY,
)


def publish_snapshot(context, root, asset, *, build, validate, raw_path=None):
    cfg = context.op_config
    stage = cfg["stage"]
    day = cfg["trade_date"]
    if stage != "manual":
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        if day != now.date().isoformat() or (stage == AFTERNOON) != (
            now.time() >= CLOSE_REFRESH
        ):
            raise ValueError("股票基础信息作业已不在本次交易日的更新时段")
    source = file_digest(raw_path) if raw_path else None
    if raw_path and stage != "manual" and cfg["raw_sha256"] != source:
        raise ValueError("股票基础信息已更新，不能用另一版原始文件发布")
    result = publish_stock_silver_file(
        lake_root=root,
        asset=asset,
        partition=None,
        operation_id=context.run.root_run_id or context.run_id,
        source_paths=(raw_path,) if raw_path else (),
        build=build,
        validate=validate,
    )
    return result, {
        STAGE_KEY: stage,
        DAY_KEY: day,
        SOURCE_KEY: source or result["sha256"],
    }


def publish_projection(context, root, asset, connection, raw_path):
    def build(candidate):
        connection.execute(
            copy_query_to_parquet("SELECT * FROM expected_snapshot", candidate)
        )
        comparison = snapshot_comparison(
            connection, "SELECT * FROM expected_snapshot", candidate, ("*",)
        )
        if not comparison or comparison["status"] != "complete":
            raise ValueError("股票基础信息候选文件与原始数据转换结果不一致")
        return comparison

    def validate(candidate):
        rows, codes = connection.execute(
            f"SELECT count(*), count(DISTINCT ts_code) FROM {read_parquet(candidate, hive_partitioning=False)}"
        ).fetchone()
        if not rows or rows != codes:
            raise ValueError("股票快照为空或证券代码缺失、重复")

    return publish_snapshot(
        context, root, asset, build=build, validate=validate, raw_path=raw_path
    )
