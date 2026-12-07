from __future__ import annotations

from datetime import date
from pathlib import Path

import typer
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from src.cli_parts.shared import (
    attach_cli_progress_reporter as _attach_cli_progress_reporter_impl,
    auto_reconcile_stale_task_runs as _auto_reconcile_stale_task_runs_impl,
    open_task_run_counts as _open_task_run_counts_impl,
    prepare_ingestion_kwargs_for_service as _prepare_ingestion_kwargs_for_service_impl,
    resolve_default_maintenance_date as _resolve_default_maintenance_date_impl,
)
from src.cli_parts.ingestion_handlers import (
    run_ingestion_snapshot as _run_ingestion_snapshot_impl,
)
from src.cli_parts.ops_handlers import (
    run_ops_audit_schedule_automation_capability as _run_ops_audit_schedule_automation_capability_impl,
    run_ops_archive_etf_realtime_minute_stats as _run_ops_archive_etf_realtime_minute_stats_impl,
    run_ops_date_completeness_scheduler_tick as _run_ops_date_completeness_scheduler_tick_impl,
    run_ops_date_completeness_worker_run as _run_ops_date_completeness_worker_run_impl,
    run_ops_date_completeness_worker_serve as _run_ops_date_completeness_worker_serve_impl,
    run_ops_daily_health_report as _run_ops_daily_health_report_impl,
    run_ops_preview_etf_minute_alignment as _run_ops_preview_etf_minute_alignment_impl,
    run_ops_rebuild_dataset_status as _run_ops_rebuild_dataset_status_impl,
    run_ops_reconcile_task_runs as _run_ops_reconcile_task_runs_impl,
    run_ops_scheduler_serve as _run_ops_scheduler_serve_impl,
    run_ops_scheduler_tick as _run_ops_scheduler_tick_impl,
    run_ops_seed_default_single_source as _run_ops_seed_default_single_source_impl,
    run_ops_seed_moneyflow_multi_source as _run_ops_seed_moneyflow_multi_source_impl,
    run_ops_seed_realtime_runtime_config as _run_ops_seed_realtime_runtime_config_impl,
    run_ops_task_completion_worker_serve as _run_ops_task_completion_worker_serve_impl,
    run_ops_lane_worker_run as _run_ops_lane_worker_run_impl,
    run_ops_lane_worker_serve as _run_ops_lane_worker_serve_impl,
    run_ops_validate_market_mood as _run_ops_validate_market_mood_impl,
    run_ops_worker_run as _run_ops_worker_run_impl,
    run_ops_worker_serve as _run_ops_worker_serve_impl,
    run_reconcile_moneyflow as _run_reconcile_moneyflow_impl,
    run_reconcile_stock_basic as _run_reconcile_stock_basic_impl,
)
from src.cli_parts.maintenance_handlers import (
    run_refresh_serving_light as _run_refresh_serving_light_impl,
    run_wealth_build_turnover_snapshot as _run_wealth_build_turnover_snapshot_impl,
)
from src.cli_parts.realtime_handlers import (
    run_etf_minute_monitor_archive as _run_etf_minute_monitor_archive_impl,
    run_etf_minute_monitor_send_trial as _run_etf_minute_monitor_send_trial_impl,
    run_etf_minute_monitor_shadow as _run_etf_minute_monitor_shadow_impl,
    run_realtime_collector_serve as _run_realtime_collector_serve_impl,
)
from src.cli_parts.stock_st_missing_date_repair_handlers import (
    run_repair_stock_st_missing_dates as _run_repair_stock_st_missing_dates_impl,
)
from src.foundation.dao.factory import DAOFactory
from src.foundation.config.logging import configure_logging
from src.foundation.config.settings import get_settings
from src.db import SessionLocal
from src.app.runtime import (
    build_index_mins_worker,
    build_operations_scheduler,
    build_operations_worker,
    build_qtf_worker,
    build_stk_mins_worker,
)
from src.foundation.ingestion.linter import lint_all_dataset_definitions
from src.foundation.ingestion.runtime_registry import DATASET_RUNTIME_REGISTRY, build_dataset_maintain_service
from src.foundation.realtime import build_realtime_state_store, get_realtime_runtime_config
from src.foundation.realtime.runtime_config_seed_service import RealtimeRuntimeConfigSeedService
from src.foundation.services.migration import RawTushareBootstrapService
from src.foundation.services.migration import StockStMissingDateRepairService
from src.foundation.serving import ServingPublishService, validate_serving_coverage
from src.ops.models.ops.task_run import TaskRun
from src.ops.runtime import TaskRunCompletionWorker
from src.ops.services.operations_daily_health_report_service import DailyHealthReportService
from src.ops.services.schedule_automation_capability_audit_service import ScheduleAutomationCapabilityAuditService
from src.ops.services.operations_dataset_status_snapshot_service import DatasetStatusSnapshotService
from src.ops.services.operations_default_single_source_seed_service import DefaultSingleSourceSeedService
from src.ops.services.operations_task_run_reconciliation_service import OperationsTaskRunReconciliationService
from src.ops.services.operations_moneyflow_multi_source_seed_service import MoneyflowMultiSourceSeedService
from src.ops.services.operations_moneyflow_reconcile_service import MoneyflowReconcileService
from src.ops.services.operations_serving_light_refresh_service import ServingLightRefreshService
from src.ops.services.operations_stock_basic_reconcile_service import StockBasicReconcileService
from src.ops.services.date_completeness_audit_service import DateCompletenessAuditWorker
from src.ops.services.date_completeness_schedule_service import DateCompletenessScheduleCommandService
from src.ops.services.etf_realtime_minute_archive_service import EtfRealtimeMinuteArchiveService
from src.ops.services.etf_minute_history_alignment_plan_service import (
    EtfMinuteHistoryAlignmentPlanService,
)
from src.biz.services.market_mood_walkforward_validation_service import MarketMoodWalkForwardValidationService
from src.biz.services.wealth.market.turnover.turnover_snapshot_materialize_service import (
    TurnoverSnapshotMaterializeService,
)


