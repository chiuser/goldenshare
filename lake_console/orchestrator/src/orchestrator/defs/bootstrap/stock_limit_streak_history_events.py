"""Batch reads of existing publications. Only the explicit writer reports Gold events."""

import itertools

import dagster as dg
import sqlalchemy as sa
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluation,
)
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData as Target,
)
from dagster._core.events.log import EventLogEntry
from dagster._core.storage.event_log.schema import (
    AssetCheckExecutionsTable as Checks,
)
from dagster._core.storage.event_log.schema import (
    DynamicPartitionsTable as Partitions,
)
from dagster._core.storage.event_log.schema import (
    SqlEventLogStorageTable as Events,
)
from dagster._serdes import deserialize_value

from orchestrator.defs.assets.stock_limit_streak import materialization_metadata
from orchestrator.defs.bootstrap.stock_limit_streak_history_inputs import (
    START,
    check_stop,
    verify_silver,
)
from orchestrator.defs.catalog.lake_assets import get_lake_asset_catalog_entry
from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.io.limit_list_d import fingerprint
from orchestrator.defs.partitions import cn_a_stock_trade_days
from orchestrator.defs.run_contracts import stock_limit_streak as c

DAILY = "silver_stock_daily"
SUSPEND = "silver_stock_suspend_daily"
OLD_DAILY = {
    "silver_stock_daily_" + suffix
    for suffix in (
        "after_list_date_only",
        "bj_after_market_open_only",
        "conflicting_duplicate_absent",
        "covers_expected_tradable_universe",
        "partition_date_matches",
        "price_sanity",
        "required_columns_non_null",
        "row_count_matches_expected_tradable_count",
        "row_count_not_greater_than_raw",
        "row_count_positive",
        "unique_ts_code_trade_date",
    )
}
OLD_SUSPEND = {
    "silver_suspend_d_unique_business_key",
    "silver_suspend_d_known_type_values",
}
GOLD = dg.AssetKey(c.ASSET)


def _checked(row, ref, key, day):
    if (
        row["execution_status"] != "SUCCEEDED"
        or row["partition"] not in (day, None)
        or row["asset_key"] != dg.AssetKey(key).to_string()
    ):
        raise ValueError(f"{key} {day} 检查失败或分区错误")
    check = deserialize_value(
        row["evaluation_event"], EventLogEntry
    ).dagster_event.event_specific_data
    if not (
        check.passed
        and check.asset_key == dg.AssetKey(key)
        and check.check_name == row["check_name"]
        and check.target_materialization_data == ref
        and check.partition in (None, day)
    ):
        raise ValueError(f"{key} {day} 检查未绑定实际物化")
    return check


def _decode(row):
    entry = deserialize_value(row["event"], EventLogEntry)
    mat = entry.dagster_event.event_specific_data.materialization
    if (
        mat.asset_key.to_string() != row["asset_key"]
        or mat.partition != row["partition"]
    ):
        raise ValueError("物化归属不符")
    return Target(
        storage_id=row["id"], run_id=entry.run_id, timestamp=entry.timestamp
    ), mat


def _check_set(key, names):
    current = set(get_lake_asset_catalog_entry(key).blocking_check_names)
    if names >= current:
        return False
    if names.isdisjoint(current):
        if key == SUSPEND and names >= OLD_SUSPEND:
            return True
        if (
            key == DAILY
            and names >= OLD_DAILY
            and names.intersection(
                {
                    "silver_stock_daily_current_listed_only",
                    "silver_stock_daily_stock_lifecycle_covered",
                }
            )
        ):
            return True
    raise ValueError(f"{key} 缺少检查 {current - names}")


def sources(storage, keys, days):
    """One query per table. Only checks tied to the latest publication can qualify."""
    encoded = {dg.AssetKey(k).to_string(): k for k in keys}
    partition_condition = (
        Events.c.partition.in_(days) if days else Events.c.partition.is_(None)
    )
    latest = (
        sa.select(sa.func.max(Events.c.id))
        .where(
            Events.c.asset_key.in_(encoded.keys()),
            partition_condition,
            Events.c.dagster_event_type == "ASSET_MATERIALIZATION",
        )
        .group_by(Events.c.asset_key, Events.c.partition)
    )
    by_id = {}
    with storage.index_connection() as connection:
        for row in connection.execute(
            sa.select(Events).where(Events.c.id.in_(latest))
        ).mappings():
            ref, mat = _decode(row)
            by_id[row["id"]] = (
                encoded[row["asset_key"]],
                row["partition"],
                ref,
                mat,
                {},
            )
        query = (
            sa.select(Checks)
            .where(Checks.c.materialization_event_storage_id.in_(by_id.keys()))
            .order_by(Checks.c.id.desc())
        )
        for row in connection.execute(query).mappings():
            key, day, ref, _, checks = by_id[row["materialization_event_storage_id"]]
            name = row["check_name"]
            if name not in checks:
                checks[name] = row
    result = {}
    for key, day, ref, mat, checks in by_id.values():
        current = set(get_lake_asset_catalog_entry(key).blocking_check_names)
        legacy = _check_set(key, set(checks))
        for name, row in checks.items():
            if legacy or name in current:
                _checked(row, ref, key, day)
        result[key, day] = (ref.storage_id, metadata(mat), legacy)
    missing = {(k, d) for k in keys for d in (days or [None])} - result.keys()
    if missing:
        raise ValueError(f"缺少上游物化 {sorted(missing)[:5]}")
    return result


