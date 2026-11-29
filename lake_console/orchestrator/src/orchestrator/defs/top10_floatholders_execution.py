"""Execute an approved set of Raw shareholder requests and publish its results."""

from dataclasses import asdict
from datetime import date, datetime
from shutil import disk_usage
from time import monotonic

import dagster as dg
from dagster._core.storage.asset_check_execution_record import (
    AssetCheckExecutionRecordStatus,
)

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.daily_data_audit.evidence import metadata
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import duckdb_string
from orchestrator.defs.io.stock_period_raw import atomic_json, read_json, safe_path
from orchestrator.defs.io.top10_floatholders import (
    COLUMN_TYPES,
    assemble_candidates,
    audit_previous_publication,
    missing_requests,
    publish_candidates,
    result_counts,
    stage_page,
    stock_codes,
)
from orchestrator.defs.paths import (
    raw_top10_floatholders_workdir,
    silver_stock_basic_path,
    silver_stock_identity_map_path,
    silver_stock_lifecycle_path,
)
from orchestrator.defs.run_contracts.top10_floatholders import (
    CHINA_TIME,
    TOP10_FLOAT_HOLDERS_HISTORY_JOB,
    TOP10_FLOAT_HOLDERS_PACING_LIMIT,
    HolderRequest,
    disclosure_periods,
    normalize_report_period,
)
from orchestrator.defs.sensors.readiness import (
    SILVER_STOCK_BASIC_READINESS_SPEC,
    SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC,
    SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
)
from orchestrator.defs.source_readiness.top10_floatholders import (
    Top10FloatHoldersSource,
    scoped_rows,
)
from orchestrator.defs.tushare_request_policy import (
    BoundedCodePageRequestSession,
    TushareRequestPolicy,
)
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
)


def now_china():
    return datetime.now(CHINA_TIME)


def passed_snapshot_version(instance, spec):
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=spec.asset_key), limit=1
    ).records
    if not records:
        return None
    materialization = records[0]
    keys = tuple(
        dg.AssetCheckKey(spec.asset_key, name) for name in spec.blocking_check_names
    )
    checks = instance.event_log_storage.get_latest_asset_check_execution_by_key(keys)
    for key in keys:
        record = checks.get(key)
        if record is None or record.status != AssetCheckExecutionRecordStatus.SUCCEEDED:
            return None
        evaluation = record.evaluation
        if (
            evaluation is None
            or not evaluation.passed
            or not evaluation.blocking
            or evaluation.asset_key != key.asset_key
            or evaluation.check_name != key.name
            or evaluation.target_materialization_data is None
            or evaluation.target_materialization_data.storage_id
            != materialization.storage_id
            or evaluation.target_materialization_data.run_id != materialization.run_id
        ):
            return None
    return metadata(materialization.asset_materialization).get("audit_file_version")


def _snapshot_version(instance, path, spec, carried_version=None):
    actual = stat_version(path)
    if actual is None:
        raise ValueError(f"股票清单文件不存在：{path.name}（{spec.asset_key}）")
    approved = (
        carried_version
        if actual == carried_version
        else passed_snapshot_version(instance, spec)
    )
    if actual != approved:
        raise ValueError(f"当前文件尚未通过上游检查：{spec.asset_key}")
    return actual


