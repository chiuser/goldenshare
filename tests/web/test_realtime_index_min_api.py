from datetime import datetime
from unittest.mock import Mock

from sqlalchemy import event

from src.app.dependencies.realtime import get_index_minute_read_store
from src.app.web.app import app
from src.biz.queries import realtime_index_rt_min_query_service as query
from src.foundation.clients.tushare_client import TushareHttpClient
from src.foundation.config.settings import get_settings
from src.foundation.realtime import InMemoryRealtimeStateStore
from src.foundation.realtime.state_store import UnavailableRealtimeStateStore
from tests.realtime_index_minute_helpers import CODES, at, collector, row, run

PATH = "/api/v1/realtime/index-rt-min"
A = CODES[0]


def _clock(monkeypatch, now):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(query, "datetime", Clock)


def test_disabled_minute_feed_error_is_not_cacheable(app_client, auth_token, monkeypatch):
    # The deployed feed is disabled with 000001.SH preselected (Prod LLD §16.5).
    obj = collector((A,), enabled=False)
    assert obj.apply_state()["codes"] == []
    app.dependency_overrides[get_index_minute_read_store] = lambda: obj.parent
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    _clock(monkeypatch, at(9, 30))
    response = app_client.get(PATH, params={"ts_code": A}, headers={"Authorization": "Bearer " + auth_token})
    assert response.status_code == 503 and response.json()["code"] == "REALTIME_FEED_UNAVAILABLE"
    assert "points" not in response.json()
    assert response.headers.get("cache-control") == "no-store"


def test_authenticated_read_only_quote_exact_example_and_errors(app_client, auth_token, monkeypatch, db_session):
    obj = collector((A,))
    run(obj, at(9, 30), [row(at(9, 30), close="3578.349", vol=326283600, amount="3170146288.1")])
    _clock(monkeypatch, at(9, 30, 5))
    app.dependency_overrides[get_index_minute_read_store] = lambda: obj.parent
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    assert app_client.get(PATH).status_code == 401
    anonymous = app_client.get(PATH, params={"ts_code": A})
    assert anonymous.status_code == 401 and anonymous.json()["code"] == "auth_required"
    assert anonymous.headers.get("cache-control") == "no-store"
    headers = {"Authorization": "Bearer " + auth_token}
    source = Mock(side_effect=AssertionError("query must not call upstream"))
    monkeypatch.setattr(TushareHttpClient, "call_bounded", source)
    monkeypatch.setattr(TushareHttpClient, "call", source)
    minutes = obj.parent.index_minute_store()
    monkeypatch.setattr(minutes, "write", Mock(side_effect=AssertionError("query wrote to cache")))
    queries = []
    event.listen(db_session.get_bind(), "before_cursor_execute", lambda c, cur, sql, *args: queries.append(sql))
    result = app_client.get(PATH, params={"ts_code": " 000001.sh "}, headers=headers)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert result.json() == {
        "ts_code": A, "trade_date": "2026-12-24", "freq": "1MIN", "as_of": "2026-12-24T09:30:05+08:00",
        "session": "trading", "coverage": "complete", "settlement": "not_due", "live_point": None,
        "expected_through": "09:30:00", "last_minute": "09:30:00", "missing_times": [],
        "pre_close": "3578.6268", "volume_base_ready": True, "base_pending": False,
        "points": [{"time": "09:30:00", "point": "3578.349", "change_pct": "-0.0078", "vol": "326283600",
                    "amount": "3170146288.1", "volume_ratio": None, "change": "-0.2778", "volume_direction": "DOWN"}],
    }
    for suffix, status, code in (
        ("", 400, "MISSING_TS_CODE"), ("?ts_code=", 400, "MISSING_TS_CODE"),
        ("?ts_code=*.SH", 400, "INVALID_TS_CODE"), ("?ts_code=000001.SH,399001.SZ", 400, "INVALID_TS_CODE"),
        ("?ts_code=000001.SH&ts_code=000001.SH", 400, "INVALID_TS_CODE"),
        ("?ts_code=000001.SH&freq=1MIN", 400, "UNSUPPORTED_QUERY_PARAM"),
        ("?ts_code=399001.SZ", 404, "INDEX_MINUTE_NOT_ENABLED"),
    ):
        response = app_client.get(PATH + suffix, headers=headers)
        assert response.status_code == status and response.json()["code"] == code
        assert response.headers.get("cache-control") == "no-store"

    del minutes.docs["2026-12-24", A]
    for _ in range(3):
        data = app_client.get(PATH, params={"ts_code": A}, headers=headers).json()
        assert data["points"] == [] and data["coverage"] == "waiting" and data["base_pending"] is False
    source.assert_not_called()
    assert not any("index_daily" in sql or "trade_calendar" in sql for sql in queries)
    for store, code in ((InMemoryRealtimeStateStore(), "REALTIME_FEED_UNAVAILABLE"),
                        (UnavailableRealtimeStateStore("private"), "REALTIME_STATE_UNAVAILABLE")):
        app.dependency_overrides[get_index_minute_read_store] = lambda: store
        response = app_client.get(PATH, params={"ts_code": A}, headers=headers)
        assert response.status_code == 503 and response.json()["code"] == code
        assert response.headers.get("cache-control") == "no-store"
        assert "private" not in response.text


