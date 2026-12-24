from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.foundation.models.meta.realtime_runtime_config import RealtimeRuntimeConfigRecord
from src.foundation.realtime.runtime_config import (
    RealtimeFeedStorageConfig,
    RealtimeEtfRtDailyConfig,
    RealtimeEtfRtDailyRequestSegment,
    RealtimeEtfRtMinConfig, RealtimeIndexRtDailyConfig, RealtimeIndexRtMinConfig,
    RealtimeRuntimeConfig,
    RealtimeStockRtDailyConfig,
    RealtimeStockRtMinConfig,
)
from src.foundation.realtime.runtime_config_seed_service import (
    DEFAULT_ETF_RT_DAILY_RUNTIME_CONFIG,
    DEFAULT_STOCK_RT_DAILY_RUNTIME_CONFIG,
    DEFAULT_STOCK_RT_MIN_RUNTIME_CONFIG,
    RealtimeRuntimeConfigSeedService,
)


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS foundation")
        RealtimeRuntimeConfigRecord.__table__.create(connection)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)()


def _runtime_config() -> RealtimeRuntimeConfig:
    storage = RealtimeFeedStorageConfig(
        snapshot_ttl_seconds=259200,
        keep_recent_batches=3,
        batch_stream_maxlen=5000,
        delta_stream_maxlen=200000,
    )
    return RealtimeRuntimeConfig(
        redis_url="redis://example/0",
        index_rt_min=RealtimeIndexRtMinConfig(version=0),
        index_rt_daily=RealtimeIndexRtDailyConfig(version=0, enabled=False),
        etf_rt_min=RealtimeEtfRtMinConfig(version=0, enabled=False),
        stock_rt_daily=RealtimeStockRtDailyConfig(
            version=0,
            feed_key="tushare_stock_rt_k",
            display_name="股票实时日线",
            source_api_name="rt_k",
            exchange="SSE",
            enabled=True,
            poll_interval_seconds=6,
            collection_sessions="09:30-11:30,13:00-15:00",
            max_calls_per_minute=10,
            lease_ttl_seconds=30,
            stale_after_seconds=20,
            storage=storage,
            ts_code_pattern="3*.SZ,6*.SH,0*.SZ,9*.BJ",
        ),
        stock_rt_min=RealtimeStockRtMinConfig(
            version=0,
            display_name="股票实时分钟",
            source_api_name="rt_min",
            exchange="SSE",
            enabled=True,
            enabled_freqs=("1MIN", "5MIN"),
            poll_interval_seconds=60,
            collection_sessions="09:30-11:30,13:00-15:00",
            max_calls_per_minute=20,
            lease_ttl_seconds=90,
            stale_after_seconds=90,
            storage=storage,
            ts_code_pattern="3*.SZ,6*.SH,0*.SZ,9*.BJ",
            source_timeout_seconds=20,
        ),
        etf_rt_daily=RealtimeEtfRtDailyConfig(
            version=0,
            feed_key="tushare_etf_rt_k",
            display_name="ETF 实时日线",
            source_api_name="rt_etf_k",
            exchange="SSE",
            enabled=True,
            poll_interval_seconds=60,
            collection_sessions="09:30-11:30,13:00-15:00",
            max_calls_per_minute=10,
            lease_ttl_seconds=120,
            stale_after_seconds=180,
            storage=storage,
            ts_code_pattern="5*.SH,1*.SZ",
            request_segments=(
                RealtimeEtfRtDailyRequestSegment(market="SH", topic="HQ_FND_TICK", ts_code="5*.SH"),
                RealtimeEtfRtDailyRequestSegment(market="SZ", topic="", ts_code="1*.SZ"),
            ),
            source_timeout_seconds=20,
        ),
    )


def _row_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(RealtimeRuntimeConfigRecord)) or 0