def _freeze_scope(context, config, connection, root):
    if config.mode == "replay":
        if not config.original_run_id:
            raise ValueError("整轮重跑必须指定原 run_id")
        original = context.instance.get_run_by_id(config.original_run_id)
        if (
            original is None
            or original.job_name != context.job_name
            or original.status
            not in {dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED}
        ):
            raise ValueError("整轮重跑只接受同一作业中失败或取消的运行")
        previous = raw_top10_floatholders_workdir(root, config.original_run_id)
        scope = read_json(previous / "range.json")
        if (
            scope["job_name"] != context.job_name
            or scope["source_contract_version"] != TOP10_FLOAT_HOLDERS_CONTRACT.version
        ):
            raise ValueError("原请求清单与当前作业或源契约不匹配")
        context.log.info(
            f"原发布文件物理核对：{audit_previous_publication(previous, root)}"
        )
        return {**scope, "original_run_id": config.original_run_id}

    if (context.job_name == TOP10_FLOAT_HOLDERS_HISTORY_JOB) != (
        config.mode == "history"
    ):
        raise ValueError("历史、日更和指定期模式必须通过对应作业运行")
    covered = {}
    identity = silver_stock_identity_map_path(root)
    identity_version = _snapshot_version(
        context.instance,
        identity,
        SILVER_STOCK_IDENTITY_MAP_READINESS_SPEC,
    )
    if config.mode == "daily":
        if not config.business_date:
            raise ValueError("自动日更必须提供业务日期")
        periods = disclosure_periods(date.fromisoformat(config.business_date))
        if not periods or tuple(config.periods) != periods:
            raise ValueError("自动日更报告期与业务日期披露窗口不符")
        snapshot = silver_stock_basic_path(root)
        stock_version = _snapshot_version(
            context.instance,
            snapshot,
            SILVER_STOCK_BASIC_READINESS_SPEC,
            config.stock_basic_version,
        )
        codes = stock_codes(connection, root, snapshot, ())
        requests, covered = missing_requests(connection, root, codes, periods)
    else:
        snapshot = silver_stock_lifecycle_path(root)
        stock_version = _snapshot_version(
            context.instance,
            snapshot,
            SILVER_STOCK_LIFECYCLE_READINESS_SPEC,
        )
        if config.mode == "period" and (not config.period or not config.ts_codes):
            raise ValueError("指定期刷新必须提供一个报告期和股票代码")
        periods = (
            (normalize_report_period(config.period),) if config.mode == "period" else ()
        )
        codes = stock_codes(connection, root, snapshot, config.ts_codes)
        requests = tuple(HolderRequest(code, periods) for code in codes)

    return {
        "job_name": context.job_name,
        "mode": config.mode,
        "business_date": config.business_date,
        "target_periods": periods,
        "upstream_versions": {"stocks": stock_version, "identities": identity_version},
        "covered": covered,
        "stock_count": len(codes),
        "requests": [asdict(request) for request in requests],
        "page_size": config.page_size,
        "source_contract_version": TOP10_FLOAT_HOLDERS_CONTRACT.version,
    }


class _ExpiredWindow(ValueError):
    pass


def _download(connection, config, scope, work, guard, started, log):
    budget = config.budget
    rate = min(budget.account_requests_per_minute, TOP10_FLOAT_HOLDERS_PACING_LIMIT)
    max_requests = min(budget.allocated_daily_requests, budget.max_requests)
    requests = tuple(
        HolderRequest(item["ts_code"], tuple(item["periods"]))
        for item in scope["requests"]
    )
    if (
        len(requests) > max_requests
        or (len(requests) - 1) * 60 / rate >= budget.download_seconds
    ):
        raise ValueError("最低请求量或时间超出已批准下载预算")
    if not requests:
        atomic_json(work / "range.json", scope)
        return {"source_rows": 0, "excluded_rows": 0, "requests": 0, "empty_units": 0}

    download_start = monotonic()
    download_deadline = min(
        download_start + budget.download_seconds,
        started + budget.run_seconds,
    )
    first_send = None
    expired = False

    def on_send():
        nonlocal first_send, expired
        if monotonic() >= download_deadline:
            raise ValueError("发出请求前已超过下载预算")
        if first_send is None:
            now = now_china()
            if config.mode == "daily" and not set(scope["target_periods"]).issubset(
                disclosure_periods(now.date())
            ):
                expired = True
                raise _ExpiredWindow("已超过自动同步窗口")
            first_send = now.isoformat()

    policy = TushareRequestPolicy(
        minimum_interval_seconds=60 / rate,
        max_requests=max_requests,
        max_elapsed_seconds=download_deadline - download_start,
    )
    session = BoundedCodePageRequestSession(
        policy=policy,
        clock=monotonic,
        pace_on_send=True,
    )
    source = Top10FloatHoldersSource(
        scope["page_size"],
        lambda: session.pace_send(on_send),
    )
    prepared = tuple(source.scope(request) for request in requests)
    for saved, (unit, parameters) in zip(scope["requests"], prepared, strict=True):
        wire = {"mode": unit.mode.name, "parameters": dict(parameters)}
        if config.mode == "replay" and saved.get("wire") != wire:
            raise ValueError("原请求参数与当前源契约不匹配")
        saved["wire"] = wire
    atomic_json(work / "range.json", scope)
    guard()
    if monotonic() >= download_deadline:
        raise ValueError("准备请求时已超过下载预算")
    source_rows = excluded_rows = empty_units = 0
    for index, (request, resource_scope) in enumerate(
        zip(requests, prepared, strict=True), 1
    ):
        attempts = {}
        accepted = 0

        def fetch(offset, *, attempts=attempts, resource_scope=resource_scope):
            attempts[offset] = attempts.get(offset, 0) + 1
            return source.page(
                resource_scope,
                offset,
                attempts[offset],
                download_deadline - monotonic(),
            )

        def consume(offset, rows, *, request=request, index=index):
            nonlocal source_rows, excluded_rows, accepted
            scoped = scoped_rows(rows, request)
            source_rows += len(rows)
            excluded_rows += len(rows) - len(scoped)
            accepted += len(scoped)
            stage_page(connection, scoped)
            guard()
            log(
                f"下载 {index}/{len(requests)}，{request.ts_code}，offset={offset}，收到 {len(rows)} 行"
            )

        result = session.execute_pages(
            request_page=fetch,
            extract_rows=lambda rows: rows,
            page_size=scope["page_size"],
            scope=request.ts_code,
            consume_page=consume,
            retain_rows=False,
        )
        if expired:
            return {
                "expired": True,
                "requests": 0,
                "source_rows": 0,
                "excluded_rows": 0,
                "empty_units": 0,
            }
        if result.budget_exceeded or result.failed_pages:
            raise ValueError(
                f"下载失败，{request.ts_code} {request.periods}：{result.to_details()}"
            )
        empty_units += int(accepted == 0)
    return {
        "source_rows": source_rows,
        "excluded_rows": excluded_rows,
        "requests": source.counters.request_count,
        "attempts": session.request_count,
        "retries": source.counters.retry_count,
        "empty_units": empty_units,
        "first_request_at": first_send,
    }


