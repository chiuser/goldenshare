from __future__ import annotations

from datetime import date

import pytest

from src.foundation.config.settings import get_settings
from src.foundation.models.core.kpl_concept_cons import KplConceptCons
from src.foundation.models.core.ths_member import ThsMember
from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.security_serving import Security


@pytest.mark.parametrize("endpoint", ["page-init", "kline"])
def test_legacy_quote_route_returns_404_and_leaves_openapi(app_client, endpoint):
    path = f"/api/v1/quote/detail/{endpoint}"
    assert app_client.get(path).status_code == 404
    paths = app_client.get("/api/openapi.json").json()["paths"]
    assert path not in paths
    assert {"/api/v1/quote/detail/related-info", "/api/v1/quote/detail/announcements",
            "/api/v1/market/trade-calendar", "/api/v1/wealth/market/stock-detail/kline",
            "/api/v1/wealth/market/index-detail/kline"} <= paths.keys()


def test_quote_related_info_and_announcements_remain_available(app_client, db_session):
    for model in (ThsMember, KplConceptCons):
        model.__table__.create(db_session.get_bind(), checkfirst=True)
    db_session.add(Security(
        ts_code="002245.SZ", symbol="002245", name="蔚蓝锂芯", exchange="SZSE",
        industry="锂电池", list_status="L", security_type="EQUITY", source="tushare",
    ))
    db_session.commit()

    related = app_client.get("/api/v1/quote/detail/related-info", params={"ts_code": "002245.SZ"})
    assert related.status_code == 200, related.text
    assert related.json() == {
        "items": [{"type": "industry", "title": "行业", "value": "锂电池", "action_target": None}],
        "capability": {"related_etf": "not_available_in_v1"},
    }
    announcements = app_client.get("/api/v1/quote/detail/announcements")
    assert announcements.status_code == 200, announcements.text
    assert announcements.json() == {
        "items": [], "capability": {"status": "placeholder", "reason": "announcement_source_not_ready"},
    }


def test_trade_calendar_endpoint_returns_rows(app_client, db_session) -> None:
    db_session.add_all(
        [
            TradeCalendar(exchange="SSE", trade_date=date(2026, 4, 1), is_open=True, pretrade_date=date(2026, 3, 31)),
            TradeCalendar(exchange="SSE", trade_date=date(2026, 4, 2), is_open=False, pretrade_date=date(2026, 4, 1)),
        ]
    )
    db_session.commit()

    response = app_client.get(
        "/api/v1/market/trade-calendar",
        params={"exchange": "SSE", "start_date": "2026-04-01", "end_date": "2026-04-02"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["exchange"] == "SSE"
    assert len(payload["items"]) == 2
    assert payload["items"][0]["trade_date"] == "2026-04-01"


def test_quote_api_auth_required_can_be_enforced(app_client, monkeypatch) -> None:
    monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    try:
        response = app_client.get("/api/v1/quote/detail/announcements")
        assert response.status_code == 401
        payload = response.json()
        assert payload["code"] == "auth_required"
    finally:
        monkeypatch.setenv("QUOTE_API_AUTH_REQUIRED", "false")
        get_settings.cache_clear()
