from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from qtf.adapters.persistence.models.research import ExperimentRevision, Research
from qtf.adapters.persistence.models.runtime import ExperimentRun, InputPreflight, InputPreflightIssue

from src.foundation.config.settings import get_settings
from src.foundation.models.meta.dataset_resolution_policy import DatasetResolutionPolicy
from src.app.models.app_user import AppUser
from src.app.user_provisioning_service import UserProvisioningService
from src.biz.models.wealth.watchlist_group import WealthWatchlistGroup
from src.biz.models.wealth.watchlist_membership import WealthWatchlistMembership
from src.app.models.auth_action_token import AuthActionToken
from src.app.models.auth_audit_log import AuthAuditLog
from src.app.models.auth_invite_code import AuthInviteCode
from src.app.models.auth_permission import AuthPermission
from src.app.models.auth_refresh_token import AuthRefreshToken
from src.app.models.auth_role import AuthRole
from src.app.models.auth_role_permission import AuthRolePermission
from src.app.models.auth_user_role import AuthUserRole
from src.foundation.models.core.equity_block_trade import EquityBlockTrade
from src.foundation.models.core.etf_basic import EtfBasic
from src.foundation.models.core.fund_daily_bar import FundDailyBar
from src.foundation.models.core.index_basic import IndexBasic
from src.foundation.models.core.dc_index import DcIndex
from src.foundation.models.core.dc_member import DcMember
from src.foundation.models.core.ths_index import ThsIndex
from src.foundation.models.core.ths_member import ThsMember
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.models.core_serving.index_weekly_serving import IndexWeeklyServing
from src.foundation.models.core_serving.index_monthly_serving import IndexMonthlyServing
from src.foundation.models.core_serving.security_serving import Security
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.raw.raw_etf_share_size import RawEtfShareSize
from src.foundation.models.raw.raw_index_daily import RawIndexDaily
from src.foundation.models.meta.realtime_runtime_config import RealtimeRuntimeConfigRecord
from src.ops.models.ops.config_revision import ConfigRevision
from src.ops.models.ops.dataset_date_completeness_exclusion import DatasetDateCompletenessExclusion
from src.ops.models.ops.dataset_date_completeness_gap import DatasetDateCompletenessGap
from src.ops.models.ops.dataset_date_completeness_run import DatasetDateCompletenessRun
from src.ops.models.ops.dataset_date_completeness_schedule import DatasetDateCompletenessSchedule
from src.ops.models.ops.dataset_status_snapshot import DatasetStatusSnapshot
from src.ops.models.ops.dataset_subject_completeness_gap import DatasetSubjectCompletenessGap
from src.ops.models.ops.dataset_subject_completeness_gap_detail import DatasetSubjectCompletenessGapDetail
from src.ops.models.ops.etf_realtime_alert import EtfRealtimeAlert
from src.ops.models.ops.etf_realtime_minute_stat import EtfRealtimeMinuteStat
from src.ops.models.ops.etf_realtime_monitor_pool import EtfRealtimeMonitorPool
from src.ops.models.ops.etf_realtime_monitor_rule import EtfRealtimeMonitorRule
from src.ops.models.ops.index_series_active import IndexSeriesActive
from src.ops.models.ops.schedule import OpsSchedule
from src.ops.models.ops.probe_rule import ProbeRule
from src.ops.models.ops.probe_run_log import ProbeRunLog
from src.ops.models.ops.resolution_release import ResolutionRelease
from src.ops.models.ops.resolution_release_stage_status import ResolutionReleaseStageStatus
from src.ops.models.ops.std_cleansing_rule import StdCleansingRule
from src.ops.models.ops.std_mapping_rule import StdMappingRule
from src.ops.models.ops.task_run import TaskRun
from src.ops.models.ops.task_run_issue import TaskRunIssue
from src.foundation.models.core.stock_period_adj_delivery import StockPeriodAdjDelivery
from src.ops.models.ops.task_run_node import TaskRunNode
from src.app.auth.password_service import PasswordService
from tests.realtime_runtime_config_helpers import seed_realtime_runtime_config