def test_live_point_is_ephemeral_and_never_a_minute():
    obj = collector((A,))
    run(obj, at(10, 18), [row(at(10, 18))])
    daily = obj.parent.index_daily_store()
    assert daily.claim(at(10, 18, 25), "one", 30)
    daily.write("one", {A: dict(ts_code=A, trade_date="2026-12-24", trade_time="2026-12-24 10:18:25",
                                close="3583.1265")})
    health = dict(thread_running=True, enabled=True, stale_after_seconds=8)
    obj.parent.set_health("tushare_rt_idx_k", health)

    def snapshot(now):
        return query.RealtimeIndexRtMinQueryService(store=obj.parent, now_provider=lambda: now).build_snapshot(A)

    live = snapshot(at(10, 18, 28))
    assert live.live_point.model_dump() == {"time": "10:18:25", "point": "3583.1265"}
    assert len(live.points) == 1 and live.points[0].point == "3583" and live.points[0].vol == "100"
    for now in [at(10, 18, 24), at(10, 18, 34), at(10, 19), at(11, 30), at(13), at(15)]:
        assert snapshot(now).live_point is None
    obj.parent.set_health("tushare_rt_idx_k", dict(health, thread_running=False))
    assert snapshot(at(10, 18, 28)).live_point is None
    assert snapshot(at(9, 29)).coverage == "empty"
    assert snapshot(at(15)).settlement == "pending"
    assert snapshot(at(15, 0, 40)).settlement == "unverified"


def test_invalid_daily_timestamp_cannot_hide_confirmed_minutes():
    # select_daily_rows persists Beijing YYYY-MM-DD HH:MM:SS. Only the second stamp is valid.
    obj = collector((A,))
    run(obj, at(10, 17), [row(at(10, 17))])
    daily = obj.parent.index_daily_store()
    assert daily.claim(at(10, 18, 25), "one", 30)
    obj.parent.set_health("tushare_rt_idx_k", dict(thread_running=True, enabled=True, stale_after_seconds=8))
    service = query.RealtimeIndexRtMinQueryService(store=obj.parent, now_provider=lambda: at(10, 18, 28))
    baseline = service.build_snapshot(A).model_dump()
    assert baseline["live_point"] is None and baseline["points"][0]["point"] == "3583"
    for stamp in ("2026-12-24 10:18", "2026-12-24 10:18:25", "2026-12-24 10:18:25.500",
                  "2026-12-24 10:18:26+00:00", "2026-12-24T10:18:27"):
        daily.write("one", {A: dict(ts_code=A, trade_date="2026-12-24", trade_time=stamp,
                                    close="3583.1265", received_at=at(10, 18, 28).isoformat())})
        assert daily.read((A,))[A]["trade_time"] == stamp
        expected = {"time": "10:18:25", "point": "3583.1265"} if stamp == "2026-12-24 10:18:25" else None
        assert service.build_snapshot(A).model_dump() == {**baseline, "live_point": expected}, stamp


