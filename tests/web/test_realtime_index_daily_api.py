from datetime import timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import event

from src.app.dependencies.realtime import get_realtime_state_store
from src.app.web.app import app
from src.biz.queries.realtime_index_rt_daily_query_service import RealtimeIndexRtDailyQueryService
from src.biz.services.wealth.market.index_detail.index_detail_universe import (
    IndexDetailQueryError, IndexDetailUniverse, IndexDetailUniverseService,
)
from src.foundation.clients.tushare_client import TushareHttpClient
from src.foundation.config.settings import get_settings
from src.foundation.realtime import InMemoryRealtimeStateStore, RealtimeStateStoreUnavailable
from src.foundation.realtime.state_store import RedisRealtimeStateStore, UnavailableRealtimeStateStore
from tests.realtime_index_redis import redis_client, redis_process_client  # noqa: F401
from tests.test_realtime_index_rt_daily_collector import collector
from tests.test_realtime_index_rt_daily_source import CODES, sample_rows
from tests.test_realtime_index_rt_daily_store import AT, selected

PATH = "/api/v1/realtime/index-rt-daily"
FEED = "tushare_rt_idx_k"


def test_http_redis_and_no_upstream(app_client, db_session, trade_calendar_factory, redis_client, monkeypatch, auth_token):
    trade_calendar_factory(exchange="SSE", trade_date=AT.date(), is_open=True)
    obj = collector()
    obj.store = RedisRealtimeStateStore(redis_client)
    # Third MCP sample (close, pre_close, trade_time) projected into the ten-field contract.
    source = sample_rows()
    source[0].update(close="3631.9307", trade_time="2026-12-14 14:04:38")
    obj.client.call_bounded.return_value = source
    now = AT.replace(second=39)
    obj.now = lambda: now
    obj.health.update(thread_running=True, codes=list(CODES))
    obj.run_slot(now)
    assert obj.health["updated_count"] == 10
    app.dependency_overrides[get_realtime_state_store] = lambda: obj.store
    from src.foundation.realtime import snapshot_reader
    class Clock(snapshot_reader.datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(snapshot_reader, "datetime", Clock)
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    assert app_client.get(PATH).status_code == 401
    headers = {"Authorization": "Bearer " + auth_token}
    source_call = Mock(side_effect=AssertionError("query invoked provider"))
    monkeypatch.setattr(TushareHttpClient, "call_bounded", source_call)
    monkeypatch.setattr(TushareHttpClient, "call", source_call)
    statements = []
    event.listen(db_session.get_bind(), "before_cursor_execute", lambda c, cur, sql, *args: statements.append(sql))
    response = app_client.get(PATH, params={"ts_codes": " 000001.sh, ,399107.SZ,000001.SH,899050.bj "}, headers=headers)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert [row["ts_code"] for row in data["items"]] == ["000001.SH", "899050.BJ"]
    assert data["missing_ts_codes"] == ["399107.SZ"]
    assert data["items"][0] == {"ts_code": "000001.SH", "name": "上证指数", "trade_time": "2026-12-14 14:04:38",
                                "point": "3631.9307", "change_pct": "0.0781", "stale": False}
    assert data["items"][1]["stale"] is True
    assert app_client.get(PATH + "?ts_codes=000001.SH", headers=headers).json()["items"] == data["items"][:1]
    assert not any("index_daily" in sql.lower() for sql in statements)
    source_call.assert_not_called()
    now += timedelta(days=1)
    assert app_client.get(PATH + "?ts_codes=000001.SH", headers=headers).json() == {
        "items": [], "missing_ts_codes": ["000001.SH"],
    }
    assert redis_client.exists("rt:feed:tushare_rt_idx_k:snapshot:000001.SH")


@pytest.mark.parametrize("code,error", [
    (None, "MISSING_TS_CODES"), (" , ", "MISSING_TS_CODES"), ("1.SH", "INVALID_TS_CODE"),
    ("000001.HK", "INVALID_TS_CODE"), ("0*.SH", "UNSUPPORTED_TS_CODE_PATTERN"),
    (",".join((*CODES, "399107.SZ")), "TOO_MANY_TS_CODES"),
])
def test_request_errors(app_client, code, error):
    response = app_client.get(PATH, params={"ts_codes": code} if code else {})
    assert response.status_code == 400 and response.json()["code"] == error
    assert response.json()["request_id"]


def test_missing_redis_and_unavailable_universe(app_client, monkeypatch):
    url = PATH + "?ts_codes=000001.SH"
    assert app_client.get(url).json() == {"items": [], "missing_ts_codes": ["000001.SH"]}
    app.dependency_overrides[get_realtime_state_store] = lambda: UnavailableRealtimeStateStore("secret")
    result = app_client.get(url)
    assert result.status_code == 503 and result.json()["code"] == "REALTIME_STATE_UNAVAILABLE"
    assert "secret" not in result.text
    monkeypatch.setattr(IndexDetailUniverseService, "load_universe", Mock(side_effect=IndexDetailQueryError()))
    result = app_client.get(url)
    assert result.status_code == 503 and result.json()["code"] == "REALTIME_FEED_UNAVAILABLE"


def test_independent_percentage_delay_and_applied_config(db_session, trade_calendar_factory, monkeypatch):
    trade_calendar_factory(exchange="SSE", trade_date=AT.date(), is_open=True)
    store = InMemoryRealtimeStateStore()
    daily = store.index_daily_store()
    assert daily.claim(AT, "test", 10)
    cases = [(99, 100, "-1.0000"), (100, 100, "0.0000"), (2, None, None), (3, 0, None),
             ("99.9999999", 100, "0.0000"), ("100.00005", 100, "0.0001")]
    snapshots = selected([dict(row, trade_time="2026-12-14 14:04:24", close=c, pre_close=p)
                          for row, (c, p, _) in zip(sample_rows(), cases)]).snapshots
    daily.write("test", snapshots)
    now = AT + timedelta(seconds=3)
    service = RealtimeIndexRtDailyQueryService(store=store, now_provider=lambda: now)

    def items():
        return service.build_snapshot(db_session, ts_codes=",".join(CODES)).items

    assert [i.change_pct for i in items()] == [case[2] for case in cases]
    assert items()[0].stale is None
    store.set_health(FEED, {"enabled": True, "thread_running": True, "stale_after_seconds": 3})
    assert items()[0].stale is False
    now += timedelta(microseconds=1)
    assert items()[0].stale is True
    now = AT.replace(hour=12)
    assert items()[0].stale is None
    now = AT.replace(hour=16)
    assert items()[0].stale is None
    now = AT
    store.set_health(FEED, {"enabled": False})
    assert items()[0].stale is True
    store.get_health = Mock(side_effect=RealtimeStateStoreUnavailable())
    assert items()[0].stale is None
    changed = IndexDetailUniverse("changed", (*CODES[1:], "399107.SZ"))
    monkeypatch.setattr(IndexDetailUniverseService, "load_universe", lambda _: changed)
    daily.read = Mock(wraps=daily.read)
    assert items()[0].ts_code == CODES[1]
    daily.read.assert_called_once_with(CODES[1:])