@pytest.fixture(autouse=True)
def configured_web_env(monkeypatch) -> Generator[None, None, None]:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-with-32-bytes-min")
    monkeypatch.setenv("WEB_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("PLATFORM_CHECK_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def web_engine(configured_web_env) -> Generator:

    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS app")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core_serving")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core_serving_light")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS foundation")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS ops")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS raw_tushare")
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS qtf")
        Research.__table__.create(connection)
        ExperimentRevision.__table__.create(connection)
        InputPreflight.__table__.create(connection)
        InputPreflightIssue.__table__.create(connection)
        ExperimentRun.__table__.create(connection)
        AppUser.__table__.create(connection)
        WealthWatchlistGroup.__table__.create(connection)
        WealthWatchlistMembership.__table__.create(connection)
        AuthRole.__table__.create(connection)
        AuthPermission.__table__.create(connection)
        AuthUserRole.__table__.create(connection)
        AuthRolePermission.__table__.create(connection)
        AuthRefreshToken.__table__.create(connection)
        AuthActionToken.__table__.create(connection)
        AuthAuditLog.__table__.create(connection)
        AuthInviteCode.__table__.create(connection)
        EquityBlockTrade.__table__.create(connection)
        EtfBasic.__table__.create(connection)
        FundDailyBar.__table__.create(connection)
        IndexBasic.__table__.create(connection)
        IndexDailyServing.__table__.create(connection)
        IndexWeeklyServing.__table__.create(connection)
        IndexMonthlyServing.__table__.create(connection)
        RawIndexDaily.__table__.create(connection)
        RawEtfShareSize.__table__.create(connection)
        ThsIndex.__table__.create(connection)
        ThsMember.__table__.create(connection)
        DcIndex.__table__.create(connection)
        DcMember.__table__.create(connection)
        Security.__table__.create(connection)
        TradeCalendar.__table__.create(connection)
        DatasetDateCompletenessRun.__table__.create(connection)
        DatasetDateCompletenessGap.__table__.create(connection)
        DatasetDateCompletenessExclusion.__table__.create(connection)
        DatasetSubjectCompletenessGap.__table__.create(connection)
        DatasetSubjectCompletenessGapDetail.__table__.create(connection)
        DatasetDateCompletenessSchedule.__table__.create(connection)
        OpsSchedule.__table__.create(connection)
        TaskRun.__table__.create(connection)
        TaskRunNode.__table__.create(connection)
        StockPeriodAdjDelivery.__table__.create(connection)
        TaskRunIssue.__table__.create(connection)
        EtfRealtimeMonitorPool.__table__.create(connection)
        EtfRealtimeMonitorRule.__table__.create(connection)
        EtfRealtimeMinuteStat.__table__.create(connection)
        EtfRealtimeAlert.__table__.create(connection)
        IndexSeriesActive.__table__.create(connection)
        DatasetStatusSnapshot.__table__.create(connection)
        ProbeRule.__table__.create(connection)
        ProbeRunLog.__table__.create(connection)
        ResolutionRelease.__table__.create(connection)
        ResolutionReleaseStageStatus.__table__.create(connection)
        StdMappingRule.__table__.create(connection)
        StdCleansingRule.__table__.create(connection)
        ConfigRevision.__table__.create(connection)
        DatasetResolutionPolicy.__table__.create(connection)
        RealtimeRuntimeConfigRecord.__table__.create(connection)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(web_engine) -> Generator[Session, None, None]:
    testing_session_local = sessionmaker(bind=web_engine, autoflush=False, autocommit=False, future=True)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def default_realtime_runtime_config(db_session: Session) -> None:
    seed_realtime_runtime_config(db_session)


@pytest.fixture()
def user_factory(db_session: Session) -> Callable[..., AppUser]:
    def build(
        *,
        username: str = "admin",
        password: str = "secret",
        display_name: str | None = "Administrator",
        email: str | None = None,
        account_state: str = "active",
        is_admin: bool = False,
        is_active: bool = True,
    ) -> AppUser:
        user = UserProvisioningService().create_user(
            db_session,
            username=username,
            password_hash=PasswordService().hash_password(password),
            display_name=display_name,
            email=email,
            account_state=account_state,
            is_admin=is_admin,
            is_active=is_active,
        )
        db_session.commit()
        db_session.refresh(user)
        return user

    return build


