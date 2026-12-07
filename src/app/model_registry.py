from __future__ import annotations

from importlib import import_module


MODEL_MODULES: tuple[str, ...] = (
    "qtf.adapters.persistence.models.research",
    "qtf.adapters.persistence.models.runtime",
    "qtf.adapters.persistence.models.validation",
    "src.foundation.models.all_models",
    "src.foundation.models.meta.realtime_runtime_config",
    "src.app.models.app_user",
    "src.biz.models.wealth.watchlist_group",
    "src.biz.models.wealth.watchlist_membership",
    "src.biz.models.wealth.trading_assistant.accounts",
    "src.biz.models.wealth.trading_assistant.ledger",
    "src.biz.models.wealth.trading_assistant.recovery",
    "src.biz.models.wealth.trading_assistant.calculation",
    "src.biz.models.wealth.trading_assistant.calculation_inputs",
    "src.biz.models.wealth.trading_assistant.publication",
    "src.biz.models.wealth.trading_assistant.rules",
    "src.biz.models.wealth.trading_assistant.rule_checks",
    "src.biz.models.wealth.trading_assistant.rule_notifications",
    "src.biz.models.wealth.trading_assistant.robots",
    "src.biz.models.wealth.trading_assistant.notification_attempts",
    "src.app.models.auth_action_token",
    "src.app.models.auth_audit_log",
    "src.app.models.auth_invite_code",
    "src.app.models.auth_permission",
    "src.app.models.auth_refresh_token",
    "src.app.models.auth_role",
    "src.app.models.auth_role_permission",
    "src.app.models.auth_user_role",
    "src.ops.models.ops.config_revision",
    "src.ops.models.ops.dataset_date_completeness_exclusion",
    "src.ops.models.ops.dataset_date_completeness_gap",
    "src.ops.models.ops.dataset_date_completeness_run",
    "src.ops.models.ops.dataset_date_completeness_schedule",
    "src.ops.models.ops.dataset_status_snapshot",
    "src.ops.models.ops.dataset_subject_completeness_gap",
    "src.ops.models.ops.dataset_subject_completeness_gap_detail",
    "src.ops.models.ops.etf_realtime_alert",
    "src.ops.models.ops.etf_minute_monitor_archive",
    "src.ops.models.ops.etf_realtime_minute_stat",
    "src.ops.models.ops.etf_realtime_monitor_pool",
    "src.ops.models.ops.etf_realtime_monitor_rule",
    "src.ops.models.ops.index_series_active",
    "src.ops.models.ops.schedule",
    "src.ops.models.ops.probe_rule",
    "src.ops.models.ops.probe_run_log",
    "src.ops.models.ops.resolution_release",
    "src.ops.models.ops.resolution_release_stage_status",
    "src.ops.models.ops.std_cleansing_rule",
    "src.ops.models.ops.std_mapping_rule",
    "src.ops.models.ops.task_run",
    "src.ops.models.ops.task_run_issue",
    "src.ops.models.ops.task_run_node",
)


def register_all_models() -> None:
    """Register all ORM models in the application composition root."""
    for module in MODEL_MODULES:
        import_module(module)
