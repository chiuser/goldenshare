"""Read-only single index quotes. Neither gaps nor cache misses start source requests."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from src.biz.queries.realtime_stock_rt_daily_query_service import RealtimeQueryValidationError
from src.biz.schemas.realtime import IndexLivePoint, IndexMinutePoint, IndexRtMinResponse
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailRequestError, IndexDetailUniverseService,
)
from src.foundation.realtime.constants import INDEX_RT_MIN_FREQ
from src.foundation.realtime.index_rt_min import missing_times, session_at, settlement_end
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.snapshot_reader import index_daily_stale
from src.foundation.realtime.state_store import RealtimeFeedUnavailable, RealtimeStateStore


class IndexMinuteNotEnabled(LookupError):
    pass


def _live_point(now, code, last, snapshot, health):
    if (not last or not snapshot or not health or health.get("thread_running") is not True
            or health.get("enabled") is not True or snapshot.get("ts_code") != code
            or snapshot.get("trade_date") != now.date().isoformat()
            or not isinstance(snapshot.get("close"), str) or type(health.get("stale_after_seconds")) is not int):
        return None
    try:
        stamp = datetime.fromisoformat(snapshot.get("trade_time")).replace(tzinfo=CN_TIMEZONE)
        if not Decimal(snapshot["close"]).is_finite() or index_daily_stale(snapshot, health, now) is not False:
            return None
    except (ValueError, TypeError, InvalidOperation):
        return None
    key = stamp.time().isoformat()
    if key > last and now.replace(second=0, microsecond=0) <= stamp <= now:
        return IndexLivePoint(time=key, point=snapshot["close"])
    return None


class RealtimeIndexRtMinQueryService:
    def __init__(self, *, store: RealtimeStateStore, now_provider=None):
        self.store = store
        self.now = now_provider or (lambda: datetime.now(CN_TIMEZONE))

    def build_snapshot(self, ts_code: str | None) -> IndexRtMinResponse:
        if not (ts_code or "").strip():
            raise RealtimeQueryValidationError("MISSING_TS_CODE", "请提供一只指数代码")
        try:
            code = IndexDetailUniverseService.normalize_ts_code(ts_code)
        except IndexDetailRequestError as exc:
            raise RealtimeQueryValidationError("INVALID_TS_CODE", "指数代码格式错误") from exc
        now = self.now().astimezone(CN_TIMEZONE)
        day = now.date().isoformat()
        active, doc, snapshot, health = self.store.index_minute_store().query(day, code)
        if (not active or active.get("available") is not True or active.get("enabled") is not True
                or not active.get("instance") or type(active.get("version")) is not int
                or active.get("day") != day or type(active.get("is_open")) is not bool
                or not isinstance(active.get("codes"), list)
                or any(type(active.get(k)) is not int for k in ("lease_ttl_seconds", "settlement_seconds"))):
            raise RealtimeFeedUnavailable("指数分钟采集范围或交易日尚未就绪")
        if code not in active["codes"]:
            raise IndexMinuteNotEnabled("该指数未启用实时分钟")
        session, expected = session_at(now, active["is_open"])
        if (not doc or not expected or doc.get("trade_date") != day
                or doc.get("ts_code") != code or doc.get("freq") != INDEX_RT_MIN_FREQ):
            doc = {}
        rows = doc.get("rows", {})
        points = [
            IndexMinutePoint(time=key, point=rows[key]["close"], change_pct=rows[key]["change_pct"],
                             vol=rows[key]["vol"], amount=rows[key]["amount"], volume_ratio=rows[key]["volume_ratio"])
            for key in expected if key in rows
        ]
        missing = missing_times(doc, expected)
        last = points[-1].time if points else None
        coverage = "empty" if not expected else "waiting" if not points else "partial" if missing else "complete"
        settlement = "not_due"
        if session in ("lunch", "closed"):
            if doc.get("verified", {}).get(session) and not missing and not doc.get("conflicts"):
                settlement = "verified"
            else:
                settlement = "pending" if now < settlement_end(now, session, active) else "unverified"
        base = doc.get("base", {})
        return IndexRtMinResponse(
            ts_code=code, trade_date=day if active["is_open"] else None, freq=INDEX_RT_MIN_FREQ, as_of=now.isoformat(),
            session=session, coverage=coverage, settlement=settlement, expected_through=expected[-1] if expected else None,
            last_minute=last, missing_times=missing, pre_close=base.get("pre_close"),
            volume_base_ready=bool(Decimal(base.get("volume_sum") or 0)),
            live_point=_live_point(now, code, last, snapshot, health) if session == "trading" else None,
            points=points,
        )
