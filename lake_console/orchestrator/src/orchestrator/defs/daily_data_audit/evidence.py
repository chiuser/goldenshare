import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import dagster as dg
import sqlalchemy as sa
from dagster._core.event_api import EventLogRecord
from dagster._core.events.log import EventLogEntry
from dagster._core.storage.asset_check_execution_record import AssetCheckExecutionRecord
from dagster._core.storage.event_log.schema import (
    AssetCheckExecutionsTable as Checks,
)
from dagster._core.storage.event_log.schema import (
    SqlEventLogStorageTable as Events,
)
from dagster._core.storage.event_log.sql_event_log import SqlEventLogStorage
from dagster._serdes import deserialize_value
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.catalog.lake_assets import (
    SILVER_STOCK_DAILY_CHECKS,
    get_lake_asset_catalog_entry,
)
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.daily_data_audit.registry import (
    DAILY_SNAPSHOTS,
    DC_CONCEPT_CLASSIFICATION,
    DELIVERY_DATE_FIELDS,
    FIXED_SNAPSHOTS,
    LATE_STOCK_DAILY_COVERAGE_CHECKS,
    OUTSIDE_LOCAL,
    SILVER_INDEX_PERIOD,
    AuditTarget,
    targets_for_day,
)
from orchestrator.defs.io.lake_file_version import legacy_candidate
from orchestrator.defs.io.stock_silver_publication import stock_receipt_matches
from orchestrator.defs.paths import silver_stock_daily_path
from orchestrator.defs.run_contracts.stock_basic import (
    AFTERNOON,
    DAY_KEY,
    SNAPSHOTS,
    STAGE_KEY,
)

STOCK_DAILY = "silver_stock_daily"
SUMMARY_JOB = "daily_data_audit_summary_job"
SUMMARY_META = "data_audit_summary"
INDEX_MINUTE_JOB = "daily_data_audit_index_minute_job"
INDEX_MINUTE_META = "data_audit_result"
AUDIT_ASSET_TAG = "audit/asset_key"
AUDIT_PUBLICATION_TAG = "audit/target_publication_run_id"
BUSINESS_DATE_TAG = "audit/business_date"
SHANGHAI = ZoneInfo("Asia/Shanghai")
logger = logging.getLogger(__name__)


@dataclass
class DeliveryEvidence:
    materialization: EventLogRecord | None = None
    checks: dict[str, AssetCheckExecutionRecord] = field(default_factory=dict)


def metadata(record) -> dict:
    return {
        name.removeprefix("goldenshare/"): item.value
        for name, item in record.metadata.items()
    }


def _event_metadata_fields(connection):
    path = (
        "dagster_event",
        "event_specific_data",
        "materialization",
        "metadata_entries",
    )
    if connection.dialect.name == "postgresql":
        entries = sa.cast(Events.c.event, JSONB)[path]
        item = sa.func.jsonb_array_elements(entries).column_valued("entry")
        label = sa.cast(item, JSONB)["label"].as_string()
        value = sa.cast(item, JSONB)[("entry_data", "text")].as_string()
    else:
        fields = sa.func.json_each(Events.c.event, "$." + ".".join(path)).table_valued(
            "value"
        )
        label = sa.func.json_extract(fields.c.value, "$.label")
        value = sa.func.json_extract(fields.c.value, "$.entry_data.text")
    return label, value


def _delivery_date_matches(connection, target):
    label, value = _event_metadata_fields(connection)
    names = (
        *DELIVERY_DATE_FIELDS,
        *(f"goldenshare/{key}" for key in DELIVERY_DATE_FIELDS),
    )
    return sa.exists(
        sa.select(1)
        .where(
            label.in_(names),
            sa.or_(
                target.c.trade_date_only.is_(False),
                label.in_(("trade_date", "goldenshare/trade_date")),
            ),
            sa.func.replace(value, "-", "") == sa.func.replace(target.c.as_of, "-", ""),
        )
        .correlate(Events, target)
    )


