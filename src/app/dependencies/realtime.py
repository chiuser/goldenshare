from __future__ import annotations

from src.foundation.realtime import RealtimeStateStore, build_realtime_state_store, get_realtime_runtime_config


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
