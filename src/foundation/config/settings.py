from __future__ import annotations

import os
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from goldenshare_technical_indicators.configuration import KernelConfig, output_row_limits
from goldenshare_technical_indicators.configuration.datasets import DATASET_LOCATIONS, MARKET_DATASETS
from goldenshare_technical_indicators.configuration.settings import DataLocation
from goldenshare_technical_indicators.contracts import Period, SecurityType


_TECHNICAL_INDICATOR_OUTPUT_ROWS = output_row_limits()


class Settings(BaseSettings):
    app_env: str = Field(default="dev", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/goldenshare",
        alias="DATABASE_URL",
    )
    tushare_token: str = Field(default="", alias="TUSHARE_TOKEN")
    tushare_base_url: str = Field(default="https://api.tushare.pro", alias="TUSHARE_BASE_URL")
    biying_token: str = Field(default="", alias="BIYING_TOKEN")
    biying_base_url: str = Field(default="https://api.biyingapi.com", alias="BIYING_BASE_URL")
    biying_max_calls_per_minute: int = Field(default=280, alias="BIYING_MAX_CALLS_PER_MINUTE")
    default_exchange: str = Field(default="SSE", alias="DEFAULT_EXCHANGE")
    sync_batch_size: int = Field(default=1000, alias="SYNC_BATCH_SIZE")
    history_start_date: str = Field(default="2000-01-01", alias="HISTORY_START_DATE")
    tushare_max_calls_per_minute: int = Field(default=280, alias="TUSHARE_MAX_CALLS_PER_MINUTE")
    tushare_enable_us_hot_markets: bool = Field(default=False, alias="TUSHARE_ENABLE_US_HOT_MARKETS")
    web_host: str = Field(default="127.0.0.1", alias="WEB_HOST")
    web_port: int = Field(default=8000, alias="WEB_PORT")
    web_debug: bool = Field(default=False, alias="WEB_DEBUG")
    web_log_level: str = Field(default="INFO", alias="WEB_LOG_LEVEL")
    web_cors_origins: str = Field(default="", alias="WEB_CORS_ORIGINS")
    frontend_dev_server_url: str = Field(default="", alias="FRONTEND_DEV_SERVER_URL")
    jwt_secret: str = Field(default="", alias="JWT_SECRET")
    jwt_expire_minutes: int = Field(default=480, alias="JWT_EXPIRE_MINUTES")
    auth_register_mode: str = Field(default="closed", alias="AUTH_REGISTER_MODE")
    auth_default_role: str = Field(default="viewer", alias="AUTH_DEFAULT_ROLE")
    auth_require_email_verification: bool = Field(default=True, alias="AUTH_REQUIRE_EMAIL_VERIFICATION")
    auth_refresh_token_expire_days: int = Field(default=14, alias="AUTH_REFRESH_TOKEN_EXPIRE_DAYS")
    auth_verify_email_expire_minutes: int = Field(default=1440, alias="AUTH_VERIFY_EMAIL_EXPIRE_MINUTES")
    auth_reset_password_expire_minutes: int = Field(default=30, alias="AUTH_RESET_PASSWORD_EXPIRE_MINUTES")
    auth_login_max_failures: int = Field(default=5, alias="AUTH_LOGIN_MAX_FAILURES")
    auth_lock_minutes: int = Field(default=15, alias="AUTH_LOCK_MINUTES")
    auth_password_min_length: int = Field(default=8, alias="AUTH_PASSWORD_MIN_LENGTH")
    auth_debug_expose_action_token: bool = Field(default=False, alias="AUTH_DEBUG_EXPOSE_ACTION_TOKEN")
    platform_check_enabled: bool = Field(default=True, alias="PLATFORM_CHECK_ENABLED")
    quote_api_auth_required: bool = Field(default=False, alias="QUOTE_API_AUTH_REQUIRED")
    biz_use_serving_light: bool = Field(default=True, alias="BIZ_USE_SERVING_LIGHT")
    biz_serving_fallback: bool = Field(default=True, alias="BIZ_SERVING_FALLBACK")
    wealth_local_announcements_enabled: bool = Field(
        default=False, alias="WEALTH_LOCAL_ANNOUNCEMENTS_ENABLED",
    )
    wealth_local_data_audit_enabled: bool = Field(
        default=False, alias="WEALTH_LOCAL_DATA_AUDIT_ENABLED",
    )
    announcement_archive_database_url: str = Field(
        default="", alias="ANNOUNCEMENT_ARCHIVE_DATABASE_URL", repr=False,
    )
    wealth_local_lake_minute_api_enabled: bool = Field(
        default=False,
        alias="WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED",
    )
    wealth_ta_credential_key_file: str = Field(default="", alias="WEALTH_TA_CREDENTIAL_KEY_FILE", repr=False)
    wealth_public_base_url: str = Field(default="", alias="WEALTH_PUBLIC_BASE_URL")
    goldenshare_lake_root: str = Field(default="", alias="GOLDENSHARE_LAKE_ROOT")
    technical_indicator_max_concurrent_requests: int = Field(
        default=2, alias="TECHNICAL_INDICATOR_MAX_CONCURRENT_REQUESTS",
    )
    technical_indicator_max_waiting_requests: int = Field(
        default=2, alias="TECHNICAL_INDICATOR_MAX_WAITING_REQUESTS",
    )
    technical_indicator_max_wait_ms: int = Field(
        default=2000, alias="TECHNICAL_INDICATOR_MAX_WAIT_MS",
    )
    technical_indicator_sql_threads: int = Field(
        default=1, alias="TECHNICAL_INDICATOR_SQL_THREADS",
    )
    technical_indicator_batch_rows: int = Field(
        default=8192, alias="TECHNICAL_INDICATOR_BATCH_ROWS",
    )
    technical_indicator_query_memory_bytes: int = Field(
        default=134217728, alias="TECHNICAL_INDICATOR_QUERY_MEMORY_BYTES",
    )
    technical_indicator_request_memory_bytes: int = Field(
        default=268435456, alias="TECHNICAL_INDICATOR_REQUEST_MEMORY_BYTES",
    )
    technical_indicator_deployment_reserve_bytes: int = Field(
        default=1073741824, alias="TECHNICAL_INDICATOR_DEPLOYMENT_RESERVE_BYTES",
    )
    technical_indicator_total_target_ms: int = Field(
        default=8000, alias="TECHNICAL_INDICATOR_TOTAL_TARGET_MS",
    )
    technical_indicator_cleanup_reserve_ms: int = Field(
        default=2000, alias="TECHNICAL_INDICATOR_CLEANUP_RESERVE_MS",
    )
    technical_indicator_max_input_rows: int = Field(
        default=1500000, alias="TECHNICAL_INDICATOR_MAX_INPUT_ROWS",
    )
    technical_indicator_max_source_files: int = Field(
        default=10000, alias="TECHNICAL_INDICATOR_MAX_SOURCE_FILES",
    )
    technical_indicator_max_output_rows: int = Field(
        default=_TECHNICAL_INDICATOR_OUTPUT_ROWS.default,
        ge=_TECHNICAL_INDICATOR_OUTPUT_ROWS.minimum,
        le=_TECHNICAL_INDICATOR_OUTPUT_ROWS.maximum,
        alias="TECHNICAL_INDICATOR_MAX_OUTPUT_ROWS",
    )
    technical_indicator_max_indicator_instances: int = Field(
        default=16, alias="TECHNICAL_INDICATOR_MAX_INDICATOR_INSTANCES",
    )
    technical_indicator_max_projected_row_group_bytes: int = Field(
        default=33554432, alias="TECHNICAL_INDICATOR_MAX_PROJECTED_ROW_GROUP_BYTES",
    )
    technical_indicator_control_poll_ms: int = Field(
        default=20, alias="TECHNICAL_INDICATOR_CONTROL_POLL_MS",
    )
    technical_indicator_monitor_join_target_ms: int = Field(
        default=200, alias="TECHNICAL_INDICATOR_MONITOR_JOIN_TARGET_MS",
    )
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="REDIS_URL")
    etf_shadow_redis_url: str = Field(default="", alias="GOLDENSHARE_ETF_SHADOW_REDIS_URL", repr=False)
    etf_live_redis_url: str = Field(default="", alias="GOLDENSHARE_ETF_LIVE_REDIS_URL", repr=False)
    etf_archive_mode: str = Field(default="disabled", alias="GOLDENSHARE_ETF_ARCHIVE_MODE")
    etf_shadow_archive_database_url: str = Field(default="", alias="GOLDENSHARE_ETF_SHADOW_ARCHIVE_DATABASE_URL", repr=False)
    etf_trial_redis_url: str = Field(default="", alias="GOLDENSHARE_ETF_TRIAL_REDIS_URL", repr=False)
    etf_trial_webhook_url: str = Field(default="", alias="GOLDENSHARE_ETF_TRIAL_WEBHOOK_URL", repr=False)
    etf_trial_webhook_secret: str = Field(default="", alias="GOLDENSHARE_ETF_TRIAL_WEBHOOK_SECRET", repr=False)
    wealth_clickhouse_url: str = Field(default="http://127.0.0.1:8123", alias="WEALTH_CLICKHOUSE_URL")
    wealth_clickhouse_database: str = Field(
        default="goldenshare_serving",
        alias="WEALTH_CLICKHOUSE_DATABASE",
    )
    wealth_clickhouse_user: str = Field(default="default", alias="WEALTH_CLICKHOUSE_USER")
    wealth_clickhouse_password: str = Field(default="", alias="WEALTH_CLICKHOUSE_PASSWORD")
    wealth_clickhouse_timeout_seconds: int = Field(default=3, alias="WEALTH_CLICKHOUSE_TIMEOUT_SECONDS")
    ops_task_completion_worker_poll_seconds: int = Field(
        default=5,
        alias="OPS_TASK_COMPLETION_WORKER_POLL_SECONDS",
    )
    ops_task_completion_worker_batch_size: int = Field(
        default=20,
        alias="OPS_TASK_COMPLETION_WORKER_BATCH_SIZE",
    )
    ops_task_notify_feishu_enabled: bool = Field(default=False, alias="OPS_TASK_NOTIFY_FEISHU_ENABLED")
    goldenshare_feishu_webhook_url: str = Field(default="", alias="GOLDENSHARE_FEISHU_WEBHOOK_URL")
    goldenshare_feishu_webhook_secret: str = Field(default="", alias="GOLDENSHARE_FEISHU_WEBHOOK_SECRET")
    ops_task_notify_timeout_seconds: int = Field(default=5, alias="OPS_TASK_NOTIFY_TIMEOUT_SECONDS")
    ops_public_base_url: str = Field(default="", alias="OPS_PUBLIC_BASE_URL")
    model_config = SettingsConfigDict(extra="ignore")


