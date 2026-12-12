"""Check the classification file recorded by this run's materialization."""

import dagster as dg
from duckdb import Error as DuckDBError

from orchestrator.defs.assets.dc_concept_classification import (
    DC_CONCEPT_CLASSIFICATION_JOB,
    silver_dc_concept_classification,
)
from orchestrator.defs.io.dc_concept_classification_publication import (
    check_published_classification,
    classification_snapshot_schema,
)
from orchestrator.defs.paths import silver_dc_concept_classification_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.metadata import (
    OBSERVED_COLUMNS_METADATA_KEY,
    CheckScope,
    build_check_metadata,
)
from orchestrator.seeds.board.eastmoney_dc_concept_classification import (
    classification_version,
    industry_tag_metadata,
)


@dg.asset_check(asset=silver_dc_concept_classification, blocking=True)
def silver_dc_concept_classification_core_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
) -> dg.AssetCheckResult:
    target = silver_dc_concept_classification_path(lake_root.root())
    try:
        if context.run.job_name != DC_CONCEPT_CLASSIFICATION_JOB:
            raise ValueError("板块映射核心检查须与完整更新作业一起运行")
        events = context.instance.get_records_for_run(
            context.run.run_id,
            of_type=dg.DagsterEventType.ASSET_MATERIALIZATION,
            limit=2,
        )
        if len(events.records) != 1:
            raise ValueError("本次更新作业必须有且只有一条板块映射物化记录")
        materialization = events.records[0].event_log_entry.asset_materialization
        if (
            materialization is None
            or materialization.asset_key != silver_dc_concept_classification.key
        ):
            raise ValueError("本次更新作业缺少板块映射物化记录")
        metadata = materialization.metadata
        version = classification_version(metadata["goldenshare/baseline_version"].value)
        file_sha256 = metadata["goldenshare/target_file_sha256"].value
        observed_columns = [
            column.name for column in classification_snapshot_schema(version)
        ]
        tags_metadata = industry_tag_metadata(version)
        if (
            metadata["dagster/uri"].value != str(target)
            or metadata["goldenshare/content_sha256"].value != version.content_sha256
            or metadata["goldenshare/code_reference_trade_date"].value
            != version.reference_date.isoformat()
            or metadata[OBSERVED_COLUMNS_METADATA_KEY].value != observed_columns
            or any(
                metadata[f"goldenshare/{key}"].value != value
                for key, value in tags_metadata.items()
            )
        ):
            raise ValueError("本次物化记录与批准版本或正式板块映射路径不符")
        check_published_classification(
            lake_root.root(), context.run.run_id, version, file_sha256
        )
    except (KeyError, OSError, ValueError, DuckDBError) as error:
        return dg.AssetCheckResult(
            passed=False,
            severity=dg.AssetCheckSeverity.ERROR,
            metadata=build_check_metadata(
                check_scope=CheckScope.RECONCILIATION,
                file_path=target,
                extra_metadata={
                    "reason": str(error)[:240],
                    "next_action": "核对失败原因后，使用同一批准版本重新提交完整更新作业。",
                },
            ),
        )
    return dg.AssetCheckResult(
        passed=True,
        metadata=build_check_metadata(
            check_scope=CheckScope.RECONCILIATION,
            checked_row_count=version.row_count,
            file_path=target,
            extra_metadata={
                "baseline_version": version.version,
                "code_reference_trade_date": version.reference_date.isoformat(),
                "board_type_counts": dict(version.type_counts),
                "content_sha256": version.content_sha256,
                "target_file_sha256": file_sha256,
                OBSERVED_COLUMNS_METADATA_KEY: observed_columns,
                **tags_metadata,
            },
        ),
    )
