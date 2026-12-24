"""Contract 420. HTTP samples use the nine columns verified on Prod, LLD §7.2."""
import json
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock

import pytest

from src.foundation.clients import bounded_tushare_call as bounded
from src.foundation.clients.tushare_client import TushareHttpClient
from src.foundation.realtime import runtime_config
from src.foundation.realtime.index_rt_min import fetch_minutes, select_minutes
from tests.realtime_index_minute_helpers import CODES, DAY, FIELDS, OPTIONS, at, row
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config


@pytest.mark.parametrize("api,codes", [("rt_idx_min", CODES), ("rt_idx_min_daily", CODES[:1])])
def test_actual_http_and_precision(api, codes, monkeypatch):
    runtime = make_realtime_runtime_config(index_min=OPTIONS)
    monkeypatch.setattr(runtime_config, "get_realtime_runtime_config", lambda _: runtime)
    assert runtime_config.get_realtime_tushare_max_calls_per_minute(api) == (45 if len(codes) == 3 else 30)
    sent = []
    # Reverse columns and add decimal precision to detect a lossy float round trip.
    items = [[c, "1MIN", "2026-12-24 10:18:00", 3573.188, 3573.047, 3573.673, 3572.501,
              139904900, 1967207712.4][::-1] for c in codes]
    body = json.dumps({"code": 0, "msg": "", "data": {"fields": FIELDS[::-1], "items": items}})
    data = body.replace("3573.047", "3573.0470000000000001").encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)

    timing = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        client = TushareHttpClient("test", f"http://127.0.0.1:{server.server_port}")
        try:
            def authorize():
                assert "spawn_mono" in timing and "http_start" not in timing

            result = fetch_minutes(client, api, codes, runtime.index_rt_min, Mock(), authorize, timing, None)
            assert timing["authorized"] and timing["released_at"] <= timing["http_start"]
            if api == "rt_idx_min_daily":
                def lost():
                    raise bounded.BoundedTushareError("lease_lost", "test")

                blocked = {}
                with pytest.raises(bounded.BoundedTushareError, match="test"):
                    fetch_minutes(client, api, codes, runtime.index_rt_min, Mock(), lost, blocked, None)
                assert "http_start" not in blocked and not blocked["authorized"]
        finally:
            server.shutdown()
            thread.join()
            client.session.close()
    assert sent == [{"token": "test", "api_name": api, "params": {"ts_code": ",".join(codes), "freq": "1MIN"},
                     "fields": ",".join(FIELDS)}]
    assert [r["ts_code"] for r in result] == list(codes)
    assert result[0]["close"] == Decimal("3573.0470000000000001")
    assert timing["response_bytes"] == len(data) and timing["http_start"] <= timing["http_end"]


@pytest.mark.parametrize("override", [
    {"index_codes": CODES, "params": {"freq": "1MIN", "ts_code": ",".join(CODES)}},
    {"api_name": "rt_idx_min"}, {"response_contract": "rt_idx_k/v1"}, {"response_contract": None},
    {"fields": FIELDS[1:]}, {"params": {"ts_code": CODES[0]}},
    {"params": {"freq": "1MIN", "ts_code": "0*.SH"}}, {"params": {"freq": "1MIN", "ts_code": CODES[1]}},
    {"params": {"freq": "5MIN", "ts_code": CODES[0]}},
])
def test_both_boundaries_reject_wrong_binding(override, monkeypatch):
    kwargs = dict(api_name="rt_idx_min_daily", response_contract="rt_idx_min_daily/v1", fields=FIELDS,
                  params={"freq": "1MIN", "ts_code": CODES[0]}, index_codes=CODES[:1]) | override
    child = bounded.call_bounded
    transport = Mock()
    monkeypatch.setattr(bounded, "call_bounded", transport)
    with pytest.raises(bounded.BoundedTushareError):
        TushareHttpClient("test").call_bounded(**kwargs, maximum=100, timeout=1, check=Mock(),
                                              tick=Mock(), before_request=Mock())
    transport.assert_not_called()
    with pytest.raises(bounded.BoundedTushareError):
        child(base_url="test", maximum=100, timeout=1, check=Mock(), tick=Mock(),
              response_contract=kwargs["response_contract"], index_codes=kwargs["index_codes"],
              payload={"api_name": kwargs["api_name"], "params": kwargs["params"],
                       "fields": ",".join(kwargs["fields"])})


@pytest.mark.parametrize("fields,deadline,limit,expected", [
    (FIELDS, None, 500, "rows"), (FIELDS[:-1], None, 500, "source_payload_invalid"),
    (FIELDS, 1, 500, "slot_missed"), (FIELDS, None, 1, "response_size_exceeded"),
])
def test_child_enforces_headers_deadline_and_wire_limit(mocker, fields, deadline, limit, expected):
    http = mocker.patch.object(bounded.requests, "Session").return_value.__enter__.return_value
    response = http.post.return_value.__enter__.return_value
    response.headers, response.status_code = {}, 200
    response.iter_content.return_value = [json.dumps({"code": 0, "msg": "", "data": {"fields": fields, "items": []}}).encode()]
    pipe = Mock()
    bounded._attempt(pipe, "test", {}, limit, 5, "rt_idx_min/v1", deadline)
    result = pipe.send.call_args.args[0]
    assert expected in str(result)
    assert http.post.call_count == int(deadline is None)


def test_selection_is_per_code_time_conflicts_and_zero():
    a = row(at(9, 30), open=3583, close=3584, vol=0, amount=None)
    b = dict(a, ts_code=CODES[1])
    rows = [a, b, a, dict(b, close=100), b, dict(a, freq="5MIN"), dict(a, close=None),
            dict(a, ts_code="000300.SH"), dict(a, time="2026-12-23 09:30:00"), row(at(13))]
    valid, problems, n = select_minutes(rows, CODES, DAY, ("09:30:00",))
    assert n == 5 and not valid[CODES[1]] and problems[CODES[1]] == {"09:30:00"}
    first = valid[CODES[0]]["09:30:00"]
    assert (first["open"], first["close"], first["vol"], first["amount"]) == ("3583", "3584", "0", None)
    with pytest.raises(ValueError):
        select_minutes([{"time": "09:30:00"}], CODES, DAY, ("09:30:00",))
