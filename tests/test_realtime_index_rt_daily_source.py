"""doc_id 403 + explicit ten-field MCP sample, 2026-12-14. HTTP wrapper follows TushareEnvelope."""
from datetime import datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from unittest.mock import Mock

import pytest

from src.biz.services.wealth.market.index_detail.index_detail_universe import IndexDetailUniverseService
from src.foundation.clients import bounded_tushare_call as bounded
from src.foundation.clients.tushare_client import TushareHttpClient, _get_rate_limiter
from src.foundation.realtime.index_rt_daily import fetch_index_daily, next_index_slot
from src.foundation.realtime.market_clock import CN_TIMEZONE

FIELDS = "ts_code,name,trade_time,close,pre_close,high,open,low,vol,amount".split(",")
CODES = tuple("000001.SH,399001.SZ,399006.SZ,000688.SH,000300.SH,000905.SH,000852.SH,899050.BJ,000510.SH,000016.SH".split(","))
ITEMS = [
    ["000001.SH","上证指数","2026-12-14 14:04:23",3631.4558,3629.0979,3648.4103,3630.0644,3622.6996,43123634900,593163260907],
    ["399001.SZ","深证成指","2026-12-14 14:04:24",10715.5131,10684.3574,10859.4507,10753.4062,10681.5337,14809146117,322357399308.86],
    ["399006.SZ","创业板指","2026-12-14 14:04:24",2310.2754,2316.9576,2352.9092,2333.0873,2303.171,2061922364,115560317518.6],
    ["000688.SH","科创50  ","2026-12-14 14:04:23",1321.5179,1347.9738,1355.6292,1354.9245,1317.9406,1136948100,79423620172.9],
    ["000300.SH","沪深300 ","2026-12-14 14:04:23",3995.3255,3989.7512,4021.0921,3993.0986,3986.7301,15436769900,333737592330.9],
    ["000905.SH","中证500 ","2026-12-14 14:04:23",6505.065,6486.8816,6606.7528,6522.1695,6479.765,13364401800,215522514068.3],
    ["000852.SH","中证1000","2026-12-14 14:04:23",6143.8211,6135.9113,6247.3568,6185.6149,6115.6979,17310120700,236797618126.7],
    ["899050.BJ","北证50  ","2026-12-14 14:04:24",817.702,810.757,829.805,821.825,814.202,452764934,8078362273],
    ["000510.SH","中证A500","2026-12-14 14:04:23",4812.3521,4804.79,4852.0762,4815.3701,4800.6364,20923779100,428921782386.4],
    ["000016.SH","上证50  ","2026-12-14 14:04:23",2796.018,2799.5388,2806.1794,2794.0738,2791.9951,3423920400,90265434082.8],
]


def sample_rows():
    return [dict(zip(FIELDS, row, strict=True)) for row in ITEMS]


def test_actual_http_single_request_and_timing():
    sent = []
    # Reversed columns, plus a synthetic precision probe beyond float resolution.
    data = {"fields": FIELDS[::-1], "items": [row[::-1] for row in ITEMS]}
    body = json.dumps({"code": 0, "msg": "", "data": data}).replace("3631.4558", "3631.4558000000000001").encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    codes = IndexDetailUniverseService().load_universe().ordered_codes
    assert codes == CODES
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        timing = {}
        try:
            result = fetch_index_daily(
                TushareHttpClient("test", f"http://127.0.0.1:{server.server_port}"), codes,
                maximum=len(body), timeout=10, check=Mock(), before_request=Mock(), timing=timing,
            )
        finally:
            server.shutdown()
            thread.join()
    assert sent == [{"token": "test", "api_name": "rt_idx_k", "params": {"ts_code": ",".join(CODES)},
                     "fields": ",".join(FIELDS)}]
    assert len(result) == 10 and {r["ts_code"] for r in result} == set(CODES)
    assert result[0]["close"] == Decimal("3631.4558000000000001")
    assert timing["response_bytes"] == len(body)
    keys = ("limiter_start_mono", "limiter_end_mono", "spawn_mono", "http_start_mono", "http_end_mono",
            "decoded_mono", "received_mono", "reaped_mono")
    assert [timing[k] for k in keys] == sorted(timing[k] for k in keys)
    assert _get_rate_limiter("rt_idx_k").max_calls == 50


