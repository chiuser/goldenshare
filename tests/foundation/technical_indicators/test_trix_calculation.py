"""Independent TRIX fixtures for nested EMA, lookback, warmup and cleanup."""

from dataclasses import replace
from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, CalculationUnsupportedError, RequestInvalidError, ResourceLimitError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_trix_uses_previous_third_ema_and_preserves_the_first_empty_signal(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (10, 18, 18))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=3, calculations=(instance("trix", period=3, signal=2),),
    ))
    assert result.times == days
    # Sixth expansion plan §2. Three EMA passes use alpha 1/2.
    # The third pass is 10, 11, 12.5. Its first rate is 10%, then 150/11%.
    assert dict(result.calculations[0].fields) == {
        "value": (None, 10, pytest.approx(150 / 11)),
        "signal": (None, None, pytest.approx(130 / 11)),
    }


def test_trix_period_one_keeps_exact_zero_rule_and_tiny_nonzero_denominators(tmp_path):
    days = _write_daily_lake(tmp_path, (0, 1e-200, 2e-200, 2e-200, 1e-200))
    service = _service(_config(tmp_path, batch_rows=2))
    result = service.calculate(_request(days[-1], count=5, calculations=(
        instance("trix", period=1, signal=2), instance("trix", period=1, signal=1),
    )))
    expected = (None, None, pytest.approx(100), 0, pytest.approx(-50))
    assert result.times == days
    assert dict(result.calculations[0].fields) == {
        "value": expected, "signal": (None, None, None, pytest.approx(50), pytest.approx(-25)),
    }
    assert dict(result.calculations[1].fields) == {"value": expected, "signal": expected}


def test_trix_default_warmup_count_and_flat_prices(tmp_path):
    days = _write_daily_lake(tmp_path, (9.1,) * 269)
    request = _request(days[-1], count=2, calculations=(instance("trix"),))
    config = _config(tmp_path)
    result = _service(replace(config, max_input_rows=268)).calculate(request)
    assert result.statistics.source_rows == 268
    assert result.source.read_start == days[-268] and result.times == days[-2:]
    assert dict(result.calculations[0].parameters) == {"period": 12, "signal": 20}
    assert dict(result.calculations[0].fields) == {"value": (0, 0), "signal": (0, 0)}
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=267)).calculate(request)


def test_trix_full_short_history_succeeds_when_a_finite_warmup_cannot_fit(tmp_path):
    days = _write_daily_lake(tmp_path, (10, 18, 18))
    config = replace(_config(tmp_path, batch_rows=1), max_input_rows=3)
    result = _service(config).calculate(_request(
        days[-1], count=3, calculations=(instance("trix", period=3, signal=2),),
    ))
    assert result.statistics.source_rows == 3 and result.times == days
    assert dict(result.calculations[0].fields) == {
        "value": (None, 10, pytest.approx(150 / 11)), "signal": (None, None, pytest.approx(130 / 11)),
    }


def test_trix_reuses_first_ema_and_shares_main_between_signals(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 18, 18, 20, 20, 17, 19))
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = _service(_config(tmp_path, batch_rows=2)).calculate(_request(
        days[-1], count=7, calculations=(instance("trix", period=3, signal=2),
                                        instance("trix", period=3, signal=1), instance("ema", period=3)),
    ))
    assert executed.count("ema_first") == 3
    assert executed.count("series_lag") == executed.count("trix_value") == 4
    assert executed.count("series_sma") == 8
    first, second, ema = (dict(item.fields) for item in result.calculations)
    assert first["value"] == second["value"] == second["signal"]
    assert ema["value"] == (10, 14, 16, 18, 19, 18, 18.5)


def test_trix_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    day = _write_daily_lake(tmp_path, (10,))[-1]
    config = _config(tmp_path)
    description = describe_calculation(create_builtin_registry(), "trix", config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    assert [(field.name, field.sql_type, field.nullable) for field in description.definition.output_fields] == [
        ("value", "DOUBLE", True), ("signal", "DOUBLE", True),
    ]
    service = _service(config)

    def unexpected_read(*args, **kwargs):
        pytest.fail("An invalid TRIX request must be rejected before opening the price source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("trix"),)))
    for name in ("period", "signal"):
        with pytest.raises(RequestInvalidError):
            service.calculate(_request(day, calculations=(instance("trix", **{name: 0}),)))
    for internal in ("series_lag", "trix_value"):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, calculations=(instance(internal),)))


def test_trix_cancel_after_derived_tail_releases_resources_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=3, calculations=(instance("trix", period=1, signal=2),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record_rows = SourceReadContext.record_price_rows
    deliveries = []

    def cancel(executor, step):
        result = execute(executor, step)
        if step.name == "value_and_signal":
            control.request_stop("cancel")
        return result

    def count(context, rows, **kwargs):
        record_rows(context, rows, **kwargs)
        deliveries.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    retry = _service(config).calculate(request)
    assert deliveries == [2] and retry.statistics.source_rows == 5
    assert control.resources_released_at is not None
    assert (retry.times, retry.calculations) == (baseline.times, baseline.calculations)
