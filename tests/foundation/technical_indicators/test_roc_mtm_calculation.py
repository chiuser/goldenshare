"""Price lookback and complete, request-local ROC and MTM signal windows."""

from dataclasses import replace
from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.calculation.indicators.close_lag import DEFINITION, CloseLagCalculation
from goldenshare_technical_indicators.calculation.registry import CalculationRegistry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, CalculationUnsupportedError, RequestInvalidError, ResourceLimitError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.service import TechnicalIndicatorService
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_close_lag_node_keeps_history_across_short_batches(tmp_path, batch_rows):
    closes = (7, 8, 9, 12, 6, 9, 14)
    days = _write_daily_lake(tmp_path, closes)
    config = _config(tmp_path, batch_rows=batch_rows)
    registry = CalculationRegistry()
    registry.register(replace(DEFINITION, public=True), CloseLagCalculation)
    registry.freeze()
    service = TechnicalIndicatorService(config=config, source=LakeTechnicalIndicatorPriceSource(config),
                                        registry=registry)
    result = service.calculate(_request(days[-1], count=7, calculations=(instance("close_lag", period=3),)))
    assert result.times == days
    assert dict(result.calculations[0].fields) == {
        "close": closes, "previous": (None, None, None, 7, 8, 9, 12),
    }


@pytest.mark.parametrize("batch_rows", [1, 2, 6, 10])
def test_roc_and_mtm_treat_zero_baseline_differently_and_wait_for_complete_signal(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (10, 12, 0, 10, 12, 14, 9, 12, 16, 12))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=10, calculations=(instance("roc", period=3, signal=2),
                                         instance("mtm", period=3, signal=2),
                                         instance("roc", period=3, signal=1))))
    assert result.times == days
    roc, mtm, unaveraged = [dict(item.fields) for item in result.calculations]
    assert roc["value"] == (None, None, None, 0, 0, None, pytest.approx(-10), 0,
                            pytest.approx(100 / 7), pytest.approx(100 / 3))
    assert roc["signal"] == (None, None, None, None, 0, None, None, pytest.approx(-5),
                             pytest.approx(50 / 7), pytest.approx(500 / 21))
    assert mtm["value"] == (None, None, None, 0, 0, 14, -1, 0, 2, 3)
    assert mtm["signal"] == (None, None, None, None, 0, 7, 6.5, -0.5, 1, 2.5)
    assert unaveraged["value"] == unaveraged["signal"] == roc["value"]


def test_roc_mtm_share_the_lag_and_get_distinct_rolling_sums(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(11, 38)))
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = _service(_config(tmp_path)).calculate(_request(days[-1], calculations=(
        instance("roc"), instance("mtm"), instance("roc", signal=2), instance("mtm", period=3, signal=2),
    )))
    roc, mtm, _, _ = result.calculations
    assert dict(roc.parameters) == dict(mtm.parameters) == {"period": 12, "signal": 6}
    assert result.statistics.source_rows == 18
    assert executed.count("close_lag") == 2
    assert executed.count("roc_value") == 1 and executed.count("mtm_value") == 2
    assert executed.count("rolling_sum") == executed.count("series_sma") == 4
    assert dict(mtm.fields) == {"value": (12,), "signal": (12,)}
    assert dict(roc.fields)["value"] == (pytest.approx(48),)
    expected = sum(1200 / start for start in range(20, 26)) / 6
    assert dict(roc.fields)["signal"] == (pytest.approx(expected),)


@pytest.mark.parametrize("name", ["roc", "mtm"])
def test_roc_mtm_discovery_and_invalid_requests(tmp_path, name):
    days = _write_daily_lake(tmp_path, tuple(range(10, 33)))
    config = _config(tmp_path)
    registry = create_builtin_registry()
    description = describe_calculation(registry, name, config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    service = _service(config)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(days[-1], kind=kind, period=period, adjustment=mode,
                                       calculations=(instance(name),)))
    for internal in ("close_lag", "roc_value", "mtm_value", "series_sma"):
        assert not registry.resolve_dependency(internal, "1.0.0").public
        with pytest.raises(CalculationUnsupportedError):
            registry.resolve(internal)
    with pytest.raises(RequestInvalidError):
        service.calculate(_request(days[-1], calculations=(instance(name, signal=0),)))
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=4)).calculate(
            _request(days[-1], calculations=(instance(name),)))


@pytest.mark.parametrize("stop_at", ["retain_tail", "retain_input_history"])
def test_cancelled_momentum_releases_raw_and_derived_history_and_retries(tmp_path, monkeypatch, stop_at):
    days = _write_daily_lake(tmp_path, tuple(range(11, 23)))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=6, calculations=(instance("roc", period=3, signal=2),
                                                       instance("mtm", period=3, signal=2)))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record = SourceReadContext.record_price_rows
    read_contexts = []

    def cancel(executor, step):
        result = execute(executor, step)
        if step.name == stop_at:
            control.request_stop("cancel")
        return result

    def count(context, rows, **kwargs):
        record(context, rows, **kwargs)
        read_contexts.append(context)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    retry = _service(config).calculate(request)
    assert len(read_contexts) == 1 and read_contexts[0].source_rows == 2
    assert retry.statistics.source_rows == 10
    # The locator can open all 10 price files before the first calculation batch.
    # qfq also opens its latest basis file and one factor file per converted row.
    assert read_contexts[0].locator_rows == retry.statistics.locator_rows == 10
    assert (read_contexts[0].source_files, retry.statistics.source_files) == (13, 20)
    assert control.resources_released_at is not None
    assert retry.times == baseline.times and retry.calculations == baseline.calculations