app = typer.Typer(help="goldenshare market data foundation CLI")


def _alembic_config() -> Config:
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
    return config


def _resolve_default_maintenance_date(session) -> date:
    return _resolve_default_maintenance_date_impl(
        session,
        build_maintain_service_fn=build_dataset_maintain_service,
        default_exchange=get_settings().default_exchange,
    )


def _open_task_run_counts(session) -> tuple[int, int]:
    return _open_task_run_counts_impl(session, task_run_model=TaskRun)


def _auto_reconcile_stale_task_runs(
    session,
    *,
    limit: int,
) -> int:
    return _auto_reconcile_stale_task_runs_impl(
        session,
        limit=limit,
        reconciliation_service=OperationsTaskRunReconciliationService(),
    )


def _prepare_ingestion_kwargs_for_service(service, kwargs: dict[str, object | None]) -> dict[str, object]:
    return _prepare_ingestion_kwargs_for_service_impl(service, kwargs)


def _attach_cli_progress_reporter(service, *, resource: str) -> None:
    _attach_cli_progress_reporter_impl(service, resource=resource)


@app.callback()
def main() -> None:
    configure_logging()


@app.command("init-db")
def init_db() -> None:
    command.upgrade(_alembic_config(), "head")


@app.command("bootstrap-raw-tushare")
def bootstrap_raw_tushare(
    table: list[str] = typer.Option([], "--table", "-t", help="指定 raw 表名；不传则处理 raw 全部表。"),
    create_only: bool = typer.Option(False, help="仅建表，不迁移数据。"),
    drop_if_exists: bool = typer.Option(False, help="若目标表已存在，先 DROP 再重建。"),
) -> None:
    with SessionLocal() as session:
        result = RawTushareBootstrapService().run(
            session,
            table_names=table or None,
            migrate_data=not create_only,
            drop_if_exists=drop_if_exists,
            progress_callback=typer.echo,
        )

    typer.echo(
        "bootstrap-raw-tushare: "
        f"tables={len(result.tables)} "
        f"created={result.created_count} "
        f"migrated={result.migrated_count} "
        f"inserted_rows={result.inserted_rows_total}"
    )
    for item in result.tables:
        typer.echo(
            f" - {item.table_name}: "
            f"created={item.created} migrated={item.migrated} inserted={item.inserted_rows}"
        )


@app.command("validate-serving-coverage")
def validate_serving_coverage_cmd() -> None:
    with SessionLocal() as session:
        dao = DAOFactory(session)
        publish_service = ServingPublishService(dao)
        issues = validate_serving_coverage(dao=dao, builder_registry=publish_service.builder_registry)

    if not issues:
        typer.echo("validate-serving-coverage: OK")
        return

    typer.echo(f"validate-serving-coverage: FAILED issues={len(issues)}")
    for issue in issues:
        typer.echo(f" - dataset={issue.dataset_key} type={issue.issue_type} detail={issue.detail}")
    raise typer.Exit(code=1)


