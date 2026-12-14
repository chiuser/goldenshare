from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import dagster as dg
import duckdb
from dagster._core.event_api import PartitionKeyFilter
from dagster._core.storage.asset_check_execution_record import (
    AssetCheckExecutionRecordStatus,
)

from orchestrator.defs import stock_suspend_confirmed_contract as confirmed_contract
from orchestrator.defs.checks.daily_audit_coverage import version_string
from orchestrator.defs.paths import silver_stock_suspend_confirmed_path
from orchestrator.defs.run_contracts.dc_daily_technical import (
    DC_DAILY_TECHNICAL_CHECKS,
)
from orchestrator.defs.run_contracts.dc_daily_technical_serving import (
    CH_DC_DAILY_TECHNICAL_CHECKS,
    PROD_CH_DC_DAILY_TECHNICAL_CHECKS,
)
from orchestrator.defs.run_contracts.metadata import (
    CONFIRMED_FACT_LOGICAL_SHA256_METADATA_KEY,
    CONFIRMED_FACT_VERSION_METADATA_KEY,
    DAGSTER_URI_METADATA_KEY,
)
from orchestrator.defs.run_contracts.stock_basic import (
    AFTERNOON,
    DAY_KEY,
    MORNING,
    RECHECK,
    SNAPSHOTS,
    SOURCE_KEY,
    STAGE_KEY,
)

CN_A_SENSOR_TIMEZONE = ZoneInfo("Asia/Shanghai")
CHECK_HISTORY_LIMIT = 5000
SILVER_INDEX_DAILY_READINESS_WINDOW_LIMIT = 10
GOLD_STOCK_DAILY_QFQ_READINESS_WINDOW_LIMIT = 10
_TERMINAL_ASSET_CHECK_STATUSES = {
    AssetCheckExecutionRecordStatus.SUCCEEDED,
    AssetCheckExecutionRecordStatus.FAILED,
}
_MISSING_WITHIN_LATEST_CHECK_HISTORY_WINDOW = (
    "missing within latest check history window"
)

RAW_STOCK_BASIC_CHECKS = (
    "raw_stock_basic_contract_check",
    "raw_stock_basic_key_integrity_check",
)
RAW_NAMECHANGE_CHECKS = (
    "raw_namechange_contract_check",
    "raw_namechange_key_integrity_check",
    "raw_namechange_date_domain_check",
)
SILVER_STOCK_BASIC_CHECKS = (
    "silver_stock_basic_contract_check",
    "silver_stock_basic_key_integrity_check",
    "silver_stock_basic_current_listed_domain_check",
)
SILVER_STOCK_LIFECYCLE_CHECKS = (
    "silver_stock_lifecycle_contract_check",
    "silver_stock_lifecycle_key_integrity_check",
    "silver_stock_lifecycle_domain_check",
)
SILVER_NAMECHANGE_CHECKS = (
    "silver_namechange_contract_check",
    "silver_namechange_key_integrity_check",
    "silver_namechange_interval_domain_check",
)
SILVER_STOCK_IDENTITY_MAP_CHECKS = (
    "silver_stock_identity_map_contract_check",
    "silver_stock_identity_map_key_integrity_check",
    "silver_stock_identity_map_reference_domain_check",
)
RAW_SUSPEND_D_CHECKS = (
    "raw_suspend_d_contract_check",
    "raw_suspend_d_partition_allowed_check",
)
SILVER_SUSPEND_D_CHECKS = (
    "silver_suspend_d_key_integrity_check",
    "silver_suspend_d_suspend_type_domain_check",
    "silver_suspend_d_partition_allowed_check",
)
RAW_STOCK_DAILY_CHECKS = (
    "raw_stock_daily_contract_check",
    "raw_stock_daily_key_integrity_check",
    "raw_stock_daily_tradable_universe_check",
    "raw_stock_daily_partition_allowed_check",
)
SILVER_STOCK_DAILY_BLOCKING_CHECKS = (
    "silver_stock_daily_contract_check",
    "silver_stock_daily_key_integrity_check",
    "silver_stock_daily_value_domain_check",
    "silver_stock_daily_lifecycle_coverage_check",
    "silver_stock_daily_tradable_universe_check",
    "silver_stock_daily_partition_allowed_check",
)
RAW_ADJ_FACTOR_CHECKS = (
    "raw_adj_factor_contract_check",
    "raw_adj_factor_key_value_integrity_check",
    "raw_adj_factor_partition_allowed_check",
)
RAW_STK_MINS_CHECKS = (
    "raw_stk_mins_contract_check",
    "raw_stk_mins_key_integrity_check",
    "raw_stk_mins_value_domain_check",
)
SILVER_STK_MINS_CHECKS = (
    "silver_stk_mins_contract_check",
    "silver_stk_mins_key_integrity_check",
    "silver_stk_mins_reference_coverage_check",
    "silver_stk_mins_value_domain_check",
)
GOLD_STK_MINS_QFQ_CHECKS = (
    "gold_stk_mins_qfq_contract_check",
    "gold_stk_mins_qfq_key_integrity_check",
    "gold_stk_mins_qfq_value_domain_check",
    "gold_stk_mins_qfq_source_coverage_check",
)
GOLD_STK_MINS_QFQ_DERIVED_CHECKS = (
    "gold_stk_mins_qfq_contract_check",
    "gold_stk_mins_qfq_key_integrity_check",
    "gold_stk_mins_qfq_value_domain_check",
    "gold_stk_mins_qfq_derived_source_coverage_check",
)
SILVER_ADJ_FACTOR_BLOCKING_CHECKS = (
    "silver_adj_factor_contract_check",
    "silver_adj_factor_key_value_integrity_check",
    "silver_adj_factor_lifecycle_coverage_check",
    "silver_adj_factor_partition_allowed_check",
)
GOLD_STOCK_DAILY_QFQ_CHECKS = (
    "gold_stock_daily_qfq_contract_check",
)
RAW_INDEX_DAILY_CHECKS = (
    "raw_index_daily_file_contract_check",
    "raw_index_daily_code_coverage_check",
)
SILVER_INDEX_DAILY_BLOCKING_CHECKS = (
    "silver_index_daily_contract_check",
    "silver_index_daily_key_integrity_check",
    "silver_index_daily_value_domain_check",
    "silver_index_daily_registered_code_coverage_check",
)
SILVER_INDEX_BASIC_BLOCKING_CHECKS = (
    "silver_index_basic_contract_check",
    "silver_index_basic_key_integrity_check",
    "silver_index_basic_lifecycle_domain_check",
)
GOLD_MARKET_MAJOR_INDICES_DAILY_BLOCKING_CHECKS = (
    "gold_market_major_indices_daily_contract_check",
    "gold_market_major_indices_daily_value_domain_check",
    "gold_market_major_indices_daily_seed_coverage_check",
    "gold_market_major_indices_daily_ranking_consistency_check",
)
GOLD_DC_DAILY_TECHNICAL_CHECKS = DC_DAILY_TECHNICAL_CHECKS