def technical_indicator_config_from_settings(
    settings: Settings, *,
    data_location: DataLocation,
    dataset_locations: Mapping[str, Mapping[str, Mapping[str, object] | None]] | None = None,
    market_datasets: Mapping[tuple[SecurityType, Period], str] | None = None,
) -> KernelConfig:
    """合并已解析的运行设置、明确的环境和部署所选的行情目录。"""

    prefix = "technical_indicator_"
    values = {
        name.removeprefix(prefix): getattr(settings, name)
        for name in Settings.model_fields if name.startswith(prefix)
    }
    return KernelConfig(
        goldenshare_lake_root=settings.goldenshare_lake_root,
        data_location=data_location,
        dataset_locations=DATASET_LOCATIONS if dataset_locations is None else dataset_locations,
        market_datasets=MARKET_DATASETS if market_datasets is None else market_datasets,
        **values,
    )


def _load_env_file_values(env_file: str) -> dict[str, str]:
    path = Path(env_file)
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    env_file = os.environ.get("GOLDENSHARE_ENV_FILE", ".env").strip() or ".env"
    env_values = _load_env_file_values(env_file)
    keyword_values: dict[str, str] = {}
    overridden_env: dict[str, str] = {}
    for field_name, field in Settings.model_fields.items():
        alias = field.alias or field_name
        if alias in env_values:
            keyword_values[alias] = env_values[alias]
            if alias in os.environ:
                overridden_env[alias] = os.environ.pop(alias)
    try:
        return Settings(_env_file=None, **keyword_values)
    finally:
        os.environ.update(overridden_env)