def test_local_wire_to_authenticated_quote(app_client, auth_token, monkeypatch):
    """HTTP + real bounded child + SQLite serving tables + memory store + FastAPI; no real Redis."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    from threading import Thread
    from tests.realtime_index_minute_helpers import FIELDS

    # Full minute bars except the independently measured boundaries are synthetic.
    # The volume and turnover totals and last three bars are from LLD §7.3–7.4.
    from tests.realtime_index_minute_helpers import series

    items = series(A)
    for entry in items:
        entry.update(vol=0, amount=0)
    items[0].update(vol=326283600, amount=3170146288.1)
    items[1].update(vol=37219065900, amount=530031024996.1)
    for entry in items[-3:-1]:
        entry.update(open=3582.409, high=3582.409, low=3582.409, close=3582.409)
    items[-1].update(open=3583.708, close=3583.724, high=3583.724, low=3583.708, vol=531208000, amount=7168007550.6)
    sent = []
    body = json.dumps({"code": 0, "msg": "", "data": {
        "fields": FIELDS, "items": [[entry[k] for k in FIELDS] for entry in reversed(items)],
    }}).encode()

    class Source(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    obj = collector((A,))
    obj.now = lambda: at(15, 0, 15)
    # The sample's business date is historical. Move only the child's absolute send deadline
    # to the real test clock; the parent still enforces its simulated five-second slot.
    import time
    from src.foundation.realtime import index_rt_min_collector
    original_fetch = index_rt_min_collector.fetch_minutes

    def sample_deadline(*args):
        return original_fetch(*args[:-1], time.time() + 5)

    monkeypatch.setattr(index_rt_min_collector, "fetch_minutes", sample_deadline)
    with ThreadingHTTPServer(("127.0.0.1", 0), Source) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        obj.client = TushareHttpClient("test", f"http://127.0.0.1:{server.server_port}")
        try:
            obj.run_slot(obj.now())
        finally:
            server.shutdown()
            thread.join()
            obj.client.session.close()
    assert [request["api_name"] for request in sent] == ["rt_idx_min_daily"]
    _clock(monkeypatch, at(15, 0, 20))
    app.dependency_overrides[get_index_minute_read_store] = lambda: obj.parent
    response = app_client.get(PATH, params={"ts_code": A}, headers={"Authorization": "Bearer " + auth_token})
    assert response.status_code == 200
    data = response.json()
    assert data["coverage"] == "complete" and data["settlement"] == "verified"
    points = data["points"]
    assert len(points) == 241 and data["live_point"] is None and not data["missing_times"]
    assert [p["time"] for p in points[120:122]] == ["11:30:00", "13:01:00"]
    assert points[-1]["point"] == "3583.724" and points[-1]["time"] == "15:00:00"
    from decimal import Decimal
    assert sum(int(p["vol"]) for p in points) == 38076557500
    assert sum(Decimal(p["amount"]) for p in points) == Decimal("540369178834.8")


def test_removed_index_cannot_be_read_from_residual_minutes(app_client, auth_token, monkeypatch):
    from dataclasses import replace
    from tests.realtime_index_minute_helpers import series

    b = CODES[1]
    prior = collector((A, b))
    run(prior, at(10), series(A, at(10)))
    run(prior, at(10, 0, 5), series(b, at(10)))
    current = collector((A,), start=at(10, 0, 10), parent=prior.parent)
    current.cfg = replace(current.cfg, version=prior.cfg.version + 1)
    run(current, current.now(), series(A, at(10)))
    _clock(monkeypatch, current.now())
    app.dependency_overrides[get_index_minute_read_store] = lambda: current.parent
    store = current.parent.index_minute_store()
    assert len(store.docs["2026-12-24", b]["rows"]) == 31

    def read(code):
        return app_client.get(PATH, params={"ts_code": code}, headers={"Authorization": "Bearer " + auth_token})

    assert read(b).status_code == 404
    store.state["codes"].append(b)
    assert read(b).status_code == read(A).status_code == 503
    current.is_current = lambda: False
    run(current, at(10, 0, 15))
    assert read(b).status_code == 503
    current.is_current = lambda: True
    run(current, at(10, 0, 20))
    assert read(b).status_code == 404 and read(A).status_code == 200


def test_intraday_direction_uses_adjacent_expected_point_and_not_daily_change():
    from tests.realtime_index_minute_helpers import series

    o = collector((A,))
    run(o, at(15), series(A))
    store = o.parent.index_minute_store()
    doc = store.docs["2026-12-24", A]
    rows = doc["rows"]
    rows["11:30:00"].update(close="3570", vol=None)
    rows["13:01:00"].update(close="3571", vol="0")
    rows["13:02:00"].update(close="3571")
    rows.pop("13:03:00")
    service = query.RealtimeIndexRtMinQueryService(store=o.parent, now_provider=lambda: at(15))

    def points():
        return {p.time: p for p in service.build_snapshot(A).points}

    p = points()
    assert p["11:30:00"].volume_direction is None
    assert p["13:01:00"].change == "-7.6268" and p["13:01:00"].volume_direction == "UP"
    assert p["13:02:00"].volume_direction == "FLAT"
    assert p["13:04:00"].volume_direction is None
    assert not service.build_snapshot(A).base_pending
    rows["11:30:00"]["close"] = "3572"
    assert points()["13:01:00"].volume_direction == "DOWN"
    doc["base"]["pre_close"] = "0"
    assert points()["09:30:00"].change is None and points()["09:30:00"].volume_direction is None
    assert not service.build_snapshot(A).base_pending


def test_intraday_missing_bases_are_independent_from_coverage_and_zero():
    from tests.realtime_index_minute_helpers import series

    o = collector((A,))
    run(o, at(15), series(A))
    doc = o.parent.index_minute_store().docs["2026-12-24", A]
    service = query.RealtimeIndexRtMinQueryService(store=o.parent, now_provider=lambda: at(15))

    def check(ready, pending):
        snap = service.build_snapshot(A)
        assert snap.volume_base_ready is ready and snap.base_pending is pending
        assert snap.coverage == "complete" and snap.settlement == "verified"
        return snap

    base = doc.pop("base")
    check(False, True)
    doc["base"] = base
    base["pre_close"] = None
    assert check(True, True).points[0].change is None
    base["volumes"] = dict.fromkeys(base["dates"], "0")
    base["volume_sum"] = "0"
    check(False, True)
    base["pre_close"] = "3578.6268"
    assert check(False, False).points[-1].volume_ratio is None
    base["volume_sum"] = None
    assert check(False, True).points[-1].change is not None


def test_entry_and_get_share_current_selection_and_skip_ineligible_reads(app_client, db_session, monkeypatch):
    from tests.web.test_wealth_index_detail_api import _seed_full_data

    _seed_full_data(db_session)
    o = collector((A,))
    run(o, at(9, 30), [row(at(9, 30))])
    _clock(monkeypatch, at(9, 30))
    app.dependency_overrides[get_index_minute_read_store] = lambda: o.parent
    store = o.parent.index_minute_store()
    active = Mock(wraps=store.active)
    monkeypatch.setattr(store, "active", active)
    url = "/api/v1/wealth/market/index-detail/"
    def init(enabled, path="page-init", **params):
        res = app_client.get(url + path, params={"tsCode": A, **params})
        assert res.status_code == 200 and res.json()["quote"]
        data = res.json()
        assert data["capabilities"]["supportsTimeShare"] is enabled
        periods = data["chartDefaults"]["availablePeriods"]
        assert periods.count("timeShare") == int(enabled)
        assert data["chartDefaults"]["defaultPeriod"] == "day"
        if enabled:
            assert periods[-1] == "timeShare"

    _clock(monkeypatch, at(9, 30).replace(month=8, day=10))
    init(False, tradeDate="2026-08-10")
    _clock(monkeypatch, at(9, 30))
    init(False, "debug/page-init")
    active.assert_not_called()
    init(True)
    active.assert_called_once()
    # Elapsed daily time must not reduce the independent active-list deadline.
    from src.biz.queries.wealth.market.index_detail.index_detail_page_query_service import IndexDetailPageQueryService
    with monkeypatch.context() as patch:
        import time
        original = IndexDetailPageQueryService.query_page_init

        def slow_daily(*args, **kwargs):
            time.sleep(0.290)
            return original(*args, **kwargs)

        patch.setattr(IndexDetailPageQueryService, "query_page_init", slow_daily)
        init(True)
    # Include decoding and confirmation in the limit even after a successful MGET.
    with monkeypatch.context() as patch:
        patch.setattr(query, "monotonic", Mock(side_effect=[0, query.ACTIVE_READ_SECONDS, 1, 1 + query.QUOTE_READ_SECONDS]))
        init(False)
        assert app_client.get(PATH, params={"ts_code": A}).json()["code"] == "REALTIME_STATE_UNAVAILABLE"
    old = store.state.copy()
    for updates, allowed in [({"is_open": False}, True), ({"is_open": None}, False),
                             ({"day": "2026-12-23"}, False), ({"pending": True}, False),
                             ({"enabled": False}, False)]:
        store.state = old | updates
        init(allowed)
    store.state = old | {"codes": [CODES[1]], "ts_codes": [CODES[1]]}
    init(False)
    assert app_client.get(PATH, params={"ts_code": A}).status_code == 404
    app.dependency_overrides[get_index_minute_read_store] = lambda: UnavailableRealtimeStateStore("secret")
    init(False)


def test_real_read_dependency_is_lazy_bounded_and_ignores_runtime_config(app_client, db_session, monkeypatch):
    import asyncio
    import json
    from unittest.mock import AsyncMock
    from src.app.dependencies import realtime
    from tests.web.test_wealth_index_detail_api import _seed_full_data

    _seed_full_data(db_session)
    o = collector((A,))
    run(o, at(9, 30), [row(at(9, 30))])
    _clock(monkeypatch, at(9, 30))
    store = o.parent.index_minute_store()
    raw = json.dumps(store.active()).encode()
    doc = json.dumps(store.docs["2026-12-24", A]).encode()
    reads = []

    async def mget(cmd, *keys, **kwargs):
        assert cmd == "MGET"
        reads.append(len(keys))
        return [raw, doc, None, None][:len(keys)]

    monkeypatch.setattr(realtime, "get_realtime_runtime_config", Mock(side_effect=AssertionError("configuration read")))
    client = AsyncMock()
    client.execute_command.side_effect = mget
    factory = Mock(return_value=client)
    monkeypatch.setattr(realtime.Redis, "from_url", factory)
    del app.dependency_overrides[get_index_minute_read_store]
    url = "/api/v1/wealth/market/index-detail/page-init?tsCode=" + A
    app_client.get(url + "&tradeDate=2026-08-10")
    factory.assert_not_called()
    factory.side_effect = ValueError("secret address")
    assert not app_client.get(url).json()["capabilities"]["supportsTimeShare"]
    error = app_client.get(PATH, params={"ts_code": A})
    assert error.status_code == 503 and error.json()["code"] == "REALTIME_STATE_UNAVAILABLE"
    assert "secret" not in error.text
    factory.reset_mock(side_effect=True)
    assert app_client.get(url).json()["capabilities"]["supportsTimeShare"]
    assert app_client.get(PATH, params={"ts_code": A}).json()["points"][0]["change"] == "4.3732"
    assert reads == [1, 4]
    factory.assert_called_once()

    async def stall(*args, **kwargs):
        await asyncio.Event().wait()

    client.execute_command.side_effect = stall
    assert not app_client.get(url).json()["capabilities"]["supportsTimeShare"]
    assert app_client.get(PATH, params={"ts_code": A}).json()["code"] == "REALTIME_STATE_UNAVAILABLE"
    client.execute_command.side_effect = mget
    assert app_client.get(url).json()["capabilities"]["supportsTimeShare"]
    schema = app.openapi()["components"]["schemas"]
    for key, fields in [("IndexMinutePoint", {"volume_direction", "change"}), ("IndexRtMinResponse", {"base_pending"})]:
        assert fields <= set(schema[key]["required"])

def test_empty_or_non_sh_sz_pages_never_consult_minute_list(app_client, db_session):
    from datetime import date
    from tests.web.test_wealth_index_detail_api import (
        IndexBasic, TradeCalendar, _daily_row, _ensure_index_detail_tables, _factor_row,
    )

    _ensure_index_detail_tables(db_session)
    day = date(2026, 8, 10)
    bj = "899050.BJ"
    daily = _daily_row(trade_date=day)
    daily.ts_code = bj
    db_session.add_all([
        TradeCalendar(exchange="SSE", trade_date=day, is_open=True, pretrade_date=date(2026, 8, 7)),
        IndexBasic(ts_code=A, name="上证指数", market="SSE"),
        IndexBasic(ts_code=bj, name="北证50", market="CN_A"),
        daily, _factor_row(ts_code=bj, trade_date=day, close=100.0),
    ])
    db_session.commit()
    store = Mock()
    store.index_minute_store.side_effect = AssertionError("ineligible lookup")
    app.dependency_overrides[get_index_minute_read_store] = lambda: store
    for code in (bj, A):
        res = app_client.get("/api/v1/wealth/market/index-detail/page-init", params={"tsCode": code})
        assert res.status_code == 200
        data = res.json()
        assert (data["quote"] is None) == (code == A)
        assert not data["capabilities"]["supportsTimeShare"]
        assert "timeShare" not in data["chartDefaults"]["availablePeriods"]
    store.index_minute_store.assert_not_called()