RAW_STOCK_BASIC_ASSET_KEY = dg.AssetKey("raw_tushare_stock_basic")
SILVER_STOCK_BASIC_ASSET_KEY = dg.AssetKey("silver_stock_basic")
SILVER_STOCK_LIFECYCLE_ASSET_KEY = dg.AssetKey("silver_stock_lifecycle")
RAW_NAMECHANGE_ASSET_KEY = dg.AssetKey("raw_tushare_namechange")
SILVER_NAMECHANGE_ASSET_KEY = dg.AssetKey("silver_namechange")
SILVER_STOCK_IDENTITY_MAP_ASSET_KEY = dg.AssetKey("silver_stock_identity_map")
RAW_SUSPEND_D_ASSET_KEY = dg.AssetKey("raw_tushare_suspend_d")
SILVER_STOCK_SUSPEND_DAILY_ASSET_KEY = dg.AssetKey("silver_stock_suspend_daily")
RAW_STOCK_DAILY_ASSET_KEY = dg.AssetKey("raw_tushare_stock_daily")
SILVER_STOCK_DAILY_ASSET_KEY = dg.AssetKey("silver_stock_daily")
RAW_ADJ_FACTOR_ASSET_KEY = dg.AssetKey("raw_tushare_adj_factor")
SILVER_ADJ_FACTOR_ASSET_KEY = dg.AssetKey("silver_adj_factor")
GOLD_STOCK_DAILY_QFQ_ASSET_KEY = dg.AssetKey("gold_stock_daily_qfq")
RAW_STK_MINS_ASSET_KEYS = (
    dg.AssetKey("raw_stk_mins_1m"),
    dg.AssetKey("raw_stk_mins_5m"),
    dg.AssetKey("raw_stk_mins_15m"),
    dg.AssetKey("raw_stk_mins_30m"),
    dg.AssetKey("raw_stk_mins_60m"),
)
SILVER_STK_MINS_ASSET_KEYS = (
    dg.AssetKey("silver_stk_mins_1m"),
    dg.AssetKey("silver_stk_mins_5m"),
    dg.AssetKey("silver_stk_mins_15m"),
    dg.AssetKey("silver_stk_mins_30m"),
    dg.AssetKey("silver_stk_mins_60m"),
)
GOLD_STK_MINS_QFQ_ASSET_KEYS = (
    dg.AssetKey("gold_stk_mins_qfq_1m"),
    dg.AssetKey("gold_stk_mins_qfq_5m"),
    dg.AssetKey("gold_stk_mins_qfq_15m"),
    dg.AssetKey("gold_stk_mins_qfq_30m"),
    dg.AssetKey("gold_stk_mins_qfq_60m"),
)
GOLD_STK_MINS_QFQ_DERIVED_ASSET_KEYS = (
    dg.AssetKey("gold_stk_mins_qfq_90m"),
    dg.AssetKey("gold_stk_mins_qfq_120m"),
)
RAW_INDEX_DAILY_ASSET_KEY = dg.AssetKey("raw_index_daily")
SILVER_INDEX_DAILY_ASSET_KEY = dg.AssetKey("silver_index_daily")
SILVER_INDEX_BASIC_ASSET_KEY = dg.AssetKey("silver_index_basic")
GOLD_MARKET_MAJOR_INDICES_DAILY_ASSET_KEY = dg.AssetKey(
    "gold_market_major_indices_daily"
)
GOLD_DC_DAILY_TECHNICAL_ASSET_KEY = dg.AssetKey("gold_dc_daily_technical")
CH_DC_DAILY_TECHNICAL_ASSET_KEY = dg.AssetKey("ch_dc_daily_technical")
PROD_CH_DC_DAILY_TECHNICAL_ASSET_KEY = dg.AssetKey("prod_ch_dc_daily_technical")


@dataclass(frozen=True)
class AssetReadinessSpec:
    asset_key: dg.AssetKey
    blocking_check_names: tuple[str, ...]


@dataclass(frozen=True)
class AssetReadinessStatus:
    asset_key: str
    partition_key: str | None
    ready: bool
    materialized: bool
    checks_passed: bool
    freshness_passed: bool
    materialization_storage_id: int | None
    materialization_date: str | None
    missing_check_names: tuple[str, ...]
    failed_check_names: tuple[str, ...]
    reason: str
    snapshot_stage: str | None = None
    snapshot_source: str | None = None
    snapshot_version: str | None = None
    stock_basic_input_version: str | None = None


