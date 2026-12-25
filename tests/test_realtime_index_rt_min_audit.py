"""Regression scenarios from index minute LLD §11. Source and storage faults are injected locally."""
from dataclasses import replace
from datetime import timedelta
import json
from unittest.mock import Mock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.biz.queries.realtime_index_rt_min_query_service import RealtimeIndexRtMinQueryService
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.realtime import RealtimeFeedUnavailable, RealtimeStateStoreUnavailable
from src.foundation.realtime.constants import INDEX_RT_MIN_FEED_KEY
from src.foundation.realtime.index_rt_min_base import read_bases
from src.foundation.realtime.index_rt_min_store import IndexMinuteStore
from src.foundation.realtime.runtime_config import RealtimeRuntimeConfigError, _build_index_minute
from src.ops.queries.realtime_feed_health_query_service import RealtimeFeedHealthQueryService
from tests.realtime_index_minute_helpers import CODES, DAY, OPTIONS, at, calls, collector, database, row, run, series

A, B, C = CODES
DAY_TEXT = "2026-12-24"


def snapshot(o, code=A):
    return RealtimeIndexRtMinQueryService(store=o.parent, now_provider=o.now).build_snapshot(code)


def monitor(o, when):
    db = Mock()
    db.get.return_value.version = o.cfg.version
    return RealtimeFeedHealthQueryService(store=o.parent, now_provider=lambda: when).build_index_rt_min_health(db)


def start(code=A, version=1, **opts):
    o = collector((code,), **opts)
    o.cfg = replace(o.cfg, version=version)
    o.health.update(loaded_version=version, thread_running=True)
    return o


def test_replaced_process_never_republishes_after_redis_loss():
    old = start(version=2)
    run(old, at(10), series(A, at(10)))
    new = start(C, 3, start=at(10, 0, 5), parent=old.parent)
    run(new, new.now(), series(C, at(10)))
    run(old, at(10, 0, 10))
    old.report(thread_running=False)
    assert monitor(new, at(10, 0, 10)).thread_running
    store = old.parent.index_minute_store()
    store.state = store.last = None
    run(old, at(10, 0, 15))
    assert not store.active() and len(calls(old)) == 1
    run(new, at(10, 0, 15))
    assert new.apply_state()["codes"] == [C] and len(calls(new)) == 1
    run(new, at(10, 0, 20))
    assert calls(new)[-1] == ("rt_idx_min", C)


@pytest.mark.parametrize("change", ["universe", "codes", "parameters"])
def test_same_version_conflict_requires_resolution(change):
    first = start()
    run(first, at(10), series(A, at(10)))
    for sec in (5, 10):
        o = start(B if change == "codes" else A, parent=first.parent, start=at(10, 0, sec))
        if change == "universe":
            o.universe_version = "v2"
        if change == "parameters":
            o.cfg = replace(o.cfg, max_response_bytes=70000)
        run(o, o.now())
        assert not calls(o) and not o.apply_state()
        with pytest.raises(RealtimeFeedUnavailable):
            snapshot(o)
    ok = start(parent=first.parent, start=at(10, 0, 15))
    run(ok, ok.now())
    assert ok.apply_state() and snapshot(ok).coverage == "complete"


def test_no_confirmation_before_readback(monkeypatch):
    o = start()
    store = o.parent.index_minute_store()
    active = store.active
    reads = 0

    def lose_first_ack():
        nonlocal reads
        reads += 1
        if reads == 2:
            raise RealtimeStateStoreUnavailable("lost")
        return active()
    monkeypatch.setattr(store, "active", lose_first_ack)
    run(o, at(10))
    assert not calls(o) and not o.apply_state()
    assert monitor(o, o.now()).applied_version is None
    with pytest.raises(RealtimeFeedUnavailable):
        snapshot(o)
    run(o, at(10, 0, 5), series(A, at(10)))
    assert o.apply_state() and snapshot(o).coverage == "complete"


def test_three_daily_calls_cannot_fit_one_per_minute():
    with pytest.raises(RealtimeRuntimeConfigError):
        _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=1, settlement_seconds=10), 1)
    assert _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=12, settlement_seconds=10), 1).enabled
    assert _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=6, ts_codes=[A]), 1).enabled


def test_no_claim_if_stopped_during_active_read(monkeypatch):
    o = start()
    s = o.parent.index_minute_store()
    active = s.active

    def interrupt():
        o.stop.set()
        return active()

    monkeypatch.setattr(s, "active", interrupt)
    run(o, at(10))
    assert s.last is None and not calls(o)