def test_realtime_runtime_config_seed_dry_run_does_not_write() -> None:
    session = _session()

    report = RealtimeRuntimeConfigSeedService().run(session, dry_run=True, runtime_config=_runtime_config())

    assert report.dry_run is True
    assert report.created_count == 6
    assert report.skipped_count == 0
    assert [item.object_key for item in report.items] == ["stock_rt_daily", "stock_rt_min", "etf_rt_daily", "etf_rt_min", "index_rt_daily", "index_rt_min"]
    assert _row_count(session) == 0


def test_realtime_runtime_config_seed_apply_creates_required_rows() -> None:
    session = _session()

    report = RealtimeRuntimeConfigSeedService().run(session, dry_run=False, runtime_config=_runtime_config())

    assert report.created_count == 6
    assert report.skipped_count == 0
    daily = session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    minute = session.get(RealtimeRuntimeConfigRecord, "stock_rt_min")
    etf = session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily")
    assert daily is not None
    assert minute is not None
    assert etf is not None
    assert daily.object_kind == "collector_feed"
    assert minute.object_kind == "feed_group"
    assert etf.object_kind == "collector_feed"
    assert daily.version == 1
    assert minute.requires_collector_restart is True
    assert etf.requires_collector_restart is True
    assert _row_count(session) == 6


def test_realtime_runtime_config_seed_default_template_creates_required_rows() -> None:
    session = _session()

    report = RealtimeRuntimeConfigSeedService().run(session, dry_run=False)

    assert report.created_count == 6
    assert report.skipped_count == 0
    daily = session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    minute = session.get(RealtimeRuntimeConfigRecord, "stock_rt_min")
    etf = session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily")
    assert daily is not None
    assert minute is not None
    assert etf is not None
    assert daily.runtime_config_json == DEFAULT_STOCK_RT_DAILY_RUNTIME_CONFIG
    assert minute.runtime_config_json == DEFAULT_STOCK_RT_MIN_RUNTIME_CONFIG
    assert etf.runtime_config_json == DEFAULT_ETF_RT_DAILY_RUNTIME_CONFIG


def test_realtime_runtime_config_seed_does_not_persist_locked_fields() -> None:
    session = _session()

    RealtimeRuntimeConfigSeedService().run(session, dry_run=False, runtime_config=_runtime_config())

    locked_fields = {
        "collection_sessions",
        "ts_code_pattern",
        "source_api_name",
        "feed_key",
        "feed_key_pattern",
        "exchange",
        "request_segments",
    }
    daily = session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    minute = session.get(RealtimeRuntimeConfigRecord, "stock_rt_min")
    etf = session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily")
    assert daily is not None
    assert minute is not None
    assert etf is not None
    assert locked_fields.isdisjoint(daily.runtime_config_json)
    assert locked_fields.isdisjoint(minute.runtime_config_json)
    assert locked_fields.isdisjoint(etf.runtime_config_json)
    assert daily.runtime_config_json == {
        "enabled": True,
        "poll_interval_seconds": 6,
        "max_calls_per_minute": 10,
        "lease_ttl_seconds": 30,
        "stale_after_seconds": 20,
        "snapshot_ttl_seconds": 259200,
        "keep_recent_batches": 3,
        "batch_stream_maxlen": 5000,
        "delta_stream_maxlen": 200000,
    }
    assert minute.runtime_config_json["enabled_freqs"] == ["1MIN", "5MIN"]
    assert minute.runtime_config_json["source_timeout_seconds"] == 20
    assert etf.runtime_config_json["enabled"] is True
    assert etf.runtime_config_json["source_timeout_seconds"] == 20


