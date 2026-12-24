from __future__ import annotations

from pydantic import BaseModel


class OpsRealtimeIndexMinuteHealthResponse(BaseModel):
    feed_key: str
    published_version: int | None
    loaded_version: int | None = None
    applied_version: int | None = None
    universe_version: str | None = None
    startup_at: str | None = None
    startup_version: int | None = None
    startup_error: str | None = None
    codes: list[str]
    enabled: bool
    thread_running: bool | None = None
    activity_at: str | None = None
    activity_age_seconds: float | None = None
    collection_status: str
    recommended_poll_interval_seconds: int
    calls_last_minute: dict[str, int] = {}
    skipped_slots: int = 0
    unknown_attempts: int = 0
    unknown_by_api: dict[str, int] = {}
    last_slot: str | None = None
    last_api: str | None = None
    last_request_slot: str | None = None
    last_request_at: str | None = None
    response_bytes: int | None = None
    cycle_ms: float | None = None
    last_error: str | None = None
    last_failure: str | None = None
    last_failure_at: str | None = None
    last_success_at: str | None = None
    base_error: str | None = None
    invalid_rows: int = 0
    indices: dict[str, dict] = {}


class OpsRealtimeStockRtDailyHealthResponse(BaseModel):
    feed_key: str
    display_name: str
    status: str
    enabled: bool
    redis_connected: bool
    collector_running: bool
    collector_id: str | None = None
    last_request_at: str | None = None
    last_success_at: str | None = None
    last_error_at: str | None = None
    last_error_message: str | None = None
    current_batch_id: str | None = None
    current_batch_age_seconds: float | None = None
    current_batch_received_at: str | None = None
    current_batch_published_at: str | None = None
    snapshot_count: int
    source_row_count: int
    source_elapsed_ms: float | None = None
    write_elapsed_ms: float | None = None
    request_count_last_minute: int
    max_calls_per_minute: int
    poll_interval_seconds: int
    is_trading_day: bool
    collection_sessions: list[str]
    collection_status: str
    stale_after_seconds: int
    snapshot_ttl_seconds: int
    keep_recent_batches: int
    batch_stream_maxlen: int
    delta_stream_maxlen: int
    last_batch_event_id: str | None = None
    last_delta_event_id: str | None = None
    delta_count_last_batch: int
    page_polling_enabled: bool
    recommended_poll_interval_seconds: int


class OpsRealtimeStockRtMinHealthItem(BaseModel):
    freq: str
    feed_key: str
    status: str
    enabled: bool
    redis_connected: bool
    collector_running: bool
    collector_id: str | None = None
    last_request_at: str | None = None
    last_success_at: str | None = None
    last_error_at: str | None = None
    last_error_message: str | None = None
    current_batch_id: str | None = None
    current_batch_age_seconds: float | None = None
    current_batch_received_at: str | None = None
    current_batch_published_at: str | None = None
    snapshot_count: int
    source_row_count: int
    source_elapsed_ms: float | None = None
    write_elapsed_ms: float | None = None
    request_count_last_minute: int
    max_calls_per_minute: int
    poll_interval_seconds: int
    is_trading_day: bool
    collection_sessions: list[str]
    collection_status: str
    stale_after_seconds: int
    snapshot_ttl_seconds: int
    keep_recent_batches: int
    batch_stream_maxlen: int
    delta_stream_maxlen: int
    last_batch_event_id: str | None = None
    last_delta_event_id: str | None = None
    delta_count_last_batch: int
    invalid_count: int
    invalid_reason_counts: dict[str, int]


class OpsRealtimeStockRtMinHealthResponse(BaseModel):
    display_name: str
    status: str
    enabled: bool
    configured_freqs: list[str]
    supported_freqs: list[str]
    page_polling_enabled: bool
    recommended_poll_interval_seconds: int
    items: list[OpsRealtimeStockRtMinHealthItem]


class OpsRealtimeEtfRtDailyHealthResponse(BaseModel):
    feed_key: str
    display_name: str
    status: str
    enabled: bool
    redis_connected: bool
    collector_running: bool
    collector_id: str | None = None
    last_request_at: str | None = None
    last_success_at: str | None = None
    last_error_at: str | None = None
    last_error_message: str | None = None
    current_batch_id: str | None = None
    current_batch_age_seconds: float | None = None
    current_batch_received_at: str | None = None
    current_batch_published_at: str | None = None
    source_snapshot_count: int
    eligible_etf_count: int
    eligible_snapshot_count: int
    snapshot_count: int
    source_row_count: int
    source_elapsed_ms: float | None = None
    write_elapsed_ms: float | None = None
    request_count_last_minute: int
    max_calls_per_minute: int
    poll_interval_seconds: int
    is_trading_day: bool
    collection_sessions: list[str]
    collection_status: str
    stale_after_seconds: int
    snapshot_ttl_seconds: int
    keep_recent_batches: int
    batch_stream_maxlen: int
    delta_stream_maxlen: int
    last_batch_event_id: str | None = None
    last_delta_event_id: str | None = None
    delta_count_last_batch: int
    invalid_count: int
    invalid_reason_counts: dict[str, int]
    segment_counts: dict[str, int]
    page_polling_enabled: bool
    recommended_poll_interval_seconds: int


class OpsRealtimeIndexItem(BaseModel):
    ts_code: str
    trade_time: str | None
    stale: bool | None


class OpsRealtimeIndexHealthResponse(BaseModel):
    enabled: bool | None
    collection_status: str
    collector_id: str | None = None
    thread_running: bool | None = None
    activity_at: str | None = None
    universe_version: str | None = None
    applied_version: int | None = None
    scheduled_at: str | None = None
    claimed: bool | None = None
    attempt: str | None = None
    request_at: str | None = None
    response_at: str | None = None
    request_ms: float | None = None
    last_write_at: str | None = None
    last_error: str | None = None
    last_failure: str | None = None
    last_failure_at: str | None = None
    skipped_slots: int | None = None
    unknown_attempts: int | None = None
    calls_last_minute: int | None = None
    max_calls_per_minute: int
    target_count: int
    fetched_rows: int | None = None
    valid_count: int | None = None
    updated_count: int | None = None
    invalid_rows: int | None = None
    unexpected_rows: int | None = None
    readable_count: int
    missing_codes: list[str]
    abnormal_codes: list[str]
    unknown_codes: list[str]
    items: list[OpsRealtimeIndexItem]
    page_polling_enabled: bool
    recommended_poll_interval_seconds: int
