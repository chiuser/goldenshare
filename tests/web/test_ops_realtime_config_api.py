from __future__ import annotations

from datetime import date, datetime
from subprocess import CompletedProcess

from sqlalchemy import delete, func, select

from src.app.dependencies.realtime import get_realtime_state_store
from src.app.web.app import app
from src.foundation.realtime import InMemoryRealtimeStateStore, REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY
from src.foundation.models.meta.realtime_runtime_config import RealtimeRuntimeConfigRecord
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.models.ops.config_revision import ConfigRevision
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, configure_realtime_watchlist


def _login_headers(app_client, user_factory, *, username: str = "admin", is_admin: bool = True) -> dict[str, str]:
    user_factory(username=username, password="secret", is_admin=is_admin)
    login = app_client.post("/api/v1/auth/login", json={"username": username, "password": "secret"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['token']}"}


def _get_detail(app_client, headers: dict[str, str], object_key: str) -> dict:
    response = app_client.get(f"/api/v1/ops/realtime/config/objects/{object_key}", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_realtime_config_api_rejects_non_admin(app_client, user_factory) -> None:
    headers = _login_headers(app_client, user_factory, username="user", is_admin=False)
    body = {"runtime_config": {"enabled": True}}
    publish_body = {"version": 1, "runtime_config": {"enabled": True}}

    cases = [
        ("get", "/api/v1/ops/realtime/config/objects", None),
        ("get", "/api/v1/ops/realtime/config/objects/stock_rt_daily", None),
        ("post", "/api/v1/ops/realtime/config/objects/stock_rt_daily/validate", body),
        ("put", "/api/v1/ops/realtime/config/objects/stock_rt_daily", publish_body),
        ("get", "/api/v1/ops/realtime/config/objects/stock_rt_daily/revisions", None),
        ("post", "/api/v1/ops/realtime/config/collector/restart", None),
    ]
    for method, url, payload in cases:
        request = getattr(app_client, method)
        response = request(url, headers=headers, json=payload) if payload is not None else request(url, headers=headers)
        assert response.status_code == 403
        assert response.json()["code"] == "forbidden"


def test_realtime_config_list_and_detail_return_field_metadata(app_client, user_factory) -> None:
    headers = _login_headers(app_client, user_factory)

    list_response = app_client.get("/api/v1/ops/realtime/config/objects", headers=headers)
    assert list_response.status_code == 200
    list_payload = list_response.json()
    assert [item["object_key"] for item in list_payload["items"]] == ["stock_rt_daily", "stock_rt_min", "etf_rt_daily", "etf_rt_min", "index_rt_daily", "index_rt_min"]
    assert list_payload["items"][0]["apply_state"]["status"] == "unknown"
    assert list_payload["items"][0]["apply_state"]["restart_pending"] is None

    daily_detail = _get_detail(app_client, headers, "stock_rt_daily")
    assert daily_detail["apply_state"]["status"] == "unknown"
    daily_field_keys = [field["key"] for field in daily_detail["fields"] if field["editable"]]
    assert "source_timeout_seconds" not in daily_field_keys
    assert daily_detail["locked_config"]["feed_key"] == "tushare_stock_rt_k"
    assert any(field["key"] == "feed_key" and not field["editable"] for field in daily_detail["fields"])

    min_detail = _get_detail(app_client, headers, "stock_rt_min")
    min_fields = {field["key"]: field for field in min_detail["fields"]}
    assert min_fields["enabled_freqs"]["control"] == "checkbox_group"
    assert [item["value"] for item in min_fields["enabled_freqs"]["options"]] == ["1MIN", "5MIN", "15MIN", "30MIN", "60MIN"]
    assert min_detail["locked_config"]["feed_key_pattern"] == "tushare_stock_rt_min_{freq}"
    assert min_fields["feed_key_pattern"]["editable"] is False

    etf_detail = _get_detail(app_client, headers, "etf_rt_daily")
    etf_fields = {field["key"]: field for field in etf_detail["fields"]}
    assert etf_detail["display_name"] == "ETF 实时日线"
    assert etf_detail["locked_config"]["feed_key"] == "tushare_etf_rt_k"
    assert etf_detail["locked_config"]["request_segments"] == [
        "SH: topic=HQ_FND_TICK ts_code=5*.SH",
        "SZ: topic= ts_code=1*.SZ",
    ]
    assert etf_fields["request_segments"]["editable"] is False
    assert etf_fields["source_timeout_seconds"]["editable"] is True


def test_etf_min_offsets_and_initial_disabled_configuration(app_client, user_factory, db_session) -> None:
    headers = _login_headers(app_client, user_factory)
    path = "/api/v1/ops/realtime/config/objects/etf_rt_min"
    detail = _get_detail(app_client, headers, "etf_rt_min")
    draft = detail["effective_config"]
    assert draft["enabled"] is False and draft["retry_offsets_seconds"] is None
    # major-etf-realtime-monitor.json activates the two 科创50 funds on 2026-12-14.
    expected_count = 16 if datetime.now(CN_TIMEZONE).date() >= date(2026, 12, 14) else 14
    assert len(detail["locked_config"]["ts_codes"]) == expected_count
    assert detail["locked_config"]["periods"] == ["1min"]
    assert next(field for field in detail["fields"] if field["key"] == "retry_offsets_seconds")["control"] == "number_list"
    for change in (
        {"enabled": True}, {"retry_offsets_seconds": ["5"]}, {"retry_offsets_seconds": [True]},
        {"retry_offsets_seconds": [5, 4]}, {"retry_offsets_seconds": [5, 5]}, {"ts_codes": []},
        {"periods": ["1min", "5min"]},
    ):
        validation = app_client.post(f"{path}/validate", headers=headers, json={"runtime_config": {**draft, **change}})
        assert validation.status_code == 200 and not validation.json()["valid"]
    valid_enabled = {
        "enabled": True, "first_request_delay_seconds": 2, "retry_offsets_seconds": [5, 9],
        "source_timeout_seconds": 3, "lease_ttl_seconds": 6, "window_deadline_seconds": 20,
        "max_response_bytes": 4000,
    }
    validation = app_client.post(f"{path}/validate", headers=headers, json={"runtime_config": valid_enabled})
    assert validation.json()["valid"]
    assert validation.json()["impact"]["affected_feeds"] == ["tushare_etf_rt_min_1min"]

    response = app_client.put(
        path, headers=headers,
        json={"version": detail["version"], "runtime_config": {**draft, "retry_offsets_seconds": []}},
    )
    assert response.status_code == 200 and response.json()["effective_config"]["retry_offsets_seconds"] == []
    record = db_session.get(RealtimeRuntimeConfigRecord, "etf_rt_min")
    assert record.runtime_config_json["retry_offsets_seconds"] == [] and record.version == 2
    revisions = app_client.get(f"{path}/revisions", headers=headers).json()
    assert revisions["total"] == 1
    assert db_session.get(RealtimeRuntimeConfigRecord, "etf_rt_daily").version == 1


def test_etf_min_configuration_displays_the_active_locked_watchlist(app_client, user_factory, tmp_path, monkeypatch):
    configure_realtime_watchlist(monkeypatch, tmp_path, start=datetime.now(CN_TIMEZONE).date())
    headers = _login_headers(app_client, user_factory)
    detail = _get_detail(app_client, headers, "etf_rt_min")
    assert detail["locked_config"]["ts_codes"] == list(EXPANDED_WATCHLIST)
    assert detail["locked_config"]["periods"] == ["1min"]
    assert next(field for field in detail["fields"] if field["key"] == "ts_codes")["editable"] is False
    assert "ts_codes" not in detail["effective_config"]


def test_realtime_config_apply_state_reports_applied_and_pending(app_client, user_factory) -> None:
    store = InMemoryRealtimeStateStore()
    app.dependency_overrides[get_realtime_state_store] = lambda: store
    headers = _login_headers(app_client, user_factory)
    store.set_health(
        REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY,
        {
            "collector_id": "collector-1",
            "process_started_at": "2026-06-02T10:00:00+08:00",
            "applied_at": "2026-06-02T10:01:00+08:00",
            "objects": {
                "stock_rt_daily": {"version": 1},
                "stock_rt_min": {"version": 0},
                "etf_rt_daily": {"version": 1},
            },
        },
    )

    daily_detail = _get_detail(app_client, headers, "stock_rt_daily")
    min_detail = _get_detail(app_client, headers, "stock_rt_min")
    etf_detail = _get_detail(app_client, headers, "etf_rt_daily")

    assert daily_detail["apply_state"] == {
        "status": "applied",
        "restart_pending": False,
        "published_version": 1,
        "applied_version": 1,
        "collector_id": "collector-1",
        "applied_at": "2026-06-02T10:01:00+08:00",
        "process_started_at": "2026-06-02T10:00:00+08:00",
        "message": "collector 已应用当前配置版本",
    }
    assert min_detail["apply_state"]["status"] == "pending_restart"
    assert min_detail["apply_state"]["restart_pending"] is True
    assert min_detail["apply_state"]["published_version"] == 1
    assert min_detail["apply_state"]["applied_version"] == 0
    assert etf_detail["apply_state"]["status"] == "applied"


def test_realtime_config_validate_reports_diff_without_persisting(app_client, user_factory, db_session) -> None:
    headers = _login_headers(app_client, user_factory)
    detail = _get_detail(app_client, headers, "stock_rt_min")
    draft = dict(detail["effective_config"])
    draft["poll_interval_seconds"] = 90

    response = app_client.post(
        "/api/v1/ops/realtime/config/objects/stock_rt_min/validate",
        headers=headers,
        json={"runtime_config": draft},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["valid"] is True
    assert payload["errors"] == []
    assert {"field": "poll_interval_seconds", "before": 60, "after": 90} in payload["diff"]
    assert payload["impact"]["requires_collector_restart"] is True
    assert "tushare_stock_rt_min_1min" in payload["impact"]["affected_feeds"]

    record = db_session.get(RealtimeRuntimeConfigRecord, "stock_rt_min")
    assert record.version == 1
    assert record.runtime_config_json["poll_interval_seconds"] == 60


def test_realtime_config_validate_reports_runtime_rule_errors(app_client, user_factory) -> None:
    headers = _login_headers(app_client, user_factory)
    detail = _get_detail(app_client, headers, "stock_rt_min")

    cases = [
        ({"enabled_freqs": ["BAD"]}, "invalid stock realtime minute freq"),
        ({"enabled_freqs": []}, "enabled_freqs cannot be empty"),
        ({"max_calls_per_minute": 4}, "cannot cover"),
        ({"stale_after_seconds": 30}, "stale_after_seconds must be greater than or equal to poll_interval_seconds"),
    ]
    for change, expected_message in cases:
        draft = dict(detail["effective_config"])
        draft.update(change)
        response = app_client.post(
            "/api/v1/ops/realtime/config/objects/stock_rt_min/validate",
            headers=headers,
            json={"runtime_config": draft},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["valid"] is False
        assert payload["errors"][0]["code"] == "validation_error"
        assert expected_message in payload["errors"][0]["message"]


def test_realtime_config_rejects_locked_unknown_and_wrong_shape_fields(app_client, user_factory) -> None:
    headers = _login_headers(app_client, user_factory)
    min_detail = _get_detail(app_client, headers, "stock_rt_min")

    cases = [
        ({"ts_code_pattern": "600*.SH"}, "locked_field"),
        ({"feed_key_pattern": "changed_{freq}"}, "locked_field"),
        ({"unknown_field": 1}, "unknown_field"),
        ({"enabled_freqs": "1MIN,5MIN"}, "validation_error"),
    ]
    for change, expected_code in cases:
        draft = dict(min_detail["effective_config"])
        draft.update(change)
        response = app_client.post(
            "/api/v1/ops/realtime/config/objects/stock_rt_min/validate",
            headers=headers,
            json={"runtime_config": draft},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["valid"] is False
        assert payload["errors"][0]["code"] == expected_code

    publish_response = app_client.put(
        "/api/v1/ops/realtime/config/objects/stock_rt_min",
        headers=headers,
        json={"version": min_detail["version"], "runtime_config": {**min_detail["effective_config"], "unknown_field": 1}},
    )
    assert publish_response.status_code == 422
    assert publish_response.json()["code"] == "unknown_field"

    etf_detail = _get_detail(app_client, headers, "etf_rt_daily")
    etf_response = app_client.post(
        "/api/v1/ops/realtime/config/objects/etf_rt_daily/validate",
        headers=headers,
        json={"runtime_config": {**etf_detail["effective_config"], "request_segments": ["BAD"]}},
    )
    assert etf_response.status_code == 200
    assert etf_response.json()["valid"] is False
    assert etf_response.json()["errors"][0]["code"] == "locked_field"


def test_realtime_config_publish_updates_record_and_records_revision(app_client, user_factory, db_session) -> None:
    headers = _login_headers(app_client, user_factory)
    detail = _get_detail(app_client, headers, "stock_rt_daily")
    first_draft = dict(detail["effective_config"])
    first_draft["enabled"] = True

    first_response = app_client.put(
        "/api/v1/ops/realtime/config/objects/stock_rt_daily",
        headers=headers,
        json={"version": detail["version"], "runtime_config": first_draft},
    )

    assert first_response.status_code == 200
    first_payload = first_response.json()
    assert first_payload["version"] == 2
    assert first_payload["effective_config"]["enabled"] is True
    assert first_payload["requires_collector_restart"] is True
    assert first_payload["warnings"][0]["message"] == "发布后需要重启 collector 才会生效"
    assert first_payload["revision_id"] is not None

    second_draft = dict(first_payload["effective_config"])
    second_draft["enabled"] = False
    second_response = app_client.put(
        "/api/v1/ops/realtime/config/objects/stock_rt_daily",
        headers=headers,
        json={"version": first_payload["version"], "runtime_config": second_draft},
    )
    assert second_response.status_code == 200
    assert second_response.json()["version"] == 3

    record = db_session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    assert record.version == 3
    assert record.runtime_config_json["enabled"] is False
    assert record.updated_by_user_id is not None

    revisions = app_client.get(
        "/api/v1/ops/realtime/config/objects/stock_rt_daily/revisions",
        headers=headers,
    )
    assert revisions.status_code == 200
    revisions_payload = revisions.json()
    assert revisions_payload["total"] == 2
    assert [item["after_json"]["version"] for item in revisions_payload["items"]] == [3, 2]
    assert revisions_payload["items"][0]["object_type"] == "realtime_runtime_config"
    assert revisions_payload["items"][0]["action"] == "published"
    assert revisions_payload["items"][0]["changed_by_username"] == "admin"


def test_realtime_config_publish_returns_pending_restart_when_collector_has_old_version(app_client, user_factory) -> None:
    store = InMemoryRealtimeStateStore()
    app.dependency_overrides[get_realtime_state_store] = lambda: store
    headers = _login_headers(app_client, user_factory)
    store.set_health(
        REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY,
        {
            "collector_id": "collector-1",
            "process_started_at": "2026-06-02T10:00:00+08:00",
            "applied_at": "2026-06-02T10:01:00+08:00",
            "objects": {
                "stock_rt_daily": {"version": 1},
                "stock_rt_min": {"version": 1},
            },
        },
    )
    detail = _get_detail(app_client, headers, "stock_rt_daily")
    draft = dict(detail["effective_config"])
    draft["enabled"] = True

    response = app_client.put(
        "/api/v1/ops/realtime/config/objects/stock_rt_daily",
        headers=headers,
        json={"version": detail["version"], "runtime_config": draft},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["version"] == 2
    assert payload["apply_state"]["status"] == "pending_restart"
    assert payload["apply_state"]["restart_pending"] is True
    assert payload["apply_state"]["applied_version"] == 1


def test_realtime_config_publish_rejects_stale_version_without_revision(app_client, user_factory, db_session) -> None:
    headers = _login_headers(app_client, user_factory)
    detail = _get_detail(app_client, headers, "stock_rt_daily")
    draft = dict(detail["effective_config"])
    draft["enabled"] = True

    response = app_client.put(
        "/api/v1/ops/realtime/config/objects/stock_rt_daily",
        headers=headers,
        json={"version": 0, "runtime_config": draft},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"
    record = db_session.get(RealtimeRuntimeConfigRecord, "stock_rt_daily")
    assert record.version == 1
    revision_count = db_session.scalar(
        select(func.count()).select_from(ConfigRevision).where(ConfigRevision.object_type == "realtime_runtime_config")
    )
    assert revision_count == 0


def test_realtime_config_missing_runtime_row_returns_structured_error(app_client, user_factory, db_session) -> None:
    headers = _login_headers(app_client, user_factory)
    db_session.execute(delete(RealtimeRuntimeConfigRecord).where(RealtimeRuntimeConfigRecord.object_key == "stock_rt_min"))
    db_session.commit()

    response = app_client.get("/api/v1/ops/realtime/config/objects", headers=headers)

    assert response.status_code == 422
    assert response.json()["code"] == "runtime_config_missing"


def test_realtime_config_restart_collector_uses_fixed_systemctl_command(app_client, user_factory, db_session, monkeypatch) -> None:
    headers = _login_headers(app_client, user_factory)
    calls: list[list[str]] = []

    def fake_run(args: list[str]) -> CompletedProcess[str]:
        calls.append(args)
        return CompletedProcess(args=args, returncode=0, stdout="active", stderr="")

    monkeypatch.setattr("src.ops.services.realtime_config_service._run_systemctl_command", fake_run)

    response = app_client.post("/api/v1/ops/realtime/config/collector/restart", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["active"] is True
    assert payload["service_name"] == "goldenshare-realtime-collector.service"
    assert calls == [
        ["restart", "goldenshare-realtime-collector.service"],
        ["status", "goldenshare-realtime-collector.service"],
    ]
    revision_count = db_session.scalar(select(func.count()).select_from(ConfigRevision))
    assert revision_count == 0


def test_realtime_config_restart_collector_returns_failed_on_systemctl_error(app_client, user_factory, monkeypatch) -> None:
    headers = _login_headers(app_client, user_factory)

    def fake_run(args: list[str]) -> CompletedProcess[str]:
        if args[0] == "restart":
            return CompletedProcess(args=args, returncode=1, stdout="", stderr="not allowed")
        return CompletedProcess(args=args, returncode=3, stdout="", stderr="inactive")

    monkeypatch.setattr("src.ops.services.realtime_config_service._run_systemctl_command", fake_run)

    response = app_client.post("/api/v1/ops/realtime/config/collector/restart", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["active"] is False
    assert payload["message"] == "not allowed"


def test_index_disabled_publish_revision_restart_and_lock(app_client, user_factory, db_session):
    headers = _login_headers(app_client, user_factory)
    store = InMemoryRealtimeStateStore()
    app.dependency_overrides[get_realtime_state_store] = lambda: store
    path = "/api/v1/ops/realtime/config/objects/index_rt_daily"
    detail = _get_detail(app_client, headers, "index_rt_daily")
    assert detail["display_name"] == "指数实时日线" and detail["version"] == 1
    draft = detail["effective_config"]
    assert draft == {"enabled": False, "max_response_bytes": None, "lease_ttl_seconds": None,
                     "source_timeout_seconds": None, "stale_after_seconds": None}
    locked = detail["locked_config"]
    assert locked["max_calls_per_minute"] == 50 and locked["poll_interval_seconds"] == 3
    assert locked["snapshot_ttl_seconds"] == 86400 and locked["source_api_name"] == "rt_idx_k"
    assert "首页主要指数" in locked["universe_source"] and "ts_codes" not in locked
    for change in ({"enabled": True}, {"lease_ttl_seconds": False}, {"source_timeout_seconds": 0},
                   {"max_response_bytes": -1}, {"stale_after_seconds": 1.2}, {"poll_interval_seconds": 4}):
        result = app_client.post(path + "/validate", headers=headers, json={"runtime_config": draft | change})
        assert result.status_code == 200 and not result.json()["valid"]
    assert not app_client.post(path + "/validate", headers=headers, json={"runtime_config": {"enabled": False}}).json()["valid"]
    valid = dict(enabled=True, source_timeout_seconds=3, max_response_bytes=4000,
                 stale_after_seconds=5, lease_ttl_seconds=8)
    validation = app_client.post(path + "/validate", headers=headers, json={"runtime_config": valid}).json()
    assert validation["valid"] and validation["impact"]["affected_feeds"] == ["tushare_rt_idx_k"]
    state = {"objects": {"index_rt_daily": {"version": 1}}, "collector_id": "test"}
    store.set_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY, state)
    body = {"version": 1, "runtime_config": valid}
    response = app_client.put(path, headers=headers, json=body)
    assert response.json()["apply_state"]["status"] == "pending_restart"
    assert app_client.put(path, headers=headers, json=body).status_code == 409
    state["objects"]["index_rt_daily"]["version"] = 2
    store.set_health(REALTIME_CONFIG_APPLY_STATE_HEALTH_KEY, state)
    unchanged = app_client.put(path, headers=headers, json={**body, "version": 2}).json()
    assert unchanged["version"] == 2 and unchanged["apply_state"]["status"] == "applied"
    assert app_client.get(path + "/revisions", headers=headers).json()["total"] == 1
    assert app_client.get("/api/v1/ops/realtime/index-rt-daily/health", headers=headers).json()["thread_running"] is None
    for key in ("stock_rt_daily", "stock_rt_min", "etf_rt_daily", "etf_rt_min"):
        assert db_session.get(RealtimeRuntimeConfigRecord, key).version == 1


def test_index_health_today_versus_last_response(app_client, user_factory, trade_calendar_factory, monkeypatch):
    from src.foundation.realtime.state_store import UnavailableRealtimeStateStore
    from src.ops.queries import realtime_feed_health_query_service
    from tests.test_realtime_index_rt_daily_collector import collector
    from tests.test_realtime_index_rt_daily_source import CODES, sample_rows
    from tests.test_realtime_index_rt_daily_store import AT
    from datetime import timedelta

    path = "/api/v1/ops/realtime/index-rt-daily/health"
    headers = _login_headers(app_client, user_factory)
    user = _login_headers(app_client, user_factory, username="staff", is_admin=False)
    assert app_client.get(path, headers=user).status_code == 403
    assert app_client.get("/api/v1/ops/realtime/config/objects/index_rt_daily", headers=user).status_code == 403
    obj = collector()
    obj.health.update(codes=list(CODES), universe_version="test", thread_running=True)
    app.dependency_overrides[get_realtime_state_store] = lambda: obj.store
    trade_calendar_factory(exchange="SSE", trade_date=AT.date(), is_open=True)
    now = AT + timedelta(seconds=3)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(realtime_feed_health_query_service, "datetime", Clock)
    obj.run_slot(AT)
    obj.now = lambda: now
    obj.client.call_bounded.return_value = [row for row in sample_rows() if row["ts_code"] != "899050.BJ"]
    obj.run_slot(now)
    health = app_client.get(path, headers=headers).json()
    assert health["readable_count"] == health["target_count"] == 10
    assert health["fetched_rows"] == health["valid_count"] == 9 and health["updated_count"] == 0
    assert health["missing_codes"] == ["899050.BJ"] and health["items"][7]["trade_time"]
    assert health["universe_version"] == "test" and health["collection_status"] == "open"
    assert health["page_polling_enabled"] and health["recommended_poll_interval_seconds"] == 60
    assert obj.client.call_bounded.call_count == 2
    now = now.replace(hour=16)
    closed = app_client.get(path, headers=headers).json()
    assert not closed["page_polling_enabled"] and all(i["stale"] is None for i in closed["items"])
    app.dependency_overrides[get_realtime_state_store] = lambda: UnavailableRealtimeStateStore("sensitive")
    assert app_client.get(path, headers=headers).status_code == 503


def test_republish_no_change_and_rollback_on_revision_failure(db_session):
    import pytest
    from sqlalchemy import event
    from tests.realtime_index_minute_helpers import CODES, OPTIONS
    from sqlalchemy.exc import IntegrityError
    from src.ops.services.realtime_config_service import RealtimeConfigCommandService

    service = RealtimeConfigCommandService(index_universe=lambda: ("v1", CODES))
    record = db_session.get(RealtimeRuntimeConfigRecord, "index_rt_min")
    args = dict(version=record.version, changed_by_user_id=1)
    original = record.runtime_config_json
    result = service.publish_object_config(db_session, "index_rt_min", runtime_config=original, **args)
    assert result.version == 1 and result.revision_id is None

    def fail(*_):
        raise IntegrityError("revision", {}, Exception())

    event.listen(ConfigRevision, "before_insert", fail)
    try:
        with pytest.raises(IntegrityError):
            service.publish_object_config(db_session, "index_rt_min", runtime_config=OPTIONS, **args)
    finally:
        event.remove(ConfigRevision, "before_insert", fail)
    assert record.version == 1 and record.runtime_config_json == original
    assert not db_session.scalars(select(ConfigRevision)).all()
    assert service.publish_object_config(db_session, "index_rt_min", runtime_config=OPTIONS, **args).version == 2
    result = service.publish_object_config(db_session, "index_rt_min", version=2, runtime_config=original,
                                           changed_by_user_id=1)
    assert result.version == 3 and len(db_session.scalars(select(ConfigRevision)).all()) == 2


def test_index_minute_independent_config_activation_and_health(app_client, user_factory, db_session, monkeypatch):
    from src.app.dependencies.realtime import index_minute_universe
    from src.ops.queries import realtime_feed_health_query_service as health_service
    from src.foundation.realtime import RealtimeCollectorService, load_realtime_runtime_config
    from tests.realtime_index_minute_helpers import CODES, OPTIONS, at, collector, run, row

    headers = _login_headers(app_client, user_factory)
    store = InMemoryRealtimeStateStore()
    app.dependency_overrides[get_realtime_state_store] = lambda: store
    key = "index_rt_min"
    path = "/api/v1/ops/realtime/config/objects/" + key
    health = "/api/v1/ops/realtime/index-rt-min/health"
    assert app_client.get(health).status_code == 401
    detail = _get_detail(app_client, headers, key)
    draft = detail["effective_config"]
    assert not draft["enabled"] and draft["ts_codes"] == ["000001.SH"]
    locked = detail["locked_config"]
    assert locked["freq"] == "1MIN" and locked["poll_interval_seconds"] == 5
    assert locked["daily_source_api_name"] == "rt_idx_min_daily"
    fields = {f["key"]: f for f in detail["fields"]}
    assert fields["ts_codes"]["control"] == "checkbox_group"
    options = [v["value"] for v in fields["ts_codes"]["options"]]
    assert options[:3] == list(CODES) and "899050.BJ" not in options
    for change in ({"ts_codes": []}, {"ts_codes": ["999999.SH"]}, {"ts_codes": ["899050.BJ"]},
                   {"ts_codes": ["000001.sh", "000001.SH"]}, {"ts_codes": ["*.SH"]},
                   {"ts_codes": "000001.SH"}, {"post_close_check_interval_seconds": 5},
                   {"base_recheck_seconds": 7}, {"settlement_seconds": 5}, {"lease_ttl_seconds": True},
                   {"daily_max_calls_per_minute": 1}, {"minute_lag_seconds": None}, {"freq": "1MIN"}, {"poll_interval_seconds": 1}):
        result = app_client.post(path + "/validate", headers=headers, json={"runtime_config": OPTIONS | change})
        assert not result.json()["valid"], change
    from src.ops.services import realtime_config_service
    monkeypatch.setattr(realtime_config_service, "datetime", type("Clock", (type(at(9)),), {
        "now": staticmethod(lambda tz: at(9, 31, 1).astimezone(tz)),
    }))
    minutes = collector(parent=store)
    minutes.cfg = load_realtime_runtime_config(db_session).index_rt_min
    minutes.codes = ()
    driver = RealtimeCollectorService(store=store, config=load_realtime_runtime_config(db_session),
                                      index_minute_state=minutes.apply_state)
    driver._record_config_apply_state()
    assert _get_detail(app_client, headers, key)["apply_state"]["status"] == "applied"
    body = {"version": 1, "runtime_config": OPTIONS | {"ts_codes": list(reversed(CODES))}}
    result = app_client.put(path, headers=headers, json=body)
    assert result.json()["apply_state"]["status"] == "pending_restart"
    assert result.json()["effective_config"]["ts_codes"] == list(CODES)
    assert not store.index_minute_store().active()["enabled"]
    cfg = load_realtime_runtime_config(db_session)
    active = collector(parent=store, start=at(9, 31))
    active.cfg = cfg.index_rt_min
    active.universe_version, _ = index_minute_universe()
    monkeypatch.setattr(health_service, "datetime", type("Clock", (type(at(9)),), {
        "now": staticmethod(lambda tz: at(9, 31, 1)),
    }))
    active.health.update(loaded_version=2, thread_running=True)
    run(active, at(9, 31), [row(at(9, 30))])
    driver = RealtimeCollectorService(store=store, config=cfg, index_minute_state=active.apply_state)
    driver._record_config_apply_state()
    assert _get_detail(app_client, headers, key)["apply_state"]["status"] == "applied"
    record = db_session.get(RealtimeRuntimeConfigRecord, key)
    saved = record.runtime_config_json
    for change in ({"ts_codes": [CODES[1]]}, {"daily_max_calls_per_minute": 50}):
        record.runtime_config_json = saved | change
        db_session.flush()
        assert _get_detail(app_client, headers, key)["apply_state"]["status"] == "unknown"
    record.runtime_config_json = saved
    db_session.flush()
    data = app_client.get(health, headers=headers).json()
    assert data["applied_version"] == data["published_version"] == 2
    assert data["last_request_slot"] == data["indices"][CODES[0]]["checked_at"] == at(9, 31).isoformat()
    assert data["last_api"] == "rt_idx_min_daily"
    assert data["codes"] == list(CODES) and data["indices"][CODES[0]]["missing_times"] == ["09:31:00"]
    active.report(thread_running=False)
    assert app_client.get(health, headers=headers).json()["thread_running"] is False
    store.index_minute_store().state = None
    assert _get_detail(app_client, headers, key)["apply_state"]["status"] == "unknown"


def test_index_version_only_revision_and_stop_without_candidates(db_session):
    import pytest
    from src.app.exceptions import WebAppError
    from src.foundation.realtime import RealtimeRuntimeConfigError, load_realtime_runtime_config
    from src.ops.services.realtime_config_service import RealtimeConfigCommandService
    from tests.realtime_index_minute_helpers import CODES, OPTIONS

    key = "index_rt_min"
    def candidates():
        if not version:
            raise RealtimeRuntimeConfigError("unavailable")
        return version, CODES

    service = RealtimeConfigCommandService(index_universe=candidates)
    def publish(v, draft):
        return service.publish_object_config(db_session, key, version=v, runtime_config=draft, changed_by_user_id=1)

    version = "v1"
    record = db_session.get(RealtimeRuntimeConfigRecord, key)
    def validate(draft):
        return service.validate_object_config(db_session, key, runtime_config=draft)

    for draft in (OPTIONS | {"universe_version": "forged"},
                  OPTIONS | {"daily_max_calls_per_minute": 10, "settlement_seconds": 10}):
        assert not validate(draft).valid
        with pytest.raises(WebAppError) as error:
            publish(1, draft)
        assert error.value.status_code == 422
    draft = OPTIONS | {"ts_codes": [" 399001.sz", "000001.SH "]}
    result = publish(1, draft)
    assert record.runtime_config_json["universe_version"] == "v1"
    assert result.effective_config["ts_codes"] == list(CODES[:2])
    assert "universe_version" not in result.effective_config
    assert publish(2, draft).revision_id is None
    version = "v2"
    detail = service.get_object_detail(db_session, key)
    assert detail.locked_config["universe_version"] == "v1"
    assert detail.locked_config["current_universe_version"] == "v2"
    assert [(d.field, d.before, d.after) for d in validate(draft).diff] == [("universe_version", "v1", "v2")]
    assert record.version == 2
    update = publish(2, draft)
    assert update.version == 3
    revision = db_session.get(ConfigRevision, update.revision_id)
    assert revision.before_json["runtime_config_json"]["universe_version"] == "v1"
    assert revision.after_json["runtime_config_json"] == record.runtime_config_json
    assert load_realtime_runtime_config(db_session).index_rt_min.universe_version == "v2"
    # Old rows without evidence need an explicit repair even if no editable field changed.
    record.runtime_config_json = update.effective_config
    db_session.flush()
    assert [d.field for d in validate(draft).diff] == ["universe_version"]
    assert publish(3, draft).version == 4
    version = None
    assert not validate(draft).valid
    assert service.get_object_detail(db_session, key).locked_config["current_universe_version"] is None
    assert publish(4, update.effective_config | {"enabled": False}).version == 5
    assert record.runtime_config_json["universe_version"] is None


def test_version_unchanged_when_commit_receipt_lost(db_session, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from tests.realtime_index_minute_helpers import OPTIONS, CODES
    from src.ops.services.realtime_config_service import RealtimeConfigCommandService

    service = RealtimeConfigCommandService(index_universe=lambda: ("v1", CODES))
    commit = db_session.commit

    def lost():
        commit()
        raise OperationalError("COMMIT", {}, Exception("lost acknowledgement"))

    monkeypatch.setattr(db_session, "commit", lost)
    result = service.publish_object_config(db_session, "index_rt_min", version=1,
                                           runtime_config=OPTIONS, changed_by_user_id=1)
    assert result.version == 2
    assert db_session.scalars(select(ConfigRevision.id)).all() == [result.revision_id]


def test_legacy_unschedulable_selection_does_not_lock_out_repair(db_session):
    from tests.realtime_index_minute_helpers import OPTIONS, CODES
    from src.ops.services.realtime_config_service import RealtimeConfigCommandService
    from src.foundation.realtime import load_realtime_runtime_config

    key = "index_rt_min"
    # Accepted before §13.2 and persisted without the version required by §13.1.
    legacy = OPTIONS | dict(daily_max_calls_per_minute=10, settlement_seconds=10)
    db_session.get(RealtimeRuntimeConfigRecord, key).runtime_config_json = legacy
    db_session.flush()
    cfg = load_realtime_runtime_config(db_session)
    assert cfg.index_rt_min.universe_version is None and cfg.stock_rt_daily.version == 1
    service = RealtimeConfigCommandService(index_universe=lambda: ("v1", CODES))
    assert service.get_object_detail(db_session, key).effective_config == legacy
    assert not service.validate_object_config(db_session, key, runtime_config=legacy).valid
    assert service.publish_object_config(db_session, key, version=1, runtime_config=legacy | {"enabled": False},
                                         changed_by_user_id=1).version == 2


def test_index_minute_pending_restart_recovery_and_day_change(db_session, monkeypatch):
    from datetime import timedelta
    from tests.realtime_index_minute_helpers import OPTIONS, CODES, at, collector, run, row, calls
    from src.ops.services import realtime_config_service as config
    from src.foundation.realtime import RealtimeCollectorService, load_realtime_runtime_config
    from src.ops.queries.realtime_feed_health_query_service import RealtimeFeedHealthQueryService

    today = at(10)
    monkeypatch.setattr(config, "datetime", type("Clock", (type(today),), {
        "now": staticmethod(lambda tz: today.astimezone(tz)),
    }))
    key = "index_rt_min"
    service = config.RealtimeConfigCommandService(index_universe=lambda: ("v1", CODES))
    store = InMemoryRealtimeStateStore()
    service.publish_object_config(db_session, key, version=1, runtime_config=OPTIONS | {"ts_codes": [CODES[0]]},
                                  changed_by_user_id=1)
    cfg = load_realtime_runtime_config(db_session)
    active = collector((CODES[0],), parent=store)
    active.cfg = cfg.index_rt_min
    active.health["loaded_version"] = 2
    run(active, today, [row(today)])
    driver = RealtimeCollectorService(store=store, config=cfg, index_minute_state=active.shared_apply_state,
                                      index_minute_instance=active.instance)
    driver._record_config_apply_state()
    service.publish_object_config(db_session, key, version=2, runtime_config=OPTIONS, changed_by_user_id=1)
    minutes = store.index_minute_store()
    minutes.state = minutes.last = None
    run(active, at(10, 0, 5))
    assert len(calls(active)) == 1 and minutes.active()["codes"] == [CODES[0]]
    driver._record_config_apply_state()

    def statuses():
        detail = service.get_object_detail(db_session, key, store=store).apply_state
        listing = next(item for item in service.list_objects(db_session, store=store).items if item.object_key == key)
        assert listing.apply_state == detail
        report = RealtimeFeedHealthQueryService(store=store, now_provider=lambda: today).build_index_rt_min_health(db_session)
        assert report.applied_version == detail.applied_version
        return detail.status, report

    status, report = statuses()
    assert status == "pending_restart" and report.applied_version == 2 and report.published_version == 3
    assert report.codes == [CODES[0]]
    attempted = collector(parent=store, start=at(10, 0, 10))
    attempted.cfg = load_realtime_runtime_config(db_session).index_rt_min
    attempted.is_current = lambda: False
    run(attempted, attempted.now())
    today = at(10, 0, 15)
    status, report = statuses()
    assert status == "pending_restart" and report.startup_version == 3 and report.applied_version == 2
    assert "另一次启动未确认" in service.get_object_detail(db_session, key, store=store).apply_state.message
    today += timedelta(days=1)
    status, report = statuses()
    assert status == "unknown" and not report.indices and not report.codes
