"""Connect the index daily query, indicator service and HTTP response."""

from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request

from src.app.runtime.technical_indicators.execution import _execute
from src.app.runtime.technical_indicators.read_session import open_technical_indicator_read_session
from src.biz.queries.wealth.market.index_detail.index_detail_kline_query_service import IndexDetailKlineQueryService
from src.biz.services.wealth.market.index_detail.index_detail_universe import IndexDetailQueryError, IndexDetailRequestError
from src.biz.services.wealth.market.index_detail.index_kline_calculations import index_daily_calculations
from src.db import get_session_factory
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader, IndexDailyLakeSourceError
from goldenshare_technical_indicators.contracts import CalculationRequest
from goldenshare_technical_indicators.errors import (
    OutputEncodingError, SourceReadError, TechnicalIndicatorError,
)
from goldenshare_technical_indicators.output.encoding import encode_response_utf8
from goldenshare_technical_indicators.service import TechnicalIndicatorService


async def run_index_daily_kline(
    request: Request, *, daily_lake: IndexDailyLakeReader | None, arrived_at: float,
    ts_code: str, period: str, end_date: date | None, limit: int, project=None,
) -> bytes:
    runtime = getattr(request.app.state, "technical_indicator_runtime", None)
    if runtime is None:
        raise IndexDetailQueryError(f"{ts_code} 日线指标运行环境未装配")

    use_dg = runtime.config.data_location == "dg"
    if use_dg and limit > runtime.config.max_output_rows:
        raise IndexDetailRequestError(f"日线 limit 必须在 1 到 {runtime.config.max_output_rows} 之间")
    if use_dg and daily_lake is None:
        daily_lake = IndexDailyLakeReader(Path(runtime.config.goldenshare_lake_root))
    if not use_dg:
        daily_lake = None
    query_params = dict(ts_code=ts_code, period=period, end_date=end_date,
                        limit=limit)

    def work(params, control) -> bytes:
        timezone = ZoneInfo("Asia/Shanghai")
        service = TechnicalIndicatorService(
            source=runtime.source, registry=runtime.registry, config=runtime.config, control=control,
        )

        def calculate(end, latest_rows):
            calculation = CalculationRequest(
                security_type="index", ts_code=ts_code, period="day", adjustment="none",
                calculations=index_daily_calculations(ts_code, include_nine_turn=use_dg),
                end=datetime.combine(end, time.min, timezone),
                latest_rows=latest_rows,
            )
            try:
                return service.calculate_with_source(calculation)
            except SourceReadError:
                raise
            except TechnicalIndicatorError as exc:
                control.check_active()
                raise IndexDetailQueryError(f"{ts_code} 日线指标计算失败") from exc

        query = IndexDetailKlineQueryService(daily_lake=daily_lake)
        try:
            if use_dg:
                facts = query.query_kline(None, **params, calculate_recent=calculate, check_active=control.check_active)
            else:
                with open_technical_indicator_read_session(get_session_factory(), control) as session:
                    context, identity = query.resolve_prod_context(session, ts_code=ts_code, end_date=end_date)
                control.check_active()
                facts = query.query_prod_kline(context=context, identity=identity, limit=limit, calculate=calculate)
            response = facts[0] if project is None else project(*facts)
        except SourceReadError as exc:
            reason = f"：{exc.detail}" if exc.detail else ""
            raise IndexDetailQueryError(f"{ts_code} 读取数据失败{reason}") from exc
        except IndexDailyLakeSourceError as exc:
            raise IndexDetailQueryError(f"{ts_code} 日线行情读取失败") from exc

        payload = response.model_dump(mode="json", by_alias=True, exclude_none=False, exclude_unset=False)
        try:
            return encode_response_utf8(payload, control=control)
        except OutputEncodingError as exc:
            raise IndexDetailQueryError(f"{ts_code} 日线回包编码失败") from exc

    return await _execute(
        runtime, arrived_at=arrived_at, validate_before_wait=lambda: query_params,
        work=work, receive=request.receive,
    )
