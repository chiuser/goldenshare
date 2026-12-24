"""One HTTP attempt with bounded wire bytes and a terminable total deadline."""
import multiprocessing
import time
import json
from decimal import Decimal
import queue
import threading
import math
import re
import requests
from requests.adapters import HTTPAdapter
from src.foundation.schemas import TushareEnvelope
from src.foundation.datasets.stock_weekly_adj_contracts import WeeklyAdjContractError, validate_weekly_response


_RESPONSE_PREFIXES = {
    'stock_period_adj/v1': 'stock_period_adj',
    'stock_period_adj_readiness/v1': 'stock_period_adj',
    'stock_weekly_adj/v1': 'weekly_adj',
    'index_period_raw/v1': 'index_period_raw',
    'daily_basic/v1': 'daily_basic',
    'rt_etf_min/v1': 'rt_etf_min',
    'rt_idx_k/v1': 'rt_idx_k',
    'rt_idx_min/v1': 'rt_idx_min',
    'rt_idx_min_daily/v1': 'rt_idx_min_daily',
}


def safe_diagnostics(details):
    """Project finite diagnostic facts; never stringify arbitrary exception/payload objects."""
    details = details if isinstance(details, dict) else {}
    result = {}
    for key in ('exception_type', 'api_name', 'dataset_key'):
        value = details.get(key)
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', value[:96]):
            result[key] = value[:96]
    causes = details.get('cause_types')
    if isinstance(causes, (list, tuple)):
        result['cause_types'] = [name[:96] for name in causes[:4]
            if isinstance(name, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', name[:96])]
    stage = details.get('failure_stage')
    if stage in ('request', 'response_body', 'decode', 'validate', 'ipc_wait', 'ipc_receive'):
        result['failure_stage'] = stage
    for key in ('http_status', 'elapsed_ms', 'connect_timeout_seconds', 'read_timeout_seconds',
                'total_timeout_seconds', 'worker_exit_code', 'page_number', 'offset', 'attempt_number',
                'actual_bytes', 'limit_bytes'):
        value = details.get(key)
        if value is None and key in details:
            result[key] = None
        elif type(value) in (int, float) and abs(value) <= 2**63 - 1 and math.isfinite(value):
            result[key] = value
    params = details.get('request_params')
    if isinstance(params, dict):
        selected = {}
        for key in ('trade_date', 'ann_date', 'start_date', 'end_date', 'ts_code', 'freq', 'limit', 'offset'):
            value = params.get(key)
            if key in ('limit', 'offset'):
                if type(value) is int and 0 <= value <= 2**63 - 1:
                    selected[key] = value
            elif isinstance(value, str):
                pattern = (r'\d{8}|\d{4}-\d{2}-\d{2}' if key.endswith('date') else
                           r'[A-Za-z0-9]+\.[A-Za-z]+' if key == 'ts_code' else r'[A-Za-z]+')
                if len(value) <= 96 and re.fullmatch(pattern, value):
                    selected[key] = value
        result['request_params'] = selected
    # Fixed field/count/string bounds above normally keep this well below 8 KiB.
    while len(json.dumps(result, ensure_ascii=True).encode()) > 8192:
        result.pop(next(reversed(result)))
    return result


def request_diagnostics(details, *, api_name, params, **context):
    return safe_diagnostics({**details, **context, 'api_name': api_name, 'request_params': params})


def _failure_details(exc, *, stage, started, timeout, status=None):
    causes, seen = [], {id(exc)}
    cause = exc.__cause__ or exc.__context__
    while cause is not None and id(cause) not in seen and len(causes) < 4:
        seen.add(id(cause))
        causes.append(type(cause).__name__)
        cause = cause.__cause__ or cause.__context__
    return safe_diagnostics({
        'exception_type': type(exc).__name__, 'cause_types': causes, 'failure_stage': stage,
        'http_status': status, 'elapsed_ms': max(0, int((time.monotonic() - started) * 1000)),
        'connect_timeout_seconds': min(5, timeout), 'read_timeout_seconds': min(5, timeout),
        'total_timeout_seconds': timeout,
    })


def source_failure_message(details):
    details = safe_diagnostics(details)
    kinds = {details.get('exception_type'), *details.get('cause_types', [])}
    if kinds & {'ConnectTimeout', 'ConnectTimeoutError'}:
        return 'Tushare连接超时'
    if kinds & {'ReadTimeout', 'ReadTimeoutError'}:
        return ('读取Tushare响应超时' if details.get('failure_stage') == 'response_body'
                else '等待Tushare响应超时')
    if 'HTTPError' in kinds and details.get('http_status') is not None:
        return f"Tushare返回HTTP {details['http_status']}"
    name = details.get('exception_type')
    return f'源调用异常（{name}）' if name else 'Tushare源单次传输失败'


class BoundedTushareError(RuntimeError):
    def __init__(self, code, message, details=None):
        self.code = code
        self.details = safe_diagnostics(details)
        super().__init__(message)


def is_index_minute(api_name, contract):
    from src.foundation.realtime.constants import INDEX_RT_MIN_CONTRACTS
    return api_name in INDEX_RT_MIN_CONTRACTS or contract in INDEX_RT_MIN_CONTRACTS.values()


def validate_index_request(payload, response_contract, codes):
    from src.foundation.realtime.constants import (
        INDEX_RT_DAILY_COUNT, INDEX_RT_DAILY_FIELDS, INDEX_RT_DAILY_SOURCE_API_NAME, INDEX_RT_DAILY_RESPONSE_CONTRACT,
    )
    api = payload.get("api_name")
    if is_index_minute(api, response_contract):
        from src.foundation.realtime.constants import (
            INDEX_RT_MIN_CONTRACTS, INDEX_RT_MIN_DAILY, INDEX_RT_MIN_FIELDS, INDEX_RT_MIN_FREQ,
        )
        if (api not in INDEX_RT_MIN_CONTRACTS or response_contract != INDEX_RT_MIN_CONTRACTS[api]
                or payload.get("fields") != ",".join(INDEX_RT_MIN_FIELDS)
                or not codes or len(set(codes)) != len(codes) or (api == INDEX_RT_MIN_DAILY and len(codes) != 1)
                or any(not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) for code in codes)
                or payload.get("params") != {"ts_code": ",".join(codes), "freq": INDEX_RT_MIN_FREQ}):
            raise BoundedTushareError("rt_idx_min.delivery_contract_mismatch", "指数实时分钟请求合同不符")
        return
    if (payload.get("api_name") != INDEX_RT_DAILY_SOURCE_API_NAME
            or response_contract != INDEX_RT_DAILY_RESPONSE_CONTRACT
            or payload.get("fields") != ",".join(INDEX_RT_DAILY_FIELDS)
            or not codes or len(codes) != INDEX_RT_DAILY_COUNT or len(set(codes)) != len(codes)
            or any(not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", code) for code in codes)
            or payload.get("params") != {"ts_code": ",".join(codes)}):
        raise BoundedTushareError("rt_idx_k.delivery_contract_mismatch", "指数实时日线请求合同不符")


def _attempt(send, base_url, payload, maximum, timeout, response_contract=None, send_before=None, authorize=False):
    prefix = _RESPONSE_PREFIXES.get(response_contract, 'anns_d')
    index_request = prefix in ("rt_idx_k", "rt_idx_min", "rt_idx_min_daily")
    started, stage, status = time.monotonic(), 'request', None
    try:
        with requests.Session() as session:
            # Exactly one real attempt: neither adapter retries nor redirects are permitted.
            session.mount('http://', HTTPAdapter(max_retries=0))
            session.mount('https://', HTTPAdapter(max_retries=0))
            if index_request:
                if authorize:
                    send.send(("index_ready",))
                    send.recv()
                if send_before is not None and time.time() >= send_before:
                    raise BoundedTushareError(f"{prefix}.slot_missed", "错过指数请求时刻")
                send.send(("index_timing", {"http_start": time.time(), "http_start_mono": time.monotonic()}))
            with session.post(base_url, json=payload, stream=True, allow_redirects=False,
                              headers={'Accept-Encoding': 'identity'}, timeout=(min(5,timeout), min(5,timeout))) as response:
                status = response.status_code
                response.raise_for_status()
                if 300 <= response.status_code < 400:
                    raise BoundedTushareError('source_http_error', '源请求重定向不允许绕过预算')
                if response.headers.get('Content-Encoding', 'identity').lower() not in ('identity', ''):
                    raise BoundedTushareError(f'{prefix}.response_size_exceeded', '源响应压缩编码不符合有界读取合同')
                stage = 'response_body'
                data = bytearray()
                for block in response.iter_content(chunk_size=65536):
                    if response_contract != 'daily_basic/v1' and len(data) + len(block) > maximum:
                        raise BoundedTushareError(f'{prefix}.response_size_exceeded', '源响应超过字节预算',
                            {'actual_bytes': len(data) + len(block), 'limit_bytes': maximum})
                    data.extend(block)
                if index_request:
                    send.send(("index_timing", {"http_end": time.time(), "http_end_mono": time.monotonic(),
                                                "response_bytes": len(data)}))
                try:
                    stage = 'decode'
                    # Weekly prices must reach normalization without a binary float round trip.
                    original = json.loads(data, parse_float=Decimal) if response_contract is not None else json.loads(data)
                    stage = 'validate'
                    envelope = TushareEnvelope.model_validate(original)
                except (ValueError, TypeError):
                    if index_request:
                        message = "指数实时日线响应结构无效" if prefix == "rt_idx_k" else "指数实时分钟响应结构无效"
                        raise BoundedTushareError(f"{prefix}.source_payload_invalid", message) from None
                    if prefix == 'rt_etf_min':
                        raise BoundedTushareError('rt_etf_min.source_payload_invalid', 'ETF 分钟响应 JSON 或结构无效') from None
                    if response_contract in {'stock_period_adj/v1','stock_period_adj_readiness/v1'}:
                        raise BoundedTushareError('stock_period_adj.source_schema_invalid', '股票复权周/月线源JSON或结构错误') from None
                    if response_contract == 'stock_weekly_adj/v1':
                        raise BoundedTushareError('weekly_adj.source_payload_invalid', '周线响应JSON或数据结构无效') from None
                    if response_contract == 'daily_basic/v1':
                        raise BoundedTushareError('daily_basic.source_payload_invalid', '每日指标响应JSON或数据结构无效') from None
                    raise
                if envelope.code != 0:
                    message = str(envelope.msg or '')
                    limited = '频率超限' in message or '次/分钟' in message
                    if index_request:
                        message = "指数实时日线请求失败" if prefix == "rt_idx_k" else "指数实时分钟请求失败"
                    send.send(('rate_limit' if limited else 'api_error', envelope.code, message))
                else:
                    if response_contract in {'stock_period_adj/v1', 'stock_period_adj_readiness/v1'}:
                        from src.foundation.datasets.stock_period_adj_contracts import validate_response, StockPeriodAdjContractError
                        try:
                            rows = validate_response(original, freq=payload['params']['freq'],
                                readiness=response_contract == 'stock_period_adj_readiness/v1')
                        except StockPeriodAdjContractError as exc:
                            raise BoundedTushareError(exc.code, str(exc)) from None
                        send.send(('rows', rows))
                        return
                    if response_contract == 'stock_weekly_adj/v1':
                        try:
                            rows = validate_weekly_response(original)
                        except WeeklyAdjContractError as exc:
                            raise BoundedTushareError(exc.code, str(exc)) from None
                        send.send(('rows', rows))
                        return
                    if prefix == 'rt_etf_min':
                        from src.foundation.realtime.constants import ETF_RT_MIN_FIELDS

                        if envelope.data is None or (
                            len(envelope.data.fields) != len(ETF_RT_MIN_FIELDS)
                            or set(envelope.data.fields) != set(ETF_RT_MIN_FIELDS)
                        ):
                            raise BoundedTushareError('rt_etf_min.source_payload_invalid', 'ETF 分钟响应表头不符')
                    if index_request:
                        from src.foundation.realtime.constants import INDEX_RT_DAILY_FIELDS, INDEX_RT_MIN_FIELDS

                        expected = INDEX_RT_DAILY_FIELDS if prefix == "rt_idx_k" else INDEX_RT_MIN_FIELDS
                        if envelope.data is None or set(envelope.data.fields) != set(expected):
                            message = "指数实时日线响应表头不符" if prefix == "rt_idx_k" else "指数实时分钟响应表头不符"
                            raise BoundedTushareError(f"{prefix}.source_payload_invalid", message)
                    rows = []
                    if envelope.data is not None:
                        fields = envelope.data.fields
                        if len(fields) != len(set(fields)) or any(len(item) != len(fields) for item in envelope.data.items):
                            raise BoundedTushareError(f'{prefix}.source_payload_invalid', '源字段重复或字段值数量不匹配')
                        rows = [dict(zip(fields, item, strict=True)) for item in envelope.data.items]
                    if index_request:
                        send.send(("index_timing", {"decoded_mono": time.monotonic()}))
                    send.send(('rows', rows))
    except BoundedTushareError as exc:
        details = _failure_details(exc, stage=stage, started=started, timeout=timeout, status=status)
        send.send(('bounded_error', exc.code, str(exc), safe_diagnostics({**details, **exc.details})))
    except Exception as exc:
        # Do not serialize token, response body, query or session exceptions across the boundary.
        send.send(('transport_error', _failure_details(
            exc, stage=stage, started=started, timeout=timeout, status=status)))
    finally:
        send.close()


def call_bounded(*, base_url, payload, maximum, timeout, check, tick, response_contract=None,
                 child_pid_changed=None, index_codes=None, timing=None, send_before=None, authorize_send=None):
    if (response_contract == "rt_idx_k/v1" or payload.get("api_name") == "rt_idx_k"
            or is_index_minute(payload.get("api_name"), response_contract)):
        validate_index_request(payload, response_contract, index_codes)
    if response_contract is not None and response_contract not in _RESPONSE_PREFIXES:
        raise BoundedTushareError('weekly_adj.delivery_contract_mismatch', '未知有界响应合同')
    if response_contract == 'daily_basic/v1':
        from src.foundation.datasets.definitions.market_equity import DAILY_BASIC_SOURCE_FIELDS
        from src.foundation.ingestion.daily_basic_limit_status_fields import DAILY_BASIC_LIMIT_STATUS_DOWNLOAD_FIELDS
        if payload.get('api_name') != 'daily_basic' or payload.get('fields') not in (
                ','.join(DAILY_BASIC_SOURCE_FIELDS), ','.join(DAILY_BASIC_LIMIT_STATUS_DOWNLOAD_FIELDS)):
            raise BoundedTushareError('daily_basic.delivery_contract_mismatch', '每日指标只支持完整19字段或收盘涨跌状态补录三字段')
    prefix = _RESPONSE_PREFIXES.get(response_contract, 'anns_d')
    ctx = multiprocessing.get_context('spawn')
    authorize = authorize_send is not None and is_index_minute(payload.get("api_name"), response_contract)
    receive, send = ctx.Pipe(duplex=authorize)
    args = (send, base_url, payload, maximum, timeout, response_contract)
    if authorize:
        args += (send_before, True)
    elif send_before is not None:
        args += (send_before,)
    worker = ctx.Process(target=_attempt, args=args, daemon=True)
    started_at = time.monotonic()
    deadline = started_at + timeout
    check()
    results = queue.Queue(maxsize=1)
    def receive_result():
        try:
            result = receive.recv()
            if result[0] == "index_ready":
                results.put(result)
                result = receive.recv()
            while result[0] == "index_timing":
                if timing is not None:
                    timing.update(result[1])
                result = receive.recv()
            results.put(result)
        except (EOFError, OSError) as exc:
            details = _failure_details(exc, stage='ipc_receive', started=started_at, timeout=timeout)
            # Read before cleanup; a supervisor's terminate/kill is not the original fault.
            details['worker_exit_code'] = worker.exitcode
            results.put(('bounded_error', 'source_connection_failed', '源调用进程未返回结果', details))
    started = False
    try:
        if timing is not None:
            timing["spawn_mono"] = started_at
            if authorize:
                timing["authorized"] = False
        worker.start()
        started = True
        if child_pid_changed is not None:
            child_pid_changed(worker.pid)
        send.close()
        # Reading/unpickling a large result must not block cancellation/deadline checks.
        reader = threading.Thread(target=receive_result, daemon=True)
        reader.start()
        while True:
            check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BoundedTushareError(f'{prefix}.source_deadline_exceeded', '源调用超过总期限',
                    _failure_details(TimeoutError(), stage='ipc_wait', started=started_at, timeout=timeout))
            try:
                result = results.get(timeout=min(remaining,0.2))
            except queue.Empty:
                tick()
                continue
            else:
                if time.monotonic() > deadline:
                    raise BoundedTushareError(f'{prefix}.source_deadline_exceeded', '源响应解码超过总期限',
                        _failure_details(TimeoutError(), stage='ipc_receive', started=started_at, timeout=timeout))
                check()
                if result[0] == "index_ready":
                    # The worker has initialized its HTTP session. Recheck the lease and
                    # cancellation here, after spawn and before authorizing the single POST.
                    authorize_send()
                    if time.monotonic() >= deadline:
                        raise BoundedTushareError(f"{prefix}.source_deadline_exceeded", "发送前已超过总期限")
                    receive.send(True)
                    if timing is not None:
                        timing["authorized"] = True
                    continue
                if timing is not None:
                    timing["received_mono"] = time.monotonic()
                return result
    finally:
        send.close()
        if started and worker.is_alive():
            worker.terminate()
        if started:
            worker.join(timeout=1)
            if worker.is_alive():
                worker.kill()
                worker.join(timeout=1)
        if child_pid_changed is not None:
            child_pid_changed(None)
        receive.close()
        if timing is not None:
            timing["reaped_mono"] = time.monotonic()
