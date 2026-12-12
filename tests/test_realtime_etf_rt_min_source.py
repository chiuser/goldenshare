from decimal import Decimal
from unittest.mock import MagicMock, Mock

import pytest

from src.foundation.clients import bounded_tushare_call, tushare_client
from src.foundation.clients.bounded_tushare_call import BoundedTushareError
from src.foundation.realtime.etf_rt_min import TushareEtfRtMinProvider, normalize_etf_rt_min_rows
from tests.test_realtime_etf_rt_min import EXPANDED_WATCHLIST, SAMPLE_DATE, WATCHLIST, at, configure_realtime_watchlist


# Field projection from local Tushare doc 416 and the historical real response.
FIELD_NAMES = ("ts_code", "freq", "time", "open", "close", "high", "low", "vol", "amount")
SOURCE_DATE = "2026-12-04"


@pytest.mark.parametrize("freq", ["1min", "5min", "15min", "30min", "60min"])
def test_provider_uses_exact_watchlist_and_projection(freq) -> None:
    client = Mock()
    provider = TushareEtfRtMinProvider(client)
    check, before = Mock(), Mock()
    provider.fetch(freq, trade_date=SAMPLE_DATE, maximum=2048, timeout=3, check=check, before_request=before)
    kwargs = client.call_bounded.call_args.kwargs
    assert kwargs["api_name"] == "rt_etf_min"
    assert kwargs["params"] == {"ts_code": ",".join(WATCHLIST), "freq": freq.upper()}
    assert kwargs["fields"] == FIELD_NAMES and kwargs["response_contract"] == "rt_etf_min/v1"
    assert kwargs["before_request"] is before and kwargs["check"] is check
    assert kwargs["etf_trade_date"] == SAMPLE_DATE


def test_tushare_client_rejects_unbound_etf_call_before_transport(monkeypatch) -> None:
    limiter = Mock()
    monkeypatch.setattr(tushare_client, "_get_rate_limiter", limiter)
    client = tushare_client.TushareHttpClient(token="test", base_url="http://127.0.0.1")
    with pytest.raises(BoundedTushareError, match="请求合同"):
        client.call_bounded(
            api_name="rt_etf_min", params={"ts_code": WATCHLIST[0], "freq": "1MIN"},
            fields=FIELD_NAMES, maximum=1000, timeout=1, check=Mock(), tick=Mock(), before_request=Mock(),
            response_contract="rt_etf_min/v1", etf_trade_date=SAMPLE_DATE,
        )
    limiter.assert_not_called()


def test_expanded_request_is_checked_before_transport_and_does_not_send_the_trade_date(tmp_path, monkeypatch):
    configure_realtime_watchlist(monkeypatch, tmp_path, start=SAMPLE_DATE)
    limiter = Mock()
    transport = Mock(return_value=("rows", []))
    monkeypatch.setattr(tushare_client, "_get_rate_limiter", limiter)
    monkeypatch.setattr(bounded_tushare_call, "call_bounded", transport)
    client = tushare_client.TushareHttpClient(token="test", base_url="http://127.0.0.1")
    provider = TushareEtfRtMinProvider(client)
    options = {"maximum": 2048, "timeout": 3, "check": Mock(), "before_request": Mock()}
    assert provider.fetch("1min", trade_date=SAMPLE_DATE, **options) == []
    transport.assert_called_once()
    assert transport.call_args.kwargs["payload"]["params"] == {"ts_code": ",".join(EXPANDED_WATCHLIST), "freq": "1MIN"}

    for codes in (WATCHLIST, tuple(reversed(EXPANDED_WATCHLIST))):
        with pytest.raises(BoundedTushareError, match="请求合同"):
            client.call_bounded(api_name="rt_etf_min", params={"ts_code": ",".join(codes), "freq": "1MIN"},
                                fields=FIELD_NAMES, tick=Mock(), response_contract="rt_etf_min/v1",
                                etf_trade_date=SAMPLE_DATE, **options)
    transport.assert_called_once()
    limiter.assert_called_once()


@pytest.mark.parametrize(
    ("data", "result"),
    [
        ('{"fields":["amount","vol","low","high","close","open","time","freq","ts_code"],'
         '"items":[[123.1234567890123456789,2,1,1,1,1,"2026-12-04 10:30:00","1MIN","510300.SH"]]}', "rows"),
        ('{"fields":["ts_code","freq","time","open","close","high","low","vol","amount"],"items":[]}', "rows"),
        ('{"fields":["ts_code","time","open","close","high","low","vol","amount"],"items":[]}', "bounded_error"),
        ('{"fields":["ts_code","freq","time","open","close","high","low","vol","amount"],"items":[["510300.SH"]]}',
         "bounded_error"),
        ("null", "bounded_error"),
    ],
)
def test_wire_response_validates_shape_and_keeps_decimal(monkeypatch, data, result) -> None:
    session = MagicMock()
    http = session.__enter__.return_value
    response = http.post.return_value.__enter__.return_value
    response.status_code = 200
    response.headers = {}
    response.iter_content.return_value = [f'{{"code":0,"msg":"","data":{data}}}'.encode()]
    monkeypatch.setattr(bounded_tushare_call.requests, "Session", lambda: session)
    send = Mock()
    bounded_tushare_call._attempt(send, "http://127.0.0.1", {}, 4096, 1, "rt_etf_min/v1")
    reply = send.send.call_args.args[0]
    assert reply[0] == result
    if result == "rows" and reply[1]:
        assert reply[1][0]["amount"] == Decimal("123.1234567890123456789")
    if result == "bounded_error":
        assert reply[1] == "rt_etf_min.source_payload_invalid"
    assert http.post.call_count == 1 and http.post.call_args.kwargs["allow_redirects"] is False


def test_rows_match_the_target_minute_and_preserve_partial_evidence() -> None:
    def row(index, time="10:30:00", freq="1MIN", amount=0):
        return dict(zip(FIELD_NAMES, (WATCHLIST[index], freq, f"{SOURCE_DATE} {time}", 1, 1, 1, 1, 0, amount)))

    end = at(SAMPLE_DATE, 10, 30)
    result = normalize_etf_rt_min_rows(
        [row(0, "10:29:00"), row(1), row(2, "10:31:00"), row(3, freq="5MIN"),
         row(4), row(4), row(5, amount=-1), {**row(6), "ts_code": "520001.SH"}, row(7, amount=1)],
        ts_codes=WATCHLIST, freq="1min", minute_end=end, received_at=end,
    )
    assert [bar.ts_code for bar in result.bars] == [WATCHLIST[1], WATCHLIST[7]]
    assert result.bars[0].amount_yuan == Decimal(0)
    assert result.observations[WATCHLIST[1]].source_minute_end == end
    assert result.observations[WATCHLIST[1]].reason == "target_bar"
    assert result.observations[WATCHLIST[0]].source_minute_end == at(SAMPLE_DATE, 10, 29)
    assert result.observations[WATCHLIST[2]].reason == "newer_bar"
    assert result.observations[WATCHLIST[3]].reason == result.observations[WATCHLIST[4]].reason == "invalid_row"
    assert result.invalid_rows == 5