@dataclass(frozen=True)
class DatasetReadinessStatus:
    ready: bool
    statuses: tuple[AssetReadinessStatus, ...]

    @property
    def reason(self) -> str:
        if self.ready:
            return "ready"
        reasons = [status.reason for status in self.statuses if not status.ready]
        return "; ".join(reasons) if reasons else "not ready"


RAW_STOCK_BASIC_READINESS_SPEC = AssetReadinessSpec(
    RAW_STOCK_BASIC_ASSET_KEY,
    RAW_STOCK_BASIC_CHECKS,
)
STOCK_BASIC_READINESS_SPECS = (
    RAW_STOCK_BASIC_READINESS_SPEC,
    AssetReadinessSpec(SILVER_STOCK_BASIC_ASSET_KEY, SILVER_STOCK_BASIC_CHECKS),
)
SILVER_STOCK_BASIC_READINESS_SPEC = AssetReadinessSpec(
    SILVER_STOCK_BASIC_ASSET_KEY,
    SILVER_STOCK_BASIC_CHECKS,
)
SILVER_STOCK_LIFECYCLE_READINESS_SPEC = AssetReadinessSpec(
    SILVER_STOCK_LIFECYCLE_ASSET_KEY,
    SILVER_STOCK_LIFECYCLE_CHECKS,
)
RAW_NAMECHANGE_READINESS_SPEC = AssetReadinessSpec(
    RAW_NAMECHANGE_ASSET_KEY,
    RAW_NAMECHANGE_CHECKS,
)
SILVER_NAMECHANGE_READINESS_SPEC = AssetReadinessSpec(
    SILVER_NAMECHANGE_ASSET_KEY,
    SILVER_NAMECHANGE_CHECKS,
)
SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC = AssetReadinessSpec(
    SILVER_STOCK_IDENTITY_MAP_ASSET_KEY,
    SILVER_STOCK_IDENTITY_MAP_CHECKS,
)
RAW_SUSPEND_D_READINESS_SPEC = AssetReadinessSpec(
    RAW_SUSPEND_D_ASSET_KEY,
    RAW_SUSPEND_D_CHECKS,
)
SUSPEND_D_READINESS_SPECS = (
    RAW_SUSPEND_D_READINESS_SPEC,
    AssetReadinessSpec(SILVER_STOCK_SUSPEND_DAILY_ASSET_KEY, SILVER_SUSPEND_D_CHECKS),
)
RAW_STOCK_DAILY_READINESS_SPEC = AssetReadinessSpec(
    RAW_STOCK_DAILY_ASSET_KEY,
    RAW_STOCK_DAILY_CHECKS,
)
SILVER_STOCK_DAILY_READINESS_SPEC = AssetReadinessSpec(
    SILVER_STOCK_DAILY_ASSET_KEY,
    SILVER_STOCK_DAILY_BLOCKING_CHECKS,
)
STOCK_DAILY_READINESS_SPECS = (
    RAW_STOCK_DAILY_READINESS_SPEC,
    SILVER_STOCK_DAILY_READINESS_SPEC,
)
RAW_ADJ_FACTOR_READINESS_SPEC = AssetReadinessSpec(
    RAW_ADJ_FACTOR_ASSET_KEY,
    RAW_ADJ_FACTOR_CHECKS,
)
ADJ_FACTOR_READINESS_SPECS = (
    RAW_ADJ_FACTOR_READINESS_SPEC,
    AssetReadinessSpec(SILVER_ADJ_FACTOR_ASSET_KEY, SILVER_ADJ_FACTOR_BLOCKING_CHECKS),
)
GOLD_STOCK_DAILY_QFQ_READINESS_SPECS = (
    AssetReadinessSpec(GOLD_STOCK_DAILY_QFQ_ASSET_KEY, GOLD_STOCK_DAILY_QFQ_CHECKS),
)
RAW_STK_MINS_READINESS_SPECS = tuple(
    AssetReadinessSpec(asset_key, RAW_STK_MINS_CHECKS)
    for asset_key in RAW_STK_MINS_ASSET_KEYS
)
SILVER_STK_MINS_READINESS_SPECS = tuple(
    AssetReadinessSpec(asset_key, SILVER_STK_MINS_CHECKS)
    for asset_key in SILVER_STK_MINS_ASSET_KEYS
)
GOLD_STK_MINS_QFQ_NATIVE_READINESS_SPECS = tuple(
    AssetReadinessSpec(asset_key, GOLD_STK_MINS_QFQ_CHECKS)
    for asset_key in GOLD_STK_MINS_QFQ_ASSET_KEYS
)
GOLD_STK_MINS_QFQ_DERIVED_READINESS_SPECS = tuple(
    AssetReadinessSpec(asset_key, GOLD_STK_MINS_QFQ_DERIVED_CHECKS)
    for asset_key in GOLD_STK_MINS_QFQ_DERIVED_ASSET_KEYS
)
GOLD_STK_MINS_QFQ_READINESS_SPECS = (
    GOLD_STK_MINS_QFQ_NATIVE_READINESS_SPECS
    + GOLD_STK_MINS_QFQ_DERIVED_READINESS_SPECS
)
RAW_INDEX_DAILY_READINESS_SPEC = AssetReadinessSpec(
    RAW_INDEX_DAILY_ASSET_KEY,
    RAW_INDEX_DAILY_CHECKS,
)
SILVER_INDEX_DAILY_READINESS_SPEC = AssetReadinessSpec(
    SILVER_INDEX_DAILY_ASSET_KEY,
    SILVER_INDEX_DAILY_BLOCKING_CHECKS,
)
SILVER_INDEX_BASIC_READINESS_SPEC = AssetReadinessSpec(
    SILVER_INDEX_BASIC_ASSET_KEY,
    SILVER_INDEX_BASIC_BLOCKING_CHECKS,
)
GOLD_MARKET_MAJOR_INDICES_DAILY_READINESS_SPEC = AssetReadinessSpec(
    GOLD_MARKET_MAJOR_INDICES_DAILY_ASSET_KEY,
    GOLD_MARKET_MAJOR_INDICES_DAILY_BLOCKING_CHECKS,
)
GOLD_DC_DAILY_TECHNICAL_READINESS_SPEC = AssetReadinessSpec(
    GOLD_DC_DAILY_TECHNICAL_ASSET_KEY,
    GOLD_DC_DAILY_TECHNICAL_CHECKS,
)
CH_DC_DAILY_TECHNICAL_READINESS_SPEC = AssetReadinessSpec(
    CH_DC_DAILY_TECHNICAL_ASSET_KEY,
    CH_DC_DAILY_TECHNICAL_CHECKS,
)
PROD_CH_DC_DAILY_TECHNICAL_READINESS_SPEC = AssetReadinessSpec(
    PROD_CH_DC_DAILY_TECHNICAL_ASSET_KEY,
    PROD_CH_DC_DAILY_TECHNICAL_CHECKS,
)


