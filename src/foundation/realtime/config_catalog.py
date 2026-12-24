from __future__ import annotations

from dataclasses import dataclass

from src.foundation.realtime.constants import (
    INDEX_RT_MIN_LATEST, INDEX_RT_MIN_FEED_KEY,
    INDEX_RT_DAILY_FEED_KEY,
    INDEX_RT_DAILY_SOURCE_API_NAME,
    ETF_RT_DAILY_DISPLAY_NAME,
    ETF_RT_DAILY_FEED_KEY,
    ETF_RT_DAILY_SOURCE_API_NAME,
    ETF_RT_MIN_FEED_KEY_PREFIX,
    ETF_RT_MIN_SOURCE_API_NAME,
    STOCK_RT_DAILY_DISPLAY_NAME,
    STOCK_RT_DAILY_FEED_KEY,
    STOCK_RT_DAILY_SOURCE_API_NAME,
    STOCK_RT_MIN_DISPLAY_NAME,
    STOCK_RT_MIN_SOURCE_API_NAME,
)


STOCK_RT_DAILY_OBJECT_KEY = "stock_rt_daily"
STOCK_RT_MIN_OBJECT_KEY = "stock_rt_min"
ETF_RT_DAILY_OBJECT_KEY = "etf_rt_daily"
ETF_RT_MIN_OBJECT_KEY = "etf_rt_min"
STOCK_RT_COLLECTION_SESSIONS = "09:30-11:30,13:00-15:00"
STOCK_RT_EXCHANGE = "SSE"
STOCK_RT_TS_CODE_PATTERN = "3*.SZ,6*.SH,0*.SZ,9*.BJ"
STOCK_RT_MIN_FEED_KEY_PREFIX = "tushare_stock_rt_min"
ETF_RT_EXCHANGE = "SSE"
ETF_RT_REQUEST_SEGMENTS = (
    {"market": "SH", "topic": "HQ_FND_TICK", "ts_code": "5*.SH"},
    {"market": "SZ", "topic": "", "ts_code": "1*.SZ"},
)


@dataclass(frozen=True, slots=True)
class RealtimeConfigCatalogEntry:
    object_key: str
    object_kind: str
    display_name: str
    source_api_name: str
    exchange: str
    collection_sessions: str
    ts_code_pattern: str
    feed_key: str | None = None
    feed_key_prefix: str | None = None
    request_segments: tuple[dict[str, str], ...] = ()


INDEX_RT_MIN_OBJECT_KEY = "index_rt_min"
INDEX_RT_MIN_POLL_SECONDS = 5
INDEX_RT_MIN_CATALOG = RealtimeConfigCatalogEntry(
    object_key=INDEX_RT_MIN_OBJECT_KEY, object_kind="collector_feed", display_name="指数实时分钟",
    source_api_name=INDEX_RT_MIN_LATEST, exchange=STOCK_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS, ts_code_pattern="", feed_key=INDEX_RT_MIN_FEED_KEY,
)


INDEX_RT_DAILY_OBJECT_KEY = "index_rt_daily"
INDEX_RT_DAILY_POLL_SECONDS = 3
INDEX_RT_DAILY_TTL_SECONDS = 24 * 60 * 60
INDEX_RT_DAILY_MAX_CALLS = 50
INDEX_RT_DAILY_CATALOG = RealtimeConfigCatalogEntry(
    object_key=INDEX_RT_DAILY_OBJECT_KEY,
    object_kind="collector_feed",
    display_name="指数实时日线",
    source_api_name=INDEX_RT_DAILY_SOURCE_API_NAME,
    exchange=STOCK_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS,
    ts_code_pattern="",
    feed_key=INDEX_RT_DAILY_FEED_KEY,
)


STOCK_RT_DAILY_CATALOG = RealtimeConfigCatalogEntry(
    object_key=STOCK_RT_DAILY_OBJECT_KEY,
    object_kind="collector_feed",
    display_name=STOCK_RT_DAILY_DISPLAY_NAME,
    source_api_name=STOCK_RT_DAILY_SOURCE_API_NAME,
    exchange=STOCK_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS,
    ts_code_pattern=STOCK_RT_TS_CODE_PATTERN,
    feed_key=STOCK_RT_DAILY_FEED_KEY,
)


STOCK_RT_MIN_CATALOG = RealtimeConfigCatalogEntry(
    object_key=STOCK_RT_MIN_OBJECT_KEY,
    object_kind="feed_group",
    display_name=STOCK_RT_MIN_DISPLAY_NAME,
    source_api_name=STOCK_RT_MIN_SOURCE_API_NAME,
    exchange=STOCK_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS,
    ts_code_pattern=STOCK_RT_TS_CODE_PATTERN,
    feed_key_prefix=STOCK_RT_MIN_FEED_KEY_PREFIX,
)


ETF_RT_DAILY_CATALOG = RealtimeConfigCatalogEntry(
    object_key=ETF_RT_DAILY_OBJECT_KEY,
    object_kind="collector_feed",
    display_name=ETF_RT_DAILY_DISPLAY_NAME,
    source_api_name=ETF_RT_DAILY_SOURCE_API_NAME,
    exchange=ETF_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS,
    ts_code_pattern="5*.SH,1*.SZ",
    feed_key=ETF_RT_DAILY_FEED_KEY,
    request_segments=ETF_RT_REQUEST_SEGMENTS,
)

ETF_RT_MIN_CATALOG = RealtimeConfigCatalogEntry(
    object_key=ETF_RT_MIN_OBJECT_KEY,
    object_kind="collector_feed",
    display_name="ETF 实时分钟",
    source_api_name=ETF_RT_MIN_SOURCE_API_NAME,
    exchange=ETF_RT_EXCHANGE,
    collection_sessions=STOCK_RT_COLLECTION_SESSIONS,
    ts_code_pattern="",
    feed_key_prefix=ETF_RT_MIN_FEED_KEY_PREFIX,
)
