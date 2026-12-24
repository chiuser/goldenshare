from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
import logging
from threading import Lock
import time
from typing import Any

import requests
from requests import Session
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.foundation.config.settings import get_settings
from src.foundation.schemas import TushareEnvelope


class TushareApiError(RuntimeError):
    def __init__(
        self,
        *,
        api_name: str,
        message: str,
        code: int | None = None,
        raw_response_json: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(f"Tushare API error: {message}")
        self.api_name = api_name
        self.message = message
        self.code = code
        self.raw_response_json = raw_response_json


class TushareRateLimitError(TushareApiError):
    pass


class _RateLimiter:
    def __init__(self, max_calls_per_minute: int) -> None:
        self.max_calls = max_calls_per_minute
        self.window_seconds = 60.0
        self.min_interval_seconds = self.window_seconds / max_calls_per_minute if max_calls_per_minute > 0 else 0.0
        self.next_allowed_at = 0.0
        self.lock = Lock()

    def acquire(self, *, check=None, tick=None) -> None:
        if self.max_calls <= 0:
            return
        while True:
            if check is not None:
                check()
            with self.lock:
                now = time.monotonic()
                sleep_seconds = self.next_allowed_at - now
                if sleep_seconds <= 0:
                    self.next_allowed_at = max(now, self.next_allowed_at) + self.min_interval_seconds
                    return
            if tick is not None:
                tick()
            time.sleep(min(max(sleep_seconds, 0.05), 0.2) if check is not None else max(sleep_seconds, 0.05))


_API_RATE_LIMITS = {
    "stock_basic": 50,
    "index_daily": 420,
    "idx_mins": 100,
    "etf_mins": 500,
    "stk_mins": 500,
    "rt_etf_min": 300,
}

_rate_limiters: dict[str, _RateLimiter] = {}
_rate_limiters_lock = Lock()


def _get_rate_limiter(api_name: str | None = None, *, index_min_config=None) -> _RateLimiter:
    from src.foundation.realtime.runtime_config import get_realtime_tushare_max_calls_per_minute

    settings = get_settings()
    key = api_name or "__default__"
    if index_min_config is not None:
        realtime_limit = get_realtime_tushare_max_calls_per_minute(api_name or "", index_min_config=index_min_config)
    else:
        realtime_limit = get_realtime_tushare_max_calls_per_minute(api_name or "")
    max_calls_per_minute = realtime_limit or _API_RATE_LIMITS.get(api_name or "", settings.tushare_max_calls_per_minute)
    with _rate_limiters_lock:
        if key not in _rate_limiters or _rate_limiters[key].max_calls != max_calls_per_minute:
            _rate_limiters[key] = _RateLimiter(max_calls_per_minute)
        return _rate_limiters[key]


class TushareHttpClient:
    def __init__(self, token: str | None = None, base_url: str | None = None, timeout: int | tuple[int, int] = (5, 30)) -> None:
        settings = get_settings()
        self.token = token or settings.tushare_token
        self.base_url = base_url or settings.tushare_base_url
        self.timeout = timeout if isinstance(timeout, tuple) else (5, timeout)
        self.session = self._build_session()
        self.logger = logging.getLogger(self.__class__.__name__)

    def _build_session(self) -> Session:
        retry = Retry(
            total=5,
            connect=5,
            read=5,
            other=3,
            backoff_factor=0.5,
            backoff_jitter=0.2,
            status=0,
            allowed_methods=None,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(
            max_retries=retry,
            pool_connections=20,
            pool_maxsize=20,
        )
        session = requests.Session()
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def call_bounded(self, *, api_name, params, fields, maximum, timeout, check, tick, before_request,
                     response_contract=None, child_pid_changed=None, etf_trade_date=None,
                     index_codes=None, timing=None, send_before=None, index_min_config=None):
        from src.foundation.clients.bounded_tushare_call import (
            call_bounded, BoundedTushareError, request_diagnostics, source_failure_message,
        )
        from src.foundation.realtime.constants import (
            ETF_RT_MIN_FIELDS, ETF_RT_MIN_PERIODS, ETF_RT_MIN_RESPONSE_CONTRACT, ETF_RT_MIN_SOURCE_API_NAME,
        )

        from src.foundation.clients.bounded_tushare_call import is_index_minute

        index_options = {}
        if api_name == "rt_idx_k" or response_contract == "rt_idx_k/v1" or is_index_minute(api_name, response_contract):
            from src.foundation.clients.bounded_tushare_call import validate_index_request

            fields = tuple(fields)
            validate_index_request({"api_name": api_name, "params": params, "fields": ",".join(fields)},
                                   response_contract, index_codes)
            index_options = dict(index_codes=index_codes, timing=timing, send_before=send_before)
        elif api_name == ETF_RT_MIN_SOURCE_API_NAME or response_contract == ETF_RT_MIN_RESPONSE_CONTRACT:
            from src.foundation.config.major_etf_watchlist import load_realtime_etf_watchlist

            fields = tuple(fields)
            if (
                api_name != ETF_RT_MIN_SOURCE_API_NAME
                or response_contract != ETF_RT_MIN_RESPONSE_CONTRACT
                or fields != ETF_RT_MIN_FIELDS
                or set(params) != {"ts_code", "freq"}
                or params["freq"] not in {freq.upper() for freq in ETF_RT_MIN_PERIODS}
                or etf_trade_date is None
                or params["ts_code"] != ",".join(load_realtime_etf_watchlist().codes_for(etf_trade_date))
            ):
                raise BoundedTushareError("rt_etf_min.delivery_contract_mismatch", "ETF 分钟请求合同不符")
        elif response_contract == 'index_period_raw/v1':
            if api_name not in {'index_weekly', 'index_monthly'}:
                raise ValueError('指数周期线响应合同只能用于指数周线和月线接口')
        elif response_contract == 'daily_basic/v1':
            from src.foundation.datasets.definitions.market_equity import DAILY_BASIC_SOURCE_FIELDS
            from src.foundation.ingestion.daily_basic_limit_status_fields import DAILY_BASIC_LIMIT_STATUS_DOWNLOAD_FIELDS
            fields = tuple(fields)
            if api_name != 'daily_basic' or fields not in (DAILY_BASIC_SOURCE_FIELDS, DAILY_BASIC_LIMIT_STATUS_DOWNLOAD_FIELDS):
                raise BoundedTushareError('daily_basic.delivery_contract_mismatch', '每日指标只支持完整19字段或收盘涨跌状态补录三字段')
        elif response_contract in {'stock_period_adj/v1', 'stock_period_adj_readiness/v1'}:
            from src.foundation.datasets.stock_period_adj_contracts import SOURCE_FIELDS, READINESS_FIELDS
            expected = READINESS_FIELDS if response_contract == 'stock_period_adj_readiness/v1' else SOURCE_FIELDS
            if api_name != 'stk_week_month_adj' or params.get('freq') not in {'week', 'month'} or tuple(fields) != expected:
                raise BoundedTushareError('stock_period_adj.source_schema_invalid', '股票复权周/月线接口、频率或字段合同不符')
        elif response_contract is not None:
            from src.foundation.datasets.stock_weekly_adj_contracts import SOURCE_FIELDS
            fields = tuple(fields)
            if (response_contract != 'stock_weekly_adj/v1' or api_name != 'stk_week_month_adj'
                    or params.get('freq') != 'week' or tuple(fields) != SOURCE_FIELDS):
                raise BoundedTushareError('weekly_adj.delivery_contract_mismatch', '周线响应合同只能绑定对应接口、频率和21列')
        if index_min_config is not None:
            if (not is_index_minute(api_name, response_contract) or not index_min_config.enabled
                    or not set(index_codes).issubset(index_min_config.ts_codes)):
                raise BoundedTushareError("rt_idx_min.delivery_contract_mismatch", "指数分钟实际名单不符")
            limiter = _get_rate_limiter(api_name, index_min_config=index_min_config)
        else:
            limiter = _get_rate_limiter(api_name)
        limiter.acquire(check=check, tick=tick)
        if index_min_config is not None and timing is not None:
            timing["released_at"] = time.time()
        check()
        if index_min_config is not None:
            index_options["authorize_send"] = before_request
        else:
            before_request()
        if callable(timeout):
            timeout = timeout()
        child_observer = {"child_pid_changed": child_pid_changed} if child_pid_changed is not None else {}
        try:
            result = call_bounded(base_url=self.base_url, payload={"api_name": api_name, "token": self.token,
                "params": params, "fields": ",".join(fields)}, maximum=maximum, timeout=timeout, check=check, tick=tick,
                response_contract=response_contract, **child_observer, **index_options)
            if result[0] == 'rows':
                return result[1]
            if result[0] in {'rate_limit', 'api_error'}:
                error = TushareRateLimitError if result[0] == 'rate_limit' else TushareApiError
                raise error(api_name=api_name, code=result[1], message=result[2])
            if result[0] == 'bounded_error':
                raise BoundedTushareError(result[1], result[2], result[3])
            if result[0] == 'transport_error':
                raise BoundedTushareError('source_connection_failed', source_failure_message(result[1]), result[1])
            raise ValueError('未知有界源结果类型')
        except BoundedTushareError as exc:
            exc.details = request_diagnostics(exc.details, api_name=api_name, params=params)
            try:
                self.logger.warning('Tushare bounded source failure code=%s details=%s', exc.code, exc.details)
            except Exception:
                pass  # Diagnostic logging cannot replace the original source failure.
            raise

    def _summarize_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        if not params:
            return {}
        keys = (
            "ts_code",
            "trade_date",
            "ann_date",
            "start_date",
            "end_date",
            "exchange",
            "freq",
            "topic",
            "offset",
            "limit",
        )
        return {key: params[key] for key in keys if key in params}

    def _retry_count(self, response: requests.Response) -> int:
        retries = getattr(getattr(response, "raw", None), "retries", None)
        if retries is None:
            return 0
        history = getattr(retries, "history", ())
        return len(history)

    def call(
        self,
        api_name: str,
        params: dict[str, Any] | None = None,
        fields: Iterable[str] | None = None,
    ) -> list[dict[str, Any]]:
        _get_rate_limiter(api_name).acquire()
        payload = {
            "api_name": api_name,
            "token": self.token,
            "params": params or {},
            "fields": ",".join(fields) if fields else "",
        }
        param_summary = self._summarize_params(params)
        preserve_amount = api_name == "stk_mins"
        try:
            response = self.session.post(self.base_url, json=payload, timeout=self.timeout)
            response.raise_for_status()
            raw_response_json = response.json(parse_float=Decimal) if preserve_amount else response.json()
            envelope = TushareEnvelope.model_validate(raw_response_json)
        except requests.RequestException as exc:
            self.logger.warning(
                "Tushare 请求失败：接口=%s 参数=%s 错误=%s",
                api_name,
                param_summary,
                exc.__class__.__name__,
            )
            raise
        retry_count = self._retry_count(response)
        if retry_count:
            self.logger.info(
                "Tushare 重试后请求成功：接口=%s 参数=%s 重试次数=%s",
                api_name,
                param_summary,
                retry_count,
            )
        if envelope.code != 0:
            message = str(envelope.msg or "")
            error_cls = TushareRateLimitError if self._is_rate_limit_message(message) else TushareApiError
            raise error_cls(
                api_name=api_name,
                message=message,
                code=envelope.code,
                raw_response_json=response.json() if preserve_amount else raw_response_json,
            )
        if envelope.data is None:
            return []
        rows = [dict(zip(envelope.data.fields, item, strict=False)) for item in envelope.data.items]
        if preserve_amount:
            for row in rows:
                for field, value in row.items():
                    if field != "amount" and isinstance(value, Decimal):
                        row[field] = float(value)
        return rows

    @staticmethod
    def _is_rate_limit_message(message: str) -> bool:
        return "频率超限" in message or "次/分钟" in message


class TushareSdkClient:
    def __init__(self, token: str | None = None) -> None:
        # HTTP clients and spawned HTTP attempts do not need the SDK/pandas stack.
        import tushare

        settings = get_settings()
        self.token = token or settings.tushare_token
        self._sdk = tushare
        self._sdk.set_token(self.token)

    def pro_bar(
        self,
        ts_code: str | None = None,
        asset: str = "E",
        start_date: str | None = None,
        end_date: str | None = None,
        adj: str | None = None,
        freq: str = "D",
    ) -> list[dict[str, Any]]:
        _get_rate_limiter("pro_bar").acquire()
        df = self._sdk.pro_bar(ts_code=ts_code, asset=asset, start_date=start_date, end_date=end_date, adj=adj, freq=freq)
        if df is None:
            return []
        return df.to_dict(orient="records")