def test_etf_min_initialization_only_adds_the_disabled_fourth_row() -> None:
    session = _session()
    service = RealtimeRuntimeConfigSeedService()
    service.run(session, dry_run=False)
    session.delete(session.get(RealtimeRuntimeConfigRecord, "etf_rt_min"))
    daily = session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily")
    daily.version = 7
    session.commit()

    assert service.run(session).created_count == 1
    assert _row_count(session) == 5
    assert service.run(session, dry_run=False).created_count == 1
    assert service.run(session, dry_run=False).created_count == 0
    assert _row_count(session) == 6
    assert daily.version == 7
    minute = session.get(RealtimeRuntimeConfigRecord, "etf_rt_min")
    assert minute.runtime_config_json == {
        "enabled": False,
        "first_request_delay_seconds": None,
        "retry_offsets_seconds": None,
        "window_deadline_seconds": None,
        "source_timeout_seconds": None,
        "lease_ttl_seconds": None,
        "max_response_bytes": None,
    }


def test_realtime_runtime_config_seed_skips_existing_rows_without_overwrite() -> None:
    session = _session()
    session.add(
        RealtimeRuntimeConfigRecord(
            object_key="stock_rt_daily",
            object_kind="collector_feed",
            runtime_config_json={"enabled": False, "custom": "kept"},
            version=9,
            requires_collector_restart=False,
        )
    )
    session.commit()

    report = RealtimeRuntimeConfigSeedService().run(session, dry_run=False, runtime_config=_runtime_config())

    assert report.created_count == 5
    assert report.skipped_count == 1
    daily = session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    minute = session.get(RealtimeRuntimeConfigRecord, "stock_rt_min")
    etf = session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily")
    assert daily is not None
    assert minute is not None
    assert etf is not None
    assert daily.runtime_config_json == {"enabled": False, "custom": "kept"}
    assert daily.version == 9
    assert minute.object_kind == "feed_group"
    assert etf.object_kind == "collector_feed"


def test_realtime_runtime_config_seed_rejects_invalid_explicit_runtime_config_without_partial_write() -> None:
    session = _session()
    valid_config = _runtime_config()
    invalid_config = replace(
        valid_config,
        stock_rt_min=replace(valid_config.stock_rt_min, enabled_freqs=("BAD",)),
    )

    with pytest.raises(ValueError, match="invalid stock realtime minute freq"):
        RealtimeRuntimeConfigSeedService().run(session, dry_run=False, runtime_config=invalid_config)

    assert _row_count(session) == 0


@pytest.mark.parametrize("missing", ["index_rt_daily", "index_rt_min"])
def test_disabled_index_only_upgrade_existing_five(missing):
    from src.foundation.realtime.runtime_config import RealtimeRuntimeConfigError, load_realtime_runtime_config

    session = _session()
    service = RealtimeRuntimeConfigSeedService()
    service.run(session, dry_run=False)
    session.delete(session.get(RealtimeRuntimeConfigRecord, missing))
    session.commit()
    before = {r.object_key: (r.version, r.runtime_config_json) for r in session.scalars(select(RealtimeRuntimeConfigRecord))}
    with pytest.raises(RealtimeRuntimeConfigError, match=f"missing: {missing}"):
        load_realtime_runtime_config(session)
    assert service.run(session).created_count == 1 and _row_count(session) == 5
    assert service.run(session, dry_run=False).created_count == 1
    assert service.run(session, dry_run=False).created_count == 0
    for key, prior in before.items():
        row = session.get(RealtimeRuntimeConfigRecord, key)
        assert (row.version, row.runtime_config_json) == prior
    if missing == "index_rt_min":
        cfg = load_realtime_runtime_config(session).index_rt_min
        assert cfg.version == 1 and cfg.enabled is False and cfg.ts_codes == ("000001.SH",)
        assert all(value is None for key, value in cfg.editable_config().items() if key not in ("enabled", "ts_codes"))
        return
    cfg = load_realtime_runtime_config(session).index_rt_daily
    assert cfg.version == 1 and cfg.editable_config() == {
        "enabled": False, "source_timeout_seconds": None, "max_response_bytes": None,
        "lease_ttl_seconds": None, "stale_after_seconds": None,
    }
