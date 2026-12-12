"""Manual Silver snapshot of the approved Eastmoney board classification."""

import dagster as dg

from orchestrator.defs.io.dc_concept_classification_publication import (
    classification_snapshot_schema,
    publish_classification_snapshot,
)
from orchestrator.defs.paths import (
    PATH_TEMPLATE_LAKE_ROOT,
    lake_path_template,
    silver_dc_concept_classification_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.asset_column_schemas import (
    SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA,
)
from orchestrator.defs.run_contracts.asset_tags import (
    AssetLayer,
    DataDomain,
    build_asset_tags,
)
from orchestrator.defs.run_contracts.metadata import (
    SourceSystem,
    build_asset_definition_metadata,
    build_materialization_metadata,
)
from orchestrator.seeds.board.eastmoney_dc_concept_classification import (
    classification_version,
    industry_tag_metadata,
)

DC_CONCEPT_CLASSIFICATION_JOB = "silver_dc_concept_classification_update_job"
DC_CONCEPT_CLASSIFICATION_CHECK_OP = (
    "silver_dc_concept_classification_silver_dc_concept_classification_core_check"
)


class DcConceptClassificationConfig(dg.Config):
    baseline_version: str


@dg.asset(
    group_name="board",
    tags=build_asset_tags(layer=AssetLayer.SILVER, data_domain=DataDomain.BASIC_DATA),
    metadata=build_asset_definition_metadata(
        dataset_id="dc_concept_classification",
        source_system=SourceSystem.SEED,
        data_contract="eastmoney_dc_concept_classification_full_snapshot",
        column_schema=SILVER_DC_CONCEPT_CLASSIFICATION_SCHEMA,
        path_template=lake_path_template(
            silver_dc_concept_classification_path(PATH_TEMPLATE_LAKE_ROOT)
        ),
        extra_metadata={"code_reference_asset": "silver_dc_index"},
    ),
    description="按批准版本维护东方财富概念、风格与特殊板块映射及概念行业标签。",
)
def silver_dc_concept_classification(
    context: dg.AssetExecutionContext,
    config: DcConceptClassificationConfig,
    lake_root: LakeRootResource,
) -> dg.MaterializeResult:
    selected_steps = context.run.step_keys_to_execute
    if (
        context.job_name != DC_CONCEPT_CLASSIFICATION_JOB
        or not context.job_def.has_node_named(DC_CONCEPT_CLASSIFICATION_CHECK_OP)
        or (
            selected_steps is not None
            and DC_CONCEPT_CLASSIFICATION_CHECK_OP not in selected_steps
        )
    ):
        raise ValueError(
            f"东方财富板块映射必须通过完整作业 {DC_CONCEPT_CLASSIFICATION_JOB} 更新"
        )

    version = classification_version(config.baseline_version)
    result = publish_classification_snapshot(
        lake_root.root(), context.run.run_id, version
    )
    return dg.MaterializeResult(
        metadata=build_materialization_metadata(
            uri=result.target_path,
            row_count=version.row_count,
            observed_columns=[
                column.name for column in classification_snapshot_schema(version)
            ],
            extra_metadata={
                "baseline_version": version.version,
                "code_reference_trade_date": version.reference_date.isoformat(),
                "code_reference_file_path": str(result.reference_path),
                "code_reference_row_count": version.row_count,
                "code_reference_sha256": version.reference_sha256,
                "code_reference_file_sha256": result.reference_file_sha256,
                "board_type_counts": dict(version.type_counts),
                "content_sha256": version.content_sha256,
                "target_file_sha256": result.target_file_sha256,
                "result_status": "published" if result.written else "verified_existing",
                **industry_tag_metadata(version),
            },
        )
    )