def execute_top10_floatholders(context, config, root):
    started = monotonic()
    budget = config.budget
    work = safe_path(raw_top10_floatholders_workdir(root, context.run.run_id))
    work.mkdir(parents=True, exist_ok=False)
    if disk_usage(work).free < budget.staging_bytes:
        raise ValueError("前十大流通股东 staging 剩余空间不足")

    def guard():
        if monotonic() - started >= budget.run_seconds:
            raise ValueError("前十大流通股东作业耗时超过批准值")
        if (
            sum(path.stat().st_size for path in work.rglob("*") if path.is_file())
            > budget.staging_bytes
        ):
            raise ValueError("前十大流通股东 staging 使用量超过批准值")

    settings = DuckDBConnectionSettings(
        temp_directory=work / "spill",
        max_temp_directory_size=f"{budget.staging_bytes}B",
        memory_limit=budget.memory_limit,
    )
    with connect_configured_duckdb(settings) as connection:
        connection.execute(
            f"ATTACH {duckdb_string(work / 'source.duckdb')} AS holder_staging"
        )
        columns = ", ".join(f"{field} {kind}" for field, kind in COLUMN_TYPES)
        connection.execute(f"CREATE TABLE holder_staging.source_rows ({columns})")
        scope = _freeze_scope(context, config, connection, root)
        guard()
        log = context.log.info
        download = _download(connection, config, scope, work, guard, started, log)
        periods = dict(result_counts(connection))
        incoming_periods = tuple(periods)
        for period in scope["target_periods"]:
            counts = periods.setdefault(
                period, {"downloaded_stocks": 0, "new_rows": 0, "latest_ann_date": None}
            )
            counts["covered"] = (
                scope["covered"].get(period, 0) if config.mode != "replay" else 0
            )
            planned = sum(period in request["periods"] for request in scope["requests"])
            counts["planned"] = planned
            counts["empty"] = (
                None
                if download.get("expired")
                else planned - counts["downloaded_stocks"]
            )
        candidates = assemble_candidates(
            connection, work, root, incoming_periods, guard, log
        )
        published = publish_candidates(connection, work, candidates, guard, log)
        result = {
            **download,
            "per_period": periods,
            "published": published,
            "finished_at": now_china().isoformat(),
            "elapsed_seconds": monotonic() - started,
        }
        atomic_json(work / "result.json", result)
        log(f"前十大流通股东完成：{download}，报告期={periods}")
        return result