def _publication_at_date(connection, scoped, midnight, snapshot_cutoff, partition_match):
    # Older snapshots have neither field. A morning/manual event must not hide
    # a valid afternoon publication or stand in for a missing one.
    label, value = _event_metadata_fields(connection)
    other_stage = sa.exists(
        sa.select(1)
        .where(
            sa.or_(
                sa.and_(label == STAGE_KEY, value != AFTERNOON),
                sa.and_(label == DAY_KEY, value != scoped.c.as_of),
            )
        )
        .correlate(Events, scoped)
    )
    return sa.and_(
        sa.or_(
            scoped.c.asset_key.not_in(
                tuple(dg.AssetKey(k).to_string() for k in SNAPSHOTS)
            ),
            scoped.c.as_of.is_(None),
            ~other_stage,
        ),
        Events.c.asset_key == scoped.c.asset_key,
        partition_match,
        Events.c.dagster_event_type == "ASSET_MATERIALIZATION",
        Events.c.timestamp <= scoped.c.cutoff,
        sa.or_(
            scoped.c.as_of.is_(None),
            _delivery_date_matches(connection, scoped),
            sa.and_(
                scoped.c.day_snapshot,
                Events.c.timestamp >= midnight,
                Events.c.timestamp < snapshot_cutoff,
            ),
        ),
    )


def _audit_day_bounds(day):
    start = datetime.combine(day, time.min, SHANGHAI).astimezone(UTC).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def _publication_cutoff(asset, cutoff, snapshot_cutoff):
    if asset == DC_CONCEPT_CLASSIFICATION:
        # The event predicate is inclusive. Midnight belongs to the next release day.
        return min(cutoff, snapshot_cutoff - timedelta.resolution)
    return min(cutoff, snapshot_cutoff) if asset in FIXED_SNAPSHOTS else cutoff


def load_evidence(
    instance: dg.DagsterInstance,
    targets: tuple[AuditTarget, ...],
    day: date,
    observed_at: datetime,
) -> dict[str, DeliveryEvidence]:
    return {
        asset: bundle
        for (asset, _), bundle in load_partition_evidence(instance, targets, day, observed_at).items()
    }


def _publication_targets(targets):
    eligible = [
        target
        for target in targets
        if target.asset_key not in OUTSIDE_LOCAL
        and (
            target.partition is not None
            or target.asset_key in FIXED_SNAPSHOTS
            or target.exact_as_of
            and target.frequency == "日更"
        )
    ]
    return {(dg.AssetKey(item.asset_key).to_string(), item.partition): item for item in eligible}


def load_publication_evidence(connection, targets, day, observed_at):
    """Read the latest applicable publication per requested partition without querying Checks."""
    cutoff = observed_at.astimezone(UTC).replace(tzinfo=None)
    return _load_publication_evidence(connection, _publication_targets(targets), day, cutoff)


def _load_publication_evidence(connection, keys, day, cutoff, *, new_runless_checks=()):
    if not keys:
        return {}
    midnight, snapshot_cutoff = _audit_day_bounds(day)
    scoped = (
        sa.values(
            sa.column("asset_key", sa.Text),
            sa.column("partition", sa.Text),
            sa.column("cutoff", sa.DateTime),
            sa.column("as_of", sa.Text),
            sa.column("day_snapshot", sa.Boolean),
            sa.column("trade_date_only", sa.Boolean),
        )
        .data(
            [
                (
                    key,
                    target.partition,
                    _publication_cutoff(target.asset_key, cutoff, snapshot_cutoff),
                    target.expected_date.isoformat()
                    if target.exact_as_of and target.expected_date
                    else None,
                    target.asset_key in DAILY_SNAPSHOTS,
                    target.asset_key in SILVER_INDEX_PERIOD,
                )
                for (key, _), target in keys.items()
            ]
        )
        .cte("audit_targets")
    )
    evidence = {}
    last_event = (
        sa.select(Events.c.id)
        .where(_publication_at_date(
            connection, scoped, midnight, snapshot_cutoff,
            Events.c.partition.is_not_distinct_from(scoped.c.partition),
        ))
        .order_by(Events.c.id.desc())
        .limit(1)
        .correlate(scoped)
        .scalar_subquery()
    )
    materializations = sa.select(
        scoped.c.asset_key, scoped.c.partition, Events.c.id, Events.c.event
    ).select_from(scoped.outerjoin(Events, Events.c.id == last_event))
    if new_runless_checks:
        # Runless evaluations use run_id='', which can be inserted only once
        # per (asset, check, partition). Detect this before replacing a file,
        # including older checks no longer bound to the latest materialization.
        occupied = sa.select(Checks.c.check_name).where(
            Checks.c.asset_key == scoped.c.asset_key,
            Checks.c.partition == scoped.c.partition,
            Checks.c.run_id == "",
            sa.tuple_(Checks.c.asset_key, Checks.c.check_name).in_(
                [(key.asset_key.to_string(), key.name) for key in new_runless_checks]
            ),
        ).correlate(scoped).limit(1).scalar_subquery()
        materializations = materializations.add_columns(occupied.label("occupied"))
    for row in connection.execute(materializations).mappings():
        if row.get("occupied") is not None:
            raise ValueError(f"{row['asset_key']} {row['partition']} 既有无任务编号检查占用登记位置 {row['occupied']}")
        target = keys[row["asset_key"], row["partition"]]
        record = (
            None
            if row["id"] is None
            else EventLogRecord(
                row["id"], deserialize_value(row["event"], EventLogEntry)
            )
        )
        evidence[target.asset_key, target.partition] = DeliveryEvidence(record)
    return evidence


