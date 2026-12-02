"""PSY uses one flag per actual close comparison and complete signal windows."""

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
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 5])
def test_psy_keeps_flat_days_and_waits_for_a_complete_signal(tmp_path, batch_rows):
    # Fifth expansion plan §6. The first comparable positions are up, flat, down, flat.
    days = _write_daily_lake(tmp_path, (10, 12, 12, 10, 10))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=5, calculations=(instance("psy", period=3, signal=2),
                                        instance("psy", period=1, signal=1)),
    ))
    assert result.times == days
    assert dict(result.calculations[0].fields) == {
        "value": (None, None, None, pytest.approx(100 / 3), 0),
        "signal": (None, None, None, None, pytest.approx(50 / 3)),
    }
    assert dict(result.calculations[1].fields) == {
        "value": (None, 100, 0, 0, 0), "signal": (None, 100, 0, 0, 0),
    }


@pytest.mark.parametrize("delta, expected", [(-1, 0), (0, 0), (1, 100)])
def test_psy_default_history_and_direction_extremes(tmp_path, delta, expected):
    days = _write_daily_lake(tmp_path, tuple(30 + delta * i for i in range(23)))
    service = _service(_config(tmp_path, batch_rows=2))
    result = service.calculate(_request(days[-1], count=2, calculations=(instance("psy"),)))
    assert result.times == days[-2:]
    assert result.source.read_start == days[-19]
    assert result.statistics.source_rows == 19
    assert dict(result.calculations[0].parameters) == {"period": 12, "signal": 6}
    assert dict(result.calculations[0].fields) == {"value": (expected,) * 2, "signal": (expected,) * 2}


def test_psy_shares_close_change_and_primary_window(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(20, 31)))
    service = _service(_config(tmp_path, batch_rows=2))
    rsi, vr = instance("rsi", period=2), instance("vr", period=2)
    base_request = _request(days[-1], count=6, calculations=(rsi, vr))
    base = service.calculate(base_request)
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(replace(base_request, calculations=(
        rsi, vr, instance("psy", period=3, signal=2), instance("psy", period=3, signal=1),
    )))
    assert result.times == base.times
    assert result.statistics.source_rows == 11
    assert executed.count("close_change") == executed.count("psy_up_day") == executed.count("psy_value") == 6
    assert executed.count("series_sma") == 12
    assert result.calculations[:2] == base.calculations
    assert dict(result.calculations[0].fields)["value"] == (100,) * 6
    assert dict(result.calculations[1].fields)["value"] == (None,) * 6
    for calculation in result.calculations[2:]:
        assert dict(calculation.fields) == {"value": (100,) * 6, "signal": (100,) * 6}


def test_psy_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    day = _write_daily_lake(tmp_path, (10,))[-1]
    config = _config(tmp_path)
    registry = create_builtin_registry()
    description = describe_calculation(registry, "psy", config=config)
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
        pytest.fail("An invalid indicator request must be rejected before opening the source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("psy"),)))
    for parameter in ("period", "signal"):
        with pytest.raises(RequestInvalidError):
            service.calculate(_request(day, calculations=(instance("psy", **{parameter: 0}),)))
    for internal in ("psy_up_day", "psy_value"):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, calculations=(instance(internal),)))


def test_psy_distinguishes_short_source_history_from_a_resource_limit(tmp_path):
    days = _write_daily_lake(tmp_path, (20, 21, 22, 23, 25, 22))
    request = _request(days[-1], count=2, calculations=(instance("psy"),))
    config = _config(tmp_path)
    result = _service(config).calculate(request)
    assert result.statistics.source_rows == 6 and result.times == days[-2:]
    assert dict(result.calculations[0].fields) == {"value": (None, None), "signal": (None, None)}
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=4)).calculate(request)


@pytest.mark.parametrize("include_brar", [False, True])
def test_cancelled_psy_releases_state_and_retries(tmp_path, monkeypatch, include_brar):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15, 9, 9, 10, 11, 10))
    config = _config(tmp_path, batch_rows=2)
    calculations = (instance("psy", period=3, signal=2),)
    if include_brar:
        calculations += (instance("brar", period=2),)
    request = _request(days[-1], count=6, calculations=calculations)
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record_rows = SourceReadContext.record_price_rows
    deliveries = []

    def cancel_after_history(executor, step):
        result = execute(executor, step)
        if step.name == "retain_input_history":
            control.request_stop("cancel")
        return result

    def count(context, rows, **kwargs):
        record_rows(context, rows, **kwargs)
        deliveries.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_history)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    retry = _service(config).calculate(request)
    assert deliveries == [2] and retry.statistics.source_rows == 10
    assert control.resources_released_at is not None
    assert (retry.times, retry.calculations) == (baseline.times, baseline.calculations)
