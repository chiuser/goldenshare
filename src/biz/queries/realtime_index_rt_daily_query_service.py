from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from src.biz.queries.realtime_stock_rt_daily_query_service import RealtimeQueryValidationError
from src.biz.schemas.realtime import IndexRtDailyItem, IndexRtDailyResponse
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailQueryError, IndexDetailRequestError, IndexDetailUniverseService,
)
from src.foundation.realtime.constants import INDEX_RT_DAILY_COUNT
from src.foundation.realtime import RealtimeFeedUnavailable, RealtimeSnapshotReader, RealtimeStateStore


def _requested_codes(raw: str | None) -> list[str]:
    codes = []
    for part in (raw or "").split(","):
        if not part.strip():
            continue
        if "*" in part or "?" in part:
            raise RealtimeQueryValidationError("UNSUPPORTED_TS_CODE_PATTERN", "不支持通配符")
        try:
            code = IndexDetailUniverseService.normalize_ts_code(part)
        except IndexDetailRequestError as exc:
            raise RealtimeQueryValidationError("INVALID_TS_CODE", "指数代码格式错误") from exc
        if code not in codes:
            codes.append(code)
        if len(codes) > INDEX_RT_DAILY_COUNT:
            raise RealtimeQueryValidationError("TOO_MANY_TS_CODES", f"一次最多查询 {INDEX_RT_DAILY_COUNT} 个指数")
    if not codes:
        raise RealtimeQueryValidationError("MISSING_TS_CODES", "请提供指数代码")
    return codes


def _percent(row: dict) -> str | None:
    previous = Decimal(row["pre_close"]) if row["pre_close"] is not None else None
    if not previous:
        return None
    value = ((Decimal(row["close"]) - previous) * 100 / previous).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP,
    )
    return str(value) if value else "0.0000"


class RealtimeIndexRtDailyQueryService:
    def __init__(self, *, store: RealtimeStateStore, now_provider=None):
        self.reader = RealtimeSnapshotReader(store=store, now_provider=now_provider)

    def build_snapshot(self, session: Session, *, ts_codes: str | None) -> IndexRtDailyResponse:
        requested = _requested_codes(ts_codes)
        try:
            universe = IndexDetailUniverseService().load_universe()
            supported = {IndexDetailUniverseService.normalize_ts_code(code) for code in universe.ordered_codes}
        except (IndexDetailQueryError, IndexDetailRequestError) as exc:
            raise RealtimeFeedUnavailable("首页指数名单不可用") from exc
        codes = tuple(code for code in requested if code in supported)
        rows = self.reader.read_index_rt_daily_snapshot(session, ts_codes=codes).items if codes else {}
        return IndexRtDailyResponse(
            items=[
                IndexRtDailyItem(ts_code=code, name=row["name"], trade_time=row["trade_time"],
                                 point=row["close"], change_pct=_percent(row), stale=row["stale"])
                for code, row in rows.items()
            ],
            missing_ts_codes=[code for code in requested if code not in rows],
        )