def _asset_key_label(asset_key: dg.AssetKey) -> str:
    return asset_key.to_user_string()


def materialized_partition_keys(
    instance: dg.DagsterInstance,
    asset_keys: tuple[dg.AssetKey, ...],
) -> set[str]:
    materialized_sets = [instance.get_materialized_partitions(asset_key) for asset_key in asset_keys]
    if not materialized_sets:
        return set()
    return set.intersection(*materialized_sets)


def _latest_materialization_record(
    instance: dg.DagsterInstance,
    asset_key: dg.AssetKey,
    partition_key: str | None,
):
    if partition_key is None:
        result = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=asset_key),
            limit=1,
        )
    else:
        result = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=asset_key, asset_partitions=[partition_key]),
            limit=1,
        )
    return result.records[0] if result.records else None


def _local_materialization_date(record) -> str:
    return datetime.fromtimestamp(record.timestamp, CN_A_SENSOR_TIMEZONE).date().isoformat()


def _check_passed_for_materialization(
    instance: dg.DagsterInstance,
    check_key: dg.AssetCheckKey,
    materialization_storage_id: int,
) -> bool | None:
    records = instance.event_log_storage.get_asset_check_execution_history(
        check_key,
        limit=CHECK_HISTORY_LIMIT,
        status=_TERMINAL_ASSET_CHECK_STATUSES,
    )
    for record in records:
        check_result = _check_result_for_materialization_ids(
            record,
            {materialization_storage_id},
        )
        if check_result is None:
            continue
        _, passed = check_result
        return passed
    return None


def _check_result_for_materialization_ids(
    record,
    materialization_storage_ids: set[int],
) -> tuple[int, bool] | None:
    if record.status.value not in {"SUCCEEDED", "FAILED"}:
        return None
    event = record.event
    dagster_event = event.dagster_event if event else None
    evaluation = dagster_event.event_specific_data if dagster_event else None
    target = getattr(evaluation, "target_materialization_data", None)
    if not target or target.storage_id not in materialization_storage_ids:
        return None
    if not evaluation.blocking:
        return target.storage_id, False
    return target.storage_id, record.status.value == "SUCCEEDED" and bool(
        evaluation.passed
    )


def _asset_readiness_status_from_check_results(
    *,
    spec: AssetReadinessSpec,
    partition_key: str | None,
    materialization,
    check_results: dict[str, bool | None],
    min_materialization_date: str | None,
    missing_check_reason: str | None = None,
    snapshot_stages: tuple[str, ...] | None = None,
) -> AssetReadinessStatus:
    asset_label = _asset_key_label(spec.asset_key)
    if materialization is None:
        return AssetReadinessStatus(
            asset_key=asset_label,
            partition_key=partition_key,
            ready=False,
            materialized=False,
            checks_passed=False,
            freshness_passed=False,
            materialization_storage_id=None,
            materialization_date=None,
            missing_check_names=spec.blocking_check_names,
            failed_check_names=(),
            reason=f"{asset_label} has no materialization",
        )

    materialization_date = _local_materialization_date(materialization)
    materialization_storage_id = materialization.storage_id
    missing_check_names = []
    failed_check_names = []
    for check_name in spec.blocking_check_names:
        check_passed = check_results.get(check_name)
        if check_passed is None:
            missing_check_names.append(check_name)
        elif not check_passed:
            failed_check_names.append(check_name)

    checks_passed = not missing_check_names and not failed_check_names
    freshness_passed = (
        min_materialization_date is None or materialization_date >= min_materialization_date
    )
    stage = source = file_version = basic_input = None
    wrong_stage = False
    if asset_label in SNAPSHOTS or asset_label == "silver_namechange":
        publication = getattr(materialization, "asset_materialization", None)
        values = publication.metadata if publication else {}
        stage = values[STAGE_KEY].value if STAGE_KEY in values else None
        source = values[SOURCE_KEY].value if SOURCE_KEY in values else None
        if asset_label in SNAPSHOTS and "goldenshare/audit_file_version" in values:
            file_version = version_string(
                values["goldenshare/audit_file_version"].value
            )
        if (
            asset_label == "silver_namechange"
            and "goldenshare/audit_comparison" in values
        ):
            comparison = values["goldenshare/audit_comparison"].value
            if comparison:
                basic_input = comparison["inputs"]["silver_stock_basic"]
        if snapshot_stages is not None or (
            stage and materialization_date == min_materialization_date
        ):
            wrong_stage = (
                stage not in (snapshot_stages or (AFTERNOON,))
                or DAY_KEY not in values
                or values[DAY_KEY].value != min_materialization_date
                or not source
            )
            freshness_passed = freshness_passed and not wrong_stage
    ready = checks_passed and freshness_passed
    if ready:
        reason = "ready"
    elif wrong_stage:
        reason = f"{asset_label} 尚无 {min_materialization_date} 对应时段的股票快照"
    elif not freshness_passed:
        reason = (
            f"{asset_label} materialized at {materialization_date}, "
            f"before required date {min_materialization_date}"
        )
    elif missing_check_names:
        if missing_check_reason:
            reason = (
                f"{asset_label} {missing_check_reason}: {missing_check_names}"
            )
        else:
            reason = f"{asset_label} missing blocking checks: {missing_check_names}"
    else:
        reason = f"{asset_label} failed blocking checks: {failed_check_names}"

    return AssetReadinessStatus(
        asset_key=asset_label,
        partition_key=partition_key,
        ready=ready,
        materialized=True,
        checks_passed=checks_passed,
        freshness_passed=freshness_passed,
        materialization_storage_id=materialization_storage_id,
        materialization_date=materialization_date,
        snapshot_stage=stage,
        snapshot_source=source,
        snapshot_version=file_version,
        stock_basic_input_version=basic_input,
        missing_check_names=tuple(missing_check_names),
        failed_check_names=tuple(failed_check_names),
        reason=reason,
    )


