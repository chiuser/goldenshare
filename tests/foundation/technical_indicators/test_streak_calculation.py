"""Page-local stock streaks with independently specified counts and bounds."""

from dataclasses import replace
from datetime import date
from time import monotonic

import pyarrow as pa
import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation, list_calculations
from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance
from test_stage_b_stock_daily import CODE, _write


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_streak_distinguishes_bounds_and_completed_runs(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (10, 11, 12, 12, 13, 12, 11))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=7, calculations=(instance("streak"),),
    ))
    assert result.times == days and result.statistics.source_rows == 7
    assert dict(result.calculations[0].fields) == {
        "updays": (None, 1, 2, 0, 1, 0, 0), "downdays": (None, 0, 0, 0, 0, 1, 2),
        "updays_exact": (None, 0, 0, 1, 1, 1, 1), "downdays_exact": (None, 1, 1, 1, 1, 1, 1),
    }


def test_streak_uses_no_historical_rows_when_another_indicator_needs_them(tmp_path):
    days = _write_daily_lake(tmp_path, (9, 10, 11, 12, 13, 13, 14))
    service = _service(_config(tmp_path, batch_rows=2))
    request = _request(days[-1], count=4, calculations=(instance("streak"),))
    alone = service.calculate(request)
    combined = service.calculate(replace(request, calculations=(*request.calculations, instance("ma", period=4))))
    assert alone.statistics.source_rows == 4 and combined.statistics.source_rows == 7
    assert combined.times == alone.times == days[-4:]
    assert combined.calculations[:1] == alone.calculations
    assert dict(alone.calculations[0].fields) == {
        "updays": (None, 1, 0, 1), "downdays": (None, 0, 0, 0),
        "updays_exact": (None, 0, 1, 1), "downdays_exact": (None, 1, 1, 1),
    }
    singleton = service.calculate(_request(days[4], calculations=request.calculations))
    assert singleton.times == (days[4],) and singleton.statistics.source_rows == 1
    assert all(values == (None,) for _, values in singleton.calculations[0].fields)


def test_streak_compares_with_previous_actual_bar_across_full_day_suspension(tmp_path):
    days = _write_daily_lake(tmp_path, (10, 11, 50, 12))
    suspended = days[2]
    (tmp_path / f"silver/quote/stock_daily/trade_date={suspended}/part-000.parquet").unlink()
    _write(tmp_path, f"silver/quote/stock_suspend_daily/trade_date={suspended}/part-000.parquet",
           [("ts_code", pa.string()), ("trade_date", pa.date32()),
            ("suspend_type", pa.string()), ("suspend_timing", pa.string())],
           [dict(ts_code=CODE, trade_date=suspended, suspend_type="S", suspend_timing=None)])
    service = _service(_config(tmp_path, batch_rows=1))
    result = service.calculate(_request(days[-1], count=3, calculations=(instance("streak"),)))
    assert result.times == (*days[:2], days[-1]) and result.statistics.source_rows == 3
    assert dict(result.calculations[0].fields)["updays"] == (None, 1, 2)


def assert_stock_daily_scope(tmp_path, monkeypatch, calculation, fields, internals=()):
    config = _config(tmp_path)
    registry = create_builtin_registry()
    description = describe_calculation(registry, calculation, config=config)
    assert description in list_calculations(registry, config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    assert [(field.name, field.sql_type, field.nullable) for field in description.definition.output_fields] == [
        (name, "DOUBLE", nullable) for name, nullable in fields
    ]
    assert description.definition.parameter_specs == ()

    def unexpected_read(*args, **kwargs):
        pytest.fail("This request must fail before opening the price source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    service = _service(config)
    day = date(2026, 1, 5)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance(calculation),)))
    with pytest.raises(CalculationUnsupportedError, match="Unknown calculation parameter"):
        service.calculate(_request(day, calculations=(instance(calculation, period=2),)))
    for internal in internals:
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, calculations=(instance(internal),)))


def test_streak_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    assert_stock_daily_scope(tmp_path, monkeypatch, "streak", tuple(
        (name, True) for name in ("updays", "downdays", "updays_exact", "downdays_exact")
    ))


def assert_cancel_retries(config, request, monkeypatch, step_name, *, cancelled_rows, retried_rows, stop_seq=None):
    service = _service(config)
    baseline = service.calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record_rows = SourceReadContext.record_price_rows
    delivered = []

    def cancel(executor, step):
        result = execute(executor, step)
        if step.name == step_name and (stop_seq is None or step.bindings == (stop_seq,)):
            control.request_stop("cancel")
        return result

    def count(context, rows, **kwargs):
        record_rows(context, rows, **kwargs)
        delivered.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    retry = service.calculate(request)
    assert sum(delivered) == cancelled_rows and retry.statistics.source_rows == retried_rows
    assert control.resources_released_at is not None
    assert (retry.times, retry.calculations) == (baseline.times, baseline.calculations)


def test_cancelled_streak_releases_state_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 11, 12))
    assert_cancel_retries(_config(tmp_path, batch_rows=2),
                          _request(days[-1], count=3, calculations=(instance("streak"),)),
                          monkeypatch, "update_streak_state", cancelled_rows=2, retried_rows=3)
