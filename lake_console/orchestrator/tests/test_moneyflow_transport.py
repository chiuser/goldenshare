"""Real owned processes/SDK/loopback; never requests the formal Tushare host.

The worker command seam only redirects the installed SDK URL in a child. Body
fields come from the independent 20-field public fixture, not the transport.
"""

import contextlib
import http.server
import json
import os
import select
import signal
import struct
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from orchestrator.defs.run_contracts.moneyflow import (
    MONEYFLOW_MKT_DC_FIELDS,
    MoneyflowContractError,
)
from orchestrator.defs.run_contracts.moneyflow_daily import daily_fields
from orchestrator.defs.source_readiness import moneyflow_transport as transport
from orchestrator.defs.tushare_request_policy import classify_tushare_error
from tests.test_moneyflow_moneyflow import FIELDS, row

TOKEN = "isolated-dummy-token"
PARAMS = {"trade_date": "20260930", "limit": 2000, "offset": 0}


@pytest.fixture
def workers(monkeypatch):
    owned = []
    original = subprocess.Popen

    def launch(*args, **kwargs):
        process = original(*args, **kwargs)
        if args[0][0] == sys.executable:
            owned.append(process)
            assert TOKEN not in repr(args)
            assert not {"DAGSTER_HOME", "TUSHARE_TOKEN", "PGPASSWORD"} & set(
                kwargs["env"]
            )
        return process

    monkeypatch.setattr(transport.subprocess, "Popen", launch)
    yield owned
    assert owned and all(process.poll() is not None for process in owned)
    assert all(process.stdin.closed and process.stdout.closed for process in owned)


@contextlib.contextmanager
def local_sdk_server(slow=False, rows=1):
    received, disconnected = [], threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                if slow:
                    # Continuous bytes never hit SDK's 30s socket-idle timeout.
                    for _ in range(2000):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        time.sleep(0.04)
                else:
                    self.wfile.write(
                        json.dumps(
                            {
                                "code": 0,
                                "data": {
                                    "fields": list(FIELDS),
                                    "items": [
                                        [row(f"{i + 1:06d}.SZ")[f] for f in FIELDS]
                                        for i in range(rows)
                                    ],
                                },
                            }
                        ).encode()
                    )
            except (BrokenPipeError, ConnectionResetError):
                disconnected.set()

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", received, disconnected
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)


def sdk_command(url, deadline):
    # The hook runs only when the worker imports the SDK, after its OS timer.
    script = f"""import builtins,runpy,sys
original=builtins.__import__
def load(name,*args,**kwargs):
    module=original(name,*args,**kwargs)
    if name=="tushare" and hasattr(module,"pro_api"):
        from tushare.pro.client import DataApi
        DataApi._DataApi__http_url={url!r}
    return module
builtins.__import__=load
sys.argv=["worker",{str(deadline)!r}]
runpy.run_module("orchestrator.defs.source_readiness.moneyflow_request_worker",run_name="__main__")
"""
    return [sys.executable, "-B", "-c", script]


def call(command=None, **kwargs):
    return transport.call_moneyflow_source(
        SimpleNamespace(token=TOKEN),
        "moneyflow",
        PARAMS,
        FIELDS,
        deadline=time.perf_counter() + 300,
        _command=command,
        **kwargs,
    )


def test_installed_sdk_round_trip_and_normal_30s_stream_deadline(workers):
    # One normal worker and one full-duration adverse request only.
    with local_sdk_server() as (url, requests, _):
        result = call(lambda deadline: sdk_command(url, deadline))
        assert tuple(result.columns) == FIELDS and result.rows == [row()]
        assert len(requests) == 1
        request = requests[0]
        assert request["api_name"] == "moneyflow" and request["fields"] == ",".join(
            FIELDS
        )
        assert request["params"] == {**PARAMS, "ts_type_name": url}
    with local_sdk_server(slow=True) as (url, requests, disconnected):
        started = time.perf_counter()
        with pytest.raises(
            MoneyflowContractError, match="source_total_deadline|source_worker_failed"
        ):
            call(lambda deadline: sdk_command(url, deadline))
        elapsed = time.perf_counter() - started
        assert 27 <= elapsed < 30
        assert len(requests) == 1 and disconnected.wait(1)
    assert len(workers) == 2