def asset_readiness_status(
    instance: dg.DagsterInstance,
    spec: AssetReadinessSpec,
    *,
    partition_key: str | None = None,
    min_materialization_date: str | None = None,
) -> AssetReadinessStatus:
    materialization = _latest_materialization_record(instance, spec.asset_key, partition_key)
    if materialization is None:
        return _asset_readiness_status_from_check_results(
            spec=spec,
            partition_key=partition_key,
            materialization=None,
            check_results={},
            min_materialization_date=min_materialization_date,
        )
    check_results: dict[str, bool | None] = {}
    for check_name in spec.blocking_check_names:
        check_key = dg.AssetCheckKey(spec.asset_key, check_name)
        check_results[check_name] = _check_passed_for_materialization(
            instance,
            check_key,
            materialization.storage_id,
        )
    return _asset_readiness_status_from_check_results(
        spec=spec,
        partition_key=partition_key,
        materialization=materialization,
        check_results=check_results,
        min_materialization_date=min_materialization_date,
    )


def _silver_index_daily_missing_materialization_status(
    trade_date: str,
) -> AssetReadinessStatus:
    return _asset_readiness_status_from_check_results(
        spec=SILVER_INDEX_DAILY_READINESS_SPEC,
        partition_key=trade_date,
        materialization=None,
        check_results={},
        min_materialization_date=None,
    )


def _gold_stock_daily_qfq_missing_materialization_status(
    trade_date: str,
) -> AssetReadinessStatus:
    return _asset_readiness_status_from_check_results(
        spec=GOLD_STOCK_DAILY_QFQ_READINESS_SPECS[0],
        partition_key=trade_date,
        materialization=None,
        check_results={},
        min_materialization_date=None,
    )


def _silver_index_daily_statuses_for_materialized_prefix(
    instance: dg.DagsterInstance,
    trade_dates: tuple[str, ...],
) -> dict[str, AssetReadinessStatus]:
    materializations = {
        trade_date: _latest_materialization_record(
            instance,
            SILVER_INDEX_DAILY_ASSET_KEY,
            trade_date,
        )
        for trade_date in trade_dates
    }
    materialization_storage_ids = {
        materialization.storage_id
        for materialization in materializations.values()
        if materialization is not None
    }
    check_results_by_storage_id: dict[int, dict[str, bool]] = {
        storage_id: {} for storage_id in materialization_storage_ids
    }
    if materialization_storage_ids:
        for check_name in SILVER_INDEX_DAILY_BLOCKING_CHECKS:
            check_key = dg.AssetCheckKey(SILVER_INDEX_DAILY_ASSET_KEY, check_name)
            matched_storage_ids: set[int] = set()
            records = instance.event_log_storage.get_asset_check_execution_history(
                check_key,
                limit=CHECK_HISTORY_LIMIT,
                status=_TERMINAL_ASSET_CHECK_STATUSES,
            )
            for record in records:
                check_result = _check_result_for_materialization_ids(
                    record,
                    materialization_storage_ids,
                )
                if check_result is None:
                    continue
                storage_id, passed = check_result
                if storage_id in matched_storage_ids:
                    continue
                check_results_by_storage_id[storage_id][check_name] = passed
                matched_storage_ids.add(storage_id)
                if matched_storage_ids == materialization_storage_ids:
                    break

    statuses = {}
    for trade_date, materialization in materializations.items():
        check_results = (
            check_results_by_storage_id.get(materialization.storage_id, {})
            if materialization
            else {}
        )
        statuses[trade_date] = _asset_readiness_status_from_check_results(
            spec=SILVER_INDEX_DAILY_READINESS_SPEC,
            partition_key=trade_date,
            materialization=materialization,
            check_results=check_results,
            min_materialization_date=None,
            missing_check_reason=_MISSING_WITHIN_LATEST_CHECK_HISTORY_WINDOW,
        )
    return statuses