def test_no_second_cold_start_after_lunch_settlement():
    o = start(start=at(11, 30, 5))
    run(o, at(11, 30, 5), series(A, at(11, 30)))
    run(o, at(13), [row(at(11, 30))])
    assert calls(o) == [("rt_idx_min_daily", A), ("rt_idx_min", A)]


def test_previous_day_health_cannot_claim_current_thread_or_count():
    o = start()
    run(o, at(15), series(A))
    same = monitor(o, at(15, 0, 1))
    assert same.thread_running and same.indices[A]["count"] == 241
    next_day = monitor(o, at(15) + timedelta(days=1))
    assert next_day.thread_running is None and not next_day.indices and next_day.applied_version is None


def test_unknown_write_is_not_publication(monkeypatch):
    o = start()
    store = o.parent.index_minute_store()
    monkeypatch.setattr(store, "write", Mock(side_effect=RedisConnectionError("lost")))
    run(o, at(15), series(A))
    info = o.health["indices"][A]
    assert info["last_result"] == "publish_unknown"
    assert not info.get("last_published") and not o.health.get("last_success_at")


@pytest.mark.parametrize("damage", ["code", "day", "freq", "row"])
def test_invalid_minute_does_not_cross_codes_or_block_rebuild(damage):
    o = collector()
    for i, code in enumerate(CODES):
        run(o, at(15, 0, 5*i), series(code))
    store = o.parent.index_minute_store()
    bad = store.docs[DAY_TEXT, B]
    bad["rows"]["09:30:00"]["close"] = "9999"
    if damage == "row":
        del bad["rows"]["09:30:00"]["change_pct"]
    else:
        bad.update({"code": {"ts_code": A}, "day": {"trade_date": "2026-12-23"}, "freq": {"freq": "5MIN"}}[damage])
    assert snapshot(o, B).coverage == "waiting"
    run(o, at(15, 0, 45), series(B))
    assert len(calls(o)) == 4 and calls(o)[-1] == ("rt_idx_min_daily", B)
    assert snapshot(o, B).points[0].point == "3583" and snapshot(o, C).settlement == "verified"


@pytest.mark.parametrize("i,bad", [(2,"bad"), (3,"bad"), (2,'{"trade_date":"2026-12-24","ts_code":"000001.SH"}')])
def test_broken_daily_does_not_hide_good_minutes(i, bad, monkeypatch):
    o = start()
    run(o, at(10), series(A, at(10)))
    s = o.parent.index_minute_store()
    wire = [json.dumps(s.active()), json.dumps(s.docs[DAY_TEXT, A]), None,
            json.dumps(dict(thread_running=True, enabled=True, stale_after_seconds=8))]
    wire[i] = bad
    client = Mock()
    client.execute_command.return_value = wire
    monkeypatch.setattr(o.parent, "index_minute_store", lambda: IndexMinuteStore(client))
    result = snapshot(o)
    assert result.coverage == "complete" and result.live_point is None
    client.execute_command.assert_called_once()


def test_previous_close_survives_missing_sunday_relation_and_zero_base_is_not_ready():
    sessions = database()
    with sessions.begin() as db:
        sunday = db.get(TradeCalendar, ("SSE", DAY.replace(day=20)))
        sunday.pretrade_date = None
        db.flush()
        base = read_bases(db, DAY.replace(day=21), {A: {}})[A]
        assert base["pre_close"] == "3578.6268" and base["volume_sum"] is None
        sunday.pretrade_date = DAY.replace(day=18)
        for d in (17, 18, 21, 22, 23):
            db.get(IndexDailyServing, (A, DAY.replace(day=d))).vol = 0
    o = start(sessions=sessions)
    run(o, at(9, 31), series(A, at(9, 31)))
    assert not snapshot(o).volume_base_ready and snapshot(o).points[-1].volume_ratio is None
    assert snapshot(o).base_pending is False


def test_conflicted_latest_stays_frozen_until_unique_daily_value():
    o = start()
    run(o, at(9, 30), [row(at(9, 30), close=11)])
    run(o, at(9, 30, 5), [row(at(9, 30), close=12), row(at(9, 30), close=13)])
    run(o, at(9, 30, 10), [])
    run(o, at(9, 30, 15), [row(at(9, 30), close=14)])
    assert snapshot(o).points[0].point == "11"
    run(o, at(9, 30, 20), [row(at(9, 30), close=15)])
    assert snapshot(o).points[0].point == "15" and not o.health["indices"][A]["conflicts"]


