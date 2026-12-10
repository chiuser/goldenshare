"""The single manual job for board classification publication and verification."""

import dagster as dg

from orchestrator.defs.assets.dc_concept_classification import (
    DC_CONCEPT_CLASSIFICATION_JOB,
    silver_dc_concept_classification,
)

silver_dc_concept_classification_update_job = dg.define_asset_job(
    name=DC_CONCEPT_CLASSIFICATION_JOB,
    selection=(
        dg.AssetSelection.assets(silver_dc_concept_classification)
        | dg.AssetSelection.checks_for_assets(silver_dc_concept_classification)
    ),
    description="手动发布批准的东方财富板块映射版本，并核对本次物化的正式文件。",
)