@app.command("maintain-dataset")
def maintain_dataset(
    resources: list[str] = typer.Option(..., "--resources", "-r"),
    source_key: str | None = typer.Option(None, "--source-key", help="Optional source selector, e.g. tushare/biying/all."),
    ts_code: str | None = typer.Option(None),
    list_status: str | None = typer.Option(None, "--list-status", help="Optional list status filter for hk_basic/stock_basic."),
    classify: str | None = typer.Option(None, "--classify", help="Optional classify filter for us_basic."),
    index_code: str | None = typer.Option(None, "--index-code", help="Optional index_code filter for etf_basic."),
    con_code: str | None = typer.Option(None, "--con-code", help="Optional concept code filter for member resources."),
    exchange: str | None = typer.Option(None, help="Optional exchange filter for reference resources."),
    exchange_id: str | None = typer.Option(None, "--exchange-id", help="Optional exchange_id filter for margin resource."),
    ths_type: str | None = typer.Option(None, "--type", help="Optional type filter for 同花顺板块主数据."),
    idx_type: str | None = typer.Option(None, "--idx-type", help="Optional 东财板块类型筛选."),
    market: str | None = typer.Option(None, "--market", help="Optional market filter for hot list resources."),
    hot_type: str | None = typer.Option(None, "--hot-type", help="Optional hot list type filter."),
    is_new: str | None = typer.Option(None, "--is-new", help="Optional latest-snapshot tag for hot list resources."),
    tag: str | None = typer.Option(None, "--tag", help="Optional tag filter for kpl_list."),
    limit_type: str | None = typer.Option(None, "--limit-type", help="Optional limit list type filter."),
) -> None:
    _run_ingestion_snapshot_impl(
        session_local=SessionLocal,
        build_maintain_service_fn=build_dataset_maintain_service,
        attach_progress_fn=_attach_cli_progress_reporter,
        prepare_kwargs_fn=_prepare_ingestion_kwargs_for_service,
        snapshot_service_cls=DatasetStatusSnapshotService,
        resources=resources,
        source_key=source_key,
        ts_code=ts_code,
        list_status=list_status,
        classify=classify,
        index_code=index_code,
        con_code=con_code,
        exchange=exchange,
        exchange_id=exchange_id,
        ths_type=ths_type,
        idx_type=idx_type,
        market=market,
        hot_type=hot_type,
        is_new=is_new,
        tag=tag,
        limit_type=limit_type,
        echo_fn=typer.echo,
    )


@app.command("rebuild-dm")
def rebuild_dm() -> None:
    with SessionLocal() as session:
        session.execute(text("REFRESH MATERIALIZED VIEW dm.equity_daily_snapshot"))
        session.commit()


@app.command("refresh-serving-light")
def refresh_serving_light(
    dataset: str = typer.Option("equity_daily_bar", "--dataset", "-d", help="当前仅支持 equity_daily_bar"),
    start_date: str | None = typer.Option(None, "--start-date", help="可选：起始日期 YYYY-MM-DD"),
    end_date: str | None = typer.Option(None, "--end-date", help="可选：结束日期 YYYY-MM-DD"),
    ts_code: str | None = typer.Option(None, "--ts-code", help="可选：仅刷新指定股票代码"),
) -> None:
    _run_refresh_serving_light_impl(
        session_local=SessionLocal,
        refresh_service_cls=ServingLightRefreshService,
        dataset=dataset,
        start_date=start_date,
        end_date=end_date,
        ts_code=ts_code,
        echo_fn=typer.echo,
    )


@app.command("wealth-build-turnover-snapshot")
def wealth_build_turnover_snapshot(
    trade_date: str | None = typer.Option(None, "--trade-date", help="交易日，格式 YYYY-MM-DD"),
    start_date: str | None = typer.Option(None, "--start-date", help="区间起始交易日，格式 YYYY-MM-DD"),
    end_date: str | None = typer.Option(None, "--end-date", help="区间结束交易日，格式 YYYY-MM-DD"),
    freq: list[int] = typer.Option(
        [],
        "--freq",
        help="可重复指定分钟频率；不传默认构建 1/5/15/30/60。",
    ),
) -> None:
    _run_wealth_build_turnover_snapshot_impl(
        session_local=SessionLocal,
        service_cls=TurnoverSnapshotMaterializeService,
        trade_date=trade_date,
        start_date=start_date,
        end_date=end_date,
        freqs=freq,
        default_exchange=get_settings().default_exchange,
        echo_fn=typer.echo,
    )


