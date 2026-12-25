"""Read-only single index quotes. Neither gaps nor cache misses start source requests."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from time import monotonic

from src.biz.queries.realtime_stock_rt_daily_query_service import RealtimeQueryValidationError
from src.biz.schemas.realtime import IndexLivePoint, IndexMinutePoint, IndexRtMinResponse
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailRequestError, IndexDetailUniverseService,
)
from src.foundation.realtime.constants import INDEX_RT_MIN_FREQ
from src.foundation.realtime.index_rt_min_base import needs_base
from src.foundation.realtime.index_rt_min_store import confirmed_record
from src.foundation.realtime.index_rt_min import missing_times, session_at, settlement_end
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.snapshot_reader import index_daily_stale
from src.foundation.realtime.state_store import RealtimeFeedUnavailable, RealtimeStateStore, RealtimeStateStoreUnavailable


# Independent read budgets from the single-key and four-key measurements in LLD §15.3.
ACTIVE_READ_SECONDS = 0.040
QUOTE_READ_SECONDS = 0.200


class IndexMinuteNotEnabled(LookupError):
    pass


def _live_point(now, code, last, snapshot, health):
    if (not last or not snapshot or not health or health.get("thread_running") is not True
            or health.get("enabled") is not True or snapshot.get("ts_code") != code
            or snapshot.get("trade_date") != now.date().isoformat()
            or not isinstance(snapshot.get("close"), str) or type(health.get("stale_after_seconds")) is not int):
        return None
    try:
        # Match select_daily_rows exactly. ISO extensions cannot be sent as HH:MM:SS.
        raw_time = snapshot.get("trade_time")
        stamp = datetime.fromisoformat(raw_time).replace(tzinfo=CN_TIMEZONE)
        if stamp.strftime("%Y-%m-%d %H:%M:%S") != raw_time:
            return None
        if not Decimal(snapshot["close"]).is_finite() or index_daily_stale(snapshot, health, now) is not False:
            return None
    except (ValueError, TypeError, InvalidOperation):
        return None
    key = stamp.time().isoformat()
    if key > last and now.replace(second=0, microsecond=0) <= stamp <= now:
        return IndexLivePoint(time=key, point=snapshot["close"])
    return None


def _ready(active, day: str) -> bool:
    return confirmed_record(active, day) and active["enabled"] and type(active["is_open"]) is bool


def read_index_time_share_capability(store: RealtimeStateStore, code: str) -> bool:
    day = datetime.now(CN_TIMEZONE).date().isoformat()
    deadline = monotonic() + ACTIVE_READ_SECONDS
    try:
        active = store.index_minute_store().active()
    except RealtimeStateStoreUnavailable:
        return False
    return _ready(active, day) and code in active["codes"] and monotonic() < deadline


def _minute_points(expected, rows, pre_close) -> list[IndexMinutePoint]:
    close = Decimal(pre_close) if pre_close is not None else None
    reference = close if close else None
    points = []
    for key in expected:
        row = rows.get(key)
        if row is None:
            # Never compare with the last available point across a missing minute.
            reference = None
            continue
        point = Decimal(row["close"])
        direction = None
        if reference is not None and row["vol"] is not None:
            direction = "UP" if point > reference else "DOWN" if point < reference else "FLAT"
        points.append(IndexMinutePoint(
            time=key, point=row["close"], change=format(point - close, "f") if close else None,
            change_pct=row["change_pct"], volume_direction=direction, vol=row["vol"],
            amount=row["amount"], volume_ratio=row["volume_ratio"],
        ))
        reference = point
    return points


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
        deadline = monotonic() + QUOTE_READ_SECONDS
        active, doc, snapshot, health = self.store.index_minute_store().query(day, code)
        ready = _ready(active, day)
        if monotonic() >= deadline:
            raise RealtimeStateStoreUnavailable("指数分钟缓存读取超时")
        if not ready:
            raise RealtimeFeedUnavailable("指数分钟采集范围或交易日尚未就绪")
        if code not in active["codes"]:
            raise IndexMinuteNotEnabled("该指数未启用实时分钟")
        session, expected = session_at(now, active["is_open"])
        if (not doc or not expected or doc.get("trade_date") != day
                or doc.get("ts_code") != code or doc.get("freq") != INDEX_RT_MIN_FREQ):
            doc = {}
        rows = doc.get("rows", {})
        base = doc.get("base", {})
        points = _minute_points(expected, rows, base.get("pre_close"))
        missing = missing_times(doc, expected)
        last = points[-1].time if points else None
        coverage = "empty" if not expected else "waiting" if not points else "partial" if missing else "complete"
        settlement = "not_due"
        if session in ("lunch", "closed"):
            if doc.get("verified", {}).get(session) and not missing and not doc.get("conflicts"):
                settlement = "verified"
            else:
                settlement = "pending" if now < settlement_end(now, session, active) else "unverified"
        return IndexRtMinResponse(
            ts_code=code, trade_date=day if active["is_open"] else None, freq=INDEX_RT_MIN_FREQ, as_of=now.isoformat(),
            session=session, coverage=coverage, settlement=settlement, expected_through=expected[-1] if expected else None,
            last_minute=last, missing_times=missing, pre_close=base.get("pre_close"),
            base_pending=bool(points) and needs_base(base),
            volume_base_ready=bool(Decimal(base.get("volume_sum") or 0)),
            live_point=_live_point(now, code, last, snapshot, health) if session == "trading" else None,
            points=points,
        )