def occupied_runless_checks(instance, requested):
    """Exact (asset, date, check) keys. Old publications also own their slots."""
    if not requested:
        return set()
    scope = (
        sa.values(
            sa.column("asset_key", sa.Text),
            sa.column("partition", sa.Text),
            sa.column("check_name", sa.Text),
        )
        .data(
            [
                (dg.AssetKey(asset).to_string(), day, name)
                for asset, day, name in sorted(set(requested))
            ]
        )
        .cte("requested_checks")
    )
    query = sa.select(scope).select_from(
        scope.join(
            Checks,
            sa.and_(
                Checks.c.asset_key == scope.c.asset_key,
                Checks.c.partition == scope.c.partition,
                Checks.c.check_name == scope.c.check_name,
                Checks.c.run_id == "",
            ),
        )
    )
    with instance.event_log_storage.index_connection() as connection:
        return {
            (dg.AssetKey.from_db_string(key).to_user_string(), day, name)
            for key, day, name in connection.execute(query)
        }


def load_partition_evidence(
    instance: dg.DagsterInstance,
    targets: tuple[AuditTarget, ...],
    day: date,
    observed_at: datetime,
    *,
    require_unambiguous_checks: bool = False,
    new_runless_checks: tuple[dg.AssetCheckKey, ...] = (),
) -> dict[tuple[str, str | None], DeliveryEvidence]:
    """Two reads across the exact asset/partition pairs. No reads of asset files."""
    return _load_scoped_partition_evidence(
        instance, _publication_targets(targets), day, observed_at,
        require_unambiguous_checks=require_unambiguous_checks,
        new_runless_checks=new_runless_checks,
    )


def _load_scoped_partition_evidence(
    instance, keys, day, observed_at, *, require_unambiguous_checks, new_runless_checks=()
):
    """Read caller-selected partitions after applying that caller's delivery scope."""
    storage = instance.event_log_storage
    if not isinstance(storage, SqlEventLogStorage):
        raise TypeError("data audit requires SQL event storage")
    return _read_checked_evidence(
        storage.index_connection, keys, day, observed_at,
        require_unambiguous_checks=require_unambiguous_checks, new_runless_checks=new_runless_checks,
    )


def latest_mapping_evidence(index_connection, observed_at):
    """Keep the later publication outside the business day's snapshot."""
    day = observed_at.astimezone(SHANGHAI).date()
    targets = (t for t in targets_for_day(day, {}) if t.asset_key == DC_CONCEPT_CLASSIFICATION)
    evidence = _read_checked_evidence(
        index_connection, _publication_targets(targets), day, observed_at, require_unambiguous_checks=False,
        propagate_check_errors=True,
    )
    return evidence.get((DC_CONCEPT_CLASSIFICATION, None))