def registered_days(storage, days):
    query = sa.select(Partitions.c.partition).where(
        Partitions.c.partitions_def_name == cn_a_stock_trade_days.name,
        Partitions.c.partition.in_(days),
    )
    with storage.index_connection() as conn:
        found = set(conn.execute(query).scalars())
    if missing := set(days) - found:
        raise ValueError(f"缺少股票交易日分区 {sorted(missing)}")
    return found


def bind(source, path, key):
    publication, fields, legacy = source
    sha = fingerprint(path)
    version = stat_version(path)
    if (
        not sha
        or fields.get("file_sha256", sha) != sha
        or fields.get("audit_file_version", version) != version
    ):
        raise ValueError(f"{key} 文件与原物化不符 {path}")
    if (
        fields.get("file_size", version[2]) != version[2]
        or fields.get("file_mtime_ns", version[3]) != version[3]
    ):
        raise ValueError(f"{key} 文件大小或时间变化 {path}")
    needs_file = legacy or not (
        fields.get("file_sha256") or fields.get("audit_file_version")
    )
    if needs_file and key not in (DAILY, SUSPEND):
        raise ValueError(f"{key} 物化缺少文件版本")
    return {
        "publication": publication,
        "version": version,
        "sha": sha,
        "legacy": legacy,
        "rechecked": needs_file or key == SUSPEND,
    }


def inputs_for_day(db, root, day, files, source, registered, snapshots):
    observed = {k: bind(source[k, day], files[k], k) for k in c.DAILY}
    verify_silver(db, root, day, registered, recheck_daily=observed[DAILY]["rechecked"])
    return observed | snapshots


def gold_events(storage, days, *, through=None):
    mats, checks = {}, {}
    end = through or days[-1]
    with storage.index_connection() as connection:
        events = sa.select(Events).where(
            Events.c.asset_key == GOLD.to_string(),
            Events.c.partition.between(days[0], end),
            Events.c.dagster_event_type == "ASSET_MATERIALIZATION",
        )
        for row in connection.execute(events).mappings():
            day = row["partition"]
            if day not in days or day in mats:
                raise ValueError(f"{day} 连板天梯物化重复或不在计划内")
            mats[day] = _decode(row)
        query = sa.select(Checks).where(
            Checks.c.asset_key == GOLD.to_string(),
            Checks.c.partition.between(days[0], end),
        )
        for row in connection.execute(query).mappings():
            day = row["partition"]
            if (
                day not in mats
                or day in checks
                or row["check_name"] != c.CHECK
                or row["materialization_event_storage_id"] != mats[day][0].storage_id
            ):
                raise ValueError(f"{day} 连板天梯检查重复或错绑")
            check = _checked(row, mats[day][0], c.ASSET, day)
            if not check.blocking or check.partition != day:
                raise ValueError(f"{day} 连板天梯检查未绑定分区")
            checks[day] = check
    return mats, checks


def _written(storage, day):
    query = sa.select(Events).where(
        Events.c.asset_key == GOLD.to_string(),
        Events.c.partition == day,
        Events.c.dagster_event_type == "ASSET_MATERIALIZATION",
    )
    with storage.index_connection() as connection:
        return _decode(connection.execute(query).mappings().one())


def _matches(event, expected, day):
    if not all(
        k in event.metadata and event.metadata[k].value == v
        for k, v in expected.items()
    ):
        raise ValueError(f"{day} 连板天梯事件版本不符")


def register(
    storage, records, prior, cancelled, *, writer=None, verify=False, through=None
):
    """The first day's seed has no Gold event. Never guess a future storage ID."""
    initial_prior = prior
    days = list(records)
    mats, checks = gold_events(storage, days, through=through)
    for day, following in itertools.pairwise(days):
        if day not in checks and following in mats:
            raise ValueError(f"{day} 前序登记未完成")
    for day in days:
        check_stop(cancelled)
        path, info, check_fields = records[day]
        if fingerprint(path) != info["file_sha256"]:
            raise ValueError(f"{day} 待登记文件版本变化")
        if day != START and not prior and (day in mats or writer or verify):
            raise ValueError(f"{day} 缺少前日已检查的物化")
        ids = dict(info["input_publications"])
        if day != START:
            ids[c.ASSET] = prior
        fields = materialization_metadata(path, {**info, "input_publications": ids})
        check_fields = {**check_fields, "goldenshare/input_publications": ids}
        if day not in mats:
            if verify:
                raise ValueError(f"{day} 缺少连板天梯物化")
            if not writer:
                prior = None
                continue
            writer.report_runless_asset_event(
                dg.AssetMaterialization(asset_key=GOLD, partition=day, metadata=fields)
            )
            mats[day] = _written(storage, day)
        ref, mat = mats[day]
        _matches(mat, fields, day)
        if day in checks:
            _matches(checks[day], check_fields, day)
        elif verify:
            raise ValueError(f"{day} 缺少连板天梯检查")
        elif writer:
            check_stop(cancelled)
            writer.report_runless_asset_event(
                AssetCheckEvaluation(
                    asset_key=GOLD,
                    partition=day,
                    check_name=c.CHECK,
                    passed=True,
                    blocking=True,
                    target_materialization_data=ref,
                    metadata=check_fields,
                )
            )
        else:
            prior = None
            continue
        prior = ref.storage_id
    if writer:
        return register(
            storage, records, initial_prior, cancelled, verify=True, through=through
        )
    return prior