@pytest.mark.parametrize("failure", ["create","start"])
def test_thread_creation_failure_isolated_from_shared_entry(failure, monkeypatch):
    from src.cli_parts import realtime_handlers
    from src.foundation.realtime import InMemoryRealtimeStateStore
    from tests.realtime_runtime_config_helpers import make_realtime_runtime_config

    from src.app.dependencies.realtime import index_minute_universe
    cfg = make_realtime_runtime_config(index_min=OPTIONS | {"universe_version": index_minute_universe()[0]})
    parent = InMemoryRealtimeStateStore()
    target = realtime_handlers if failure == "create" else realtime_handlers.Thread
    monkeypatch.setattr(target, "Thread" if failure == "create" else "start", Mock(side_effect=RuntimeError("no thread")))
    with realtime_handlers._index_threads(cfg, parent, database()) as (stop, worker):
        assert not stop.is_set() and worker.apply_state() is None
        assert parent.get_health(INDEX_RT_MIN_FEED_KEY)["last_error"] == "startup_failed"


def test_overlapping_edits_only_one_revision():
    from sqlalchemy import create_engine, event, select
    from sqlalchemy.orm import Session
    from src.app.exceptions import WebAppError
    from src.ops.services.realtime_config_service import RealtimeConfigCommandService, ConfigRevision
    from tests.realtime_runtime_config_helpers import seed_realtime_runtime_config, RealtimeRuntimeConfigRecord

    engine = create_engine("sqlite+pysqlite://")
    with engine.begin() as con:
        for name in ("foundation", "ops"):
            con.exec_driver_sql("ATTACH DATABASE ':memory:' AS " + name)
        RealtimeRuntimeConfigRecord.__table__.create(con)
        ConfigRevision.__table__.create(con)
    service = RealtimeConfigCommandService(index_universe=lambda: ("v1", CODES))

    def publish(session, code):
        return service.publish_object_config(session, "index_rt_min", version=1,
            runtime_config=OPTIONS | {"ts_codes": [code]}, changed_by_user_id=1)

    with Session(engine) as first, Session(engine) as second:
        seed_realtime_runtime_config(first)
        # Both calls have read v1 before the first actual UPDATE is issued.
        @event.listens_for(engine, "before_cursor_execute")
        def overlap(conn, cursor, stmt, params, context, many):
            if stmt.startswith("UPDATE") and not started:
                started.append(True)
                assert publish(first, A).version == 2

        started = []
        with pytest.raises(WebAppError) as error:
            publish(second, B)
        assert error.value.status_code == 409
        assert started and len(second.scalars(select(ConfigRevision)).all()) == 1
        assert second.get(RealtimeRuntimeConfigRecord, "index_rt_min").runtime_config_json["ts_codes"] == [A]


def test_service_identity_on_reconnect_before_old_instance_observed_handover(monkeypatch):
    from src.cli_parts import realtime_handlers as cli

    old = start()
    old.is_current = cli._is_collector_main
    show = Mock(return_value=Mock(returncode=0, stdout=f"{cli.os.getpid()}\n"))
    monkeypatch.setattr(cli.subprocess, "run", show)
    run(old, at(10), series(A, at(10)))
    assert show.call_args.args[0][-3:] == ["--property=MainPID", "--value", "goldenshare-realtime-collector.service"]
    new = start(B, 2, parent=old.parent, start=at(10, 0, 5))
    run(new, new.now(), series(B, at(10)))
    old.report(thread_running=False)
    assert monitor(new, at(10, 0, 6)).thread_running
    store = old.parent.index_minute_store()
    store.state = store.last = None
    show.return_value.stdout = "0"
    run(old, at(10, 0, 10))
    show.side_effect = OSError()
    run(old, at(10, 0, 15))
    assert not store.active() and old.health["last_error"] == "instance_unconfirmed" and len(calls(old)) == 1
    run(new, at(10, 0, 15))
    assert store.active()["codes"] == [B] and len(calls(new)) == 1


def test_only_active_lost_uses_persisted_slot_and_no_duplicate():
    o = start()
    run(o, at(10), series(A, at(10)))
    store = o.parent.index_minute_store()
    store.state = None
    run(o, at(10, 0, 5))
    assert calls(o) == [("rt_idx_min_daily", A), ("rt_idx_min", A)]
    store.last = None
    run(o, at(10, 0, 5))
    assert len(calls(o)) == 2