@app.command("repair-stock-st-missing-dates")
def repair_stock_st_missing_dates(
    dates: list[str] = typer.Option([], "--date", help="缺失交易日，格式 YYYY-MM-DD；可重复传入。"),
    date_file: Path | None = typer.Option(None, "--date-file", help="缺失日期文件，一行一个 YYYY-MM-DD。"),
    output_dir: Path | None = typer.Option(None, "--output-dir", help="预览 CSV 输出目录。"),
    apply: bool = typer.Option(False, "--apply", help="执行落库；默认仅 preview。"),
    fail_on_review_items: bool = typer.Option(False, "--fail-on-review-items", help="若存在人工审查项或验证冲突则拒绝 apply。"),
) -> None:
    _run_repair_stock_st_missing_dates_impl(
        session_local=SessionLocal,
        service_cls=StockStMissingDateRepairService,
        dates=dates,
        date_file=date_file,
        output_dir=output_dir,
        apply=apply,
        fail_on_review_items=fail_on_review_items,
        echo_fn=typer.echo,
    )


@app.command("list-resources")
def list_resources() -> None:
    for resource in DATASET_RUNTIME_REGISTRY:
        typer.echo(resource)


@app.command("ingestion-lint-definitions")
def ingestion_lint_definitions() -> None:
    report = lint_all_dataset_definitions()
    if report.passed:
        typer.echo("ingestion-lint-definitions: passed")
        return
    typer.echo(f"ingestion-lint-definitions: failed issues={len(report.issues)}")
    for issue in report.issues:
        typer.echo(f" - dataset={issue.dataset_key} code={issue.code} message={issue.message}")
    raise typer.Exit(code=1)


@app.command("ops-rebuild-dataset-status")
def ops_rebuild_dataset_status() -> None:
    _run_ops_rebuild_dataset_status_impl(
        session_local=SessionLocal,
        dataset_status_snapshot_service_cls=DatasetStatusSnapshotService,
        echo_fn=typer.echo,
    )


@app.command("ops-audit-schedule-automation-capability")
def ops_audit_schedule_automation_capability(
    batch_size: int = typer.Option(100, min=1, max=1_000, help="每页最多读取的配置行数。"),
    max_records: int = typer.Option(100, min=1, max=1_000, help="schedule 与 ProbeRule 各自的只读扫描上限。"),
    expected_schedule_count: int | None = typer.Option(None, help="可选：期望的 schedule 数量。"),
    expected_probe_rule_count: int | None = typer.Option(None, help="可选：期望的 ProbeRule 数量。"),
) -> None:
    _run_ops_audit_schedule_automation_capability_impl(
        session_local=SessionLocal,
        service_cls=ScheduleAutomationCapabilityAuditService,
        batch_size=batch_size,
        max_records=max_records,
        expected_schedule_count=expected_schedule_count,
        expected_probe_rule_count=expected_probe_rule_count,
        echo_fn=typer.echo,
    )


@app.command("ops-daily-health-report")
def ops_daily_health_report(
    report_date: str | None = typer.Option(None, "--date", help="报告日期，格式 YYYY-MM-DD；默认今天"),
    output_format: str = typer.Option("md", "--format", help="输出格式：md 或 json"),
    output: Path | None = typer.Option(None, "--output", help="输出文件路径；不传则打印到终端"),
) -> None:
    _run_ops_daily_health_report_impl(
        session_local=SessionLocal,
        daily_health_report_service_cls=DailyHealthReportService,
        report_date_text=report_date,
        output_format=output_format,
        output=output,
        echo_fn=typer.echo,
    )


@app.command("ops-preview-etf-minute-alignment")
def ops_preview_etf_minute_alignment(
    alignment_start_date: str = typer.Option(
        ...,
        "--alignment-start-date",
        help="对齐开始日，格式 YYYY-MM-DD；可为休市日",
    ),
    alignment_end_date: str = typer.Option(
        ...,
        "--alignment-end-date",
        help="对齐截止日，格式 YYYY-MM-DD；必须是当前已完成的 SSE 开市日",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        help="可选完整 JSON 输出路径；不传时只打印摘要",
    ),
) -> None:
    _run_ops_preview_etf_minute_alignment_impl(
        session_local=SessionLocal,
        service_cls=EtfMinuteHistoryAlignmentPlanService,
        alignment_start_date_text=alignment_start_date,
        alignment_end_date_text=alignment_end_date,
        output=output,
        echo_fn=typer.echo,
    )


