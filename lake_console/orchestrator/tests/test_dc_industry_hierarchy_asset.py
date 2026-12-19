import fcntl
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dagster as dg
import duckdb
import pytest

from orchestrator.defs.assets.dc_industry_hierarchy import (
    DcIndustryHierarchyValidationError,
    audit_dc_industry_hierarchy_reference,
    build_dc_industry_hierarchy_select_sql,
    load_dc_industry_hierarchy_reference,
    silver_dc_industry_hierarchy,
    write_silver_dc_industry_hierarchy_snapshot,
)
from orchestrator.defs.catalog import (
    PartitionModel,
    get_lake_asset_catalog_entry,
)
from orchestrator.defs.checks.dc_industry_hierarchy_checks import (
    silver_dc_industry_hierarchy_core_check,
)
from orchestrator.defs.jobs.dc_industry_hierarchy import (
    silver_dc_industry_hierarchy_update_job,
)
from orchestrator.defs.paths import (
    silver_dc_index_path,
    silver_dc_industry_hierarchy_path,
)
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.configs import (
    build_silver_dc_industry_hierarchy_update_job_run_config,
)
from orchestrator.defs.run_contracts.metadata import SourceSystem
from orchestrator.seeds.board.eastmoney_dc_industry_hierarchy import (
    load_eastmoney_dc_industry_hierarchy_seed,
)

REFERENCE_TRADE_DATE = "2026-12-17"
REFERENCE_LEVEL_NAME_BY_INDUSTRY_LEVEL = {
    1: "东财一级行业",
    2: "东财二级行业",
    3: "东财三级行业",
}


def _write_reference(
    root: Path,
    *,
    trade_date: str = REFERENCE_TRADE_DATE,
    missing_node_path: str | None = None,
    duplicate_first_node: bool = False,
    invalid_code: bool = False,
    duplicate_code: bool = False,
) -> None:
    path = silver_dc_index_path(root, trade_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = load_eastmoney_dc_industry_hierarchy_seed()
    # The 12/17 dc_index sample fixes this path. Other BK codes are synthetic.
    codes = {"非银金融": "BK1203.DC", "多元金融": "BK0738.DC", "其他多元金融": "BK1362.DC"}
    rows = [
        (
            "BAD" if invalid_code and index == 1 else codes.get(row.name, f"BK{index:04d}.DC"),
            row.name,
            "行业板块",
            REFERENCE_LEVEL_NAME_BY_INDUSTRY_LEVEL[row.industry_level],
        )
        for index, row in enumerate(seed.rows, start=1)
        if row.node_path != missing_node_path
    ]
    if trade_date == "2026-12-16":
        rows = [
            ("BK1318.DC", "光伏主材", "行业板块", "东财三级行业") if row[0] == "BK1362.DC" else row
            for row in rows
        ]
    if duplicate_code:
        rows[1] = (rows[0][0], *rows[1][1:])
    if duplicate_first_node:
        rows.append(("BK9999.DC", rows[0][1], "行业板块", rows[0][3]))

    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE reference_rows(ts_code VARCHAR, name VARCHAR, idx_type VARCHAR, level VARCHAR)"
    )
    connection.executemany("INSERT INTO reference_rows VALUES (?, ?, ?, ?)", rows)
    connection.execute(f"COPY reference_rows TO '{path}' (FORMAT PARQUET)")
    connection.close()


def _definitions(root: Path) -> dg.Definitions:
    return dg.Definitions(
        assets=[silver_dc_industry_hierarchy],
        asset_checks=[silver_dc_industry_hierarchy_core_check],
        jobs=[silver_dc_industry_hierarchy_update_job],
        resources={
            "lake_root": LakeRootResource(root_path=str(root)),
            "duckdb": DuckDBResource(),
        },
    )