@pytest.fixture()
def app_client(db_session: Session, monkeypatch) -> Generator[TestClient, None, None]:
    from src.app.web.app import app
    from src.app.dependencies.db import get_db_session
    from src.app.dependencies.realtime import get_index_minute_read_store, get_realtime_state_store
    from src.foundation.realtime import InMemoryRealtimeStateStore

    get_settings.cache_clear()

    @asynccontextmanager
    async def isolated_trading_assistant(_app, **_kwargs):
        # This shared fixture owns only SQLite/request dependencies. It must
        # never start recovery/calculation against the configured database.
        # TA lifecycle and real API tests use their explicit isolated PG.
        yield

    monkeypatch.setattr("src.app.web.lifespan.trading_assistant_lifespan", isolated_trading_assistant)
    # Shared Web tests do not exercise the stock indicator runtime. Dedicated
    # integration cases install their own backend and real target middleware.
    monkeypatch.setattr("src.app.web.lifespan.stock_daily_technical_indicators_lifespan",
                        isolated_trading_assistant)

    def override_db_session():
        yield db_session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_realtime_state_store] = lambda: InMemoryRealtimeStateStore()
    minute_store = InMemoryRealtimeStateStore()
    app.dependency_overrides[get_index_minute_read_store] = lambda: minute_store
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture()
def auth_token(app_client: TestClient, user_factory: Callable[..., AppUser]) -> str:
    user_factory(username="admin", password="secret", is_admin=True)
    response = app_client.post("/api/v1/auth/login", json={"username": "admin", "password": "secret"})
    assert response.status_code == 200
    return response.json()["token"]


@pytest.fixture()
def task_run_factory(db_session: Session) -> Callable[..., TaskRun]:
    def build(
        *,
        task_type: str = "dataset_action",
        resource_key: str | None = "stock_basic",
        action: str = "maintain",
        title: str = "股票主数据",
        trigger_source: str = "manual",
        status: str = "queued",
        requested_by_user_id: int | None = None,
        requested_at: datetime | None = None,
        time_input_json: dict | None = None,
        filters_json: dict | None = None,
        request_payload_json: dict | None = None,
        rows_fetched: int = 0,
        rows_saved: int = 0,
        rows_rejected: int = 0,
        rejected_reason_counts_json: dict | None = None,
        rejected_reason_samples_json: dict | None = None,
        unit_done: int = 0,
        unit_total: int = 0,
        unit_failed: int = 0,
        progress_percent: int | None = None,
        current_object_json: dict | None = None,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        cancel_requested_at: datetime | None = None,
        canceled_at: datetime | None = None,
        primary_issue_id: int | None = None,
        schedule_id: int | None = None,
    ) -> TaskRun:
        next_id = (db_session.scalar(select(func.max(TaskRun.id))) or 0) + 1
        task_run = TaskRun(
            id=next_id,
            task_type=task_type,
            resource_key=resource_key,
            action=action,
            title=title,
            schedule_id=schedule_id,
            trigger_source=trigger_source,
            status=status,
            requested_by_user_id=requested_by_user_id,
            requested_at=requested_at or datetime.now(timezone.utc),
            queued_at=requested_at or datetime.now(timezone.utc),
            time_input_json=time_input_json or {},
            filters_json=filters_json or {},
            request_payload_json=request_payload_json or {},
            plan_snapshot_json={},
            rows_fetched=rows_fetched,
            rows_saved=rows_saved,
            rows_rejected=rows_rejected,
            rejected_reason_counts_json=rejected_reason_counts_json or {},
            rejected_reason_samples_json=rejected_reason_samples_json or {},
            unit_done=unit_done,
            unit_total=unit_total,
            unit_failed=unit_failed,
            progress_percent=progress_percent,
            current_object_json=current_object_json or {},
            started_at=started_at,
            ended_at=ended_at,
            cancel_requested_at=cancel_requested_at,
            canceled_at=canceled_at,
            primary_issue_id=primary_issue_id,
        )
        db_session.add(task_run)
        db_session.commit()
        db_session.refresh(task_run)
        return task_run

    return build

@pytest.fixture()
def trade_calendar_factory(db_session: Session) -> Callable[..., TradeCalendar]:
    def build(
        *,
        exchange: str = "SSE",
        trade_date,
        is_open: bool = True,
        pretrade_date=None,
    ) -> TradeCalendar:
        row = TradeCalendar(
            exchange=exchange,
            trade_date=trade_date,
            is_open=is_open,
            pretrade_date=pretrade_date,
        )
        db_session.add(row)
        db_session.commit()
        db_session.refresh(row)
        return row

    return build


@pytest.fixture()
def equity_block_trade_factory(db_session: Session) -> Callable[..., EquityBlockTrade]:
    def build(
        *,
        ts_code: str = "000001.SZ",
        trade_date,
        buyer: str = "buyer",
        seller: str = "seller",
        price="10.00",
        vol="1000.00",
        amount="10000.00",
    ) -> EquityBlockTrade:
        row = EquityBlockTrade(
            ts_code=ts_code,
            trade_date=trade_date,
            buyer=buyer,
            seller=seller,
            price=price,
            vol=vol,
            amount=amount,
        )
        db_session.add(row)
        db_session.commit()
        db_session.refresh(row)
        return row

    return build