@app.command("ops-validate-market-mood")
def ops_validate_market_mood(
    start_date: str | None = typer.Option(None, "--start-date", help="可选：起始日期 YYYY-MM-DD"),
    end_date: str | None = typer.Option(None, "--end-date", help="可选：结束日期 YYYY-MM-DD"),
    exchange: str = typer.Option("SSE", "--exchange", help="交易所，默认 SSE"),
    train_days: int = typer.Option(140, min=1, help="训练窗口交易日数"),
    valid_days: int = typer.Option(40, min=1, help="验证窗口交易日数"),
    test_days: int = typer.Option(20, min=1, help="测试窗口交易日数"),
    roll_days: int = typer.Option(20, min=1, help="每折向前滚动交易日数"),
    min_state_samples: int = typer.Option(30, min=1, help="状态最小样本阈值"),
    max_signal_days: int | None = typer.Option(None, min=1, help="最多使用最近 N 个共同交易日"),
    delta_temp: float = typer.Option(5.0, "--delta-temp", help="MTI 连续标签容忍阈值"),
    delta_emotion: float = typer.Option(8.0, "--delta-emotion", help="MSI 连续标签容忍阈值"),
    include_points: bool = typer.Option(False, "--include-points", help="输出每个测试日的详细点位"),
    output: Path | None = typer.Option(None, "--output", help="输出文件路径；不传则打印到终端"),
) -> None:
    _run_ops_validate_market_mood_impl(
        session_local=SessionLocal,
        validation_service_cls=MarketMoodWalkForwardValidationService,
        start_date_text=start_date,
        end_date_text=end_date,
        exchange=exchange,
        train_days=train_days,
        valid_days=valid_days,
        test_days=test_days,
        roll_days=roll_days,
        min_state_samples=min_state_samples,
        max_signal_days=max_signal_days,
        delta_temp=delta_temp,
        delta_emotion=delta_emotion,
        include_points=include_points,
        output=output,
        echo_fn=typer.echo,
    )


@app.command("reconcile-stock-basic")
def reconcile_stock_basic(
    sample_limit: int = typer.Option(20, min=0, max=200, help="每类差异最多输出多少条样例。"),
    threshold_only_tushare: int = typer.Option(
        -1,
        help="only_tushare 阈值；-1 表示不校验。超过阈值时命令返回非 0。",
    ),
    threshold_only_biying: int = typer.Option(
        -1,
        help="only_biying 阈值；-1 表示不校验。超过阈值时命令返回非 0。",
    ),
    threshold_comparable_diff: int = typer.Option(
        -1,
        help="comparable_diff 阈值；-1 表示不校验。超过阈值时命令返回非 0。",
    ),
) -> None:
    _run_reconcile_stock_basic_impl(
        session_local=SessionLocal,
        reconcile_service_cls=StockBasicReconcileService,
        sample_limit=sample_limit,
        threshold_only_tushare=threshold_only_tushare,
        threshold_only_biying=threshold_only_biying,
        threshold_comparable_diff=threshold_comparable_diff,
        echo_fn=typer.echo,
    )


@app.command("reconcile-moneyflow")
def reconcile_moneyflow(
    start_date: str | None = typer.Option(None, "--start-date", help="对账开始日期（YYYY-MM-DD），默认自动推导。"),
    end_date: str | None = typer.Option(None, "--end-date", help="对账结束日期（YYYY-MM-DD），默认自动推导。"),
    range_days: int = typer.Option(5, min=1, max=120, help="当未传 start_date 时，默认回看最近 N 天。"),
    sample_limit: int = typer.Option(20, min=0, max=200, help="每类差异最多输出多少条样例。"),
    abs_tol: float = typer.Option(1.0, "--abs-tol", help="绝对误差阈值。"),
    rel_tol: float = typer.Option(0.03, "--rel-tol", help="相对误差阈值。"),
    threshold_only_tushare: int = typer.Option(-1, help="only_tushare 阈值；-1 表示不校验。"),
    threshold_only_biying: int = typer.Option(-1, help="only_biying 阈值；-1 表示不校验。"),
    threshold_comparable_diff: int = typer.Option(-1, help="comparable_diff 阈值；-1 表示不校验。"),
) -> None:
    _run_reconcile_moneyflow_impl(
        session_local=SessionLocal,
        reconcile_service_cls=MoneyflowReconcileService,
        start_date_text=start_date,
        end_date_text=end_date,
        range_days=range_days,
        sample_limit=sample_limit,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
        threshold_only_tushare=threshold_only_tushare,
        threshold_only_biying=threshold_only_biying,
        threshold_comparable_diff=threshold_comparable_diff,
        echo_fn=typer.echo,
    )


@app.command("ops-seed-default-single-source")
def ops_seed_default_single_source(
    source_key: str = typer.Option("tushare", "--source-key", help="默认来源键（例如 tushare）。"),
    apply: bool = typer.Option(False, "--apply", help="执行写入。默认仅预览（dry-run）。"),
) -> None:
    _run_ops_seed_default_single_source_impl(
        session_local=SessionLocal,
        service_cls=DefaultSingleSourceSeedService,
        source_key=source_key,
        apply=apply,
        echo_fn=typer.echo,
    )