@pytest.mark.parametrize(
    "category,retryable",
    [
        ("source_or_data_contract", False),
        ("non_retryable", False),
        ("source_permission_or_parameter", False),
        ("rate_limit", True),
        ("transient", True),
        ("source_response_unclassified", True),
    ],
)
def test_remote_error_classification_keeps_original_policy(category, retryable):
    error = transport.source_error({"category": category, "retryable": retryable})
    assert classify_tushare_error(error) == (category, retryable)
    with pytest.raises(MoneyflowContractError):
        transport.source_error({"category": category, "retryable": not retryable})


@pytest.mark.parametrize(
    "output", [b"", struct.pack("!Q", 2**40), struct.pack("!Q", 2) + b"{}"]
)
def test_truncated_and_oversized_frames_never_become_empty_success(workers, output):
    code = f"import sys;sys.stdin.buffer.readline();sys.stdout.buffer.write({output!r});sys.stdout.buffer.flush()"
    with pytest.raises(MoneyflowContractError, match="source_worker_result"):
        call([sys.executable, "-B", "-c", code])


def test_cancel_kills_owned_worker_even_if_term_is_ignored(workers):
    started = time.perf_counter()

    def canceled():
        if time.perf_counter() - started > 0.2:
            raise KeyboardInterrupt("isolated cancellation")

    code = (
        "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(10)"
    )
    with pytest.raises(KeyboardInterrupt):
        call([sys.executable, "-B", "-c", code], check_cancel=canceled)
    assert time.perf_counter() - started < 2


def test_budget_rejection_precedes_worker_creation():
    with pytest.raises(MoneyflowContractError, match="request_budget_exceeded"):
        transport.call_moneyflow_source(
            SimpleNamespace(token=TOKEN),
            "moneyflow",
            PARAMS,
            FIELDS,
            deadline=time.perf_counter() + 29,
        )


def test_missing_capability_and_unresolved_token_reject_before_worker(monkeypatch):
    monkeypatch.setattr(transport.os, "access", lambda *_: False)
    with pytest.raises(MoneyflowContractError, match="source_worker_platform"):
        call()
    with pytest.raises(MoneyflowContractError, match="source_worker_token"):
        transport.call_moneyflow_source(
            SimpleNamespace(),
            "moneyflow",
            PARAMS,
            FIELDS,
            deadline=time.perf_counter() + 300,
        )


def test_installed_sdk_single_page_capacity_cost(workers, caplog, record_property):
    import logging

    with local_sdk_server(rows=2000) as (url, requests, _):
        started = time.perf_counter()
        with caplog.at_level(logging.INFO, logger=transport.__name__):
            result = call(lambda deadline: sdk_command(url, deadline))
        elapsed = time.perf_counter() - started
        assert len(result.rows) == 2000 and len(requests) == 1
        assert result.rows[0] == row("000001.SZ") and result.rows[-1] == row(
            "002000.SZ"
        )
        assert elapsed <= 2
        metric = next(r.args for r in caplog.records if r.name == transport.__name__)
        assert 0 < metric[2] < metric[3] <= 768 * 1024 * 1024
        record_property("sdk_page2000_metrics", json.dumps({"rows": 2000, "wall_seconds": elapsed, "request_elapsed_ms": metric[1], "child_peak_rss_bytes": metric[2], "pair_peak_upper_bytes": metric[3], "loopback_only": True}))


def test_rss_observation_failure_ends_owned_request(workers, monkeypatch):
    def unavailable(_, *, include_parent, deadline):
        assert include_parent
        raise MoneyflowContractError("source_worker_rss_unavailable")

    monkeypatch.setattr(transport, "_check_request_rss", unavailable)
    with pytest.raises(MoneyflowContractError, match="rss_unavailable"):
        call([sys.executable, "-B", "-c", "import time;time.sleep(10)"])


def test_rss_slow_sample_can_use_one_sampling_interval(workers, monkeypatch):
    # Model a 200 ms ps, slower than IPC polling but within the 1 s sample.
    def slow(command, *, timeout, **kwargs):
        if timeout < 0.2:
            raise subprocess.TimeoutExpired(command, timeout)
        assert timeout <= 1
        return SimpleNamespace(stdout="".join(f"{pid} 42\n" for pid in command[4].split(",")))

    monkeypatch.setattr(transport.subprocess, "run", slow)
    assert call(memory_result_command(1)).rows == []


