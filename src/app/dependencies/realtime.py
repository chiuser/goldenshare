from __future__ import annotations

import asyncio
from time import monotonic

from anyio import from_thread
from fastapi import Request
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from src.foundation.config.settings import get_settings
from src.foundation.realtime import RealtimeStateStore, build_realtime_state_store, get_realtime_runtime_config
from src.foundation.realtime.state_store import RedisRealtimeStateStore, RealtimeStateStoreUnavailable


def index_minute_universe() -> tuple[str, tuple[str, ...]]:
    from src.biz.services.wealth.market.index_detail.index_detail_universe import (
        IndexDetailQueryError, IndexDetailUniverseService,
    )
    from src.foundation.realtime.runtime_config import RealtimeRuntimeConfigError

    try:
        service = IndexDetailUniverseService()
        universe = service.load_universe()
        codes = tuple(service.normalize_ts_code(code) for code in universe.ordered_codes)
    except (IndexDetailQueryError, ValueError) as exc:
        raise RealtimeRuntimeConfigError("沪深主要指数名单不可用") from exc
    return universe.config_version, tuple(code for code in codes if code.endswith((".SH", ".SZ")))


def get_realtime_state_store() -> RealtimeStateStore:
    return build_realtime_state_store(get_realtime_runtime_config().redis_url)


class _IndexMinuteReadClient:
    """Bridge the sync quote readers to the app loop, including DNS and pool wait in one deadline."""

    def __init__(self, request: Request):
        self.state = request.app.state

    def execute_command(self, command, *keys, **options):
        from src.biz.queries.realtime_index_rt_min_query_service import ACTIVE_READ_SECONDS, QUOTE_READ_SECONDS

        if command != "MGET":
            raise RealtimeStateStoreUnavailable("指数分钟仅支持读取")
        limit = ACTIVE_READ_SECONDS if len(keys) == 1 else QUOTE_READ_SECONDS
        deadline = monotonic() + limit
        try:
            return from_thread.run(self._read, keys, options, deadline)
        except (TimeoutError, RedisError, OSError, ValueError, TypeError) as exc:
            raise RealtimeStateStoreUnavailable("指数分钟缓存不可读") from exc

    async def _read(self, keys, options, deadline):
        # Runs on the ASGI loop. Never open a connection for a skipped capability check.
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        async with asyncio.timeout(remaining):
            client = getattr(self.state, "index_minute_reader", None)
            if client is None:
                client = Redis.from_url(
                    get_settings().redis_url, decode_responses=False, protocol=2, retry=Retry(NoBackoff(), 0),
                )
                self.state.index_minute_reader = client
            return await client.execute_command("MGET", *keys, **options)


def get_index_minute_read_store(request: Request) -> RealtimeStateStore:
    return RedisRealtimeStateStore(_IndexMinuteReadClient(request))


async def close_index_minute_reader(app) -> None:
    client = getattr(app.state, "index_minute_reader", None)
    if client is not None:
        del app.state.index_minute_reader
        await client.aclose()