def _gold_stock_daily_qfq_statuses_for_materialized_prefix(
    instance: dg.DagsterInstance,
    trade_dates: tuple[str, ...],
) -> dict[str, AssetReadinessStatus]:
    spec = GOLD_STOCK_DAILY_QFQ_READINESS_SPECS[0]
    materializations = {
        trade_date: _latest_materialization_record(
            instance,
            GOLD_STOCK_DAILY_QFQ_ASSET_KEY,
            trade_date,
        )
        for trade_date in trade_dates
    }
    materialization_storage_ids = {
        materialization.storage_id
        for materialization in materializations.values()
        if materialization is not None
    }
    check_results_by_storage_id: dict[int, dict[str, bool]] = {
        storage_id: {} for storage_id in materialization_storage_ids
    }
    if materialization_storage_ids:
        for check_name in GOLD_STOCK_DAILY_QFQ_CHECKS:
            check_key = dg.AssetCheckKey(GOLD_STOCK_DAILY_QFQ_ASSET_KEY, check_name)
            matched_storage_ids: set[int] = set()
            records = instance.event_log_storage.get_asset_check_execution_history(
                check_key,
                limit=CHECK_HISTORY_LIMIT,
                status=_TERMINAL_ASSET_CHECK_STATUSES,
            )
            for record in records:
                check_result = _check_result_for_materialization_ids(
                    record,
                    materialization_storage_ids,
                )
                if check_result is None:
                    continue
                storage_id, passed = check_result
                if storage_id in matched_storage_ids:
                    continue
                check_results_by_storage_id[storage_id][check_name] = passed
                matched_storage_ids.add(storage_id)
                if matched_storage_ids == materialization_storage_ids:
                    break

    statuses = {}
    for trade_date, materialization in materializations.items():
        check_results = (
            check_results_by_storage_id.get(materialization.storage_id, {})
            if materialization
            else {}
        )
        statuses[trade_date] = _asset_readiness_status_from_check_results(
            spec=spec,
            partition_key=trade_date,
            materialization=materialization,
            check_results=check_results,
            min_materialization_date=None,
            missing_check_reason=_MISSING_WITHIN_LATEST_CHECK_HISTORY_WINDOW,
        )
    return statuses


def select_first_not_ready_silver_index_daily_partition(
    instance: dg.DagsterInstance,
    trade_dates: tuple[str, ...],
) -> tuple[str | None, AssetReadinessStatus | None]:
    if len(trade_dates) > SILVER_INDEX_DAILY_READINESS_WINDOW_LIMIT:
        raise ValueError(
            "silver_index_daily readiness selector is limited to the daily "
            f"{SILVER_INDEX_DAILY_READINESS_WINDOW_LIMIT}-trade-date sensor window."
        )
    if not trade_dates:
        return None, None

    materialized_trade_dates = set(
        instance.get_materialized_partitions(SILVER_INDEX_DAILY_ASSET_KEY)
    )
    first_missing_index = next(
        (
            index
            for index, trade_date in enumerate(trade_dates)
            if trade_date not in materialized_trade_dates
        ),
        None,
    )
    if first_missing_index == 0:
        trade_date = trade_dates[0]
        return trade_date, _silver_index_daily_missing_materialization_status(
            trade_date
        )

    prefix_trade_dates = (
        trade_dates
        if first_missing_index is None
        else trade_dates[:first_missing_index]
    )
    prefix_statuses = _silver_index_daily_statuses_for_materialized_prefix(
        instance,
        prefix_trade_dates,
    )
    for trade_date in prefix_trade_dates:
        status = prefix_statuses[trade_date]
        if not status.ready:
            return trade_date, status

    if first_missing_index is not None:
        trade_date = trade_dates[first_missing_index]
        return trade_date, _silver_index_daily_missing_materialization_status(
            trade_date
        )
    return None, None


def select_first_not_ready_gold_stock_daily_qfq_partition(
    instance: dg.DagsterInstance,
    trade_dates: tuple[str, ...],
) -> tuple[str | None, DatasetReadinessStatus | None]:
    if len(trade_dates) > GOLD_STOCK_DAILY_QFQ_READINESS_WINDOW_LIMIT:
        raise ValueError(
            "gold_stock_daily_qfq readiness selector is limited to the daily "
            f"{GOLD_STOCK_DAILY_QFQ_READINESS_WINDOW_LIMIT}-trade-date sensor window."
        )
    if not trade_dates:
        return None, None

    materialized_trade_dates = set(
        instance.get_materialized_partitions(GOLD_STOCK_DAILY_QFQ_ASSET_KEY)
    )
    first_missing_index = next(
        (
            index
            for index, trade_date in enumerate(trade_dates)
            if trade_date not in materialized_trade_dates
        ),
        None,
    )
    if first_missing_index == 0:
        trade_date = trade_dates[0]
        status = _gold_stock_daily_qfq_missing_materialization_status(trade_date)
        return trade_date, DatasetReadinessStatus(
            ready=status.ready,
            statuses=(status,),
        )

    prefix_trade_dates = (
        trade_dates
        if first_missing_index is None
        else trade_dates[:first_missing_index]
    )
    prefix_statuses = _gold_stock_daily_qfq_statuses_for_materialized_prefix(
        instance,
        prefix_trade_dates,
    )
    for trade_date in prefix_trade_dates:
        asset_status = prefix_statuses[trade_date]
        status = DatasetReadinessStatus(
            ready=asset_status.ready,
            statuses=(asset_status,),
        )
        if not status.ready:
            return trade_date, status

    if first_missing_index is not None:
        trade_date = trade_dates[first_missing_index]
        status = _gold_stock_daily_qfq_missing_materialization_status(trade_date)
        return trade_date, DatasetReadinessStatus(
            ready=status.ready,
            statuses=(status,),
        )
    return None, None


def dataset_readiness_status(
    instance: dg.DagsterInstance,
    specs: tuple[AssetReadinessSpec, ...],
    *,
    partition_key: str | None = None,
    min_materialization_date: str | None = None,
) -> DatasetReadinessStatus:
    statuses = tuple(
        asset_readiness_status(
            instance,
            spec,
            partition_key=partition_key,
            min_materialization_date=min_materialization_date,
        )
        for spec in specs
    )
    return DatasetReadinessStatus(
        ready=all(status.ready for status in statuses),
        statuses=statuses,
    )