def test_live_rss_timeout_restarts_only_current_dc_page(workers, monkeypatch):
    from orchestrator.defs.source_readiness import moneyflow_daily
    from tests.test_moneyflow_moneyflow_dc import FIELDS as DC_FIELDS
    from tests.test_moneyflow_moneyflow_dc import Clock
    from tests.test_moneyflow_moneyflow_dc import row as dc_row

    # Real transport, page policy and cleanup. Replace only ps for one page,
    # SDK data with the independent 15-field fixture and the 60 s wait clock.
    offsets, consumed = [], []
    clock = Clock()
    clock.now = time.perf_counter()
    original_ps = subprocess.run

    def sample(command, **kwargs):
        if len(offsets) == 4:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return original_ps(command, **kwargs)

    def request(source, api, params, fields, **kwargs):
        assert api == "moneyflow_dc" and fields == DC_FIELDS
        offsets.append(params["offset"])
        # First page 2,000 rows, final page one row, no network requests.
        script = f"""import json,struct,sys
p=json.loads(sys.stdin.buffer.readline())['params']
rows=[dict({dc_row()!r},ts_code=f'{{i:06d}}.SZ') for i in range(p['offset']+1,min(p['offset']+2000,2001)+1)]
body=json.dumps(dict(ok=True,columns={DC_FIELDS!r},rows=rows,metadata={{}})).encode()
sys.stdout.buffer.write(struct.pack('!Q',len(body))+body+struct.pack('!Q',1))"""
        return transport.call_moneyflow_source(
            source, api, params, fields, **kwargs, _command=[sys.executable, "-B", "-c", script],
        )

    monkeypatch.setattr(transport.subprocess, "run", sample)
    monkeypatch.setattr(moneyflow_daily, "call_moneyflow_source", request)
    result = moneyflow_daily.collect_daily_moneyflow(
        tushare=SimpleNamespace(token=TOKEN), dataset="moneyflow_dc", trade_date="2026-09-30",
        consume_page=lambda n, _, offset, rows: consumed.append((n, offset, len(rows))),
        complete_round=lambda n, count: count, clock=clock, sleep_fn=clock.sleep,
    )
    assert offsets == [0, 2000, 0, 2000, 2000]
    assert consumed == [(1, 0, 2000), (1, 2000, 1), (2, 0, 2000), (2, 2000, 1)]
    assert (result.request_count, result.retry_count, result.row_count) == (5, 1, 2001)


@pytest.mark.parametrize("status", [0, 1])
def test_rss_exit_during_ps_still_requires_successful_complete_frame(workers, monkeypatch, status):
    # Let the worker consume the request, then exit during the next ps.
    first = True

    def exited(command, **kwargs):
        nonlocal first
        if first:
            first = False
            return SimpleNamespace(stdout="".join(f"{pid} 42\n" for pid in command[4].split(",")))
        workers[-1].wait(timeout=5)
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(transport, "MONEYFLOW_WORKER_RSS_SAMPLE_SECONDS", 0.001)
    monkeypatch.setattr(transport.subprocess, "run", exited)
    body = json.dumps({"ok": True, "columns": list(FIELDS), "rows": [], "metadata": {}}).encode()
    frame = struct.pack("!Q", len(body)) + body + struct.pack("!Q", 1)
    command = [sys.executable, "-B", "-c", f"import sys,time;sys.stdin.buffer.readline();time.sleep(.15);sys.stdout.buffer.write({frame!r});sys.exit({status})"]
    if status:
        with pytest.raises(MoneyflowContractError, match="source_worker_failed"):
            call(command)
    else:
        assert call(command).rows == []


@pytest.mark.parametrize("error,reason,transient", [
    (subprocess.TimeoutExpired("ps", 1), "timeout", True),
    (PermissionError("denied"), "permission", False),
    (subprocess.CalledProcessError(1, "ps"), "ps_exit", False),
    (None, "missing_pid", False),
    (b"bad rss", "invalid", False),
])
def test_rss_live_worker_classification_and_cleanup(workers, monkeypatch, error, reason, transient):
    def sample(command, **kwargs):
        if isinstance(error, Exception):
            raise error
        return SimpleNamespace(stdout=error or b"")

    monkeypatch.setattr(transport.subprocess, "run", sample)
    with pytest.raises((MoneyflowContractError, TimeoutError)) as caught:
        call([sys.executable, "-B", "-c", "import time;time.sleep(10)"])
    assert classify_tushare_error(caught.value)[1] is transient
    message = str(caught.value)
    assert f"source_worker_rss_unavailable:{reason}" in message
    assert "elapsed_ms=" in message and "state=running" in message and TOKEN not in message