@pytest.mark.parametrize("override", [
    {"params": {"ts_code": "0*.SH"}}, {"params": {"ts_code": ",".join(CODES), "freq": "1MIN"}},
    {"params": {"ts_code": ",".join(CODES), "trade_date": "20261214"}},
    {"params": {"ts_code": CODES[0]}}, {"index_codes": ()}, {"fields": FIELDS[:-1]},
    {"api_name": "rt_k"}, {"response_contract": None}, {"response_contract": "rt_etf_min/v1"},
])
def test_binding_before_outbound(override, monkeypatch):
    transport = Mock()
    monkeypatch.setattr(bounded, "call_bounded", transport)
    args = dict(api_name="rt_idx_k", params={"ts_code": ",".join(CODES)}, index_codes=CODES,
                fields=FIELDS, response_contract="rt_idx_k/v1")
    with pytest.raises(bounded.BoundedTushareError, match="请求合同"):
        TushareHttpClient("test").call_bounded(**(args | override), check=Mock(), tick=Mock(),
                                              before_request=Mock(), timeout=1, maximum=1)
    transport.assert_not_called()


@pytest.mark.parametrize("data,code,outcome", [
    ({"fields": FIELDS, "items": []}, 0, "rows"),
    (None, 0, "bounded_error"),
    ({"fields": FIELDS[:-1], "items": []}, 0, "bounded_error"),
    ({"fields": FIELDS + ["name"], "items": []}, 0, "bounded_error"),
    ({"fields": FIELDS, "items": [ITEMS[0][:-1]]}, 0, "bounded_error"),
    (None, -1, "api_error"),
])
def test_response_contract(mocker, data, code, outcome):
    http = mocker.patch.object(bounded.requests, "Session").return_value.__enter__.return_value
    response = http.post.return_value.__enter__.return_value
    response.headers, response.status_code = {}, 200
    response.iter_content.return_value = [json.dumps({"code": code, "msg": "secret", "data": data}).encode()]
    pipe = Mock()
    bounded._attempt(pipe, "test", {}, 65536, 3, "rt_idx_k/v1")
    result = pipe.send.call_args.args[0]
    assert result[0] == outcome and "secret" not in str(result)
    if outcome == "rows":
        assert result[1] == []
    http.post.assert_called_once()


def test_session_grid_no_replay():
    first = datetime(2026, 12, 14, 9, 30, tzinfo=CN_TIMEZONE)
    slot = next_index_slot(first - timedelta(hours=1))
    slots = []
    while slot:
        slots.append(slot)
        slot = next_index_slot(slot + timedelta(microseconds=1))
    assert len(slots) == 4802
    assert slots[0] == first and slots[2400] == first.replace(hour=11)
    assert slots[2401] == first.replace(hour=13, minute=0)
    assert slots[-1] == first.replace(hour=15, minute=0)
    assert next_index_slot(first + timedelta(seconds=4)) == first + timedelta(seconds=6)


def test_universe_is_injected_and_cannot_be_replaced_by_single_or_wildcard(monkeypatch):
    transport = Mock(return_value=("rows", []))
    monkeypatch.setattr(bounded, "call_bounded", transport)
    client = TushareHttpClient("test")
    options = dict(maximum=1024, timeout=3, check=Mock(), before_request=Mock(), timing={})
    for codes in [(), CODES[:1], (*CODES[:-1], "0*.SH"), (*CODES[:-1], CODES[0])]:
        with pytest.raises(bounded.BoundedTushareError, match="请求合同"):
            fetch_index_daily(client, codes, **options)
    transport.assert_not_called()
    changed = (*CODES[:-1], "399107.SZ")
    fetch_index_daily(client, changed, **options)
    transport.assert_called_once()
    assert transport.call_args.kwargs["payload"]["params"] == {"ts_code": ",".join(changed)}