@pytest.mark.usefixtures("isolated_hierarchy_duckdb")
class DcIndustryHierarchyAssetTests(unittest.TestCase):
    def test_asset_check_and_catalog_share_the_manual_full_snapshot_contract(self) -> None:
        entry = get_lake_asset_catalog_entry("silver_dc_industry_hierarchy")
        self.assertIsNone(silver_dc_industry_hierarchy.partitions_def)
        self.assertEqual(entry.dataset_id, "dc_industry_hierarchy")
        self.assertEqual(entry.source_system, SourceSystem.SEED)
        self.assertEqual(
            entry.partition_model,
            PartitionModel.FULL_FILE_SILVER_DC_INDUSTRY_HIERARCHY,
        )
        self.assertEqual(
            entry.blocking_check_names,
            ("silver_dc_industry_hierarchy_core_check",),
        )
        self.assertEqual(
            {spec.name for spec in silver_dc_industry_hierarchy_core_check.check_specs},
            {"silver_dc_industry_hierarchy_core_check"},
        )

    def test_writer_builds_contract_snapshot_and_core_check_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root)
            definitions = _definitions(root)
            with patch.object(LakeRootResource, "ensure_available_for_run"):
                result = definitions.resolve_job_def(
                    "silver_dc_industry_hierarchy_update_job"
                ).execute_in_process(
                    instance=dg.DagsterInstance.ephemeral(),
                    run_config=build_silver_dc_industry_hierarchy_update_job_run_config(
                        reference_trade_date=REFERENCE_TRADE_DATE,
                    ),
                    raise_on_error=True,
                )

            target_path = silver_dc_industry_hierarchy_path(root)
            self.assertTrue(result.success)
            self.assertTrue(target_path.is_file())
            directory = root.parent / "data_lake_staging/dc_industry_hierarchy" / f"run_id={result.run_id}"
            state = json.loads((directory / "publication.json").read_text())
            self.assertEqual(state["phase"], "published")
            self.assertEqual(state["candidate_sha256"], hashlib.sha256(target_path.read_bytes()).hexdigest())
            self.assertFalse((directory / "candidate.parquet").exists())
            connection = duckdb.connect()
            row_count = connection.execute(
                f"SELECT count(*) FROM read_parquet('{target_path}', hive_partitioning=false)"
            ).fetchone()[0]
            level_counts = dict(
                connection.execute(
                    f"SELECT industry_level, count(*) FROM read_parquet('{target_path}', hive_partitioning=false) GROUP BY industry_level"
                ).fetchall()
            )
            column_names = [
                row[0]
                for row in connection.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{target_path}', hive_partitioning=false)"
                ).fetchall()
            ]
            node = connection.execute(
                f"SELECT name, parent_ts_code, root_ts_code, hierarchy_path, display_order, "
                f"baseline_version, source_received_date::VARCHAR, code_reference_trade_date::VARCHAR "
                f"FROM read_parquet('{target_path}', hive_partitioning=false) WHERE ts_code='BK1362.DC'"
            ).fetchone()
            connection.close()
            self.assertEqual(node, (
                "其他多元金融", "BK0738.DC", "BK1203.DC", "非银金融 > 多元金融 > 其他多元金融",
                327, "eastmoney_dc_industry_hierarchy.cn_a.v2", "2026-08-02", "2026-12-17",
            ))
            self.assertEqual(row_count, 495)
            self.assertEqual(level_counts, {1: 31, 2: 128, 3: 336})
            self.assertEqual(
                column_names,
                [
                    "ts_code",
                    "name",
                    "industry_level",
                    "industry_level_name",
                    "parent_ts_code",
                    "parent_name",
                    "root_ts_code",
                    "root_name",
                    "hierarchy_path",
                    "is_leaf",
                    "display_order",
                    "baseline_version",
                    "source_received_date",
                    "code_reference_trade_date",
                ],
            )
            check_events = [
                event.event_specific_data
                for event in result.all_events
                if event.event_type == dg.DagsterEventType.ASSET_CHECK_EVALUATION
            ]
            self.assertEqual(len(check_events), 1)
            self.assertTrue(check_events[0].passed)

    def test_asset_without_its_manual_job_or_blocking_check_cannot_publish(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir, dg.DagsterInstance.ephemeral() as instance:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root)
            definitions = _definitions(root)
            config = build_silver_dc_industry_hierarchy_update_job_run_config(
                reference_trade_date=REFERENCE_TRADE_DATE,
            )
            with patch.object(LakeRootResource, "ensure_available_for_run") as availability:
                for job in (
                    definitions.resolve_implicit_global_asset_job_def(),
                    definitions.resolve_job_def(silver_dc_industry_hierarchy_update_job.name),
                ):
                    result = job.execute_in_process(
                        instance=instance, run_config=config, raise_on_error=False,
                        op_selection=["silver_dc_industry_hierarchy"],
                    )
                    self.assertFalse(result.success)
                    self.assertFalse(result.get_asset_materialization_events())
                    self.assertIn("完整手动作业", str(result.failure_data_for_node(
                        "silver_dc_industry_hierarchy"
                    ).error))
                availability.assert_not_called()
            self.assertFalse(silver_dc_industry_hierarchy_path(root).exists())

    def test_reference_audit_rejects_missing_seed_node_without_replacing_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            missing_node = load_eastmoney_dc_industry_hierarchy_seed().rows[-1].node_path
            _write_reference(root, missing_node_path=missing_node)
            target_path = silver_dc_industry_hierarchy_path(root)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(b"existing snapshot must remain")

            with self.assertRaisesRegex(DcIndustryHierarchyValidationError, "level_counts"):
                write_silver_dc_industry_hierarchy_snapshot(
                    run_id="missing",
                    lake_root_path=root,
                    duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE,
                )

            self.assertEqual(target_path.read_bytes(), b"existing snapshot must remain")

    def test_reference_loader_rejects_duplicate_level_name_and_invalid_bk_code(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root, duplicate_first_node=True)
            with self.assertRaisesRegex(DcIndustryHierarchyValidationError, "duplicate_level_name_count"):
                load_dc_industry_hierarchy_reference(
                    lake_root_path=root,
                    duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE,
                )

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root, invalid_code=True)
            with self.assertRaisesRegex(DcIndustryHierarchyValidationError, "invalid_count"):
                load_dc_industry_hierarchy_reference(
                    lake_root_path=root,
                    duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE,
                )

    def test_duplicate_bk_even_with_distinct_names_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            _write_reference(root, duplicate_code=True)
            with self.assertRaisesRegex(DcIndustryHierarchyValidationError, "duplicate_code_count=1"):
                load_dc_industry_hierarchy_reference(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE,
                )

    def test_same_count_dec_16_reference_cannot_replace_the_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root, trade_date="2026-12-16")
            target = silver_dc_industry_hierarchy_path(root)
            target.parent.mkdir(parents=True)
            target.write_bytes(b"known good snapshot")
            with self.assertRaisesRegex(DcIndustryHierarchyValidationError, "其他多元金融.*光伏主材"):
                write_silver_dc_industry_hierarchy_snapshot(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date="2026-12-16", run_id="dec16",
                )
            self.assertEqual(target.read_bytes(), b"known good snapshot")

    def test_invalid_parent_in_candidate_is_rejected_before_promotion(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root)
            target = silver_dc_industry_hierarchy_path(root)
            target.parent.mkdir(parents=True)
            target.write_bytes(b"known good snapshot")

            def broken_parent(*, reference):
                query = build_dc_industry_hierarchy_select_sql(reference=reference)
                return (
                    "SELECT * REPLACE (CASE WHEN ts_code='BK1362.DC' THEN 'BK9999.DC' "
                    f"ELSE parent_ts_code END AS parent_ts_code) FROM ({query})"
                )

            with (
                patch(
                    "orchestrator.defs.assets.dc_industry_hierarchy.build_dc_industry_hierarchy_select_sql",
                    side_effect=broken_parent,
                ),
                self.assertRaisesRegex(DcIndustryHierarchyValidationError, "invalid_parent_count"),
            ):
                write_silver_dc_industry_hierarchy_snapshot(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE, run_id="broken",
                )
            self.assertEqual(target.read_bytes(), b"known good snapshot")

    def test_cross_device_or_concurrent_writer_cannot_publish(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            staging = root.parent / "data_lake_staging"
            family = staging / "dc_industry_hierarchy"
            family.mkdir(parents=True)
            _write_reference(root)
            stat = Path.stat

            def other_device(path, **kwargs):
                info = stat(path, **kwargs)
                if path == staging:
                    return os.stat_result((*info[:2], info.st_dev + 1, *info[3:]))
                return info

            with (
                patch.object(Path, "stat", other_device),
                self.assertRaisesRegex(DcIndustryHierarchyValidationError, "同一文件系统"),
            ):
                write_silver_dc_industry_hierarchy_snapshot(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE, run_id="cross",
                )
            descriptor = os.open(family, os.O_RDONLY)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    write_silver_dc_industry_hierarchy_snapshot(
                        lake_root_path=root, duckdb_resource=DuckDBResource(),
                        reference_trade_date=REFERENCE_TRADE_DATE, run_id="concurrent",
                    )
            finally:
                os.close(descriptor)
            self.assertEqual(list(family.iterdir()), [])
            self.assertFalse(silver_dc_industry_hierarchy_path(root).exists())

    def test_promote_failure_keeps_target_and_staged_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            staging = root.parent / "data_lake_staging"
            staging.mkdir()
            _write_reference(root)
            target = silver_dc_industry_hierarchy_path(root)
            target.parent.mkdir(parents=True)
            target.write_bytes(b"known good snapshot")
            replace = os.replace

            def fail_target_only(source, destination):
                if destination == target:
                    raise OSError("promote failed")
                replace(source, destination)

            with (
                patch("os.replace", side_effect=fail_target_only),
                self.assertRaisesRegex(OSError, "promote failed"),
            ):
                write_silver_dc_industry_hierarchy_snapshot(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE, run_id="failed",
                )
            self.assertEqual(target.read_bytes(), b"known good snapshot")
            self.assertEqual(list(target.parent.iterdir()), [target])
            directory = staging / "dc_industry_hierarchy/run_id=failed"
            state = json.loads((directory / "publication.json").read_text())
            self.assertEqual(state["phase"], "prepared")
            self.assertEqual(state["candidate_sha256"], hashlib.sha256(
                (directory / "candidate.parquet").read_bytes()
            ).hexdigest())

    def test_interruption_after_replace_retries_without_replacing_identical_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            staging = root.parent / "data_lake_staging"
            staging.mkdir()
            _write_reference(root)
            target = silver_dc_industry_hierarchy_path(root)
            replace = os.replace

            def interrupt(source, destination):
                replace(source, destination)
                if destination == target:
                    raise OSError("interrupted")

            with (
                patch("os.replace", side_effect=interrupt),
                self.assertRaisesRegex(OSError, "interrupted"),
            ):
                write_silver_dc_industry_hierarchy_snapshot(
                    lake_root_path=root, duckdb_resource=DuckDBResource(),
                    reference_trade_date=REFERENCE_TRADE_DATE, run_id="first",
                )
            identity = target.stat().st_ino
            retry = write_silver_dc_industry_hierarchy_snapshot(
                lake_root_path=root, duckdb_resource=DuckDBResource(),
                reference_trade_date=REFERENCE_TRADE_DATE, run_id="retry",
            )
            self.assertFalse(retry.written)
            self.assertEqual(target.stat().st_ino, identity)
            for run, phase in (("first", "prepared"), ("retry", "verified_existing")):
                checkpoint = staging / f"dc_industry_hierarchy/run_id={run}/publication.json"
                state = json.loads(checkpoint.read_text())
                self.assertEqual(state["phase"], phase)
                self.assertEqual(state["reference_trade_date"], REFERENCE_TRADE_DATE)
                self.assertEqual(state["baseline_version"], "eastmoney_dc_industry_hierarchy.cn_a.v2")
                self.assertEqual(state["candidate_sha256"], hashlib.sha256(target.read_bytes()).hexdigest())

    def test_reference_audit_is_two_way_on_the_valid_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve() / "data_lake"
            (root.parent / "data_lake_staging").mkdir()
            _write_reference(root)
            reference = load_dc_industry_hierarchy_reference(
                lake_root_path=root,
                duckdb_resource=DuckDBResource(),
                reference_trade_date=REFERENCE_TRADE_DATE,
            )
            audit = audit_dc_industry_hierarchy_reference(
                duckdb_resource=DuckDBResource(),
                reference=reference,
            )
            self.assertEqual(audit.missing_seed_node_count, 0)
            self.assertEqual(audit.extra_reference_node_count, 0)


if __name__ == "__main__":
    unittest.main()