@app.command("ops-seed-moneyflow-multi-source")
def ops_seed_moneyflow_multi_source(
    apply: bool = typer.Option(False, "--apply", help="执行写入。默认仅预览（dry-run）。"),
) -> None:
    _run_ops_seed_moneyflow_multi_source_impl(
        session_local=SessionLocal,
        service_cls=MoneyflowMultiSourceSeedService,
        apply=apply,
        echo_fn=typer.echo,
    )


@app.command("ops-seed-realtime-runtime-config")
def ops_seed_realtime_runtime_config(
    apply: bool = typer.Option(False, "--apply", help="执行写入。默认仅预览（dry-run）。"),
) -> None:
    _run_ops_seed_realtime_runtime_config_impl(
        session_local=SessionLocal,
        service_cls=RealtimeRuntimeConfigSeedService,
        apply=apply,
        echo_fn=typer.echo,
    )


@app.command("ops-archive-etf-realtime-minute-stats")
def ops_archive_etf_realtime_minute_stats(
    trade_date: str = typer.Option(..., "--trade-date", help="归档交易日，格式 YYYY-MM-DD。"),
) -> None:
    _run_ops_archive_etf_realtime_minute_stats_impl(
        session_local=SessionLocal,
        service_cls=EtfRealtimeMinuteArchiveService,
        store_factory=build_realtime_state_store,
        runtime_config_factory=get_realtime_runtime_config,
        trade_date=trade_date,
        echo_fn=typer.echo,
    )