def _read_checked_evidence(
    index_connection, keys, day, observed_at, *, require_unambiguous_checks, new_runless_checks=(),
    propagate_check_errors=False,
):
    if not keys:
        return {}
    cutoff = observed_at.astimezone(UTC).replace(tzinfo=None)
    with index_connection() as connection:
        evidence = _load_publication_evidence(connection, keys, day, cutoff, new_runless_checks=new_runless_checks)
        check_scope = [
            (
                key,
                target.partition,
                name,
                evidence[target.asset_key, target.partition].materialization.storage_id,
                evidence[target.asset_key, target.partition].materialization.run_id
                if target.asset_key in SILVER_INDEX_PERIOD
                else None,
            )
            for (key, _), target in keys.items()
            if evidence[target.asset_key, target.partition].materialization is not None
            for name in target.check_names
        ]
        if not check_scope:
            return evidence
        scope = (
            sa.values(
                sa.column("asset_key", sa.Text),
                sa.column("partition", sa.Text),
                sa.column("check_name", sa.Text),
                sa.column("materialization_id", sa.BigInteger),
                sa.column("producer_run_id", sa.Text),
            )
            .data(check_scope)
            .cte("audit_checks")
        )
        binding = Checks.c.materialization_event_storage_id == scope.c.materialization_id
        if require_unambiguous_checks:
            # A later check for this partition targeting a different publication is
            # a conflict for a repair writer, never permission to publish another check.
            binding = sa.or_(binding, sa.and_(
                Checks.c.partition == scope.c.partition,
                Checks.c.evaluation_event_storage_id > scope.c.materialization_id,
            ))
        last_check = (
            sa.select(Checks.c.id)
            .where(
                Checks.c.asset_key == scope.c.asset_key,
                Checks.c.check_name == scope.c.check_name,
                binding,
                sa.or_(
                    scope.c.producer_run_id.is_(None),
                    Checks.c.run_id == scope.c.producer_run_id,
                    Checks.c.check_name.in_(tuple(LATE_STOCK_DAILY_COVERAGE_CHECKS.values())),
                ),
                # Legacy checks can omit their own partition. The native
                # target still points to the exact partitioned publication.
                sa.or_(
                    Checks.c.partition.is_(None),
                    Checks.c.partition == scope.c.partition,
                ),
                Checks.c.execution_status.in_(("SUCCEEDED", "FAILED")),
                Checks.c.evaluation_event_timestamp <= cutoff,
            )
            .order_by(Checks.c.evaluation_event_storage_id.desc())
            .limit(1)
            .correlate(scope)
            .scalar_subquery()
        )
        query = sa.select(Checks, scope.c.partition.label("audit_target_partition")).select_from(
            scope.join(Checks, Checks.c.id == last_check)
        )
        try:
            evaluations = connection.execute(query).mappings().all()
        except SQLAlchemyError:
            if require_unambiguous_checks or propagate_check_errors:
                raise
            logger.exception("无法读取本批 Check 记录")
            return evidence
        for row in evaluations:
            target = keys[row["asset_key"], row["audit_target_partition"]]
            check_key = dg.AssetCheckKey(
                dg.AssetKey(target.asset_key), row["check_name"]
            )
            record = AssetCheckExecutionRecord.from_db_row(row, check_key)
            current = evidence[target.asset_key, target.partition]
            reference = (
                record.evaluation.target_materialization_data
                if record.evaluation
                else None
            )
            if (
                reference
                and reference.run_id == current.materialization.run_id
                and reference.storage_id == current.materialization.storage_id
            ):
                current.checks[row["check_name"]] = record
            elif require_unambiguous_checks:
                raise ValueError(f"检查未绑定最新物化 {target.asset_key} {target.partition} {check_key}")
    return evidence


