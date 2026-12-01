"""Publish sealed ETF share-size history for one calendar year in one DG run."""

from time import monotonic

import dagster as dg
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)

from orchestrator.defs.bootstrap.etf_share_size_history import (
    _batch_lock,
    _batch_path,
    _load_plan,
    preflight_etf_share_size_history_year,
)
from orchestrator.defs.checks.etf_share_size_checks import etf_share_size_check_result
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    EtfShareSizeError,
)
from orchestrator.defs.io.etf_share_size_raw import (
    _read_json,
    etf_share_size_day_lock,
    publish_etf_share_size_delivery,
    validate_history_delivery,
)
from orchestrator.defs.paths import etf_share_size_staging_root, raw_etf_share_size_path

_ASSET = dg.AssetKey(ETF_SHARE_SIZE_ASSET)


class EtfShareSizeHistoryPublishConfig(dg.Config):
    history_batch_id: str
    year: int


def _window_checks(context, published):
    ids = context.instance.event_log_storage.get_latest_storage_id_by_partition(
        _ASSET,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(published),
    )
    if set(ids) != set(published):
        raise EtfShareSizeError("ETF 份额规模历史窗口缺少分区物化")
    events = context.instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=_ASSET, storage_ids=list(ids.values())),
        limit=len(ids),
    ).records
    by_day = {event.partition_key: event for event in events}
    if set(by_day) != set(published) or any(
        event.run_id != context.run_id for event in events
    ):
        raise EtfShareSizeError("ETF 份额规模历史窗口物化与本次运行不符")

    for day, (path, file, file_sha256) in published.items():
        event = by_day[day]
        binding = AssetCheckEvaluationTargetMaterializationData(
            storage_id=event.storage_id,
            run_id=event.run_id,
            timestamp=event.event_log_entry.timestamp,
        )
        for name in ETF_SHARE_SIZE_CHECKS:
            check = etf_share_size_check_result(
                name=name,
                path=path,
                day=day,
                file=file,
                materialization=event.asset_materialization,
                file_sha256=file_sha256,
            )
            yield dg.AssetCheckEvaluation(
                asset_key=_ASSET,
                check_name=name,
                partition=day,
                passed=check.passed,
                target_materialization_data=binding,
                blocking=True,
                severity=check.severity,
                metadata=check.metadata,
            )
            if not check.passed:
                raise EtfShareSizeError(f"{day} ETF 份额规模检查未通过：{name}")


@dg.op(required_resource_keys={"duckdb", "lake_root"}, out={})
def etf_share_size_history_publish_op(
    context, config: EtfShareSizeHistoryPublishConfig
):
    context.resources.lake_root.ensure_available_for_run()
    lake = context.resources.lake_root.root()
    batch = config.history_batch_id
    root = _batch_path(lake, batch)
    plan = _load_plan(root, batch)
    staging = etf_share_size_staging_root(lake)
    started = monotonic()
    with _batch_lock(root), context.resources.duckdb.connect() as connection:
        windows = preflight_etf_share_size_history_year(
            instance=context.instance,
            connection=connection,
            lake_root=lake,
            root=root,
            batch_id=batch,
            plan=plan,
            year=config.year,
        )
        total = sum(len(days) for _, _, _, days in windows)
        context.log.info(
            f"{config.year} ETF 份额规模待交付 {total} 日、{len(windows)} 窗，"
            f"年度预检 {monotonic() - started:.3f} 秒"
        )
        done = 0
        for window_id, window, marker, days in windows:
            window_started = monotonic()
            published = {}
            for day in days:
                directory = root / f"trade_date={day}"
                path = raw_etf_share_size_path(lake, day)
                with etf_share_size_day_lock(staging, day):
                    delivery = _read_json(directory / "delivery.json")
                    validate_history_delivery(
                        delivery, batch, window_id, window, marker, day
                    )
                    metadata, file = publish_etf_share_size_delivery(
                        connection,
                        directory,
                        directory / "part-000.parquet",
                        path,
                        delivery,
                        context.run_id,
                        context.log,
                    )
                published[day] = (path, file, metadata["goldenshare/file_sha256"])
                yield dg.AssetMaterialization(_ASSET, partition=day, metadata=metadata)
            checked_at = monotonic()
            yield from _window_checks(context, published)
            done += len(days)
            context.log.info(
                f"{window_id} 写入及物化 {checked_at - window_started:.3f} 秒，"
                f"检查 {monotonic() - checked_at:.3f} 秒，已交付 {done}/{total} 日"
            )


@dg.job(
    name="raw_tushare_etf_share_size_history_publish_job",
    executor_def=dg.in_process_executor,
    tags={"dagster/priority": "-1"},
    description="合并发布一个自然年内已封存的 ETF 份额规模 Raw，按日记录物化和检查。",
)
def raw_tushare_etf_share_size_history_publish_job():
    etf_share_size_history_publish_op()