@pytest.mark.parametrize("mode", ["stop", "replace", "lost_final_ack"])
def test_pending_is_never_visible_or_promoted_after_handoff(mode, monkeypatch):
    o = start()
    store = o.parent.index_minute_store()
    write = store._replace

    def observe(previous, value):
        if value.get("pending"):
            assert write(previous, value)
            with pytest.raises(RealtimeFeedUnavailable):
                snapshot(o)
            if mode == "stop":
                o.stop.set()
            return True
        if mode == "replace":
            store.state = dict(store.state, version=2)
        changed = write(previous, value)
        if mode == "lost_final_ack":
            raise RedisConnectionError("lost")
        return changed

    monkeypatch.setattr(store, "_replace", observe)
    run(o, at(10), series(A, at(10)))
    if mode == "lost_final_ack":
        assert o.apply_state() and len(calls(o)) == 1
    else:
        assert not o.apply_state() and not calls(o) and not store.active()["available"]


def test_disabled_new_version_and_repeated_startup_failure(monkeypatch):
    o = start()
    run(o, at(10), series(A, at(10)))
    disabled = start(version=2, parent=o.parent, start=at(10, 0, 5))
    disabled.cfg = replace(disabled.cfg, enabled=False)
    disabled.codes = ()
    assert disabled.apply_state()["codes"] == []
    run(o, at(10, 0, 10))
    assert not o.apply_state() and len(calls(o)) == 1
    with pytest.raises(RealtimeFeedUnavailable):
        snapshot(disabled)
    enabled = start(version=3, parent=o.parent, start=at(10, 0, 15))
    enabled.client = None
    monkeypatch.setattr("src.foundation.realtime.index_rt_min_collector.TushareHttpClient",
                        Mock(side_effect=RuntimeError("private")))
    enabled.run()
    assert not enabled.apply_state() and enabled.health["last_error"] == "startup_failed"
    ok = start(version=3, parent=o.parent, start=at(10, 0, 20))
    run(ok, ok.now(), series(A, at(10)))
    assert ok.apply_state() and len(calls(ok)) == 1


def test_one_bad_json_compare_and_replace_race(monkeypatch):
    o = collector()
    for i, code in enumerate(CODES):
        run(o, at(15, 0, i * 5), series(code))
    store = o.parent.index_minute_store()
    valid = store.docs[DAY_TEXT, B]
    store.docs[DAY_TEXT, B] = "{bad"
    batch = store.read(DAY_TEXT, CODES)
    assert set(batch) == {A, C} and batch.invalid == {B: "{bad"}
    wire = Mock()
    wire.execute_command.return_value = [json.dumps(batch[A]), "{bad", json.dumps(batch[C])]
    assert IndexMinuteStore(wire).read(DAY_TEXT, CODES) == batch
    run(o, at(15, 0, 45), [])
    assert store.docs[DAY_TEXT, B] == "{bad"

    def repair_elsewhere(**_):
        store.docs[DAY_TEXT, B] = valid
        return [row(at(9, 30), B, close=9999)]

    o.client.call_bounded.side_effect = repair_elsewhere
    run(o, at(15, 1, 45))
    assert o.health["indices"][B]["last_result"] == "write_not_confirmed"
    assert snapshot(o, B).points[0].point == "3583" and snapshot(o, B).settlement == "verified"


def test_recovery_status_and_fairness_with_actual_limiter(monkeypatch):
    from src.foundation.clients import tushare_client as source
    from src.foundation.clients import bounded_tushare_call as transport

    # Real client and limiter. Only the clock and the child HTTP process are replaced.
    o = collector(daily_max_calls_per_minute=12, settlement_seconds=10)
    o.client = source.TushareHttpClient("local")
    clock = Mock()
    monkeypatch.setattr(source, "time", clock)
    clock.monotonic.side_effect = clock.time.side_effect = lambda: o.now().timestamp()
    clock.sleep.side_effect = lambda s: setattr(o, "now", lambda t=o.now() + timedelta(seconds=s): t)
    limiter = source._RateLimiter(12)
    monkeypatch.setattr(source, "_rate_limiters", {"rt_idx_min_daily": limiter})
    sent = []

    def simulate(*, timing, payload, authorize_send, **_):
        authorize_send()
        code = payload["params"]["ts_code"]
        sent.append((code, o.now().strftime("%H:%M:%S")))
        timing["http_start"] = o.now().timestamp()
        return "rows", [] if code == A else series(code)

    monkeypatch.setattr(transport, "call_bounded", simulate)

    def tick(stamp):
        o.now = lambda: stamp
        o.run_slot(stamp)

    # A shared user of this limiter consumed the opportunity just before B.
    tick(at(15, 0, 25))
    limiter.next_allowed_at = at(15, 0, 35).timestamp()
    tick(at(15, 0, 30))
    assert o.health["indices"][B]["recovery_attempts"] == 0
    assert o.health["indices"][B]["send_status"] == "not_sent"
    tick(at(15, 0, 35))
    # Late A would now block B in the next round.
    o.daily_release = at(15, 1, 25).timestamp()
    limiter.next_allowed_at = at(15, 1, 30).timestamp()
    tick(at(15, 1, 25))
    assert o.health["indices"][A]["last_result"] == "quota_reserved"
    tick(at(15, 1, 30))
    assert sent == [(A, "15:00:25"), (C, "15:00:35"), (B, "15:01:30")]
    assert o.health["indices"][B]["recovery_attempts"] == 1
    assert o.health["indices"][B]["last_release"] == o.health["indices"][B]["last_sent"]
    assert snapshot(o, B).settlement == snapshot(o, C).settlement == "verified"