def find_audit_changes(instance, targets, rows, day, observed_at, *, partitions_by_asset=None):
    """Read only changed asset keys and observation times from the event index."""
    cutoff = observed_at.astimezone(UTC).replace(tzinfo=None)
    midnight, snapshot_cutoff = _audit_day_bounds(day)
    day_scope = []
    check_scope = []
    keys = {}
    for target in targets:
        asset = target.asset_key
        row = rows[asset]
        expected = row["update"]["expected_date"]
        if asset in OUTSIDE_LOCAL:
            continue
        native_key = dg.AssetKey(asset).to_string()
        keys[native_key] = asset
        partitions = (partitions_by_asset or {}).get(asset, (row["scope"]["partition_key"],))
        for partition in partitions:
            if partition is None and asset not in FIXED_SNAPSHOTS and not (
                target.exact_as_of and target.frequency == "日更"
            ):
                continue
            day_scope.append((
                native_key, partition,
                _publication_cutoff(asset, cutoff, snapshot_cutoff),
                expected if target.exact_as_of else None,
                asset in DAILY_SNAPSHOTS, asset in SILVER_INDEX_PERIOD,
                datetime.fromisoformat(row["observed_at"]).astimezone(UTC).replace(tzinfo=None),
            ))
        check_scope.extend((native_key, name) for name in target.check_names)
    if not day_scope:
        return {}
    scope = sa.values(
        sa.column("asset_key", sa.Text), sa.column("partition", sa.Text),
        sa.column("cutoff", sa.DateTime), sa.column("as_of", sa.Text),
        sa.column("day_snapshot", sa.Boolean), sa.column("trade_date_only", sa.Boolean),
        sa.column("observed_at", sa.DateTime),
    ).data(day_scope).cte("audit_refresh_scope")
    with instance.event_log_storage.index_connection() as connection:
        def latest_id(partition_match):
            return (
                sa.select(Events.c.id)
                .where(_publication_at_date(connection, scope, midnight, snapshot_cutoff, partition_match))
                .order_by(Events.c.id.desc()).limit(1).correlate(scope).scalar_subquery()
            )

        # Equality lets PostgreSQL seek directly into idx_events_by_asset_partition.
        # Fixed snapshots have no partition and use the asset index instead.
        latest = sa.case(
            (scope.c.partition.is_(None), latest_id(Events.c.partition.is_(None))),
            else_=latest_id(Events.c.partition == scope.c.partition),
        )
        publications = sa.select(
            scope.c.asset_key, scope.c.observed_at, scope.c.partition,
            scope.c.trade_date_only, Events.c.id, Events.c.timestamp, Events.c.run_id,
        ).select_from(scope.join(Events, Events.c.id == latest)).cte("audit_refresh_publications")
        changes = sa.select(
            publications.c.asset_key, publications.c.timestamp.label("changed_at"),
        ).where(publications.c.timestamp > publications.c.observed_at)
        if check_scope:
            # Folding a one-row list into constants makes PostgreSQL scan the
            # check's history even when the publication id is available.
            names = sa.values(
                sa.column("asset_key", sa.Text), sa.column("check_name", sa.Text),
            ).data(check_scope).cte("audit_refresh_checks").prefix_with("MATERIALIZED", dialect="postgresql")
            # Correlate the aggregate with the publication so the index lookup
            # includes its materialization id, even when the check runs much later.
            last_check = sa.select(sa.func.max(Checks.c.evaluation_event_timestamp)).where(
                Checks.c.asset_key == names.c.asset_key,
                Checks.c.check_name == names.c.check_name,
                Checks.c.materialization_event_storage_id == publications.c.id,
                sa.or_(Checks.c.partition.is_(None), Checks.c.partition == publications.c.partition),
                sa.or_(
                    publications.c.trade_date_only.is_(False),
                    Checks.c.run_id == publications.c.run_id,
                    Checks.c.check_name.in_(tuple(LATE_STOCK_DAILY_COVERAGE_CHECKS.values())),
                ),
                Checks.c.execution_status.in_(("SUCCEEDED", "FAILED")),
                Checks.c.evaluation_event_timestamp > publications.c.observed_at,
                Checks.c.evaluation_event_timestamp <= cutoff,
            ).correlate(publications, names).scalar_subquery()
            checks = sa.select(publications.c.asset_key, last_check.label("changed_at")).select_from(
                publications.join(names, names.c.asset_key == publications.c.asset_key)
            )
            changes = changes.union_all(checks)
        hits = changes.subquery()
        latest_change = sa.func.max(hits.c.changed_at)
        query = sa.select(hits.c.asset_key, latest_change).group_by(hits.c.asset_key).having(latest_change.is_not(None))
        return {
            keys[key]: timestamp.replace(tzinfo=UTC).timestamp()
            for key, timestamp in connection.execute(query)
        }


