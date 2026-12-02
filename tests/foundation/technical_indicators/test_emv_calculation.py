"""Stock EMV with independent price and traded-share examples."""

from dataclasses import replace
from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation, list_calculations
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, CalculationUnsupportedError, RequestInvalidError, ResourceLimitError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 8])
def test_emv_uses_shares_and_keeps_invalid_windows_aligned(tmp_path, batch_rows):
    days = write_hlcv(tmp_path, (
        (12, 8, 10, 200_000), (13, 9, 11, 200_000), (14, 10, 12, 0), (13, 13, 13, 200_000),
        (16, 12, 14, None), (15, 11, 13, 200_000), (16, 12, 14, 200_000), (17, 13, 15, 200_000),
    ))
    request = _request(days[-1], count=len(days), calculations=(
        instance("emv", period=1, signal=1), instance("emv", period=2, signal=2),
    ))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(request)
    assert result.times == days
    # One yuan of midpoint movement times four yuan of range, with 20m shares, gives 20.
    raw = (None, 20, None, 0, None, -20, 20, 20)
    assert dict(result.calculations[0].fields) == {"value": raw, "signal": raw}
    assert dict(result.calculations[1].fields) == {
        "value": (None,) * 6 + (0, 20), "signal": (None,) * 7 + (10,),
    }


def test_emv_default_warmup_first_values_and_resource_limit(tmp_path):
    days = write_hlcv(tmp_path, [(i + 12, i + 8, i + 10, 200_000) for i in range(26)])
    config = _config(tmp_path, batch_rows=2)
    service = _service(config)
    request = _request(days[-1], count=2, calculations=(instance("emv"),))
    result = service.calculate(request)
    assert result.times == days[-2:] and result.source.read_start == days[-24]
    assert result.statistics.source_rows == 24
    assert dict(result.calculations[0].parameters) == {"period": 14, "signal": 9}
    assert dict(result.calculations[0].fields) == {"value": (20, 20), "signal": (20, 20)}
    short = service.calculate(_request(days[22], count=23, calculations=request.calculations))
    assert short.times == days[:23] and short.statistics.source_rows == 23
    assert dict(short.calculations[0].fields) == {
        "value": (None,) * 14 + (20,) * 9, "signal": (None,) * 22 + (20,),
    }
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=23)).calculate(request)


def test_emv_different_signals_share_one_main_line_and_price_read(tmp_path, monkeypatch):
    days = write_hlcv(tmp_path, [(i + 12, i + 8, i + 10, 200_000) for i in range(9)])
    service = _service(_config(tmp_path, batch_rows=2))
    execute = DuckDBExecutor.execute
    executed = []

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(_request(days[-1], count=5, calculations=(
        instance("emv", period=2, signal=2), instance("emv", period=2, signal=3),
    )))
    assert result.statistics.source_rows == 9
    for step in ("emv_midpoint", "series_lag", "emv_raw"):
        assert executed.count(step) == 5
    assert executed.count("series_sma") == 15  # One main line and two signals in each of five batches.
    for calculation in result.calculations:
        assert dict(calculation.fields) == {"value": (20,) * 5, "signal": (20,) * 5}


def test_emv_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    day = write_hlcv(tmp_path, ((12, 8, 10, 200_000),))[-1]
    config = _config(tmp_path)
    registry = create_builtin_registry()
    description = describe_calculation(registry, "emv", config=config)
    assert description in list_calculations(registry, config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    assert [(field.name, field.sql_type, field.nullable) for field in description.definition.output_fields] == [
        ("value", "DOUBLE", True), ("signal", "DOUBLE", True),
    ]
    service = _service(config)

    def unexpected_read(*args, **kwargs):
        pytest.fail("An invalid EMV request must be rejected before opening the source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("emv"),)))
    for name in ("period", "signal"):
        with pytest.raises(RequestInvalidError):
            service.calculate(_request(day, calculations=(instance("emv", **{name: 0}),)))
    for internal in ("emv_midpoint", "emv_raw", "emv_value"):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, calculations=(instance(internal),)))


def test_cancelled_emv_releases_state_and_retries(tmp_path, monkeypatch):
    days = write_hlcv(tmp_path, [(i + 12, i + 8, i + 10, 200_000) for i in range(5)])
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=3, calculations=(instance("emv", period=1, signal=2),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record_rows = SourceReadContext.record_price_rows
    delivered = []

    def cancel(executor, step):
        result = execute(executor, step)
        if step.name == "value_and_signal":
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
    retry = _service(config).calculate(request)
    assert delivered == [2] and retry.statistics.source_rows == 5
    assert control.resources_released_at is not None
    assert (retry.times, retry.calculations) == (baseline.times, baseline.calculations)