@app.command("ops-scheduler-tick")
def ops_scheduler_tick(
    limit: int = typer.Option(100, min=1, max=1000, help="Maximum due schedules to enqueue in one tick."),
) -> None:
    _run_ops_scheduler_tick_impl(
        session_local=SessionLocal,
        scheduler_factory=build_operations_scheduler,
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("ops-worker-run")
def ops_worker_run(
    limit: int = typer.Option(1, min=1, max=1000, help="Maximum queued task runs to consume in one run."),
    auto_reconcile_limit: int = typer.Option(200, min=1, max=1000, help="Maximum open task runs to inspect per auto-reconcile."),
) -> None:
    _run_ops_worker_run_impl(
        session_local=SessionLocal,
        worker_factory=build_operations_worker,
        auto_reconcile_fn=_auto_reconcile_stale_task_runs,
        open_task_run_counts_fn=_open_task_run_counts,
        limit=limit,
        auto_reconcile_limit=auto_reconcile_limit,
        echo_fn=typer.echo,
    )


@app.command("ops-stk-mins-worker-run")
def ops_stk_mins_worker_run(
    limit: int = typer.Option(1, min=1, max=1000, help="Maximum queued stk_mins task runs to consume in one run."),
) -> None:
    _run_ops_lane_worker_run_impl(
        session_local=SessionLocal,
        worker_factory=build_stk_mins_worker,
        lane_name="stk-mins",
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("ops-index-mins-worker-run")
def ops_index_mins_worker_run(
    limit: int = typer.Option(1, min=1, max=1000, help="Maximum queued index_mins task runs to consume in one run."),
) -> None:
    _run_ops_lane_worker_run_impl(
        session_local=SessionLocal,
        worker_factory=build_index_mins_worker,
        lane_name="index-mins",
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("qtf-worker-run")
def qtf_worker_run(
    limit: int = typer.Option(1, min=1, max=1000, help="Maximum queued QTF experiment runs to consume."),
) -> None:
    _run_ops_lane_worker_run_impl(
        session_local=SessionLocal,
        worker_factory=build_qtf_worker,
        lane_name="qtf",
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("ops-date-completeness-worker-run")
def ops_date_completeness_worker_run(
    limit: int = typer.Option(1, min=1, max=1000, help="Maximum queued date completeness audit runs to consume."),
) -> None:
    _run_ops_date_completeness_worker_run_impl(
        session_local=SessionLocal,
        worker_cls=DateCompletenessAuditWorker,
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("ops-date-completeness-scheduler-tick")
def ops_date_completeness_scheduler_tick(
    limit: int = typer.Option(100, min=1, max=1000, help="Maximum due date completeness schedules to enqueue."),
) -> None:
    _run_ops_date_completeness_scheduler_tick_impl(
        session_local=SessionLocal,
        schedule_service_cls=DateCompletenessScheduleCommandService,
        limit=limit,
        echo_fn=typer.echo,
    )


@app.command("ops-date-completeness-worker-serve")
def ops_date_completeness_worker_serve(
    limit: int = typer.Option(5, min=1, max=1000, help="Maximum queued date completeness audit runs to consume per cycle."),
    sleep_seconds: float = typer.Option(10.0, min=1.0, help="Seconds to sleep between worker cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_ops_date_completeness_worker_serve_impl(
        session_local=SessionLocal,
        worker_cls=DateCompletenessAuditWorker,
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("ops-scheduler-serve")
def ops_scheduler_serve(
    limit: int = typer.Option(100, min=1, max=1000, help="Maximum due schedules to enqueue per cycle."),
    sleep_seconds: float = typer.Option(30.0, min=1.0, help="Seconds to sleep between scheduler cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_ops_scheduler_serve_impl(
        session_local=SessionLocal,
        scheduler_factory=build_operations_scheduler,
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("ops-task-completion-worker-serve")
def ops_task_completion_worker_serve(
    batch_size: int = typer.Option(
        get_settings().ops_task_completion_worker_batch_size,
        min=1,
        max=1000,
        help="Maximum completed task runs to process per cycle.",
    ),
    sleep_seconds: float = typer.Option(
        float(get_settings().ops_task_completion_worker_poll_seconds),
        min=1.0,
        help="Seconds to sleep between completion worker cycles.",
    ),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_ops_task_completion_worker_serve_impl(
        session_local=SessionLocal,
        worker_cls=TaskRunCompletionWorker,
        batch_size=batch_size,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("ops-worker-serve")
def ops_worker_serve(
    limit: int = typer.Option(10, min=1, max=1000, help="Maximum queued task runs to consume per cycle."),
    sleep_seconds: float = typer.Option(5.0, min=1.0, help="Seconds to sleep between worker cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
    auto_reconcile_limit: int = typer.Option(200, min=1, max=1000, help="Maximum open task runs to inspect per auto-reconcile."),
) -> None:
    _run_ops_worker_serve_impl(
        session_local=SessionLocal,
        worker_factory=build_operations_worker,
        auto_reconcile_fn=_auto_reconcile_stale_task_runs,
        open_task_run_counts_fn=_open_task_run_counts,
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        auto_reconcile_limit=auto_reconcile_limit,
        echo_fn=typer.echo,
    )


@app.command("ops-stk-mins-worker-serve")
def ops_stk_mins_worker_serve(
    limit: int = typer.Option(10, min=1, max=1000, help="Maximum queued stk_mins task runs to consume per cycle."),
    sleep_seconds: float = typer.Option(5.0, min=1.0, help="Seconds to sleep between worker cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_ops_lane_worker_serve_impl(
        session_local=SessionLocal,
        worker_factory=build_stk_mins_worker,
        lane_name="stk-mins",
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("ops-index-mins-worker-serve")
def ops_index_mins_worker_serve(
    limit: int = typer.Option(10, min=1, max=1000, help="Maximum queued index_mins task runs to consume per cycle."),
    sleep_seconds: float = typer.Option(5.0, min=1.0, help="Seconds to sleep between worker cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_ops_lane_worker_serve_impl(
        session_local=SessionLocal,
        worker_factory=build_index_mins_worker,
        lane_name="index-mins",
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("qtf-worker-serve")
def qtf_worker_serve(
    limit: int = typer.Option(10, min=1, max=1000, help="Maximum queued QTF experiment runs per cycle."),
    sleep_seconds: float = typer.Option(5.0, min=1.0, help="Seconds to sleep between QTF worker cycles."),
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    worker = build_qtf_worker()
    _run_ops_lane_worker_serve_impl(
        session_local=SessionLocal,
        worker_factory=lambda: worker,
        lane_name="qtf",
        limit=limit,
        sleep_seconds=sleep_seconds,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("realtime-collector-serve")
def realtime_collector_serve(
    max_cycles: int | None = typer.Option(None, min=1, help="Optional max cycles for testing or one-off runs."),
) -> None:
    _run_realtime_collector_serve_impl(
        session_local=SessionLocal,
        max_cycles=max_cycles,
        echo_fn=typer.echo,
    )


@app.command("ops-etf-minute-monitor")
def ops_etf_minute_monitor(
    trade_date: str = typer.Option(..., help="北京时间交易日，格式 YYYY-MM-DD。"),
    mode: str = typer.Option("shadow", help="仅支持 shadow 旁路。"),
    wait_seconds: int = typer.Option(..., min=1, help="K 线结束后的监控合并等待秒数。"),
    source_window_seconds: int = typer.Option(..., min=1, help="采集配置中的窗口截止偏移秒数。"),
    poll_seconds: float = typer.Option(..., help="窗口读回间隔秒数。"),
    redis_timeout_seconds: float = typer.Option(..., help="Redis 连接和读取超时秒数。"),
    lease_seconds: int = typer.Option(..., min=1, help="旁路消费者领取有效期秒数。"),
    history_timeout_seconds: int = typer.Option(..., min=1, help="盘前历史查询单条语句超时秒数。"),
) -> None:
    if mode != "shadow":
        raise typer.BadParameter("当前入口仅支持 shadow", param_hint="--mode")
    try:
        day = date.fromisoformat(trade_date)
        if day.isoformat() != trade_date:
            raise ValueError("expected YYYY-MM-DD")
    except ValueError:
        raise typer.BadParameter("交易日格式须为 YYYY-MM-DD", param_hint="--trade-date") from None
    try:
        outcome = _run_etf_minute_monitor_shadow_impl(
            session_local=SessionLocal, day=day, history_timeout_seconds=history_timeout_seconds,
            wait_seconds=wait_seconds, source_window_seconds=source_window_seconds,
            poll_seconds=poll_seconds, redis_timeout_seconds=redis_timeout_seconds,
            lease_seconds=lease_seconds, echo_fn=typer.echo,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    typer.echo(f"ops-etf-minute-monitor: {outcome}")
    if outcome in {"already_running", "lease_lost"}:
        raise typer.Exit(1)


@app.command("ops-etf-minute-monitor-send-trial")
def ops_etf_minute_monitor_send_trial(
    trade_date: str = typer.Option(..., help="北京时间交易日，格式 YYYY-MM-DD。"),
    timeout_seconds: int = typer.Option(..., min=1, help="Feishu HTTP 总超时秒数。"),
    redis_timeout_seconds: int = typer.Option(..., min=1, help="试发 Redis 连接与读写超时秒数。"),
    lease_seconds: int = typer.Option(..., min=1, help="试发卡片领取有效期秒数。"),
    send: bool = typer.Option(False, "--send", help="显式执行至多一次 ETF 试发请求。"),
) -> None:
    if not send:
        raise typer.BadParameter("ETF 试发需要显式指定 --send", param_hint="--send")
    try:
        day = date.fromisoformat(trade_date)
        if day.isoformat() != trade_date:
            raise ValueError
    except ValueError:
        raise typer.BadParameter("交易日格式须为 YYYY-MM-DD", param_hint="--trade-date") from None
    try:
        outcome = _run_etf_minute_monitor_send_trial_impl(
            day=day, timeout_seconds=timeout_seconds, redis_timeout_seconds=redis_timeout_seconds,
            lease_seconds=lease_seconds,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    typer.echo(f"ops-etf-minute-monitor-send-trial: {outcome}")
    if outcome not in {"accepted", "no_due_card"}:
        raise typer.Exit(1)


@app.command("ops-etf-minute-monitor-archive")
def ops_etf_minute_monitor_archive(
    trade_date: str | None = typer.Option(None, help="手工归档的北京时间交易日，格式 YYYY-MM-DD。"),
    mode: str | None = typer.Option(None, help="手工归档模式 shadow 或 live。"),
    apply: bool = typer.Option(False, "--apply", help="显式执行单日手工归档。"),
    scheduled: bool = typer.Option(False, "--scheduled", help="按收盘调度配置归档北京时间当日。"),
) -> None:
    import json

    day = None
    if scheduled:
        if trade_date is not None or mode is not None or apply:
            raise typer.BadParameter("--scheduled 不可与手工归档参数同时使用")
    else:
        if trade_date is None or mode is None or not apply:
            raise typer.BadParameter("手工归档须指定 --trade-date、--mode 和 --apply")
        try:
            day = date.fromisoformat(trade_date)
            if day.isoformat() != trade_date:
                raise ValueError
        except ValueError:
            raise typer.BadParameter("交易日格式须为 YYYY-MM-DD", param_hint="--trade-date") from None

    try:
        result = _run_etf_minute_monitor_archive_impl(session_local=SessionLocal, day=day, mode=mode,
                                                       scheduled=scheduled)
    except ValueError as exc:
        typer.echo(json.dumps({"status": "failed", "trade_date": trade_date,
                               "mode": mode, "reason": str(exc)}, ensure_ascii=False))
        raise typer.Exit(2) from None
    typer.echo(json.dumps(result, ensure_ascii=False))
    if result["status"] not in {"disabled", "written", "updated", "unchanged", "market_closed"}:
        raise typer.Exit(1)


@app.command("ops-reconcile-task-runs")
def ops_reconcile_task_runs(
    limit: int = typer.Option(200, min=1, max=1000, help="Maximum open task runs to inspect."),
    apply: bool = typer.Option(False, "--apply", help="Actually repair stale task run statuses. Without this flag, only preview."),
) -> None:
    _run_ops_reconcile_task_runs_impl(
        session_local=SessionLocal,
        service_cls=OperationsTaskRunReconciliationService,
        limit=limit,
        apply=apply,
        echo_fn=typer.echo,
    )
