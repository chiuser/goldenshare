"""2026-12-24 LLD §§3,6,7. Synthetic intraday rows except where stated."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from threading import Event
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.realtime import InMemoryRealtimeStateStore
from src.foundation.realtime.index_rt_min_collector import IndexMinuteCollector
from src.foundation.realtime.market_clock import CN_TIMEZONE
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config

DAY = date(2026, 12, 24)
CODES = ("000001.SH", "399001.SZ", "399006.SZ")
FIELDS = "ts_code,freq,time,open,close,high,low,vol,amount".split(",")
# Simulation choices, not proposed production settings. Last normal close slot +25, E +40.
OPTIONS = dict(enabled=True, ts_codes=list(CODES), source_timeout_seconds=5, max_response_bytes=65536,
               lease_ttl_seconds=10, settlement_seconds=25, minute_lag_seconds=15,
               post_close_check_interval_seconds=60, base_recheck_seconds=60,
               daily_max_calls_per_minute=30, latest_max_calls_per_minute=45)
VOLUMES = (
    ("390367016", "423009350", "414757263", "409394689", "395535632"),
    ("139002305.54", "144520560.69", "163280805.11", "165431854.17", "150852770.73"),
    ("22696053.97", "21298212.74", "25433939.31", "26187111.69", "24024444.31"),
)


def at(h, m=0, s=0):
    return datetime(2026, 12, 24, h, m, s, tzinfo=CN_TIMEZONE)


# Independent exchange grid. 13:00 is absent, both sessions include their last point.
TIMES = [at(9, 30) + timedelta(minutes=i) for i in range(121)] + [
    at(13) + timedelta(minutes=i) for i in range(1, 121)
]


def row(stamp, code=CODES[0], **changes):
    return dict(zip(FIELDS, [code, "1MIN", stamp.strftime("%Y-%m-%d %H:%M:%S"),
                            3583, 3583, 3583, 3583, 100, 300], strict=True)) | changes


def series(code, through=at(15)):
    return [row(stamp, code) for stamp in TIMES if stamp <= through]


def database():
    engine = create_engine("sqlite+pysqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS core_serving")
        TradeCalendar.__table__.create(conn)
        IndexDailyServing.__table__.create(conn)
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        previous = DAY.replace(day=16)
        for d in range(17, 25):
            current = DAY.replace(day=d)
            db.add(TradeCalendar(exchange="SSE", trade_date=current, pretrade_date=previous, is_open=d not in (19, 20)))
            if d not in (19, 20):
                previous = current
        for i, code in enumerate(CODES):
            for d, volume in zip((17, 18, 21, 22, 23), VOLUMES[i], strict=True):
                db.add(IndexDailyServing(ts_code=code, trade_date=DAY.replace(day=d), vol=Decimal(volume),
                                         close=Decimal(("3578.6268", "10437.2852", "2227.3259")[i]),
                                         pre_close=Decimal("3603.0574")))
    return sessions


def collector(codes=CODES, *, parent=None, sessions=None, start=at(9, 30), **changes):
    cfg = make_realtime_runtime_config(index_min={**OPTIONS, "universe_version": "v1",
                                                   "ts_codes": list(codes), **changes}).index_rt_min
    return IndexMinuteCollector(cfg, parent or InMemoryRealtimeStateStore(), sessions or database(), Event(),
                                codes=codes, universe_version="v1", client=Mock(), now=lambda: start)


def run(obj, stamp, rows=()):
    obj.now = lambda: stamp
    # Successful local transport follows bounded_tushare_call._attempt's index_timing message.
    # Explicit failure injections control their own timing (including no confirmed send).
    def sent(**kwargs):
        kwargs["timing"].update(released_at=stamp.timestamp(), http_start=stamp.timestamp())
        return rows

    request = obj.client.call_bounded
    request.return_value = rows
    if request.side_effect is not None:
        obj.run_slot(stamp)
        return
    request.side_effect = sent
    try:
        obj.run_slot(stamp)
    finally:
        request.side_effect = None


def calls(obj):
    return [(c.kwargs["api_name"], c.kwargs["params"]["ts_code"]) for c in obj.client.call_bounded.call_args_list]