def test_unknown_send_not_counted_as_recovery_or_empty_response():
    from src.foundation.clients.bounded_tushare_call import BoundedTushareError

    o = start()

    def unknown(**kwargs):
        kwargs["timing"].update(spawn_mono=1, authorized=True)
        raise BoundedTushareError("source_connection_failed", "private")

    o.client.call_bounded.side_effect = unknown
    run(o, at(15, 0, 40))
    assert o.health["unknown_by_api"] == {"rt_idx_min_daily": 1, "rt_idx_min": 0}
    assert o.health["indices"][A]["send_status"] == "send_unknown"
    assert not o.health["indices"][A]["recovery_attempts"]
    assert "private" not in str(o.health)


def test_quota_carryover_latest_and_close_boundary():
    for override in (dict(latest_max_calls_per_minute=11),
                     dict(daily_max_calls_per_minute=6, ts_codes=[A], settlement_seconds=0),
                     dict(daily_max_calls_per_minute=10, post_close_check_interval_seconds=15)):
        with pytest.raises(RealtimeRuntimeConfigError):
            _build_index_minute(OPTIONS | override, 1)
    with pytest.raises(RealtimeRuntimeConfigError, match="399006.SZ"):
        _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=10, settlement_seconds=10), 1)
    assert _build_index_minute(OPTIONS | dict(daily_max_calls_per_minute=11, settlement_seconds=10), 1).enabled
    assert _build_index_minute(OPTIONS | dict(enabled=False, daily_max_calls_per_minute=None), 1).enabled is False


def test_unconfirmed_no_active_or_claim_and_same_day_monitor_is_last_report():
    o = start()
    o.is_current = lambda: False
    run(o, at(15))
    assert monitor(o, at(15)).last_error == "instance_unconfirmed"
    assert not calls(o) and not o.apply_state()
    o.is_current = lambda: True
    run(o, at(15, 0, 5), series(A))
    info = monitor(o, at(16, 0, 5))
    assert info.activity_age_seconds == 3600
    assert info.activity_at == at(15, 0, 5).isoformat()
    o.report(thread_running=False)
    assert monitor(o, at(16)).thread_running is False and snapshot(o).settlement == "verified"


def test_selection_with_invalid_auxiliary_and_still_good_neighbors():
    o = collector()
    for i, code in enumerate(CODES):
        run(o, at(10, 0, i*5), series(code, at(10)))
    store = o.parent.index_minute_store()
    store.docs[DAY_TEXT, B]["rows"]["11:30:01"] = {}
    run(o, at(10, 1), [row(at(10, 1), code) for code in CODES])
    assert snapshot(o, A).last_minute == snapshot(o, C).last_minute == "10:01:00"
    assert snapshot(o, B).coverage == "waiting"
    run(o, at(10, 1, 5), series(B, at(10, 1)))
    assert snapshot(o, B).coverage == "complete"


def test_no_previous_value_for_conflict_and_independent_new_point():
    o = start()
    run(o, at(9, 30), [row(at(9, 30), close=12), row(at(9, 30), close=13)])
    run(o, at(9, 31), [row(at(9, 30), close=14), row(at(9, 31), close=15)])
    assert [(p.time, p.point) for p in snapshot(o).points] == [("09:31:00", "15")]
    run(o, at(9, 31, 5), [row(at(9, 30), close=16)])
    assert snapshot(o).points[0].point == "16" and snapshot(o).points[1].volume_ratio is not None


def test_index_minute_provider_is_injected_and_route_is_unique():
    import inspect
    from src.app.web.app import app
    from src.ops.api import realtime

    source = inspect.getsource(realtime)
    assert "from src.app.dependencies.realtime import" not in source
    assert "from src.biz" not in source and "import src.biz" not in source
    for path in ("/api/v1/ops/realtime/index-rt-min/health", "/api/v1/realtime/index-rt-min",
                 "/api/v1/ops/realtime/config/objects"):
        assert sum(getattr(route, "path", None) == path and "GET" in route.methods for route in app.routes) == 1