def partition_dataset_readiness_status_from_latest_checks(
    instance: dg.DagsterInstance,
    specs: tuple[AssetReadinessSpec, ...],
    *,
    partition_key: str,
    min_materialization_date: str | None = None,
) -> DatasetReadinessStatus:
    if not partition_key:
        raise ValueError("partition_key is required for partition batch readiness.")

    materializations = {
        spec.asset_key: _latest_materialization_record(
            instance,
            spec.asset_key,
            partition_key,
        )
        for spec in specs
    }
    check_keys = tuple(
        dg.AssetCheckKey(spec.asset_key, check_name)
        for spec in specs
        if materializations[spec.asset_key] is not None
        for check_name in spec.blocking_check_names
    )
    check_records_by_key = (
        instance.event_log_storage.get_latest_asset_check_execution_by_key(
            check_keys,
            partition_filter=PartitionKeyFilter(key=partition_key),
        )
        if check_keys
        else {}
    )

    statuses = []
    for spec in specs:
        materialization = materializations[spec.asset_key]
        check_results: dict[str, bool | None] = {}
        if materialization is not None:
            materialization_storage_ids = {materialization.storage_id}
            for check_name in spec.blocking_check_names:
                check_key = dg.AssetCheckKey(spec.asset_key, check_name)
                check_record = check_records_by_key.get(check_key)
                check_result = (
                    _check_result_for_materialization_ids(
                        check_record,
                        materialization_storage_ids,
                    )
                    if check_record is not None
                    else None
                )
                check_results[check_name] = (
                    check_result[1] if check_result is not None else None
                )
        statuses.append(
            _asset_readiness_status_from_check_results(
                spec=spec,
                partition_key=partition_key,
                materialization=materialization,
                check_results=check_results,
                min_materialization_date=min_materialization_date,
            )
        )

    return DatasetReadinessStatus(
        ready=all(status.ready for status in statuses),
        statuses=tuple(statuses),
    )


def stock_snapshot_statuses(instance, day, stages, *, raw_only=False):
    """Latest publications and the checks targeted at each one, without history scans."""
    specs = (
        (RAW_STOCK_BASIC_READINESS_SPEC,)
        if raw_only
        else (
            RAW_STOCK_BASIC_READINESS_SPEC,
            SILVER_STOCK_BASIC_READINESS_SPEC,
            SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
        )
    )
    records = {
        item.asset_entry.asset_key: item.asset_entry.last_materialization_record
        for item in instance.get_asset_records([spec.asset_key for spec in specs])
    }
    keys = [
        dg.AssetCheckKey(spec.asset_key, name)
        for spec in specs
        if records.get(spec.asset_key)
        for name in spec.blocking_check_names
    ]
    checks = {}
    if keys:
        for info in instance.event_log_storage.get_asset_check_partition_info(keys):
            key = info.check_key
            if (
                info.latest_execution_status is not None
                and info.latest_target_materialization_storage_id
                == records[key.asset_key].storage_id
            ):
                checks.setdefault(key.asset_key, {})[key.name] = (
                    info.latest_execution_status.value == "SUCCEEDED"
                )
    return tuple(
        _asset_readiness_status_from_check_results(
            spec=spec,
            partition_key=None,
            materialization=records.get(spec.asset_key),
            check_results=checks.get(spec.asset_key, {}),
            min_materialization_date=day,
            snapshot_stages=stages,
        )
        for spec in specs
    )


def stock_snapshot_complete(statuses):
    return (
        all(s.ready for s in statuses)
        and len({(s.snapshot_stage, s.snapshot_source) for s in statuses}) == 1
    )


def stock_basic_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
    *,
    morning: bool = False,
) -> DatasetReadinessStatus:
    if morning:
        statuses = stock_snapshot_statuses(instance, trade_date, (MORNING, RECHECK))
        return DatasetReadinessStatus(ready=stock_snapshot_complete(statuses), statuses=statuses)
    return dataset_readiness_status(
        instance,
        STOCK_BASIC_READINESS_SPECS,
        min_materialization_date=trade_date,
    )


def stock_basic_ready_without_freshness(
    instance: dg.DagsterInstance,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(instance, STOCK_BASIC_READINESS_SPECS)


def raw_tushare_stock_basic_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_STOCK_BASIC_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def silver_stock_basic_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_BASIC_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def silver_stock_lifecycle_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def silver_stock_lifecycle_ready_without_freshness(
    instance: dg.DagsterInstance,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
    )


def raw_tushare_namechange_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_NAMECHANGE_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def silver_namechange_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_NAMECHANGE_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def silver_stock_identity_map_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC,
        min_materialization_date=trade_date,
    )


def suspend_d_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        SUSPEND_D_READINESS_SPECS,
        partition_key=trade_date,
    )


def raw_tushare_suspend_d_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_SUSPEND_D_READINESS_SPEC,
        partition_key=trade_date,
    )


def raw_tushare_stock_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_STOCK_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )


def stock_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        STOCK_DAILY_READINESS_SPECS,
        partition_key=trade_date,
    )


def silver_stock_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )


def raw_tushare_adj_factor_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_ADJ_FACTOR_READINESS_SPEC,
        partition_key=trade_date,
    )


def adj_factor_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        ADJ_FACTOR_READINESS_SPECS,
        partition_key=trade_date,
    )


def gold_stock_daily_qfq_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        GOLD_STOCK_DAILY_QFQ_READINESS_SPECS,
        partition_key=trade_date,
    )


def raw_stk_mins_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        RAW_STK_MINS_READINESS_SPECS,
        partition_key=trade_date,
    )