def verified_stock_version(instance, root, asset, record, path, published, current):
    if not legacy_candidate(published, current):
        return False
    try:
        producer = instance.get_run_by_id(record.run_id)
    except SQLAlchemyError:
        logger.warning("暂无法核实 %s 生产运行", asset, exc_info=True)
        return False
    return bool(
        producer and producer.status == dg.DagsterRunStatus.SUCCESS
        and stock_receipt_matches(
            root, asset, path, producer.root_run_id or producer.run_id, published
        )
        and stat_version(path) == current
    )


def verified_stock_daily(instance, root, day):
    """Return the published daily quote file only when its own Checks passed."""
    path = silver_stock_daily_path(root, day)
    version = stat_version(path)
    if version is None:
        return None
    trade_date = date.fromisoformat(day)
    target = AuditTarget(
        get_lake_asset_catalog_entry(STOCK_DAILY),
        day, trade_date, True, SILVER_STOCK_DAILY_CHECKS, False, "日更",
    )
    try:
        bundle = load_evidence(instance, (target,), trade_date, datetime.now(SHANGHAI)).get(STOCK_DAILY)
    except SQLAlchemyError:
        logger.warning("暂无法读取 %s 股票日线的齐备证据", day, exc_info=True)
        return None
    if not bundle or not bundle.materialization or not all(
        name in bundle.checks and bundle.checks[name].evaluation.passed for name in SILVER_STOCK_DAILY_CHECKS
    ):
        return None
    published = metadata(bundle.materialization.asset_materialization).get("audit_file_version")
    if published == version or verified_stock_version(
        instance, root, STOCK_DAILY, bundle.materialization, path, published, version
    ):
        # Protect the read with the current observation, reference the original publication.
        return path, version, published
    return None


def read_summary(instance: dg.DagsterInstance, business_date: date) -> dict | None:
    records = instance.get_run_records(
        filters=dg.RunsFilter(
            job_name=SUMMARY_JOB,
            tags={BUSINESS_DATE_TAG: business_date.isoformat()},
            statuses=[dg.DagsterRunStatus.SUCCESS],
        ),
        limit=1,
    )
    if not records:
        return None
    records = instance.get_records_for_run(
        records[0].dagster_run.run_id,
        of_type=dg.DagsterEventType.STEP_OUTPUT,
        limit=1,
    ).records
    if not records:
        return None
    entry = records[0].event_log_entry.dagster_event.step_output_data.metadata.get(
        SUMMARY_META
    )
    if (
        entry
        and entry.value["schema_version"] == 1
        and entry.value["business_date"] == business_date.isoformat()
    ):
        return entry.value
    return None


def read_index_minute_result(instance, day, asset_key, publication_run_id, observed_at):
    runs = instance.get_run_records(
        filters=dg.RunsFilter(
            job_name=INDEX_MINUTE_JOB,
            statuses=[dg.DagsterRunStatus.SUCCESS],
            tags={
                BUSINESS_DATE_TAG: day.isoformat(),
                AUDIT_ASSET_TAG: asset_key,
                AUDIT_PUBLICATION_TAG: publication_run_id,
            },
            updated_before=observed_at,
        ),
        order_by="update_timestamp",
        limit=1,
    )
    if not runs:
        return None
    outputs = instance.get_records_for_run(
        runs[0].dagster_run.run_id, of_type=dg.DagsterEventType.STEP_OUTPUT, limit=1,
    ).records
    if not outputs:
        return None
    output = outputs[0]
    event = output.event_log_entry.dagster_event
    if event.step_key != "audit_index_minute":
        return None
    entry = event.step_output_data.metadata.get(INDEX_MINUTE_META)
    if not isinstance(entry, dg.JsonMetadataValue) or not isinstance(entry.value, dict):
        return None
    result = entry.value
    if not all(isinstance(result.get(key), dict) for key in ("scope", "version", "completeness", "files")):
        return None
    if result.get("target_publication_run_id") != publication_run_id:
        return None
    return output, result


def get_completeness(
    instance: dg.DagsterInstance, scope: dict, version: dict
) -> dict | None:
    """Return only the published result for the caller's exact input and target versions."""
    if not version.get("target_version") or not version.get("rule_version"):
        return None
    summary = read_summary(instance, date.fromisoformat(scope["business_date"]))
    if summary is not None:
        for row in summary["rows"]:
            if row["scope"] == scope and row["version"] == version:
                return row["completeness"]
    return None
