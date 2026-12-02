"""Rolling stock ASI with independently derived swing values and windows."""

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
from test_brar_calculation import write_ohlc
from test_nine_turn_calculation import _config, _request, _service
from test_registry_dependencies import instance


@pytest.mark.parametrize(("previous", "current", "swing"), [
    # A wins only for an inverted prior range here. This synthetic row exercises the formula branch.
    ((10, 12, 11, 10), (11, 14, 11, 13), 512 / 9),
    ((10, 12, 9, 10), (7, 8, 6, 7), -192 / 5),
    ((10, 12, 9, 10), (11, 14, 11, 13), 256 / 5),
    ((9.5, 10, 9, 10), (9, 9, 9, 9), -64),
    ((10, 10, 9, 10), (9, 9, 9, 9), None),
    ((10 - 2**-40, 10, 9, 10), (9, 9, 9, 9), 64 - 2**46),
    ((20, 25, 19, 20), (20, 25, 19, 20), 0),
    ((20, 20, 20, 20), (20, 20, 20, 20), None),
])
def test_asi_swing_divisor_branches_and_zero(tmp_path, previous, current, swing):
    days = write_ohlc(tmp_path, (previous, current))
    result = _service(_config(tmp_path, batch_rows=1)).calculate(_request(
        days[-1], count=2, calculations=(instance("asi", period=1, signal=1),),
    ))
    assert result.times == days
    expected = (None, None if swing is None else pytest.approx(swing))
    assert dict(result.calculations[0].fields) == {"value": expected, "signal": expected}


@pytest.mark.parametrize("batch_rows", [1, 2, 8])
def test_asi_rolls_and_recovers_after_a_missing_swing(tmp_path, batch_rows):
    days = write_ohlc(tmp_path, (
        (9.5, 10, 9, 10), (9, 9, 9, 9), (9, 10, 8, 9), (9, 10, 8, 9),
        (8, 8, 8, 8), (8, 9, 7, 8), (8, 9, 7, 8), (8, 9, 7, 8),
    ))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=8, calculations=(instance("asi", period=2, signal=2),),
    ))
    assert result.times == days
    # The single-bar sequence is empty, -64, 0, 0, empty, 0, 0, 0.
    assert dict(result.calculations[0].fields) == {
        "value": (None, None, -64, 0, None, None, 0, 0),
        "signal": (None, None, None, -32, None, None, None, 0),
    }


def test_asi_default_warmup_first_values_and_resource_limit(tmp_path):
    days = write_ohlc(tmp_path, ((20, 25, 19, 20),) * 39)
    config = _config(tmp_path, batch_rows=2)
    service = _service(config)
    request = _request(days[-1], count=2, calculations=(instance("asi"),))
    result = service.calculate(request)
    assert result.times == days[-2:] and result.source.read_start == days[-37]
    assert result.statistics.source_rows == 37
    assert dict(result.calculations[0].parameters) == {"period": 26, "signal": 10}
    assert dict(result.calculations[0].fields) == {"value": (0, 0), "signal": (0, 0)}
    short = service.calculate(_request(days[35], count=36, calculations=request.calculations))
    assert short.times == days[:36] and short.statistics.source_rows == 36
    assert dict(short.calculations[0].fields) == {
        "value": (None,) * 26 + (0,) * 10, "signal": (None,) * 35 + (0,),
    }
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=36)).calculate(request)


def test_asi_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    day = write_ohlc(tmp_path, ((20, 25, 19, 20),))[-1]
    config = _config(tmp_path)
    registry = create_builtin_registry()
    description = describe_calculation(registry, "asi", config=config)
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
        pytest.fail("An invalid ASI request must be rejected before opening the source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("asi"),)))
    for name in ("period", "signal"):
        with pytest.raises(RequestInvalidError):
            service.calculate(_request(day, calculations=(instance("asi", **{name: 0}),)))
    for internal in ("asi_swing", "asi_value"):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, calculations=(instance(internal),)))


def test_cancelled_asi_and_emv_release_history_and_retry_together(tmp_path, monkeypatch):
    days = write_ohlc(tmp_path, tuple((c, c + 5, c - 1, c) for c in (20, 21, 22, 21, 23, 24)))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=3, calculations=(
        instance("emv", period=1, signal=2), instance("asi", period=2, signal=2),
    ))
    service = _service(config)
    baseline = service.calculate(request)
    for calculation, expected in zip(request.calculations, baseline.calculations, strict=True):
        assert service.calculate(replace(request, calculations=(calculation,))).calculations == (expected,)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record_rows = SourceReadContext.record_price_rows
    delivered = []

    def cancel(executor, step):
        result = execute(executor, step)
        if step.name == "retain_input_history":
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
    assert delivered == [2] and retry.statistics.source_rows == 6
    assert control.resources_released_at is not None
    assert (retry.times, retry.calculations) == (baseline.times, baseline.calculations)