@pytest.mark.parametrize("stop", ["deadline", "cancel", "probe"])
def test_rss_timeout_respects_deadline_cancel_and_probe(workers, monkeypatch, stop):
    # Only the transport clock and ps observation are replaced. The child is real.
    now = [100.0]
    monkeypatch.setattr(transport, "perf_counter", lambda: now[0])

    def timeout(command, **kwargs):
        assert kwargs["timeout"] == 0.5  # 2.5 s less the 2 s cleanup reservation
        now[0] += 0.5 if stop == "deadline" else 0.25
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    def check_cancel():
        if stop == "cancel" and now[0] > 100:
            raise MoneyflowContractError("cancelled")

    monkeypatch.setattr(transport.subprocess, "run", timeout)
    reason = {"deadline": "source_total_deadline", "cancel": "cancelled", "probe": "rss_unavailable:timeout"}
    with pytest.raises(MoneyflowContractError, match=reason[stop]):
        transport.call_moneyflow_source(
            SimpleNamespace(token=TOKEN), "moneyflow_ths", PARAMS, ("ts_code", "trade_date"),
            deadline=102.5, check_cancel=check_cancel,
            _command=[sys.executable, "-B", "-c", "import time;time.sleep(10)"],
        )


@pytest.mark.parametrize("include_parent,parent_kib,child_kib,accepted", [
    (False, 786433, 1, True),
    (False, 1, 786432, True),
    (False, 1, 786433, False),
    (True, 1, 786431, True),
    (True, 1, 786432, False),
    (True, 786433, 1, False),
])
def test_request_rss_checks_only_owned_processes(monkeypatch, include_parent, parent_kib, child_kib, accepted):
    # /bin/ps reports KiB: 768 MiB is 786432 KiB, independently confirmed.
    process = SimpleNamespace(pid=999999, poll=lambda: None)
    observed = []

    def rss(command, **kwargs):
        pids = [int(value) for value in command[4].split(",")]
        observed.append(pids)
        values = {os.getpid(): parent_kib, process.pid: child_kib}
        return SimpleNamespace(stdout="\n".join(f"{pid} {values[pid]}" for pid in pids))

    monkeypatch.setattr(transport.subprocess, "run", rss)
    if accepted:
        transport._check_request_rss(process, include_parent=include_parent, deadline=time.perf_counter() + 30)
    else:
        with pytest.raises(MoneyflowContractError, match="memory_budget_exceeded"):
            transport._check_request_rss(process, include_parent=include_parent, deadline=time.perf_counter() + 30)
    assert observed == [[os.getpid(), 999999] if include_parent else [999999]]


@pytest.mark.parametrize("projection", [True, False])
def test_child_current_rss_over_limit_ends_request(workers, monkeypatch, projection):
    def rss(command, **kwargs):
        pids = [int(value) for value in command[4].split(",")]
        return SimpleNamespace(stdout="\n".join(
            f"{pid} {1 if pid == os.getpid() else 786433}" for pid in pids
        ))

    monkeypatch.setattr(transport.subprocess, "run", rss)
    fields = ("ts_code", "trade_date") if projection else FIELDS
    with pytest.raises(MoneyflowContractError, match="memory_budget_exceeded"):
        transport.call_moneyflow_source(
            SimpleNamespace(token=TOKEN), "moneyflow_ths" if projection else "moneyflow",
            PARAMS, fields, deadline=time.perf_counter() + 300,
            _command=[sys.executable, "-B", "-c", "import sys;sys.stdin.buffer.readline()"],
        )


def memory_result_command(peak):
    # IPC fixture only: the peak is a deliberately injected observation.
    code = (
        "import json,struct,sys;value=json.loads(sys.stdin.buffer.readline());"
        "body=json.dumps({'ok':True,'columns':value['fields'],'rows':[],'metadata':{}}).encode();"
        f"sys.stdout.buffer.write(struct.pack('!Q',len(body))+body+struct.pack('!Q',{peak}));"
        "sys.stdout.buffer.flush()"
    )
    return [sys.executable, "-B", "-c", code]


