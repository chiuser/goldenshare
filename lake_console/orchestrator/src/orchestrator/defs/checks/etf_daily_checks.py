"""Raw and Silver checks for ETF daily source datasets."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import dagster as dg

from orchestrator.defs.asset_guards.etf_adj_factor_history import (
    FactorHistoryAudit,
    FactorMaterializationEvidence,
    audit_factor_history,
    load_factor_history_evidence,
    needs_factor_history,
)
from orchestrator.defs.asset_guards.etf_adj_factor_history_completion import (
    CompletionBasicCache,
    PreparedCompletionBasic,
    audit_completed_target,
    require_prepared_basic,
)
from orchestrator.defs.assets.etf_daily import (
    raw_tushare_fund_adj,
    raw_tushare_fund_daily,
    silver_etf_adj_factor,
    silver_etf_daily,
)
from orchestrator.defs.confirmed_business_facts import (
    CONFIRMED_FACTS_READ_FAILED,
    ConfirmedFactsError,
    FactRevision,
    FactType,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.fund_daily_coverage import evaluate_fund_daily_coverage
from orchestrator.defs.io.etf_daily_raw_writer import (
    FUND_ADJ_RAW_SPEC,
    FUND_DAILY_RAW_SPEC,
    EtfDailyRawAudit,
    EtfDailyRawSpec,
    audit_etf_daily_raw_relation,
)
from orchestrator.defs.io.etf_daily_silver_writer import (
    FUND_ADJ_SILVER_SPEC,
    FUND_DAILY_SILVER_SPEC,
    EtfDailyCoverageAudit,
    EtfDailyDomainAudit,
    EtfDailySilverAudit,
    EtfDailySilverSpec,
    EtfDailySourceFilterAudit,
    EtfDailySourceParityAudit,
    audit_etf_daily_basic_coverage,
    audit_etf_daily_domain,
    audit_etf_daily_silver_relation,
    audit_etf_daily_source_filter,
    audit_etf_daily_source_parity,
    validate_etf_daily_basic_reference,
)
from orchestrator.defs.partitions import cn_a_etf_mins_trade_days
from orchestrator.defs.resources import (
    ConfirmedBusinessFactsResource,
    DuckDBResource,
    LakeRootResource,
)
from orchestrator.defs.run_contracts.etf_basic import (
    EtfBasicSilverSnapshotReference,
)
from orchestrator.defs.run_contracts.etf_daily import (
    ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT,
    ETF_FACTOR_COMPLETION_METADATA_KEY,
    FUND_DAILY_COVERAGE_VERIFICATION,
    RAW_FUND_ADJ_CHECKS,
    RAW_FUND_DAILY_CHECKS,
    SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS,
    SILVER_ETF_DAILY_BLOCKING_CHECKS,
    SILVER_ETF_DAILY_COVERAGE_CHECK,
    EtfFactorCompletionPlan,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    build_check_metadata,
)


@dataclass(frozen=True, slots=True)
class EtfDailyRawFileAudit:
    spec: EtfDailyRawSpec
    partition_key: str
    file_path: Path
    relation: EtfDailyRawAudit | None
    materialization_metadata: dict[str, Any] | None
    materialization_errors: tuple[str, ...]
    error_type: str | None


@dataclass(frozen=True, slots=True)
class EtfDailySilverFileAudit:
    spec: EtfDailySilverSpec
    partition_key: str
    raw_file_path: Path
    silver_file_path: Path
    basic_reference: EtfBasicSilverSnapshotReference | None
    relation: EtfDailySilverAudit | None
    source_filter: EtfDailySourceFilterAudit | None
    source_parity: EtfDailySourceParityAudit | None
    domain: EtfDailyDomainAudit | None
    coverage: EtfDailyCoverageAudit | None
    materialization_metadata: dict[str, Any] | None
    materialization_errors: tuple[str, ...]
    basic_reference_errors: tuple[str, ...]
    raw_errors: tuple[str, ...]
    error_type: str | None
    history: FactorHistoryAudit | None = None
    missing_file_paths: tuple[Path, ...] = ()
    coverage_facts: tuple[FactRevision, ...] | None = None
    confirmed_facts_read_failed: bool = False
    raw_content_hash: str | None = None
    coverage_verification: dict | None = None


def _metadata_scalar(value: Any) -> Any:
    return getattr(value, "value", value)


def _latest_materialization_metadata(
    *,
    instance: dg.DagsterInstance,
    asset_key: str,
    partition_key: str,
) -> dict[str, Any] | None:
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(asset_key),
            asset_partitions=[partition_key],
        ),
        limit=1,
    ).records
    if not records:
        return None
    materialization = records[0].asset_materialization
    if materialization is None:
        return None
    return {
        key: _metadata_scalar(value) for key, value in materialization.metadata.items()
    }


def _integer_metadata(metadata: dict[str, Any] | None, key: str) -> int | None:
    if metadata is None:
        return None
    value = metadata.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _materialization_errors(
    *,
    metadata: dict[str, Any] | None,
    relation: EtfDailyRawAudit | None,
) -> tuple[str, ...]:
    if metadata is None:
        return ("materialization_missing",)
    errors: list[str] = []
    expected_counts = {
        "goldenshare/source_row_count": _integer_metadata(
            metadata, "goldenshare/source_row_count"
        ),
        "goldenshare/normalized_row_count": _integer_metadata(
            metadata, "goldenshare/normalized_row_count"
        ),
        "goldenshare/written_row_count": _integer_metadata(
            metadata, "goldenshare/written_row_count"
        ),
    }
    if any(value is None for value in expected_counts.values()):
        errors.append("materialization_row_counts_missing")
    elif relation is not None and any(
        value != relation.row_count for value in expected_counts.values()
    ):
        errors.append("materialization_row_counts_mismatch")
    return tuple(errors)


def audit_etf_daily_raw_partition(
    *,
    instance: dg.DagsterInstance,
    lake_root_path: Path,
    duckdb_resource: DuckDBResource,
    spec: EtfDailyRawSpec,
    partition_key: str,
) -> EtfDailyRawFileAudit:
    file_path = spec.target_path_builder(lake_root_path, partition_key)
    metadata = _latest_materialization_metadata(
        instance=instance,
        asset_key=spec.asset_key,
        partition_key=partition_key,
    )
    if not file_path.is_file():
        return EtfDailyRawFileAudit(
            spec=spec,
            partition_key=partition_key,
            file_path=file_path,
            relation=None,
            materialization_metadata=metadata,
            materialization_errors=_materialization_errors(
                metadata=metadata,
                relation=None,
            ),
            error_type="file_missing",
        )
    source_count = _integer_metadata(
        metadata,
        "goldenshare/source_row_count",
    )
    try:
        with duckdb_resource.connect() as connection:
            relation = audit_etf_daily_raw_relation(
                connection,
                relation_sql=read_parquet(file_path, hive_partitioning=False),
                spec=spec,
                partition_key=partition_key,
                expected_source_row_count=source_count,
            )
    except Exception as error:  # noqa: BLE001 - checks report corrupt files.
        return EtfDailyRawFileAudit(
            spec=spec,
            partition_key=partition_key,
            file_path=file_path,
            relation=None,
            materialization_metadata=metadata,
            materialization_errors=_materialization_errors(
                metadata=metadata,
                relation=None,
            ),
            error_type=type(error).__name__,
        )
    return EtfDailyRawFileAudit(
        spec=spec,
        partition_key=partition_key,
        file_path=file_path,
        relation=relation,
        materialization_metadata=metadata,
        materialization_errors=_materialization_errors(
            metadata=metadata,
            relation=relation,
        ),
        error_type=None,
    )


def _basic_reference_from_metadata(
    metadata: dict[str, Any] | None,
) -> tuple[EtfBasicSilverSnapshotReference | None, tuple[str, ...]]:
    if metadata is None:
        return None, ("materialization_missing",)
    value = metadata.get("goldenshare/basic_reference")
    if not isinstance(value, Mapping):
        return None, ("basic_reference_metadata_missing",)
    try:
        reference = EtfBasicSilverSnapshotReference.model_validate(dict(value))
        return reference.validate_contract(), ()
    except (TypeError, ValueError) as error:
        return None, (f"basic_reference_metadata_{type(error).__name__}",)


def _silver_materialization_errors(
    *,
    metadata: dict[str, Any] | None,
    relation: EtfDailySilverAudit | None,
    parity: EtfDailySourceParityAudit | None,
    reference: EtfBasicSilverSnapshotReference | None,
) -> tuple[str, ...]:
    if metadata is None:
        return ("materialization_missing",)
    errors: list[str] = []
    expected_integer_values = {
        "dagster/row_count": relation.row_count if relation is not None else None,
        "goldenshare/written_row_count": (
            relation.row_count if relation is not None else None
        ),
        "goldenshare/raw_row_count": (
            parity.raw_row_count if parity is not None else None
        ),
        "goldenshare/selected_row_count": (
            parity.selected_row_count if parity is not None else None
        ),
        "goldenshare/rejected_row_count": (
            parity.rejected_row_count if parity is not None else None
        ),
    }
    for key, expected in expected_integer_values.items():
        observed = _integer_metadata(metadata, key)
        if observed is None:
            errors.append(
                f"{key.removeprefix('goldenshare/').replace('/', '_')}_missing"
            )
        elif expected is not None and observed != expected:
            errors.append(
                f"{key.removeprefix('goldenshare/').replace('/', '_')}_mismatch"
            )
    if relation is not None:
        content_hash = metadata.get("goldenshare/content_hash")
        if not isinstance(content_hash, str):
            errors.append("content_hash_missing")
        elif content_hash != relation.content_hash:
            errors.append("content_hash_mismatch")
    if reference is not None:
        flat_reference_values = {
            "goldenshare/basic_reference_fingerprint": reference.reference_fingerprint,
            "goldenshare/basic_raw_snapshot_hash": reference.raw_snapshot_hash,
            "goldenshare/basic_silver_content_hash": reference.silver_content_hash,
            "goldenshare/basic_raw_uri": reference.raw_uri,
            "goldenshare/basic_silver_uri": reference.silver_uri,
        }
        for key, expected in flat_reference_values.items():
            if metadata.get(key) != expected:
                errors.append(
                    f"{key.removeprefix('goldenshare/').replace('/', '_')}_mismatch"
                )
    return tuple(dict.fromkeys(errors))


def audit_etf_daily_silver_partition(
    *,
    instance: dg.DagsterInstance,
    lake_root_path: Path,
    duckdb_resource: DuckDBResource,
    spec: EtfDailySilverSpec,
    partition_key: str,
    check_kind: str | None = None,
    current_run_id: str | None = None,
    check_kinds: frozenset[str] | None = None,
    prepared_basic: PreparedCompletionBasic | None = None,
    maintenance_plan_hash: str | None = None,
    confirmed_business_facts: ConfirmedBusinessFactsResource | None = None,
) -> EtfDailySilverFileAudit:
    """Build one shared audit used by all six checks for a Silver asset."""

    supported_kinds = {
        None,
        "contract",
        "source_filter",
        "source_parity",
        "key_integrity",
        "domain",
        "coverage",
    }
    if check_kind not in supported_kinds:
        raise ValueError(f"unsupported ETF daily Silver check kind: {check_kind!r}")
    selected_kinds = (
        check_kinds
        if check_kinds is not None
        else frozenset(supported_kinds - {None})
        if check_kind is None
        else frozenset({check_kind})
    )
    if not selected_kinds or not selected_kinds <= supported_kinds - {None}:
        raise ValueError("unsupported ETF daily Silver check selection")
    needs_raw = bool(selected_kinds & {"source_parity", "coverage"})
    needs_basic = bool(selected_kinds & {"source_filter", "source_parity", "coverage"})
    needs_domain = "domain" in selected_kinds
    daily_coverage = "coverage" in selected_kinds and spec is FUND_DAILY_SILVER_SPEC
    raw_file_path = spec.raw_spec.target_path_builder(lake_root_path, partition_key)
    silver_file_path = spec.target_path_builder(lake_root_path, partition_key)
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(
            asset_key=dg.AssetKey(spec.asset_key), asset_partitions=[partition_key]
        ),
        limit=1,
    ).records
    target = FactorMaterializationEvidence.from_record(records[0]) if records else None
    metadata = dict(target.metadata) if target else None
    if maintenance_plan_hash is not None:
        prepared_basic = require_prepared_basic(prepared_basic)
        if target is None or ETF_FACTOR_COMPLETION_METADATA_KEY not in target.metadata:
            raise ValueError("completion_maintenance_target_missing")
        completion_plan = EtfFactorCompletionPlan.from_dict(
            target.metadata[ETF_FACTOR_COMPLETION_METADATA_KEY]
        )
        if completion_plan.plan_hash != maintenance_plan_hash:
            raise ValueError("completion_maintenance_plan_mismatch")
    if target is not None and ETF_FACTOR_COMPLETION_METADATA_KEY in target.metadata:
        with duckdb_resource.connect() as connection:
            basic_cache = CompletionBasicCache(connection, lake_root_path)
            if prepared_basic is not None:
                completion_plan = EtfFactorCompletionPlan.from_dict(
                    target.metadata[ETF_FACTOR_COMPLETION_METADATA_KEY]
                )
                item = completion_plan.file(partition_key)
                references = (
                    EtfBasicSilverSnapshotReference.model_validate(
                        completion_plan.basic_reference
                    ),
                    EtfBasicSilverSnapshotReference.model_validate(
                        item.original_metadata["goldenshare/basic_reference"]
                    ),
                )
                basic_cache = prepared_basic.seed_cache(
                    connection, lake_root_path, references
                )
            history = (
                audit_completed_target(
                    connection=connection,
                    lake_root=lake_root_path,
                    storage=instance.event_log_storage,
                    trade_date=partition_key,
                    target=target,
                    basic_cache=basic_cache,
                    require_current_checks=False,
                )
                if spec is FUND_ADJ_SILVER_SPEC
                else FactorHistoryAudit(None, None, ("completion_wrong_asset",))
            )
        return EtfDailySilverFileAudit(
            spec=spec,
            partition_key=partition_key,
            raw_file_path=raw_file_path,
            silver_file_path=silver_file_path,
            basic_reference=history.basic_reference,
            relation=history.relation,
            source_filter=None,
            source_parity=None,
            domain=None,
            coverage=None,
            materialization_metadata=metadata,
            materialization_errors=(),
            basic_reference_errors=(),
            raw_errors=(),
            error_type=None,
            history=history,
            missing_file_paths=tuple(
                path for path in (raw_file_path, silver_file_path) if not path.is_file()
            ),
        )
    if target is not None and needs_factor_history(spec.asset_key, target.metadata):
        evidence = load_factor_history_evidence(
            instance,
            {partition_key: target},
            current_run_id=current_run_id,
        )[partition_key]
        with duckdb_resource.connect() as connection:
            history = audit_factor_history(
                connection=connection,
                lake_root=lake_root_path,
                trade_date=partition_key,
                evidence=evidence,
                validated_basic_references={},
            )
        return EtfDailySilverFileAudit(
            spec=spec,
            partition_key=partition_key,
            raw_file_path=raw_file_path,
            silver_file_path=silver_file_path,
            basic_reference=history.basic_reference,
            relation=history.relation,
            source_filter=None,
            source_parity=None,
            domain=None,
            coverage=None,
            materialization_metadata=metadata,
            materialization_errors=(),
            basic_reference_errors=(),
            raw_errors=(),
            error_type=None,
            history=history,
            missing_file_paths=tuple(
                path for path in (raw_file_path, silver_file_path) if not path.is_file()
            ),
        )
    reference, reference_errors = _basic_reference_from_metadata(metadata)
    silver_missing = not silver_file_path.is_file()
    raw_missing = needs_raw and not raw_file_path.is_file()
    missing_paths = tuple(
        path
        for path, missing in (
            (silver_file_path, silver_missing),
            (raw_file_path, raw_missing),
        )
        if missing
    )
    if silver_missing:
        return EtfDailySilverFileAudit(
            spec=spec,
            partition_key=partition_key,
            raw_file_path=raw_file_path,
            silver_file_path=silver_file_path,
            basic_reference=reference,
            relation=None,
            source_filter=None,
            source_parity=None,
            domain=None,
            coverage=None,
            materialization_metadata=metadata,
            materialization_errors=_silver_materialization_errors(
                metadata=metadata,
                relation=None,
                parity=None,
                reference=reference,
            ),
            basic_reference_errors=reference_errors,
            raw_errors=("raw_file_missing",) if raw_missing else (),
            error_type="silver_file_missing",
            missing_file_paths=missing_paths,
        )
    if needs_basic and reference is not None:
        try:
            reference = validate_etf_daily_basic_reference(
                lake_root_path=lake_root_path,
                duckdb_resource=duckdb_resource,
                basic_reference=reference,
            )
        except Exception as error:  # noqa: BLE001 - check reports invalid reference.
            reference_errors = (
                *reference_errors,
                f"basic_reference_{type(error).__name__}",
            )
    relation: EtfDailySilverAudit | None = None
    source_filter: EtfDailySourceFilterAudit | None = None
    source_parity: EtfDailySourceParityAudit | None = None
    domain: EtfDailyDomainAudit | None = None
    coverage: EtfDailyCoverageAudit | None = None
    coverage_facts: tuple[FactRevision, ...] | None = None
    confirmed_facts_read_failed = False
    raw_content_hash: str | None = None
    coverage_verification = None
    raw_errors: tuple[str, ...] = ("raw_file_missing",) if raw_missing else ()
    error_type: str | None = None
    try:
        with duckdb_resource.connect() as connection:
            silver_sql = read_parquet(silver_file_path, hive_partitioning=False)
            if spec is FUND_ADJ_SILVER_SPEC or daily_coverage:
                connection.execute(
                    f"CREATE OR REPLACE TEMP TABLE etf_check_silver AS SELECT * FROM {silver_sql}"
                )
                silver_sql = "etf_check_silver"
            relation = audit_etf_daily_silver_relation(
                connection,
                relation_sql=silver_sql,
                spec=spec,
                partition_key=partition_key,
            )
            raw_sql: str | None = None
            if needs_raw and not raw_missing:
                try:
                    raw_sql = read_parquet(raw_file_path, hive_partitioning=False)
                    if spec is FUND_ADJ_SILVER_SPEC or daily_coverage:
                        connection.execute(
                            f"CREATE OR REPLACE TEMP TABLE etf_check_raw AS SELECT * FROM {raw_sql}"
                        )
                        raw_sql = "etf_check_raw"
                    raw_relation = audit_etf_daily_raw_relation(
                        connection,
                        relation_sql=raw_sql,
                        spec=spec.raw_spec,
                        partition_key=partition_key,
                    )
                    raw_errors = raw_relation.error_codes
                    raw_content_hash = raw_relation.content_hash
                except Exception as error:  # noqa: BLE001 - independent input failure.
                    raw_errors = (f"raw_file_{type(error).__name__}",)
                    raw_sql = None
            if needs_domain and not relation.schema_errors:
                domain = audit_etf_daily_domain(
                    connection,
                    silver_relation_sql=silver_sql,
                    spec=spec,
                )
            if (
                needs_basic
                and not relation.schema_errors
                and reference is not None
                and not reference_errors
            ):
                basic_sql = read_parquet(
                    Path(reference.silver_uri),
                    hive_partitioning=False,
                )
                if spec is FUND_ADJ_SILVER_SPEC:
                    connection.execute(
                        f"CREATE OR REPLACE TEMP TABLE etf_factor_check_basic AS SELECT * FROM {basic_sql}"
                    )
                    basic_sql = "etf_factor_check_basic"
                if "source_filter" in selected_kinds:
                    source_filter = audit_etf_daily_source_filter(
                        connection,
                        silver_relation_sql=silver_sql,
                        basic_relation_sql=basic_sql,
                    )
                if (
                    "source_parity" in selected_kinds
                    and raw_sql is not None
                    and not raw_errors
                    and not relation.error_codes
                ):
                    source_parity = audit_etf_daily_source_parity(
                        connection,
                        raw_relation_sql=raw_sql,
                        silver_relation_sql=silver_sql,
                        basic_relation_sql=basic_sql,
                        spec=spec,
                    )
                if (
                    "coverage" in selected_kinds
                    and raw_sql is not None
                    and not raw_errors
                    and not relation.error_codes
                ):
                    is_daily_bar = spec is FUND_DAILY_SILVER_SPEC
                    if confirmed_business_facts is not None:
                        day = date.fromisoformat(partition_key)
                        fact_type = (
                            FactType.FUND_FULL_DAY_SUSPENSION
                            if is_daily_bar
                            else FactType.FUND_LIQUIDATION_STARTED
                        )
                        try:
                            coverage_facts = confirmed_business_facts.read_facts(
                                subject_type="etf",
                                fact_types=(fact_type,),
                                window_start=day,
                                window_end_exclusive=day + timedelta(days=1),
                            )
                        except ConfirmedFactsError:
                            confirmed_facts_read_failed = True
                        if is_daily_bar and coverage_facts is not None:
                            coverage_facts = tuple(
                                fact for fact in coverage_facts if fact.time_precision == "day"
                            )
                    if not confirmed_facts_read_failed:
                        codes = tuple(fact.subject_key for fact in coverage_facts or ())
                        coverage = audit_etf_daily_basic_coverage(
                            connection,
                            raw_relation_sql=raw_sql,
                            silver_relation_sql=silver_sql,
                            basic_relation_sql=basic_sql,
                            partition_key=partition_key,
                            liquidating_codes=() if is_daily_bar else codes,
                            full_day_suspended_codes=codes if is_daily_bar else (),
                            include_missing_codes=daily_coverage,
                        )
                        if daily_coverage:
                            coverage_verification = _verify_daily_coverage(
                                instance, partition_key, records, raw_content_hash, relation,
                                reference, metadata, coverage, confirmed_business_facts,
                            )
    except Exception as error:  # noqa: BLE001 - checks report corrupt files.
        error_type = type(error).__name__
    return EtfDailySilverFileAudit(
        spec=spec,
        partition_key=partition_key,
        raw_file_path=raw_file_path,
        silver_file_path=silver_file_path,
        basic_reference=reference,
        relation=relation,
        source_filter=source_filter,
        source_parity=source_parity,
        domain=domain,
        coverage=coverage,
        materialization_metadata=metadata,
        materialization_errors=_silver_materialization_errors(
            metadata=metadata,
            relation=relation,
            parity=source_parity,
            reference=reference,
        ),
        basic_reference_errors=tuple(dict.fromkeys(reference_errors)),
        raw_errors=raw_errors,
        error_type=error_type,
        coverage_facts=coverage_facts,
        confirmed_facts_read_failed=confirmed_facts_read_failed,
        raw_content_hash=raw_content_hash,
        coverage_verification=coverage_verification,
        missing_file_paths=(
            *missing_paths,
            *(
                (Path(reference.silver_uri),)
                if needs_basic
                and reference is not None
                and not Path(reference.silver_uri).is_file()
                else ()
            ),
        ),
    )


def _verify_daily_coverage(
    instance, partition, silver_records, raw_hash, silver_relation, reference,
    silver_fields, coverage, facts_resource,
) -> dict | None:
    if not silver_records:
        return None
    silver_record = silver_records[0]
    raw_key = FUND_DAILY_RAW_SPEC.asset_key
    raw_records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(raw_key), asset_partitions=[partition]),
        limit=1,
    ).records
    if not raw_records:
        return None
    raw_record = raw_records[0]
    raw_fields = raw_record.asset_materialization.metadata
    pointer = (silver_record.asset_materialization.tags or {}).get(
        f"dagster/input_event_pointer/{raw_key}"
    )
    if (
        pointer != str(raw_record.storage_id)
        or not raw_hash
        or raw_hash != _metadata_scalar(raw_fields.get("goldenshare/content_hash"))
        or _silver_materialization_errors(
            metadata=silver_fields, relation=silver_relation, parity=None, reference=reference
        )
    ):
        return {"schema_version": 1, "trade_date": partition, "verification_status": "version_mismatch"}

    def read_facts(day, codes):
        if facts_resource is None:
            raise ConfirmedFactsError("读取基金日线成交证据失败。")
        return facts_resource.read_fund_trade_facts(day, codes)

    return evaluate_fund_daily_coverage(
        coverage, date.fromisoformat(partition), raw_record.storage_id,
        silver_record.storage_id, read_facts,
        basic_reference_fingerprint=reference.reference_fingerprint,
    )


def _partition_key(context: dg.AssetCheckExecutionContext) -> str | None:
    partition_keys = tuple(sorted(set(context.partition_keys)))
    return partition_keys[0] if len(partition_keys) == 1 else None


def _failed_rules(
    audit: EtfDailyRawFileAudit,
    *,
    check_kind: str,
) -> tuple[str, ...]:
    relation = audit.relation
    if relation is None:
        return (audit.error_type or "parquet_unreadable",)
    if check_kind == "source_contract":
        return tuple(
            dict.fromkeys(
                relation.source_contract_errors + audit.materialization_errors
            )
        )
    if check_kind == "partition_scope":
        return relation.partition_scope_errors
    if check_kind == "key_integrity":
        return relation.key_integrity_errors
    raise ValueError(f"unsupported ETF daily Raw check kind: {check_kind!r}")


def evaluate_etf_daily_raw_check(
    *,
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb_resource: DuckDBResource,
    spec: EtfDailyRawSpec,
    check_kind: str,
) -> dg.AssetCheckResult:
    partition_key = _partition_key(context)
    if partition_key is None:
        return dg.AssetCheckResult(
            passed=False,
            severity=dg.AssetCheckSeverity.ERROR,
            metadata=build_check_metadata(
                check_scope=CheckScope.PARTITION_ALIGNMENT,
                checked_row_count=0,
                failed_row_count=0,
                extra_metadata={
                    "reason_code": "single_partition_required",
                    "failed_rule_names": ["single_partition_execution"],
                    "next_action": "请只选择一个交易日重新执行检查。",
                },
            ),
        )
    audit = audit_etf_daily_raw_partition(
        instance=context.instance,
        lake_root_path=lake_root.root(),
        duckdb_resource=duckdb_resource,
        spec=spec,
        partition_key=partition_key,
    )
    failed_rules = _failed_rules(audit, check_kind=check_kind)
    relation = audit.relation
    checked_row_count = relation.row_count if relation is not None else 0
    if relation is None:
        failed_row_count = 0
    elif check_kind == "partition_scope":
        failed_row_count = relation.invalid_date_count + (
            1 if relation.row_count == 0 else 0
        )
    elif check_kind == "key_integrity":
        failed_row_count = relation.invalid_key_count + relation.duplicate_key_count
    else:
        failed_row_count = checked_row_count if failed_rules else 0
    return dg.AssetCheckResult(
        passed=not failed_rules,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata=build_check_metadata(
            check_scope={
                "source_contract": CheckScope.SCHEMA,
                "partition_scope": CheckScope.PARTITION_ALIGNMENT,
                "key_integrity": CheckScope.KEY_UNIQUENESS,
            }[check_kind],
            file_path=audit.file_path,
            checked_row_count=checked_row_count,
            failed_row_count=failed_row_count,
            missing_file_paths=(
                (audit.file_path,) if audit.error_type == "file_missing" else ()
            ),
            extra_metadata={
                "asset_key": spec.asset_key,
                "partition_key": partition_key,
                "reason_code": (
                    "ready"
                    if not failed_rules
                    else f"etf_daily_raw_{check_kind}_failed"
                ),
                "failed_rule_names": list(failed_rules),
                "observed_columns": (
                    list(relation.columns) if relation is not None else []
                ),
                "observed_column_types": (
                    list(relation.column_types) if relation is not None else []
                ),
                "invalid_key_count": (
                    relation.invalid_key_count if relation is not None else 0
                ),
                "duplicate_key_count": (
                    relation.duplicate_key_count if relation is not None else 0
                ),
                "invalid_date_count": (
                    relation.invalid_date_count if relation is not None else 0
                ),
                "content_hash": (
                    relation.content_hash if relation is not None else None
                ),
                "failure_samples": (
                    list(relation.failure_samples) if relation is not None else []
                ),
                "error_type": audit.error_type,
                "conclusion": (
                    "Raw 分区结构符合准入合同。"
                    if not failed_rules
                    else "Raw 分区未通过准入检查。"
                ),
                "next_action": (
                    "无需处理。"
                    if not failed_rules
                    else "查看失败规则和样本，修复源端或候选文件后重跑。"
                ),
            },
        ),
    )


def _build_raw_check(
    *,
    asset: dg.AssetsDefinition,
    spec: EtfDailyRawSpec,
    name: str,
    check_kind: str,
) -> dg.AssetsDefinition:
    @dg.asset_check(
        asset=asset,
        name=name,
        partitions_def=cn_a_etf_mins_trade_days,
        blocking=True,
    )
    def check(
        context: dg.AssetCheckExecutionContext,
        lake_root: LakeRootResource,
        duckdb: DuckDBResource,
    ) -> dg.AssetCheckResult:
        return evaluate_etf_daily_raw_check(
            context=context,
            lake_root=lake_root,
            duckdb_resource=duckdb,
            spec=spec,
            check_kind=check_kind,
        )

    return check


(
    raw_tushare_fund_daily_source_contract_check,
    raw_tushare_fund_daily_partition_scope_check,
    raw_tushare_fund_daily_key_integrity_check,
) = tuple(
    _build_raw_check(
        asset=raw_tushare_fund_daily,
        spec=FUND_DAILY_RAW_SPEC,
        name=name,
        check_kind=kind,
    )
    for name, kind in zip(
        RAW_FUND_DAILY_CHECKS,
        ("source_contract", "partition_scope", "key_integrity"),
        strict=True,
    )
)

(
    raw_tushare_fund_adj_source_contract_check,
    raw_tushare_fund_adj_partition_scope_check,
    raw_tushare_fund_adj_key_integrity_check,
) = tuple(
    _build_raw_check(
        asset=raw_tushare_fund_adj,
        spec=FUND_ADJ_RAW_SPEC,
        name=name,
        check_kind=kind,
    )
    for name, kind in zip(
        RAW_FUND_ADJ_CHECKS,
        ("source_contract", "partition_scope", "key_integrity"),
        strict=True,
    )
)


def _silver_failed_rules(
    audit: EtfDailySilverFileAudit,
    *,
    check_kind: str,
) -> tuple[str, ...]:
    if audit.history is not None:
        return audit.history.errors
    relation = audit.relation
    if relation is None:
        return (audit.error_type or "silver_parquet_unreadable",)
    if check_kind == "contract":
        return tuple(
            dict.fromkeys(
                relation.schema_errors
                + tuple(
                    error
                    for error in audit.materialization_errors
                    if not error.startswith("basic_")
                    # Raw-derived comparisons from the shared audit are not
                    # dependencies of the original Silver-only contract check.
                    and error
                    not in {
                        "raw_row_count_mismatch",
                        "selected_row_count_mismatch",
                        "rejected_row_count_mismatch",
                    }
                )
            )
        )
    if check_kind == "source_filter":
        reference_metadata_errors = tuple(
            error
            for error in audit.materialization_errors
            if error.startswith("basic_")
        )
        if audit.source_filter is None:
            return tuple(
                dict.fromkeys(
                    audit.basic_reference_errors
                    + reference_metadata_errors
                    + ("source_filter_not_evaluated",)
                )
            )
        return tuple(
            dict.fromkeys(
                audit.basic_reference_errors
                + reference_metadata_errors
                + audit.source_filter.error_codes
            )
        )
    if check_kind == "source_parity":
        if audit.source_parity is None:
            return tuple(
                dict.fromkeys(
                    audit.raw_errors
                    + audit.basic_reference_errors
                    + ("source_parity_not_evaluated",)
                )
            )
        return tuple(dict.fromkeys(audit.raw_errors + audit.source_parity.error_codes))
    if check_kind == "key_integrity":
        if relation.schema_errors:
            return tuple(dict.fromkeys(relation.schema_errors + ("key_not_evaluated",)))
        return relation.key_errors
    if check_kind == "domain":
        if audit.domain is None:
            return ("domain_not_evaluated",)
        return audit.domain.error_codes
    if check_kind == "coverage":
        if audit.confirmed_facts_read_failed:
            return (CONFIRMED_FACTS_READ_FAILED,)
        if audit.coverage is None:
            return tuple(
                dict.fromkeys(
                    audit.raw_errors
                    + audit.basic_reference_errors
                    + ("coverage_not_evaluated",)
                )
            )
        return audit.coverage.error_codes
    raise ValueError(f"unsupported ETF daily Silver check kind: {check_kind!r}")


def evaluate_etf_daily_silver_check(
    *,
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb_resource: DuckDBResource,
    spec: EtfDailySilverSpec,
    check_kind: str,
    confirmed_business_facts: ConfirmedBusinessFactsResource | None = None,
) -> dg.AssetCheckResult:
    partition_key = _partition_key(context)
    is_coverage = check_kind == "coverage"
    coverage_warn_only = (
        is_coverage and spec.asset_key == FUND_DAILY_SILVER_SPEC.asset_key
    )
    severity = (
        dg.AssetCheckSeverity.WARN
        if coverage_warn_only
        else dg.AssetCheckSeverity.ERROR
    )
    if partition_key is None:
        return dg.AssetCheckResult(
            passed=False,
            severity=severity,
            metadata=build_check_metadata(
                check_scope=CheckScope.PARTITION_ALIGNMENT,
                checked_row_count=0,
                failed_row_count=0,
                extra_metadata={
                    "reason_code": "single_partition_required",
                    "failed_rule_names": ["single_partition_execution"],
                    "next_action": "请只选择一个交易日重新执行检查。",
                },
            ),
        )
    audit = audit_etf_daily_silver_partition(
        instance=context.instance,
        lake_root_path=lake_root.root(),
        duckdb_resource=duckdb_resource,
        spec=spec,
        partition_key=partition_key,
        check_kind=check_kind,
        current_run_id=getattr(getattr(context, "run", None), "run_id", None),
        confirmed_business_facts=confirmed_business_facts,
    )
    return build_etf_daily_silver_check_result(audit, check_kind=check_kind)


def build_etf_daily_silver_check_result(
    audit: EtfDailySilverFileAudit,
    *,
    check_kind: str,
    check_name: str | None = None,
) -> dg.AssetCheckResult:
    """Construct one result from shared facts without reading files or storage."""
    spec = audit.spec
    partition_key = audit.partition_key
    is_coverage = check_kind == "coverage"
    registry_error = is_coverage and audit.confirmed_facts_read_failed
    coverage_warn_only = (
        is_coverage and spec.asset_key == FUND_DAILY_SILVER_SPEC.asset_key
    )
    severity = (
        dg.AssetCheckSeverity.WARN
        if coverage_warn_only
        else dg.AssetCheckSeverity.ERROR
    )
    failed_rules = _silver_failed_rules(audit, check_kind=check_kind)
    relation = audit.relation
    parity = audit.source_parity
    source_filter = audit.source_filter
    domain = audit.domain
    coverage = audit.coverage
    verification = None
    evaluated = False
    if coverage_warn_only:
        verification = audit.coverage_verification or {
            "schema_version": 1,
            "trade_date": partition_key,
            "verification_status": "not_verified",
        }
        evaluated = verification["verification_status"] == "evaluated"
        if evaluated:
            raw_group, silver_group = verification["raw"], verification["silver"]
            failed_rules = tuple(
                rule for rule, failed in (
                    ("missing_expected_codes", silver_group["confirmed_missing_count"] or silver_group["pending_count"]),
                    ("unexpected_silver_codes", silver_group["extra_count"]),
                    ("missing_raw_expected_codes", raw_group["confirmed_missing_count"]),
                ) if failed
            )
        elif not failed_rules:
            failed_rules = ("fund_daily_coverage_" + verification["verification_status"],)
    if is_coverage:
        passed = not failed_rules
        failed_row_count = (
            coverage.missing_expected_code_count + coverage.silver_extra_code_count
            if coverage is not None
            else 0
        )
        if evaluated:
            traded = sum(ref["trade_status"] == "traded" for ref in verification["evidence_refs"])
            failed_row_count = (
                raw_group["confirmed_missing_count"] + silver_group["confirmed_missing_count"]
                - traded + silver_group["pending_count"] + silver_group["extra_count"]
            )
    else:
        passed = not failed_rules
        failed_row_count = {
            "contract": relation.row_count if failed_rules and relation else 0,
            "source_filter": (
                source_filter.failure_count
                if source_filter is not None
                else (relation.row_count if relation is not None else 0)
            ),
            "source_parity": (
                parity.expected_minus_silver_count + parity.silver_minus_expected_count
                if parity is not None
                else 0
            ),
            "key_integrity": (
                relation.invalid_key_count + relation.duplicate_key_count
                if relation is not None
                else 0
            ),
            "domain": domain.failed_row_count if domain is not None else 0,
        }[check_kind]
    if passed:
        failed_row_count = 0
    failure_samples: tuple[dict[str, object], ...] = ()
    if check_kind == "contract" and relation is not None:
        failure_samples = relation.failure_samples
    elif check_kind == "source_filter" and source_filter is not None:
        failure_samples = source_filter.failure_samples
    elif check_kind == "source_parity" and parity is not None:
        failure_samples = parity.failure_samples
    elif check_kind == "domain" and domain is not None:
        failure_samples = domain.failure_samples
    elif check_kind == "coverage" and coverage is not None:
        failure_samples = coverage.failure_samples
        if evaluated:
            sample_pairs = tuple(dict.fromkeys(
                (sample["reason_code"], sample["ts_code"])
                for sample in (*silver_group["samples"], *raw_group["samples"])
            ))
            failure_samples = tuple(
                {"reason_code": reason, "ts_code": code}
                for reason, code in sample_pairs[:ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT]
            )
    input_file_paths: list[Path] = []
    if check_kind in {"source_parity", "coverage"}:
        input_file_paths.append(audit.raw_file_path)
    if (
        check_kind in {"source_filter", "source_parity", "coverage"}
        and audit.basic_reference is not None
    ):
        input_file_paths.append(Path(audit.basic_reference.silver_uri))
    required_file_paths = [audit.silver_file_path, *input_file_paths]
    return dg.AssetCheckResult(
        passed=passed,
        asset_key=spec.asset_key,
        check_name=check_name,
        severity=severity,
        metadata=build_check_metadata(
            check_scope={
                "contract": CheckScope.SCHEMA,
                "source_filter": CheckScope.REFERENTIAL_INTEGRITY,
                "source_parity": CheckScope.RECONCILIATION,
                "key_integrity": CheckScope.KEY_UNIQUENESS,
                "domain": CheckScope.VALUE_SANITY,
                "coverage": CheckScope.REFERENTIAL_INTEGRITY,
            }[check_kind],
            file_path=audit.silver_file_path,
            input_file_paths=tuple(input_file_paths),
            missing_file_paths=tuple(
                path for path in required_file_paths if path in audit.missing_file_paths
            ),
            checked_row_count=relation.row_count if relation is not None else 0,
            failed_row_count=failed_row_count,
            extra_metadata={
                "asset_key": spec.asset_key,
                "partition_key": partition_key,
                **({FUND_DAILY_COVERAGE_VERIFICATION: dg.MetadataValue.json(verification)}
                   if verification is not None else {}),
                "reason_code": (
                    "ready"
                    if passed
                    else CONFIRMED_FACTS_READ_FAILED
                    if registry_error
                    else "coverage_warning"
                    if coverage_warn_only and coverage is not None
                    else f"etf_daily_silver_{check_kind}_failed"
                ),
                "failed_rule_names": list(failed_rules),
                **(
                    {
                        "confirmed_business_fact_versions": [
                            {
                                "ts_code": fact.subject_key,
                                "fact_id": fact.fact_id,
                                "revision": fact.revision,
                            }
                            for fact in audit.coverage_facts
                        ]
                    }
                    if is_coverage and audit.coverage_facts is not None
                    else {}
                ),
                **(
                    {
                        "raw_content_hash": audit.raw_content_hash,
                        "silver_content_hash": relation.content_hash,
                    }
                    if coverage_warn_only and coverage is not None and relation is not None
                    else {}
                ),
                "raw_row_count": parity.raw_row_count if parity is not None else 0,
                "selected_row_count": (
                    parity.selected_row_count if parity is not None else 0
                ),
                "rejected_row_count": (
                    parity.rejected_row_count if parity is not None else 0
                ),
                "silver_row_count": relation.row_count if relation is not None else 0,
                "reject_reason_counts": (
                    dict(parity.reason_counts) if parity is not None else {}
                ),
                **(
                    {"historical_added_row_count": audit.history.added_row_count}
                    if audit.history is not None
                    and audit.history.added_row_count > 0
                    and audit.materialization_metadata is not None
                    and ETF_FACTOR_COMPLETION_METADATA_KEY
                    in audit.materialization_metadata
                    else {}
                ),
                "historical_acceptance_verified": audit.history is not None
                and not audit.history.errors,
                "domain_failure_counts": (
                    dict(domain.failure_counts) if domain is not None else {}
                ),
                "expected_code_count": (
                    raw_group["expected_count"] if evaluated
                    else coverage.expected_code_count if coverage is not None else 0
                ),
                "raw_matching_code_count": (
                    coverage.raw_matching_code_count if coverage is not None else 0
                ),
                "missing_expected_code_count": (
                    silver_group["confirmed_missing_count"] + silver_group["pending_count"]
                    if evaluated else coverage.missing_expected_code_count if coverage is not None else 0
                ),
                "raw_extra_code_count": (
                    coverage.raw_extra_code_count if coverage is not None else 0
                ),
                "silver_extra_code_count": (
                    coverage.silver_extra_code_count if coverage is not None else 0
                ),
                "basic_reference_fingerprint": (
                    audit.basic_reference.reference_fingerprint
                    if audit.basic_reference is not None
                    else None
                ),
                "basic_raw_snapshot_hash": (
                    audit.basic_reference.raw_snapshot_hash
                    if audit.basic_reference is not None
                    else None
                ),
                "basic_silver_content_hash": (
                    audit.basic_reference.silver_content_hash
                    if audit.basic_reference is not None
                    else None
                ),
                "failure_samples": list(failure_samples),
                "error_type": audit.error_type,
                "conclusion": (
                    f"已扣除 {verification['no_trade_count']} 只零成交。"
                    f"基金日线 Raw 已确认缺少 {raw_group['confirmed_missing_count']} 只，"
                    f"ETF 日线 Silver 已确认缺少 {silver_group['confirmed_missing_count']} 只，"
                    f"两层各待核实 {silver_group['pending_count']} 只。"
                    if evaluated
                    else f"已核对原有行未变，另有{audit.history.added_row_count}条指定Raw记录追加；未生成因子。"
                    if passed
                    and audit.history is not None
                    and audit.history.added_row_count
                    else "已核对原历史验收及实际文件，内容未变；未重新补值。"
                    if passed and audit.history is not None
                    else "Silver 分区通过当前检查。"
                    if passed
                    else "读取已确认业务事实失败。"
                    if registry_error
                    else "Silver 分区存在覆盖差异；本检查只告警，不阻断。"
                    if coverage_warn_only and coverage is not None
                    else "Silver 分区未通过准入检查。"
                ),
                "next_action": (
                    "无需处理。"
                    if passed
                    else "核对业务事实登记库的只读连接后重试。"
                    if registry_error
                    else "查看覆盖差异样本；日线缺码保持告警，不自动补值。"
                    if coverage_warn_only and coverage is not None
                    else "检查因子缺码及 Basic 基线；分区不可用，不自动填值或覆盖。"
                    if is_coverage
                    else "查看失败规则和样本，修复输入或候选后重跑。"
                ),
            },
        ),
    )


def _build_silver_check(
    *,
    asset: dg.AssetsDefinition,
    spec: EtfDailySilverSpec,
    name: str,
    check_kind: str,
) -> dg.AssetsDefinition:
    @dg.asset_check(
        asset=asset,
        name=name,
        partitions_def=cn_a_etf_mins_trade_days,
        blocking=True,
    )
    def check(
        context: dg.AssetCheckExecutionContext,
        lake_root: LakeRootResource,
        duckdb: DuckDBResource,
    ) -> dg.AssetCheckResult:
        return evaluate_etf_daily_silver_check(
            context=context,
            lake_root=lake_root,
            duckdb_resource=duckdb,
            spec=spec,
            check_kind=check_kind,
        )

    return check


(
    silver_etf_daily_contract_check,
    silver_etf_daily_source_filter_check,
    silver_etf_daily_source_parity_check,
    silver_etf_daily_key_integrity_check,
    silver_etf_daily_bar_domain_check,
) = tuple(
    _build_silver_check(
        asset=silver_etf_daily,
        spec=FUND_DAILY_SILVER_SPEC,
        name=name,
        check_kind=kind,
    )
    for name, kind in zip(
        SILVER_ETF_DAILY_BLOCKING_CHECKS,
        (
            "contract",
            "source_filter",
            "source_parity",
            "key_integrity",
            "domain",
        ),
        strict=True,
    )
)


@dg.asset_check(
    asset=silver_etf_daily,
    name=SILVER_ETF_DAILY_COVERAGE_CHECK,
    partitions_def=cn_a_etf_mins_trade_days,
    blocking=False,
)
def silver_etf_daily_basic_coverage_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
    confirmed_business_facts: ConfirmedBusinessFactsResource,
) -> dg.AssetCheckResult:
    return evaluate_etf_daily_silver_check(
        context=context,
        lake_root=lake_root,
        duckdb_resource=duckdb,
        spec=FUND_DAILY_SILVER_SPEC,
        check_kind="coverage",
        confirmed_business_facts=confirmed_business_facts,
    )


_FACTOR_CHECK_KINDS = (
    "contract",
    "source_filter",
    "source_parity",
    "key_integrity",
    "domain",
    "coverage",
)


@dg.multi_asset_check(
    name="silver_etf_adj_factor_checks",
    specs=[
        dg.AssetCheckSpec(
            name=name,
            asset=silver_etf_adj_factor,
            blocking=True,
            partitions_def=cn_a_etf_mins_trade_days,
        )
        for name in SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS
    ],
    can_subset=True,
    required_resource_keys={
        "lake_root",
        "duckdb",
        "prepared_basic",
        "confirmed_business_facts",
    },
    resource_defs={"prepared_basic": dg.ResourceDefinition.hardcoded_resource(None)},
)
def silver_etf_adj_factor_checks(
    context: dg.AssetCheckExecutionContext,
) -> Iterator[dg.AssetCheckResult]:
    """Read one selected partition once and emit the original six check results."""
    selected_names = {key.name for key in context.selected_asset_check_keys}
    selected_checks = tuple(
        (name, kind)
        for name, kind in zip(
            SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS, _FACTOR_CHECK_KINDS, strict=True
        )
        if name in selected_names
    )
    partition_key = _partition_key(context)
    if partition_key is None:
        for name, _ in selected_checks:
            yield dg.AssetCheckResult(
                passed=False,
                asset_key=FUND_ADJ_SILVER_SPEC.asset_key,
                check_name=name,
                severity=dg.AssetCheckSeverity.ERROR,
                metadata=build_check_metadata(
                    check_scope=CheckScope.PARTITION_ALIGNMENT,
                    checked_row_count=0,
                    failed_row_count=0,
                    extra_metadata={
                        "reason_code": "single_partition_required",
                        "failed_rule_names": ["single_partition_execution"],
                        "next_action": "请只选择一个交易日重新执行检查。",
                    },
                ),
            )
        return
    plan_hash = context.run.tags.get(ETF_FACTOR_COMPLETION_METADATA_KEY)
    prepared_basic = context.resources.prepared_basic
    if plan_hash is not None:
        prepared_basic = require_prepared_basic(prepared_basic)
    audit = audit_etf_daily_silver_partition(
        instance=context.instance,
        lake_root_path=context.resources.lake_root.root(),
        duckdb_resource=context.resources.duckdb,
        spec=FUND_ADJ_SILVER_SPEC,
        partition_key=partition_key,
        check_kinds=frozenset(kind for _, kind in selected_checks),
        current_run_id=context.run.run_id,
        prepared_basic=prepared_basic,
        maintenance_plan_hash=plan_hash,
        confirmed_business_facts=context.resources.confirmed_business_facts,
    )
    for name, kind in selected_checks:
        yield build_etf_daily_silver_check_result(
            audit, check_kind=kind, check_name=name
        )


__all__ = [
    "EtfDailyRawFileAudit",
    "EtfDailySilverFileAudit",
    "audit_etf_daily_raw_partition",
    "audit_etf_daily_silver_partition",
    "build_etf_daily_silver_check_result",
    "evaluate_etf_daily_raw_check",
    "evaluate_etf_daily_silver_check",
    "raw_tushare_fund_adj_key_integrity_check",
    "raw_tushare_fund_adj_partition_scope_check",
    "raw_tushare_fund_adj_source_contract_check",
    "raw_tushare_fund_daily_key_integrity_check",
    "raw_tushare_fund_daily_partition_scope_check",
    "raw_tushare_fund_daily_source_contract_check",
    "silver_etf_adj_factor_checks",
    "silver_etf_daily_bar_domain_check",
    "silver_etf_daily_basic_coverage_check",
    "silver_etf_daily_contract_check",
    "silver_etf_daily_key_integrity_check",
    "silver_etf_daily_source_filter_check",
    "silver_etf_daily_source_parity_check",
]