@pytest.fixture()
def ops_schedule_factory(db_session: Session) -> Callable[..., OpsSchedule]:
    def build(
        *,
        target_type: str = "dataset_action",
        target_key: str = "stock_basic.maintain",
        display_name: str = "股票主数据刷新",
        status: str = "active",
        schedule_type: str | None = None,
        trigger_mode: str = "schedule",
        cron_expr: str | None = None,
        timezone_name: str = "Asia/Shanghai",
        calendar_policy: str | None = None,
        probe_config_json: dict | None = None,
        params_json: dict | None = None,
        retry_policy_json: dict | None = None,
        concurrency_policy_json: dict | None = None,
        next_run_at: datetime | None = None,
        last_triggered_at: datetime | None = None,
        created_by_user_id: int | None = None,
        updated_by_user_id: int | None = None,
    ) -> OpsSchedule:
        next_id = (db_session.scalar(select(func.max(OpsSchedule.id))) or 0) + 1
        resolved_schedule_type = schedule_type or ("cron" if trigger_mode == "probe" else "once")
        schedule = OpsSchedule(
            id=next_id,
            target_type=target_type,
            target_key=target_key,
            display_name=display_name,
            status=status,
            schedule_type=resolved_schedule_type,
            trigger_mode=trigger_mode,
            cron_expr=cron_expr,
            timezone=timezone_name,
            calendar_policy=calendar_policy,
            probe_config_json=probe_config_json or {},
            params_json=params_json or {},
            retry_policy_json=retry_policy_json or {},
            concurrency_policy_json=concurrency_policy_json or {},
            next_run_at=next_run_at,
            last_triggered_at=last_triggered_at,
            created_by_user_id=created_by_user_id,
            updated_by_user_id=updated_by_user_id,
        )
        db_session.add(schedule)
        db_session.commit()
        db_session.refresh(schedule)
        return schedule

    return build


@pytest.fixture()
def task_run_node_factory(db_session: Session) -> Callable[..., TaskRunNode]:
    def build(
        *,
        task_run_id: int,
        node_key: str = "node_1",
        title: str = "节点 1",
        sequence_no: int = 1,
        status: str = "pending",
        node_type: str = "dataset_plan",
        resource_key: str | None = None,
        time_input_json: dict | None = None,
        context_json: dict | None = None,
        rows_fetched: int = 0,
        rows_saved: int = 0,
        rows_rejected: int = 0,
        rejected_reason_counts_json: dict | None = None,
        rejected_reason_samples_json: dict | None = None,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
    ) -> TaskRunNode:
        next_id = (db_session.scalar(select(func.max(TaskRunNode.id))) or 0) + 1
        node = TaskRunNode(
            id=next_id,
            task_run_id=task_run_id,
            node_key=node_key,
            node_type=node_type,
            sequence_no=sequence_no,
            title=title,
            resource_key=resource_key,
            status=status,
            time_input_json=time_input_json or {},
            context_json=context_json or {},
            rows_fetched=rows_fetched,
            rows_saved=rows_saved,
            rows_rejected=rows_rejected,
            rejected_reason_counts_json=rejected_reason_counts_json or {},
            rejected_reason_samples_json=rejected_reason_samples_json or {},
            started_at=started_at,
            ended_at=ended_at,
        )
        db_session.add(node)
        db_session.commit()
        db_session.refresh(node)
        return node

    return build


@pytest.fixture()
def task_run_issue_factory(db_session: Session) -> Callable[..., TaskRunIssue]:
    def build(
        *,
        task_run_id: int,
        node_id: int | None = None,
        severity: str = "error",
        code: str = "test_issue",
        title: str = "测试问题",
        message: str | None = None,
        technical_payload_json: dict | None = None,
        object_json: dict | None = None,
        occurred_at: datetime | None = None,
    ) -> TaskRunIssue:
        next_id = (db_session.scalar(select(func.max(TaskRunIssue.id))) or 0) + 1
        issue = TaskRunIssue(
            id=next_id,
            task_run_id=task_run_id,
            node_id=node_id,
            severity=severity,
            code=code,
            title=title,
            operator_message=message,
            suggested_action=None,
            technical_message=message,
            technical_payload_json=technical_payload_json or {},
            object_json=object_json or {},
            source_phase="test",
            fingerprint=f"{task_run_id}:{node_id or 0}:{code}:{next_id}",
            occurred_at=occurred_at or datetime.now(timezone.utc),
        )
        db_session.add(issue)
        db_session.commit()
        db_session.refresh(issue)
        return issue

    return build