def silver_stk_mins_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        SILVER_STK_MINS_READINESS_SPECS,
        partition_key=trade_date,
    )


def gold_stk_mins_qfq_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> DatasetReadinessStatus:
    return dataset_readiness_status(
        instance,
        GOLD_STK_MINS_QFQ_READINESS_SPECS,
        partition_key=trade_date,
    )


def raw_index_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        RAW_INDEX_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )


def silver_index_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_INDEX_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )


def silver_index_basic_ready(instance: dg.DagsterInstance) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_INDEX_BASIC_READINESS_SPEC,
    )


def gold_market_major_indices_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        GOLD_MARKET_MAJOR_INDICES_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )


@dataclass(frozen=True)
class ConfirmedReadinessStatus:
    ready: bool
    reason_code: str
    reason: str
    version: str | None = None
    physical_logical_sha256: str | None = None
    materialization_storage_id: int | None = None
    check_results: dict[str, bool | None] | None = None


def stock_suspend_confirmed_readiness(
    instance: dg.DagsterInstance,
    connection: duckdb.DuckDBPyConnection,
    *,
    lake_root: Path,
) -> ConfirmedReadinessStatus:
    """Validate the file once, then the latest publication/checks; never seek old green events."""
    version = confirmed_contract.STOCK_SUSPEND_CONFIRMED_VERSION
    physical_hash = None
    materialization_id = None
    check_results = dict.fromkeys(confirmed_contract.STOCK_SUSPEND_CONFIRMED_CHECKS)

    def result(code: str, reason: str) -> ConfirmedReadinessStatus:
        return ConfirmedReadinessStatus(
            code == "ok", code, reason, version, physical_hash, materialization_id,
            check_results,
        )

    path = silver_stock_suspend_confirmed_path(lake_root)
    try:
        confirmed_contract.assert_suspend_path(path, root=lake_root)
        inspection = confirmed_contract.inspect_confirmed_file(connection, path)
        loaded = confirmed_contract.load_confirmed_relation(
            connection, inspection, relation_name="confirmed_readiness",
        )
        validation = confirmed_contract.validate_confirmed_content(connection, loaded.relation_name)
        physical_hash = validation.logical_sha256
        if not validation.passed:
            return result(validation.reason_code, "历史固定停牌事实未通过批准内容校验。")
    except (OSError, duckdb.Error, confirmed_contract.ConfirmedFactsError) as error:
        return result(getattr(error, "reason_code", "physical_read_failed"),
                      f"历史固定停牌事实无法校验：{type(error).__name__}。")

    asset_key = dg.AssetKey(confirmed_contract.STOCK_SUSPEND_CONFIRMED_ASSET_KEY)
    identity_metadata = {
        CONFIRMED_FACT_VERSION_METADATA_KEY: version,
        CONFIRMED_FACT_LOGICAL_SHA256_METADATA_KEY: physical_hash,
    }
    try:
        records = instance.fetch_materializations(dg.AssetRecordsFilter(asset_key=asset_key), limit=1).records
        if not records:
            return result("publication_missing", "历史固定停牌事实尚无发布记录。")
        record = records[0]
        materialization_id = record.storage_id
        materialization = record.asset_materialization
        if materialization.asset_key != asset_key or materialization.partition is not None:
            return result("publication_partition_mismatch", "固定事实最新发布记录不是该无分区资产。")
        for key, expected in {**identity_metadata, DAGSTER_URI_METADATA_KEY: str(path)}.items():
            if getattr(materialization.metadata.get(key), "value", None) != expected:
                return result("publication_identity_mismatch", "固定事实最新发布身份与当前文件不一致。")
        for name in confirmed_contract.STOCK_SUSPEND_CONFIRMED_CHECKS:
            history = instance.event_log_storage.get_asset_check_execution_history(
                dg.AssetCheckKey(asset_key, name), limit=1,
            )
            if not history:
                continue
            latest = history[0]
            event = latest.event.dagster_event if latest.event else None
            evaluation = event.event_specific_data if event else None
            target = getattr(evaluation, "target_materialization_data", None)
            check_results[name] = bool(
                latest.status == AssetCheckExecutionRecordStatus.SUCCEEDED
                and evaluation is not None
                and evaluation.asset_key == asset_key
                and evaluation.check_name == name
                and evaluation.passed and evaluation.blocking
                and evaluation.partition is None
                and target is not None and target.storage_id == materialization_id
                and all(getattr(evaluation.metadata.get(key), "value", None) == expected
                        for key, expected in identity_metadata.items())
            )
    except Exception as error:  # noqa: BLE001 -- storage observation fails closed without writes.
        # Event storage is an observation gate; do not repair it or write an event here.
        return result("event_read_failed", f"固定事实发布/检查记录暂不可读：{type(error).__name__}。")
    if not all(value is True for value in check_results.values()):
        return result("checks_not_ready", "固定事实最新检查缺失、未通过、进行中或不属于当前发布。")
    return result("ok", "固定停牌事实的文件、发布和最新检查一致；无每日刷新要求。")


def status_payload(status: DatasetReadinessStatus) -> list[dict[str, object]]:
    return [
        {
            "asset_key": asset_status.asset_key,
            "partition_key": asset_status.partition_key,
            "ready": asset_status.ready,
            "materialized": asset_status.materialized,
            "checks_passed": asset_status.checks_passed,
            "freshness_passed": asset_status.freshness_passed,
            "materialization_storage_id": asset_status.materialization_storage_id,
            "materialization_date": asset_status.materialization_date,
            "missing_check_names": list(asset_status.missing_check_names),
            "failed_check_names": list(asset_status.failed_check_names),
            "reason": asset_status.reason,
        }
        for asset_status in status.statuses
    ]