@pytest.mark.parametrize("projection,peak,accepted", [
    (True, 0, False),
    (True, 805306368, True),
    (True, 805306369, False),
    (False, 805306367, True),
    (False, 805306368, False),
])
def test_returned_peak_preserves_exact_limit(workers, monkeypatch, projection, peak, accepted):
    monkeypatch.setattr(transport, "moneyflow_peak_rss_bytes", lambda: 1)
    fields = ("ts_code", "trade_date") if projection else FIELDS

    def request():
        return transport.call_moneyflow_source(
            SimpleNamespace(token=TOKEN), "moneyflow_ths" if projection else "moneyflow",
            PARAMS, fields, deadline=time.perf_counter() + 300,
            _command=memory_result_command(peak),
        )

    if accepted:
        assert request().rows == []
    else:
        with pytest.raises(MoneyflowContractError, match="memory_budget_exceeded"):
            request()


@pytest.mark.parametrize("dataset", [
    "moneyflow", "moneyflow_mkt_dc", "moneyflow_ths", "moneyflow_dc",
    "moneyflow_ind_ths", "moneyflow_cnt_ths", "moneyflow_ind_dc",
])
@pytest.mark.parametrize("observation", ["current", "peak"])
def test_all_full_field_downloads_keep_parent_limit(workers, monkeypatch, dataset, observation):
    def rss(command, **kwargs):
        pids = [int(value) for value in command[4].split(",")]
        assert os.getpid() in pids
        return SimpleNamespace(stdout="\n".join(
            f"{pid} {786433 if observation == 'current' and pid == os.getpid() else 1}"
            for pid in pids
        ))

    monkeypatch.setattr(transport.subprocess, "run", rss)
    monkeypatch.setattr(transport, "moneyflow_peak_rss_bytes", lambda: 805306369 if observation == "peak" else 1)
    fields = MONEYFLOW_MKT_DC_FIELDS if dataset == "moneyflow_mkt_dc" else daily_fields(dataset)
    params = {**PARAMS, **({"content_type": "行业"} if dataset == "moneyflow_ind_dc" else {})}
    with pytest.raises(MoneyflowContractError, match="memory_budget_exceeded"):
        transport.call_moneyflow_source(
            SimpleNamespace(token=TOKEN), dataset, params, fields,
            deadline=time.perf_counter() + 300, _command=memory_result_command(1),
        )


def test_parent_death_closes_real_inflight_sdk_request():
    with local_sdk_server(slow=True) as (url, requests, disconnected):
        script = f"""import subprocess,sys
from tests.test_moneyflow_transport import call,sdk_command
from orchestrator.defs.source_readiness import moneyflow_transport as transport
original=subprocess.Popen
def owned(*args,**kwargs):
    process=original(*args,**kwargs)
    if args[0][0]==sys.executable: print(process.pid,flush=True)
    return process
transport.subprocess.Popen=owned
call(lambda deadline:sdk_command({url!r},deadline))
"""
        parent = subprocess.Popen(
            [sys.executable, "-B", "-c", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=transport._environment(),
            start_new_session=True,
        )
        child_pid = None
        try:
            assert select.select([parent.stdout], [], [], 10)[0]
            child_pid = int(parent.stdout.readline())
            deadline = time.monotonic() + 10
            while not requests and time.monotonic() < deadline:
                time.sleep(0.02)
            assert len(requests) == 1
            parent.kill()
            parent.wait(timeout=2)
            assert disconnected.wait(2), (
                "child must close the in-flight socket on parent EOF"
            )
            state = subprocess.run(
                ["/bin/ps", "-o", "stat=", "-p", str(child_pid)],
                capture_output=True,
                timeout=1,
                check=False,
            ).stdout.strip()
            assert not state or state.startswith(b"Z"), state
        finally:
            if parent.poll() is None:
                parent.kill()
            parent.wait(timeout=2)
            parent.stdout.close()
            if child_pid is not None:
                try:
                    if os.getpgid(child_pid) == parent.pid:
                        os.killpg(parent.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