@pytest.fixture()
def probe_rule_factory(db_session: Session) -> Callable[..., ProbeRule]:
    def build(
        *,
        schedule_id: int | None = None,
        name: str = "收盘探测",
        dataset_key: str = "equity_daily",
        source_key: str | None = "tushare",
        status: str = "active",
        window_start: str | None = "15:30",
        window_end: str | None = "17:30",
        probe_interval_seconds: int = 300,
        probe_condition_json: dict | None = None,
        on_success_action_json: dict | None = None,
        max_triggers_per_day: int = 1,
        timezone_name: str = "Asia/Shanghai",
        created_by_user_id: int | None = None,
        updated_by_user_id: int | None = None,
        workflow_key: str | None = None,
        step_key: str | None = None,
    ) -> ProbeRule:
        next_id = (db_session.scalar(select(func.max(ProbeRule.id))) or 0) + 1
        rule = ProbeRule(
            id=next_id,
            schedule_id=schedule_id,
            name=name,
            dataset_key=dataset_key,
            source_key=source_key,
            status=status,
            window_start=window_start,
            window_end=window_end,
            probe_interval_seconds=probe_interval_seconds,
            probe_condition_json=probe_condition_json or {},
            on_success_action_json=on_success_action_json or {},
            max_triggers_per_day=max_triggers_per_day,
            timezone_name=timezone_name,
            created_by_user_id=created_by_user_id,
            updated_by_user_id=updated_by_user_id,
            workflow_key=workflow_key,
            step_key=step_key,
        )
        db_session.add(rule)
        db_session.commit()
        db_session.refresh(rule)
        return rule

    return build


@pytest.fixture()
def probe_run_log_factory(db_session: Session) -> Callable[..., ProbeRunLog]:
    def build(
        *,
        probe_rule_id: int,
        schedule_id: int | None = None,
        status: str = "success",
        condition_matched: bool = True,
        message: str | None = None,
        payload_json: dict | None = None,
        probed_at: datetime | None = None,
        triggered_task_run_id: int | None = None,
        duration_ms: int | None = None,
    ) -> ProbeRunLog:
        next_id = (db_session.scalar(select(func.max(ProbeRunLog.id))) or 0) + 1
        log = ProbeRunLog(
            id=next_id,
            probe_rule_id=probe_rule_id,
            schedule_id=schedule_id,
            status=status,
            condition_matched=condition_matched,
            message=message,
            payload_json=payload_json or {},
            probed_at=probed_at or datetime.now(timezone.utc),
            triggered_task_run_id=triggered_task_run_id,
            duration_ms=duration_ms,
        )
        db_session.add(log)
        db_session.commit()
        db_session.refresh(log)
        return log

    return build


@pytest.fixture()
def resolution_release_factory(db_session: Session) -> Callable[..., ResolutionRelease]:
    def build(
        *,
        dataset_key: str = "security_master",
        target_policy_version: int = 1,
        status: str = "previewing",
        triggered_by_user_id: int | None = None,
        triggered_at: datetime | None = None,
        finished_at: datetime | None = None,
        rollback_to_release_id: int | None = None,
    ) -> ResolutionRelease:
        next_id = (db_session.scalar(select(func.max(ResolutionRelease.id))) or 0) + 1
        release = ResolutionRelease(
            id=next_id,
            dataset_key=dataset_key,
            target_policy_version=target_policy_version,
            status=status,
            triggered_by_user_id=triggered_by_user_id,
            triggered_at=triggered_at or datetime.now(timezone.utc),
            finished_at=finished_at,
            rollback_to_release_id=rollback_to_release_id,
        )
        db_session.add(release)
        db_session.commit()
        db_session.refresh(release)
        return release

    return build


@pytest.fixture()
def resolution_release_stage_status_factory(db_session: Session) -> Callable[..., ResolutionReleaseStageStatus]:
    def build(
        *,
        release_id: int,
        dataset_key: str = "security_master",
        source_key: str | None = "tushare",
        stage: str = "std",
        status: str = "running",
        rows_in: int | None = None,
        rows_out: int | None = None,
        message: str | None = None,
        updated_at: datetime | None = None,
    ) -> ResolutionReleaseStageStatus:
        next_id = (db_session.scalar(select(func.max(ResolutionReleaseStageStatus.id))) or 0) + 1
        stage_status = ResolutionReleaseStageStatus(
            id=next_id,
            release_id=release_id,
            dataset_key=dataset_key,
            source_key=source_key,
            stage=stage,
            status=status,
            rows_in=rows_in,
            rows_out=rows_out,
            message=message,
            updated_at=updated_at or datetime.now(timezone.utc),
        )
        db_session.add(stage_status)
        db_session.commit()
        db_session.refresh(stage_status)
        return stage_status

    return build
